import contextlib
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from fbn.session_analysis.cli import main
from fbn.session_analysis.config import ModelProfile, resolve_profile
from fbn.session_analysis.output_policy import OutputPolicy
from fbn.session_analysis.service import SessionAnalysisService
from fbn.session_analysis.workflow import run_session_analysis
from fbn.session_analysis.input import SessionInput
from tests.session_analysis.test_workflow import FakeExecutor
from tests.task_analytics.test_pipeline import fixture


class ServiceCLITests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / 'source.json'
        self.source.write_text(json.dumps(fixture()))

    def tearDown(self):
        self.temp.cleanup()

    def test_cli_combined_fake_execution_and_explicit_no_save(self):
        output = StringIO()
        with contextlib.redirect_stdout(output), patch('fbn.session_analysis.transports.memory_codex.CodexMemoryExecutor', lambda profile: FakeExecutor()):
            code = main(['--session-file', str(self.source), '--no-save-submission'])
        record = json.loads(output.getvalue())
        self.assertEqual(code, 0, record)
        self.assertEqual(record['submission']['schema'], 'fbn-session-submission-1')
        self.assertEqual(list(self.root.iterdir()), [self.source])
        self.assertNotIn(str(self.source), output.getvalue())

    def test_cli_opencode_export_runs_both_stages_and_saves_restricted_submission(self):
        data = fixture()
        messages = []

        def append(kind, **fields):
            index = len(messages)
            messages.append({"id": f"msg_fictional_{index}", "type": kind,
                             "time": {"created": 1794276000000 + index * 1000}, **fields})

        for message in data["conversation"]["messages"]:
            if message["role"] == "user":
                append("user", text=message["text"])
            else:
                append("assistant", content=[{"type": "text", "text": message["text"]}], finish="stop",
                       model={"id": "gpt-5.5", "providerID": "openai", "variant": "max"})
                append("idle", outcome="succeeded")
        first_assistant = next(message for message in messages if message["type"] == "assistant")
        first_assistant["tokens"] = {"input": 10, "output": 5, "reasoning": 2, "cache": {"read": 3, "write": 1}}
        self.source.write_text(json.dumps({"info": {"id": "ses_fictional"}, "messages": messages}))
        destination = self.root / "submission.json"
        worker = FakeExecutor(data)
        worker.profile = resolve_profile(source_harness="opencode")
        output = StringIO()
        with contextlib.redirect_stdout(output), patch(
            "fbn.session_analysis.transports.opencode_go.OpenCodeGoExecutor", return_value=worker
        ) as executor:
            code = main(["--source-harness", "opencode", "--session-file", str(self.source),
                         "--save-submission", str(destination)])
        result = json.loads(output.getvalue())
        self.assertEqual(code, 0, result)
        saved = json.loads(destination.read_text())
        self.assertEqual(saved, result["submission"])
        self.assertEqual([request[0] for request in worker.requests], ["evidence", "assessment"])
        setup = saved["work_setup"][0]
        self.assertEqual((setup["harness"], setup["model"], setup["provider"], setup["variant"],
                          setup["reasoning_effort"]),
                         ("opencode", "gpt-5.5", "openai", "max", "max"))
        self.assertEqual(saved["setup_segments"][0]["setup"], setup)
        evaluator = saved["provenance"]["evaluator"]
        self.assertEqual((evaluator["harness"], evaluator["model"], evaluator["reasoning_effort"]),
                         ("opencode-go", "deepseek-v4.1-flash", "high"))
        executor.assert_called_once_with(worker.profile)
        self.assertEqual(saved["timing"]["work_turns"], 3)
        expected_usage = {"input_tokens": 14, "cached_input_tokens": 3, "output_tokens": 7,
                          "reasoning_output_tokens": 2, "total_tokens": 21, "partial": True, "missing": False}
        self.assertEqual(saved["work_usage"], expected_usage)
        self.assertEqual(saved["setup_segments"][0]["usage"], expected_usage)
        self.assertIn("partial_usage", saved["quality"]["warning_codes"])
        self.assertIsNone(saved["human_feedback"])
        self.assertNotIn("ses_fictional", destination.read_text())
        self.assertNotIn(messages[0]["text"], destination.read_text())

    def test_cli_rejects_codex_evaluator_for_opencode_source(self):
        output = StringIO()
        with contextlib.redirect_stdout(output):
            code = main(["--source-harness", "opencode", "--harness", "codex",
                         "--session-file", str(self.source), "--no-save-submission"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output.getvalue())["error_code"], "evaluator_source_mismatch")

    def test_cli_default_saves_restricted_record_to_controlled_dated_destination(self):
        from fbn.session_analysis.submission import validate_submission
        output = StringIO()
        source_before = self.source.read_bytes()
        destination_root = self.root / 'submissions'
        with contextlib.redirect_stdout(output), patch('fbn.session_analysis.transports.memory_codex.CodexMemoryExecutor', lambda profile: FakeExecutor()):
            code = main(['--session-file', str(self.source), '--submission-root', str(destination_root),
                         '--session-name', 'fictional-session'])
        result = json.loads(output.getvalue())
        self.assertEqual(code, 0, result)
        saved = Path(result['saved_submission'])
        relative = saved.resolve().relative_to(destination_root.resolve())
        self.assertEqual(len(relative.parts), 2)
        self.assertEqual(relative.parts[0], datetime.now(timezone(timedelta(hours=8))).strftime('task-summary-%Y-%m-%d'))
        self.assertRegex(saved.name, r'^fictional-session-[0-9a-f]{12}\.json$')
        record = json.loads(saved.read_text())
        validate_submission(record)
        self.assertEqual(record, result['submission'])
        self.assertIsNone(result['saved_private_archive'])
        self.assertNotIn(str(self.source), saved.read_text())
        self.assertEqual(self.source.read_bytes(), source_before)
        self.assertEqual({path.resolve() for path in self.root.rglob('*') if path.is_file()},
                         {self.source.resolve(), saved.resolve()})

    def test_cli_invalid_argument_is_content_free(self):
        output, errors = StringIO(), StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            with self.assertRaises(SystemExit):
                main(['--FICTIONAL_PRIVATE_CLI_MARKER'])
        self.assertNotIn('FICTIONAL_PRIVATE_CLI_MARKER', output.getvalue() + errors.getvalue())

    def test_same_process_feedback_handoff_and_eof_deferral(self):
        destination = self.root / 'submission.json'
        answers = {'will_use': True, 'happy_with_work': 'positive', 'worked_score': 5}
        output = StringIO()
        fake = lambda profile: FakeExecutor()
        argv = ['--mode', 'in-session', '--session-file', str(self.source), '--cutoff-at',
                '2026-10-25T10:00:00+08:00', '--feedback-stdin', '--save-submission', str(destination)]
        with contextlib.redirect_stdout(output), patch('sys.stdin', StringIO(json.dumps(answers) + '\n')), patch('fbn.session_analysis.transports.memory_codex.CodexMemoryExecutor', fake):
            code = main(argv)
        self.assertEqual(code, 0, output.getvalue())
        messages = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(len(messages), 2)
        self.assertEqual(len(messages[0]['questions']), 3)
        self.assertEqual({key: json.loads(destination.read_text())['human_feedback'][key] for key in answers}, answers)
        destination.unlink()
        with contextlib.redirect_stdout(StringIO()), patch('sys.stdin', StringIO('')), patch('fbn.session_analysis.transports.memory_codex.CodexMemoryExecutor', fake):
            self.assertEqual(main(argv), 1)
        self.assertFalse(destination.exists())

    def test_service_and_feedback_save_no_models_or_sidecars(self):
        service = SessionAnalysisService(self.root)
        result = run_session_analysis(SessionInput(summary=fixture()), ModelProfile(), OutputPolicy(save_submission=False), FakeExecutor())
        record = result.submission
        service._jobs['fictional'] = dict(result.as_dict(), job_id='fictional')
        destination = self.root / 'submission.json'
        destination.write_text(json.dumps(record))
        service._save_paths[record['record_id']] = destination
        answers = {'will_use': False, 'happy_with_work': 'neutral', 'worked_score': None}
        with patch('fbn.session_analysis.workflow.run_session_analysis', side_effect=AssertionError('no model rerun')):
            revised = service.feedback(record, answers, record['revision'])
        self.assertEqual(revised['record_id'], record['record_id'])
        self.assertEqual(revised['revision'], record['revision'] + 1)
        self.assertEqual(json.loads(destination.read_text()), revised)
        self.assertEqual({p.name for p in self.root.iterdir()}, {'source.json', 'submission.json'})
        with self.assertRaises(ValueError):
            service.feedback(record, answers, record['revision'])

    def test_service_jobs_use_same_workflow_and_old_feedback_cannot_replace_new_export(self):
        class Immediate:
            def __init__(self, target, **kwargs):
                self.target = target
            def start(self):
                self.target()
        service = SessionAnalysisService(self.root, executor_factory=lambda profile: FakeExecutor())
        destination = self.root / 'submission.json'
        payload = {'session_file':str(self.source.resolve()), 'save_submission':True, 'submission_path':str(destination.resolve())}
        with patch('fbn.session_analysis.service.threading.Thread', Immediate):
            first = service.get(service.start(payload)['job_id'])
            second = service.get(service.start(payload)['job_id'])
        self.assertEqual(first['status'], 'complete', first)
        self.assertEqual(second['status'], 'complete', second)
        record = first['submission']
        current = destination.read_bytes()
        with self.assertRaisesRegex(ValueError, 'stale_export'):
            service.feedback(record, {'will_use':True,'happy_with_work':None,'worked_score':None}, record['revision'])
        self.assertEqual(destination.read_bytes(), current)
        altered = json.loads(json.dumps(second['submission']))
        altered['analytics']['classification']['difficulty'] = 'routine'
        if altered == second['submission']:
            altered['analytics']['classification']['difficulty'] = 'complex'
        with self.assertRaisesRegex(ValueError, 'stale_feedback'):
            service.feedback(altered, None, altered['revision'])

    def test_service_default_save_and_later_feedback_reuse_one_restricted_file(self):
        from fbn.session_analysis.submission import validate_submission
        class Immediate:
            def __init__(self, target, **kwargs):
                self.target = target
            def start(self):
                self.target()
        executors = []
        def factory(profile):
            worker = FakeExecutor()
            executors.append(worker)
            return worker
        service = SessionAnalysisService(self.root, executor_factory=factory)
        with patch('fbn.session_analysis.service.threading.Thread', Immediate):
            result = service.get(service.start({'session_file': str(self.source.resolve()),
                                               'session_name': 'fictional-service'})['job_id'])
        self.assertEqual(result['status'], 'complete', result)
        saved = Path(result['saved_submission'])
        relative = saved.resolve().relative_to(self.root.resolve())
        self.assertEqual(len(relative.parts), 2)
        self.assertRegex(relative.parts[0], r'^task-summary-\d{4}-\d{2}-\d{2}$')
        self.assertRegex(saved.name, r'^fictional-service-[0-9a-f]{12}\.json$')
        record = json.loads(saved.read_text())
        validate_submission(record)
        self.assertIsNone(result['saved_private_archive'])
        self.assertEqual([stage[0] for stage in executors[0].requests], ['evidence', 'assessment'])
        with patch('fbn.session_analysis.workflow.run_session_analysis', side_effect=AssertionError('feedback must not rerun models')):
            revised = service.feedback(record, {'will_use': True, 'happy_with_work': 'positive', 'worked_score': 5}, record['revision'])
        self.assertEqual(revised['record_id'], record['record_id'])
        self.assertEqual(revised['revision'], record['revision'] + 1)
        self.assertEqual(json.loads(saved.read_text()), revised)
        self.assertEqual(service.get(result['job_id'])['submission'], revised)
        self.assertEqual({path.resolve() for path in self.root.rglob('*') if path.is_file()},
                         {self.source.resolve(), saved.resolve()})

    def test_http_combined_routes_reject_private_marker_and_validate_feedback(self):
        from fbn.app.server import make_server
        from fbn.dashboard.captured_tasks import Engine
        engine = Engine(self.root / 'engine', self.root / 'no-codex', self.root / 'no-helper')
        service = SessionAnalysisService(self.root, executor_factory=lambda profile: FakeExecutor())
        server = make_server(engine, port=0, session_analysis=service)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        address = 'http://127.0.0.1:%s' % server.server_port
        try:
            with urlopen(address + '/api/session-analysis/config') as response:
                config = json.load(response)
            self.assertEqual(config['model'], 'gpt-6-luna')
            marker = 'FICTIONAL_PRIVATE_HTTP_MARKER'
            request = Request(address + '/api/session-analysis/start', data=json.dumps({'session_file':marker}).encode(), headers={'Content-Type':'application/json'})
            with self.assertRaises(HTTPError) as raised:
                urlopen(request)
            self.assertNotIn(marker, raised.exception.read().decode())
            record = run_session_analysis(SessionInput(summary=fixture()), ModelProfile(), OutputPolicy(save_submission=False), FakeExecutor()).submission
            body = {'record':record,'feedback':{'will_use':True,'happy_with_work':'positive','worked_score':5},'expected_revision':record['revision']}
            request = Request(address + '/api/session-analysis/feedback',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
            with urlopen(request) as response:
                revised = json.load(response)
            self.assertEqual(revised['revision'], record['revision'] + 1)
        finally:
            server.shutdown()
            server.server_close()
            worker.join()


if __name__ == '__main__':
    unittest.main()
