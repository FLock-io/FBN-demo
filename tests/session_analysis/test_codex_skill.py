from copy import deepcopy
import io
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fbn.session_analysis.codex_skill import _read_feedback, main
from fbn.session_analysis.input import InputError
from fbn.session_analysis.invocation import InvocationController
from fbn.session_analysis.output_policy import publish_outputs
from fbn.session_analysis.workflow import FeedbackPending
from tests.session_analysis.test_workflow import FakeExecutor, MARKER
from tests.task_analytics.test_pipeline import fixture


ANSWERS = {"will_use": True, "happy_with_work": "neutral", "worked_score": 4}


class CodexLocalSkillTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.path = self.root / "fictional-source.jsonl"
        self.path.write_text("fictional source remains untouched\n")
        self.data = fixture()
        self.data["configuration"]["harness"] = {"name": "codex"}
        self.data["usage"]["turns"] = 3
        self.reads = 0

        def reader(max_chars=120000):
            self.reads += 1
            return {"summary": deepcopy(self.data), "file_sha256": "fictional-frozen-fingerprint",
                    "source_path": str(self.path)}

        self.context = SimpleNamespace(path=self.path, session_id="fictional-local-session",
                                       turn_id="fictional-invocation", reader=reader)

    def run_local(self, args=None, feedback=None, executor=None):
        outgoing = io.StringIO()
        worker = executor or FakeExecutor(self.data)
        incoming = io.StringIO(json.dumps(ANSWERS) + "\n" if feedback is None else feedback)
        selected = args if args is not None else ["--output-directory", str(self.root / "reports")]
        with patch("fbn.session_analysis.codex_skill.resolve_codex_context", return_value=self.context), \
                patch("fbn.session_analysis.transports.memory_codex.CodexMemoryExecutor", return_value=worker):
            code = main(selected, input_stream=incoming, output_stream=outgoing)
        return code, [json.loads(line) for line in outgoing.getvalue().splitlines()], worker

    def test_local_skill_uses_pinned_worker_and_grouped_neutral_feedback_then_saves(self):
        code, events, worker = self.run_local()
        self.assertEqual(code, 0, events)
        self.assertEqual([request[0] for request in worker.requests], ["evidence", "assessment"])
        request, = [event for event in events if event["event"] == "feedback_required"]
        self.assertEqual([question["field"] for question in request["payload"]["questions"]],
                         ["will_use", "happy_with_work", "worked_score"])
        self.assertEqual(set(request["payload"]["preview"]), {"work_turns", "source_coverage", "work_usage"})
        self.assertNotIn("assessment", json.dumps(request["payload"]))
        result = events[-1]["payload"]
        self.assertEqual(events[-1]["event"], "completed")
        saved, = (self.root / "reports").glob("*.json")
        record = json.loads(saved.read_text())
        self.assertEqual(record, result["submission"])
        self.assertEqual(record["human_feedback"], dict(ANSWERS, source="user_review"))
        self.assertEqual(record["provenance"]["evaluator"]["model"], "gpt-6-luna")
        self.assertEqual(record["provenance"]["evaluator"]["reasoning_effort"], "medium")
        encoded = json.dumps(events)
        for private in (str(self.path), self.context.session_id, self.context.turn_id,
                        self.data["conversation"]["messages"][0]["text"], MARKER):
            self.assertNotIn(private, encoded)
        self.assertEqual(self.path.read_text(), "fictional source remains untouched\n")
        self.assertEqual(self.reads, 2)

    def test_preview_and_explicit_skip_write_no_report(self):
        code, events, _ = self.run_local(["--no-save-submission"], feedback="null\n")
        self.assertEqual(code, 0, events)
        self.assertIsNone(events[-1]["payload"]["saved_submission"])
        self.assertEqual(set(self.root.iterdir()), {self.path})
        self.assertIsNone(events[-1]["payload"]["submission"]["human_feedback"])

    def test_eof_defers_without_treating_missing_feedback_as_skip(self):
        code, events, worker = self.run_local(feedback="")
        self.assertEqual(code, 1)
        self.assertEqual(events[-1]["payload"]["error_code"], "feedback_required")
        self.assertEqual(events[-1]["payload"]["status"], "deferred")
        self.assertEqual(len(worker.requests), 2)
        self.assertFalse((self.root / "reports").exists())

    def test_invalid_or_incomplete_feedback_never_publishes(self):
        for value in (json.dumps(dict(ANSWERS, note="fictional private value")) + "\n",
                      json.dumps(dict(ANSWERS, worked_score=True)) + "\n", "null", "{}\n"):
            with self.subTest(value=value):
                code, events, _ = self.run_local(feedback=value)
                self.assertEqual(code, 1)
                self.assertEqual(events[-1]["payload"]["error_code"], "invalid_feedback")
                self.assertIsNone(events[-1]["payload"]["submission"])
                self.assertFalse((self.root / "reports").exists())

    def test_inspect_checks_source_without_worker_or_output_preflight(self):
        with patch("fbn.session_analysis.codex_skill.preflight_output") as preflight:
            code, events, worker = self.run_local(["--inspect"])
        self.assertEqual(code, 0, events)
        self.assertEqual(events, [{"status": "ready", "work_turns": 3, "evaluator_requests_performed": 0}])
        self.assertEqual(worker.requests, [])
        preflight.assert_not_called()
        self.assertEqual(set(self.root.iterdir()), {self.path})

    def test_missing_runtime_context_stops_without_model_or_private_diagnostics(self):
        output = io.StringIO()
        with patch("fbn.session_analysis.codex_skill.resolve_codex_context",
                   side_effect=InputError("codex_session_context_required")), \
                patch("fbn.session_analysis.transports.memory_codex.CodexMemoryExecutor") as worker:
            code = main([], input_stream=io.StringIO(), output_stream=output)
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(output.getvalue())["payload"],
                         {"status": "deferred", "error_code": "codex_session_context_required"})
        worker.assert_not_called()

    def test_output_options_must_be_absolute_and_unambiguous(self):
        for args in (["--output-directory", "relative-reports"],
                     ["--no-save-submission", "--output-directory", str(self.root / "reports")],
                     ["--session-file", "/fictional/private-transcript.jsonl"]):
            with self.subTest(args=args), patch("fbn.session_analysis.codex_skill.resolve_codex_context") as context:
                output = io.StringIO()
                code = main(args, input_stream=io.StringIO(), output_stream=output)
                self.assertEqual(code, 1)
                context.assert_not_called()
                self.assertNotIn("private-transcript", output.getvalue())

    def test_output_permission_preflight_runs_before_evaluator(self):
        with patch("fbn.session_analysis.codex_skill.preflight_output",
                   side_effect=InputError("output_permission_denied", "failed")):
            code, events, worker = self.run_local()
        self.assertEqual(code, 1)
        self.assertEqual(events[-1]["payload"]["error_code"], "output_permission_denied")
        self.assertEqual(worker.requests, [])

    def test_changed_frozen_source_stops_publication_after_feedback(self):
        reader = self.context.reader

        def changed(max_chars=120000):
            if self.reads:
                raise InputError("source_or_review_changed")
            return reader(max_chars)

        self.context.reader = changed
        code, events, worker = self.run_local()
        self.assertEqual(code, 1)
        self.assertEqual(len(worker.requests), 2)
        self.assertEqual(events[-1]["payload"]["error_code"], "source_or_review_changed")
        self.assertFalse((self.root / "reports").exists())

    def test_interrupt_cancels_owned_worker_and_restores_signal_handlers(self):
        class Worker(FakeExecutor):
            def set_cancellation(self, event):
                self.cancelled = event

            def cancel(self):
                self.cancel_called = True

        for signum in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=signum):
                worker = Worker(self.data, lambda *_: signal.raise_signal(signum))
                worker.cancel_called = False
                previous = signal.getsignal(signum)
                code, events, _ = self.run_local(executor=worker)
                self.assertEqual(code, 130, events)
                self.assertEqual(events[-1]["payload"]["error_code"], "cancelled")
                self.assertTrue(worker.cancel_called)
                self.assertTrue(worker.cancelled.is_set())
                self.assertIs(signal.getsignal(signum), previous)
                self.assertFalse((self.root / "reports").exists())

    def test_signal_before_publication_prevents_save(self):
        publication = InvocationController.publication
        for signum in (signal.SIGINT, signal.SIGTERM):
            def interrupted(controller, publish):
                signal.raise_signal(signum)
                return publication(controller, publish)

            with self.subTest(signal=signum), \
                    patch.object(InvocationController, "publication", interrupted):
                code, events, _ = self.run_local()
                self.assertEqual(code, 130, events)
                self.assertEqual(events[-1]["payload"]["error_code"], "cancelled")
                self.assertIsNone(events[-1]["payload"]["saved_submission"])
                self.assertFalse((self.root / "reports").exists())

    def test_signal_after_atomic_save_reports_the_committed_result(self):
        for signum in (signal.SIGINT, signal.SIGTERM):
            def interrupted(*args, **kwargs):
                saved = publish_outputs(*args, **kwargs)
                self.assertTrue(saved[0].is_file())
                signal.raise_signal(signum)
                return saved

            with self.subTest(signal=signum), \
                    patch("fbn.session_analysis.workflow.publish_outputs", side_effect=interrupted):
                code, events, _ = self.run_local()
                self.assertEqual(code, 0, events)
                self.assertEqual(events[-1]["event"], "completed")
                result = events[-1]["payload"]
                self.assertEqual(result["status"], "complete")
                self.assertEqual(result["stages"]["publication"], "complete")
                self.assertIsNone(result["error_code"])
                self.assertEqual(json.loads(Path(result["saved_submission"]).read_text()), result["submission"])

    def test_descriptor_feedback_wait_observes_cancellation(self):
        read_end, write_end = os.pipe()
        self.addCleanup(os.close, write_end)
        with os.fdopen(read_end, "rb") as incoming:
            cancelled = threading.Event()
            cancelled.set()
            with self.assertRaises(FeedbackPending):
                _read_feedback(incoming, cancelled)

    def test_script_can_start_outside_checkout_without_private_diagnostics(self):
        root = Path(__file__).resolve().parents[2]
        launcher = root / "fbn/session_analysis/skill/scripts/fbn_codex_session.py"
        environment = dict(os.environ)
        environment.pop("CODEX_THREAD_ID", None)
        environment.pop("CODEX_SESSION_ID", None)
        process = subprocess.run([sys.executable, "-B", str(launcher), "--inspect"], cwd=self.root,
                                 env=environment, capture_output=True, text=True, timeout=10)
        self.assertEqual(process.returncode, 1)
        self.assertEqual(json.loads(process.stdout)["payload"]["error_code"], "codex_session_context_required")
        self.assertEqual(process.stderr, "")


if __name__ == "__main__":
    unittest.main()
