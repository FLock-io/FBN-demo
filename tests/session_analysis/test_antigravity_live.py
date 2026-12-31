"""Fictional injected host metadata exercises the live helper, without a host UI."""
import contextlib
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import uuid4

from fbn.session_analysis import antigravity_context as context, antigravity_skill as skill
from fbn.session_analysis.input import InputError
from fbn.session_analysis.transports.memory_codex import ModelError
from tests.session_analysis.test_antigravity_batch import fictional_transcript
from tests.session_analysis.test_workflow import FakeExecutor
from tests.task_analytics.test_pipeline import fixture


class AntigravityLiveTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.home, self.guard = self.root / 'home', self.root / 'guard'
        self.guard.mkdir()
        self.chat = str(uuid4())
        self.app = self.home / '.gemini' / 'antigravity'
        self.path = self.app / 'brain' / self.chat / '.system_generated/logs/transcript.jsonl'
        self.path.parent.mkdir(parents=True)
        self.data = fixture()
        self.rows = [json.loads(line) for line in fictional_transcript(self.data).splitlines()]
        self.start = datetime.now(timezone.utc) - timedelta(seconds=100)
        for index, row in enumerate(self.rows):
            row['created_at'] = (self.start + timedelta(seconds=index)).isoformat()
        self.add('USER_INPUT', '/fbn-session-analysis-antigravity', source='USER_EXPLICIT')
        self.add_call('run_command', {'CommandLine':'python3 /fictional/fbn_antigravity_session.py inspect'})
        self.write()
        self.environment = {'ANTIGRAVITY_CONVERSATION_ID':self.chat,
                            'ANTIGRAVITY_APP_DATA_DIR':str(self.app)}
        self.set_step()
        self.worker = FakeExecutor(self.data)
        from fbn.session_analysis.config import resolve_profile
        self.worker.profile = resolve_profile(source_harness='antigravity')
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch('pathlib.Path.home', return_value=self.home))
        self.stack.enter_context(patch.dict(os.environ, self.environment))
        self.stack.enter_context(patch.object(skill.tempfile, 'gettempdir', return_value=str(self.guard)))
        self.factory = self.stack.enter_context(patch(
            'fbn.session_analysis.transports.gemini.GeminiExecutor', return_value=self.worker))
        self.upload = self.stack.enter_context(patch.object(skill, 'after_save', return_value={'status':'off'}))
        self.options = ['--output-directory', str(self.root / 'reports')]

    def add(self, kind, content='', source='MODEL', status='DONE', **fields):
        index = len(self.rows)
        row = {'step_index':index, 'type':kind, 'source':source, 'status':status,
               'created_at':(self.start + timedelta(seconds=index)).isoformat(), 'content':content, **fields}
        self.rows.append(row)
        return row

    def add_call(self, name, args):
        return self.add('PLANNER_RESPONSE', tool_calls=[{'name':name, 'args':args}])

    def write(self):
        self.path.write_text(''.join(json.dumps(row) + '\n' for row in self.rows))

    def set_step(self):
        step = len(self.rows)
        self.environment['ANTIGRAVITY_SOURCE_METADATA'] = json.dumps({
            'conversationId':self.chat, 'rootConversationId':self.chat,
            'contentKind':'CONTENT_KIND_CONVERSATION', 'stepIndex':step,
            'tool':{'conversationId':self.chat, 'stepIndex':step}})
        if hasattr(self, 'stack'):
            os.environ['ANTIGRAVITY_SOURCE_METADATA'] = self.environment['ANTIGRAVITY_SOURCE_METADATA']

    def invoke(self, action, checkpoint=None):
        output = StringIO()
        arguments = [action, *self.options]
        if checkpoint is not None:
            arguments.extend(['--checkpoint', checkpoint])
        with contextlib.redirect_stdout(output):
            code = skill.main(arguments)
        return code, json.loads(output.getvalue())

    def inspect(self):
        code, result = self.invoke('inspect')
        self.assertEqual(code, 0, result)
        self.assertEqual(result['status'], 'ready')
        return result['checkpoint']

    def ready(self, answers=('Yes','Positive','5'), result_status='DONE', prompt=None):
        checkpoint = self.inspect()
        self.add('GENERIC', json.dumps({'checkpoint':checkpoint}))
        self.add_call('ask_question', {'questions':context.questions() if prompt is None else prompt})
        self.add('GENERIC', 'Created At: fictional\nCompleted At: fictional\nDuration: 1s\n' +
                 '\n'.join('A%d: %s' % (i, answer) for i, answer in enumerate(answers, 1)), status=result_status)
        self.add_call('run_command', {'CommandLine':'python3 /fictional/fbn_antigravity_session.py run --checkpoint '+checkpoint})
        self.write()
        self.set_step()
        return checkpoint

    def test_assisted_installation_launches_inspection_from_a_different_directory(self):
        installer = Path(__file__).resolve().parents[2] / "scripts/install_session_skill.py"
        env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home))
        env.pop("PYTHONPATH", None)
        setup = subprocess.run([sys.executable, str(installer), "install", "--harness", "antigravity",
                                "--scope", "project", "--project", str(self.root)],
                               cwd=self.home, env=env, capture_output=True, text=True, check=True)
        folder = Path(json.loads(setup.stdout)["installation_folder"])
        lines = (folder / "SKILL.md").read_text(encoding="utf-8").splitlines()
        command = next(line.strip() for line in lines if line.strip().startswith("python3 ")
                       and line.endswith(" inspect")) + " --no-save-submission"
        self.rows[-1]["tool_calls"][0]["args"]["CommandLine"] = command
        self.write()
        process = subprocess.run([sys.executable, *shlex.split(command)[1:]], cwd=self.home, env=env,
                                 capture_output=True, text=True, check=True)
        result = json.loads(process.stdout)
        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["questions"], context.questions())
        self.assertNotIn("saved_submission", result)

    def test_inspect_returns_only_questions_and_opaque_reference_without_evaluation(self):
        checkpoint = self.inspect()
        self.assertEqual(len(checkpoint), 64)
        self.factory.assert_not_called()
        self.upload.assert_not_called()
        self.assertEqual(self.worker.requests, [])
        self.assertEqual(list(self.root.rglob('antigravity-*.json')), [])
        self.assertEqual([len(q['options']) for q in context.questions()], [3,4,6])

    def truncated_assistant(self):
        index = next(i for i, row in enumerate(self.rows) if row['type'] == 'PLANNER_RESPONSE')
        head, middle, tail = 'Fictional answer begins. ', '中文🙂 omitted material', ' Answer ends.'
        self.rows[index]['content'] = head + '\n<truncated %d bytes>\n' % len(middle.encode('utf-8')) + tail
        self.rows[index]['truncated_fields'] = ['content']
        full_rows = json.loads(json.dumps(self.rows))
        full = full_rows[index]
        full['content'] = head + middle + tail
        full.pop('truncated_fields')
        full['thinking'] = 'private-thinking-sentinel'
        full['tool_calls'] = [{'name': 'run_command', 'args': {'CommandLine': 'private-tool-sentinel'}}]
        self.write()
        companion = self.path.with_name('transcript_full.jsonl')
        companion.write_text(''.join(json.dumps(row) + '\n' for row in full_rows))
        return companion, full_rows, index

    def test_truncated_assistant_content_recovers_without_hidden_fields(self):
        _, full_rows, index = self.truncated_assistant()
        self.inspect()
        captured = context.bind('inspect', (self.root / 'reports').resolve()).live_input().reader(120000)
        messages = captured['summary']['conversation']['messages']
        self.assertIn(full_rows[index]['content'], [message['text'] for message in messages])
        serialized = json.dumps(captured)
        self.assertNotIn('<truncated ', serialized)
        self.assertNotIn('private-thinking-sentinel', serialized)
        self.assertNotIn('private-tool-sentinel', serialized)
        self.assertEqual(captured['summary']['usage']['tool_calls'], 0)
        self.factory.assert_not_called()
        self.upload.assert_not_called()

    def test_truncated_assistant_requires_matching_full_record(self):
        companion, full_rows, index = self.truncated_assistant()
        variants = []
        for field, value in [('created_at', self.rows[0]['created_at']), ('status', 'ERROR'),
                             ('step_index', 999), ('source', 'USER_EXPLICIT')]:
            variant = json.loads(json.dumps(full_rows))
            variant[index][field] = value
            variants.append((field, variant))
        variants.append(('missing_record', full_rows[:index] + full_rows[index + 1:]))
        variant = json.loads(json.dumps(full_rows))
        variant[index]['content'] = variant[index]['content'].replace('中文', 'English')
        variants.append(('wrong_byte_count', variant))
        for label, rows in variants:
            with self.subTest(case=label):
                companion.write_text(''.join(json.dumps(row) + '\n' for row in rows))
                code, result = self.invoke('inspect')
                self.assertEqual(code, 1, result)
                self.assertEqual(result['error_code'], 'incomplete_source_content')
        companion.unlink()
        self.assertEqual(self.invoke('inspect')[1]['error_code'], 'incomplete_source_content')
        self.factory.assert_not_called()
        self.upload.assert_not_called()

    def test_changed_recovered_middle_same_size_invalidates_checkpoint(self):
        companion, full_rows, index = self.truncated_assistant()
        checkpoint = self.ready()
        before = companion.read_bytes()
        full_rows[index]['content'] = full_rows[index]['content'].replace('omitted', 'altered')
        companion.write_text(''.join(json.dumps(row) + '\n' for row in full_rows))
        self.assertEqual(len(before), len(companion.read_bytes()))
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 1, result)
        self.assertEqual(result['error_code'], 'source_changed_after_inspect')
        self.factory.assert_not_called()
        self.upload.assert_not_called()

    def sandbox_retry(self, encoded=False):
        first = self.rows[-1]['tool_calls'][0]['args']
        if encoded:
            first['CommandLine'] = json.dumps(first['CommandLine'])
        receipt = self.add('GENERIC', (
            'Created At: 2026-01-01T00:00:00Z\nCompleted At: 2026-01-01T00:00:01Z\n'
            'Command exited with code 2.\n\n'
            'There were sandbox errors that may or may not be related to the failure. '
            'If you think the failure is because of running in the sandbox, you can run the command '
            'again with `BypassSandbox` set to true to request explicit user permission.\n\n'
            'Command output:\n'
            "/usr/bin/python3: can't open file '/fictional/fbn_antigravity_session.py': "
            '[Errno 1] Operation not permitted\r\n'), exit_code=2)
        second = dict(first, BypassSandbox='true' if encoded else True)
        self.add_call('run_command', second)
        self.write()
        self.set_step()
        return first, receipt, second

    def test_sandbox_denied_before_launch_then_permitted_inspection_runs_once(self):
        self.sandbox_retry(encoded=True)
        checkpoint = self.ready()
        self.factory.assert_not_called()
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 0, result)
        self.assertNotIn('Operation not permitted', json.dumps(self.worker.requests))
        self.assertEqual(self.invoke('run', checkpoint)[1]['error_code'], 'stale_or_duplicate_invocation')
        self.assertEqual(len(self.worker.requests), 2)
        self.upload.assert_called_once()

    def test_permission_on_first_inspection_needs_no_retry(self):
        self.rows[-1]['tool_calls'][0]['args']['BypassSandbox'] = 'true'
        self.write()
        self.inspect()
        self.factory.assert_not_called()

    def test_intervening_event_blocks_recovery(self):
        _, _, second = self.sandbox_retry()
        self.rows.pop()
        self.add('SYSTEM_MESSAGE', 'Permission refused', source='SYSTEM')
        self.add_call('run_command', second)
        self.assert_duplicate_inspect()

    def test_prior_run_blocks_recovery(self):
        self.rows.pop()
        self.add_call('run_command', {'CommandLine': 'python3 /fictional/fbn_antigravity_session.py run'})
        self.add('GENERIC', 'Error', exit_code=1)
        self.add_call('run_command', {'CommandLine': 'python3 /fictional/fbn_antigravity_session.py inspect'})
        self.sandbox_retry()
        self.assert_duplicate_inspect()

    def test_recovered_inspection_binds_denial_and_still_requires_feedback(self):
        _, receipt, _ = self.sandbox_retry()
        checkpoint = self.ready(result_status='CANCELED')
        self.assertEqual(self.invoke('run', checkpoint)[1]['error_code'], 'feedback_required')
        receipt['content'] = receipt['content'].replace('00:00:01', '00:00:02')
        self.write()
        self.assertEqual(self.invoke('run', checkpoint)[1]['error_code'], 'source_changed_after_inspect')
        self.factory.assert_not_called()
        self.upload.assert_not_called()

    def test_duplicate_inspections_require_unambiguous_prelaunch_denial(self):
        first, receipt, second = self.sandbox_retry()
        message = receipt['content']
        for change in [
            {'exit_code': 0, 'content': '{"status":"ready"}'}, {'exit_code': 1}, {'exit_code': 2.0},
            {'content': '{"status":"deferred"}'}, {'status': 'CANCELED'}, {'source': 'SYSTEM'},
            {'truncated_fields': ['content']}, {'content': message + 'extra output'},
            {'content': message.replace('/fictional/', '/other/')},
            {'content': message.replace('sandbox errors', 'other errors')},
            {'content': message.replace('sandbox errors', 'sandbox errors and user permission was denied')},
            {'content': message.replace('Operation not permitted', 'No such file or directory')},
        ]:
            with self.subTest(fields=change), patch.dict(receipt, change):
                self.assert_duplicate_inspect()
        for args, change in [
            (first, {'BypassSandbox': True}), (second, {'BypassSandbox': False}),
            (second, {'BypassSandbox': 1}),
            (second, {'Cwd': '/other'}),
            (second, {'CommandLine': first['CommandLine'] + ' --no-save-submission'}),
            (second, {'CommandLine': first['CommandLine'].replace('/fictional/', '/other/')}),
        ]:
            with self.subTest(args=change), patch.dict(args, change):
                self.assert_duplicate_inspect()
        self.add('GENERIC', message, exit_code=2)
        self.add_call('run_command', second)
        self.assert_duplicate_inspect()
        self.factory.assert_not_called()
        self.upload.assert_not_called()

    def assert_duplicate_inspect(self):
        self.write()
        self.set_step()
        code, result = self.invoke('inspect')
        self.assertEqual(code, 1, result)
        self.assertEqual(result['error_code'], 'stale_or_duplicate_invocation')

    def test_submitted_form_runs_once_with_restricted_save_and_upload_after_save(self):
        checkpoint = self.ready()
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 0, result)
        self.assertEqual(result['submission']['human_feedback'],
                         {'source':'user_review','will_use':True,'happy_with_work':'positive','worked_score':5})
        saved = Path(result['saved_submission'])
        self.assertTrue(saved.exists())
        self.assertNotIn(self.chat, saved.read_text())
        self.assertEqual([call[0] for call in self.worker.requests], ['evidence','assessment'])
        self.assertEqual([request[3]['model'] for request in self.worker.requests], ['gemini-4-hydrogen'] * 2)
        self.assertEqual([request[3]['reasoning_effort'] for request in self.worker.requests], ['medium'] * 2)
        self.assertEqual(result['submission']['provenance']['evaluator']['transport'], 'antigravity-cli')
        self.upload.assert_called_once()
        code, duplicate = self.invoke('run', checkpoint)
        self.assertEqual(code, 1)
        self.assertEqual(duplicate['error_code'], 'stale_or_duplicate_invocation')
        self.assertEqual(len(self.worker.requests), 2)

    def test_lost_upload_confirmation_retries_saved_antigravity_report_without_evaluating_again(self):
        from fbn.session_analysis import upload, upload_config
        from tests.session_analysis.test_upload import FakeService, FAKE_KEY, duplicate, _file_part

        service = FakeService([(201, {}, {"status": "created"}), (200, {}, duplicate)])
        self.addCleanup(service.close)
        with patch.dict(os.environ, FBN_CONFIG_DIR=str(self.root / "config"),
                        FBN_BASE_URL=service.url, FBN_API_KEY=FAKE_KEY):
            upload_config.save_settings(mode="auto")
            self.upload.side_effect = upload.after_save
            code, result = self.invoke("run", self.ready())
            self.assertEqual(code, 0, result)
            self.assertEqual(result["upload"]["confirmation"], "unconfirmed")
            path = Path(result["saved_submission"])
            self.assertEqual(result["upload"]["file"], str(path))
            report = upload.read_submission_file(path)
            self.assertEqual(report["provenance"]["evaluator"]["harness"], "antigravity")
            retry = upload.retry_reviewed(path, fingerprint=result["upload"]["fingerprint"])
            self.assertEqual(retry["status"], "duplicate")
            self.assertEqual(upload_config.confirmed_revision(report["record_id"]), report["revision"])
            self.assertEqual([json.loads(_file_part(r["body"])) for r in service.requests], [report, report])
            self.assertEqual(len(self.worker.requests), 2)

    def test_partial_and_complete_skip_are_deliberate_answers(self):
        checkpoint = self.ready(('Skip','Neutral','Skip'))
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 0, result)
        self.assertEqual(result['submission']['human_feedback'],
                         {'source':'user_review','will_use':None,'happy_with_work':'neutral','worked_score':None})

    def test_app_encoded_tool_arguments_and_fast_form_without_duration(self):
        command = self.rows[-1]['tool_calls'][0]['args']
        command['CommandLine'] = json.dumps(command['CommandLine'])
        self.write()
        checkpoint = self.ready(('Yes', 'Skip', '5'))
        self.rows[-3]['tool_calls'][0]['args']['questions'] = json.dumps(context.questions())
        self.rows[-2]['content'] = self.rows[-2]['content'].replace('Duration: 1s\n', '')
        command = self.rows[-1]['tool_calls'][0]['args']
        command['CommandLine'] = json.dumps(command['CommandLine'])
        self.write()
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 0, result)
        self.assertEqual(result['submission']['human_feedback'],
                         {'source':'user_review','will_use':True,'happy_with_work':None,'worked_score':5})

    def test_all_skip_saves_null_fields(self):
        checkpoint = self.ready(('Skip','Skip','Skip'))
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 0, result)
        self.assertIsNone(result['submission']['human_feedback'])

    def test_dismissed_and_incomplete_forms_never_evaluate(self):
        for status, answers in [('CANCELED',('Yes','Positive','5')), ('DONE',('Yes','','5'))]:
            with self.subTest(status=status, answers=answers):
                original = list(self.rows)
                checkpoint = self.ready(answers, result_status=status)
                code, result = self.invoke('run', checkpoint)
                self.assertEqual(code, 1, result)
                self.assertEqual(result['error_code'], 'feedback_required')
                self.rows = original
                self.write()
                self.set_step()
        self.factory.assert_not_called()
        self.upload.assert_not_called()

    def test_changed_destination_or_prefix_and_replaced_source_stop_before_evaluation(self):
        checkpoint = self.ready()
        original_options = self.options
        self.options = ['--output-directory', str(self.root / 'changed')]
        self.assertEqual(self.invoke('run', checkpoint)[1]['error_code'], 'source_changed_after_inspect')
        self.options = original_options
        original = self.path.read_bytes()
        self.rows[0]['content'] += ' altered'
        self.write()
        self.assertEqual(self.invoke('run', checkpoint)[1]['error_code'], 'source_changed_after_inspect')
        replacement = self.path.with_suffix('.replacement')
        replacement.write_bytes(original)
        replacement.replace(self.path)
        self.assertEqual(self.invoke('run', checkpoint)[1]['error_code'], 'source_changed_after_inspect')
        self.factory.assert_not_called()

    def test_session_switch_and_subagent_context_rejected(self):
        for field in ('rootConversationId','conversationId'):
            metadata = json.loads(self.environment['ANTIGRAVITY_SOURCE_METADATA'])
            metadata[field] = str(uuid4())
            with patch.dict(os.environ, {'ANTIGRAVITY_SOURCE_METADATA':json.dumps(metadata)}):
                self.assertEqual(self.invoke('inspect')[1]['error_code'], 'antigravity_parent_context_required')
        self.factory.assert_not_called()

    def test_preflight_denial_performs_no_evaluation(self):
        with patch.object(skill, 'preflight_output', side_effect=InputError('output_permission_denied','failed')):
            self.assertEqual(self.invoke('inspect')[1]['error_code'], 'output_permission_denied')
        self.factory.assert_not_called()

    def test_preview_does_not_save_and_upload_handler_receives_unsaved_result(self):
        self.options = ['--no-save-submission']
        checkpoint = self.ready()
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 0, result)
        self.assertIsNone(result['saved_submission'])
        self.assertIsNone(self.upload.call_args.args[0]['saved_submission'])
        self.assertEqual(list(self.root.rglob('antigravity-*.json')), [])

    def test_changed_prefix_during_evaluation_prevents_publication(self):
        checkpoint = self.ready()
        def change(stage, _worker):
            if stage == 'assessment':
                self.rows[0]['content'] += ' changed'
                self.write()
        self.worker.hook = change
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 1, result)
        self.assertEqual(result['error_code'], 'source_changed_after_inspect')
        self.assertIsNone(result['saved_submission'])
        self.upload.assert_not_called()

    def test_model_failure_never_saves(self):
        checkpoint = self.ready()
        def fail(_stage, _worker):
            raise ModelError('model_access_denied')
        self.worker.hook = fail
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 1, result)
        self.assertIsNone(result['saved_submission'])
        self.upload.assert_not_called()

    def test_redirected_directory_during_evaluation_prevents_publication(self):
        checkpoint = self.ready()
        redirect = self.root / 'unexpected'
        redirect.mkdir()
        def redirect_output(stage, _worker):
            if stage == 'assessment':
                (self.root / 'reports').symlink_to(redirect, target_is_directory=True)
        self.worker.hook = redirect_output
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 1, result)
        self.assertEqual(result['error_code'], 'save_destination_changed')
        self.assertEqual(list(redirect.iterdir()), [])
        self.upload.assert_not_called()

    def test_output_inside_transcript_tree_is_rejected(self):
        self.options = ['--output-directory', str(self.path.parent)]
        self.assertEqual(self.invoke('inspect')[1]['error_code'], 'invalid_save_destination')
        self.factory.assert_not_called()

    def test_nonce_prevents_duplicate_runs_in_separate_processes(self):
        invocation = 'a' * 64
        code = ('import sys; from unittest.mock import patch; '
                'from fbn.session_analysis.antigravity_skill import _claim; '
                'from fbn.session_analysis.input import InputError; '
                'scope=patch("tempfile.gettempdir",return_value=sys.argv[1]); scope.start(); '
                '_claim(sys.argv[2])')
        command = [sys.executable,'-c',code,str(self.guard),invocation]
        first = subprocess.run(command, capture_output=True, text=True)
        second = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertNotEqual(second.returncode, 0)
        self.assertIn('stale_or_duplicate_invocation', second.stderr)

    def test_appends_after_selected_prefix_do_not_expand_work(self):
        checkpoint = self.ready()
        count = len(self.rows)
        def append(stage, _worker):
            if stage == 'assessment':
                self.add('USER_INPUT', 'Later fictional task', source='USER_EXPLICIT')
                self.add('PLANNER_RESPONSE', 'Later fictional answer')
                self.write()
        self.worker.hook = append
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 0, result)
        self.assertGreater(len(self.rows), count)
        captured = self.worker.requests[0][1]['messages']
        self.assertNotIn('Later fictional task', json.dumps(captured))

    def test_source_replaced_during_evaluation_prevents_publication(self):
        checkpoint = self.ready()
        def replace_source(stage, _worker):
            if stage == 'assessment':
                replacement = self.path.with_suffix('.replacement')
                replacement.write_bytes(self.path.read_bytes())
                replacement.replace(self.path)
        self.worker.hook = replace_source
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 1, result)
        self.assertEqual(result['error_code'], 'source_changed_after_inspect')
        self.assertIsNone(result['saved_submission'])
        self.upload.assert_not_called()

    def test_controller_cancellation_during_evaluation_prevents_publication(self):
        checkpoint = self.ready()
        from fbn.session_analysis.invocation import InvocationController
        controllers = []
        def factory(*args, **kwargs):
            controller = InvocationController(*args, **kwargs)
            controllers.append(controller)
            return controller
        def cancel(_stage, _worker):
            controllers[0].cancel()
        self.worker.hook = cancel
        with patch.object(skill, 'InvocationController', side_effect=factory):
            code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 1, result)
        self.assertEqual(result['error_code'], 'cancelled')
        self.assertIsNone(result['saved_submission'])
        self.upload.assert_not_called()

    def test_expired_and_wrong_question_groups_never_evaluate(self):
        checkpoint = self.ready()
        with patch.object(context.time, 'time', return_value=datetime.now(timezone.utc).timestamp()+3600):
            self.assertEqual(self.invoke('run', checkpoint)[1]['error_code'], 'feedback_expired')
        self.rows[-3]['tool_calls'][0]['args']['questions'][2]['options'] = ['1','2','3','4','5']
        self.write()
        self.assertEqual(self.invoke('run', checkpoint)[1]['error_code'], 'feedback_required')
        self.factory.assert_not_called()

    def test_two_open_chats_do_not_select_the_other_transcript(self):
        other = self.app / 'brain' / str(uuid4()) / '.system_generated/logs/transcript.jsonl'
        other.parent.mkdir(parents=True)
        other.write_bytes(self.path.read_bytes().replace(b'Create', b'Other fictional task Create'))
        checkpoint = self.ready()
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 0, result)
        self.assertNotIn('Other fictional task', json.dumps(self.worker.requests))

    def test_upload_failure_cannot_remove_saved_report(self):
        checkpoint = self.ready()
        self.upload.side_effect = RuntimeError('fictional private diagnostics')
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 0, result)
        self.assertEqual(result['upload']['status'], 'upload_failed')
        self.assertNotIn('retry', result['upload'])
        self.assertTrue(Path(result['saved_submission']).exists())
        self.assertNotIn('fictional private diagnostics', json.dumps(result))

    def test_host_context_change_during_evaluation_defers_publication(self):
        checkpoint = self.ready()
        def switch(stage, _worker):
            if stage == 'assessment':
                os.environ['ANTIGRAVITY_CONVERSATION_ID'] = str(uuid4())
        self.worker.hook = switch
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 1, result)
        self.assertIsNone(result['saved_submission'])
        self.upload.assert_not_called()

    def test_host_canceled_tool_result_prevents_save(self):
        checkpoint = self.ready()
        def cancel_host(stage, _worker):
            if stage == 'assessment':
                self.add('GENERIC', 'Fictional canceled command', status='CANCELED')
                self.write()
        self.worker.hook = cancel_host
        code, result = self.invoke('run', checkpoint)
        self.assertEqual(code, 1, result)
        self.assertEqual(result['error_code'], 'cancelled')
        self.assertIsNone(result['saved_submission'])
        self.upload.assert_not_called()
