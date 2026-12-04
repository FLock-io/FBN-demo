from contextlib import nullcontext
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from fbn.session_analysis import opencode_skill
from fbn.session_analysis.input import InputError
from fbn.session_analysis.workflow import QUESTIONS, WorkflowResult
from tests.session_analysis.test_opencode_capture import export as fictional_export


RUNTIME_ID = "ses_current_conversation"
ROOT = Path(__file__).resolve().parents[2]


def run_cli(argv=(), env=None):
    buffer = StringIO()
    code = opencode_skill.main(list(argv), environ={} if env is None else env, output_stream=buffer)
    return code, json.loads(buffer.getvalue())


class OpenCodeSkillTests(unittest.TestCase):
    def setUp(self):
        self.monitor = patch.object(opencode_skill, "watch_session_interrupt", return_value=nullcontext())
        self.monitor_mock = self.monitor.start()
        self.addCleanup(self.monitor.stop)
        self.service = patch.object(opencode_skill, "OpenCodeService")
        self.service_mock = self.service.start()
        self.addCleanup(self.service.stop)

    def test_launcher_subprocess_rejects_missing_session_context_cleanly(self):
        launcher = ROOT / "fbn/session_analysis/skill/scripts/fbn_opencode_session.py"
        env = {key: value for key, value in os.environ.items() if key != opencode_skill.SESSION_ENV}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        result = subprocess.run([sys.executable, "-B", str(launcher)], env=env,
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stderr, "")
        self.assertEqual(json.loads(result.stdout),
                         {"status": "deferred", "error_code": "opencode_session_context_required"})

    def test_rejects_missing_context_and_invalid_arguments_before_export(self):
        env = {opencode_skill.SESSION_ENV: RUNTIME_ID}
        with patch.object(opencode_skill, "export_current_session") as export:
            for argv, context, code in (
                ([], {}, "opencode_session_context_required"),
                ([], {opencode_skill.SESSION_ENV: "--session-file"}, "opencode_session_context_required"),
                (["--session-id", "ses_old_chat"], env, "invalid_arguments"),
                (["--output-directory", "relative"], env, "invalid_save_destination"),
                (["--output-directory", "/fictional", "--no-save-submission"], env, "invalid_arguments"),
            ):
                with self.subTest(argv=argv, context=context):
                    exit_code, result = run_cli(argv, context)
                    self.assertEqual(exit_code, 1)
                    self.assertEqual(result["error_code"], code)
            export.assert_not_called()

    def test_passes_explicit_live_source_and_start_time_to_controller(self):
        document = fictional_export()
        document["info"]["id"] = RUNTIME_ID
        raw = json.dumps(document).encode()
        env = {opencode_skill.SESSION_ENV: RUNTIME_ID}
        restricted = {"record_id": "fictional"}
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(opencode_skill, "export_current_session", return_value=raw) as export,
              patch.object(opencode_skill.time, "time_ns", return_value=1794276010000_000000),
              patch.object(opencode_skill, "OpenCodeGoExecutor") as executor,
              patch.object(opencode_skill, "InvocationController") as factory):
            controller = factory.return_value
            controller.cancel_event = threading.Event()
            controller.run.return_value = WorkflowResult("complete", submission=restricted)
            directory = Path(folder) / "summaries"
            exit_code, result = run_cli(["--output-directory", str(directory)], env)
            source, profile, policy = controller.run.call_args.args
            captured = source.capture_normalized()
            captured_again = source.capture_normalized()
            self.assertEqual(captured["eligible_fingerprint"], captured_again["eligible_fingerprint"])
            self.assertEqual(captured["summary"]["usage"]["turns"], 1)
            self.assertEqual(policy.submission_path.parent, directory)
        self.assertEqual(exit_code, 0)
        self.assertEqual(result["coverage"], "completed_turns_before_invocation")
        self.assertEqual(result["submission"], restricted)
        self.assertNotIn(RUNTIME_ID, json.dumps(result))
        self.assertNotIn("fictional session title", json.dumps(result))
        self.assertEqual(export.call_count, 2)
        export.assert_called_with(RUNTIME_ID, cancel_event=controller.cancel_event,
                                  client=self.service_mock.return_value)
        self.assertEqual((source.source_harness, source.mode), ("opencode", "in-session"))
        self.assertEqual(profile.harness, "opencode-go")
        executor.assert_called_once_with(profile, use_desktop_credentials=True)
        self.assertIs(controller.run.call_args.kwargs["executor"], executor.return_value)
        self.assertTrue(callable(factory.call_args.kwargs["feedback_handler"]))
        self.assertTrue(policy.save_submission)
        self.assertFalse(policy.save_private_archive)

    def test_inspect_verifies_binding_without_evaluation_or_writes(self):
        document = fictional_export()
        document["info"]["id"] = RUNTIME_ID
        raw = json.dumps(document).encode()
        env = {opencode_skill.SESSION_ENV: RUNTIME_ID}
        with (patch.object(opencode_skill, "export_current_session", return_value=raw) as export,
              patch.object(opencode_skill.time, "time_ns", return_value=1794276010000_000000),
              patch.object(opencode_skill, "OpenCodeGoExecutor") as executor):
            exit_code, result = run_cli(["--inspect"], env)
        self.assertEqual(exit_code, 0)
        self.assertEqual(result, {"status": "ready", "work_turns": 1, "evaluator_requests_performed": 0})
        export.assert_called_once_with(RUNTIME_ID, client=self.service_mock.return_value)
        executor.assert_not_called()

    def test_reports_source_error_without_retrying_with_another_source(self):
        env = {opencode_skill.SESSION_ENV: RUNTIME_ID}
        with patch.object(opencode_skill, "export_current_session", side_effect=InputError("opencode_export_failed")) as export:
            exit_code, result = run_cli([], env)
        self.assertEqual(exit_code, 1)
        self.assertEqual((result["status"], result["error_code"]), ("deferred", "opencode_export_failed"))
        self.assertIsNone(result["submission"])
        self.assertIsNone(result["saved_submission"])
        self.assertEqual(export.call_args.args, (RUNTIME_ID,))

    def test_workflow_rejects_different_export_id_before_model_or_save(self):
        raw = b'{"info":{"id":"ses_old_conversation"},"messages":[]}'
        env = {opencode_skill.SESSION_ENV: RUNTIME_ID}
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(opencode_skill, "export_current_session", return_value=raw),
              patch.object(opencode_skill, "OpenCodeGoExecutor") as executor):
            output = Path(folder) / "summaries"
            exit_code, result = run_cli(["--output-directory", str(output)], env)
            self.assertEqual(exit_code, 1)
            self.assertEqual(result["error_code"], "opencode_session_mismatch")
            self.assertFalse(output.exists())
        executor.return_value.call.assert_not_called()

    def test_feedback_callback_uses_the_same_runtime_session_and_service(self):
        raw = b'{"fictional":"export"}'
        answers = {"will_use": True, "happy_with_work": None, "worked_score": 4}
        env = {opencode_skill.SESSION_ENV: RUNTIME_ID}

        def run(_source, _profile, _policy, *, executor):
            handler = factory.call_args.kwargs["feedback_handler"]
            self.assertEqual(handler({"payload": {"questions": QUESTIONS}}), answers)
            return WorkflowResult("complete", submission={"human_feedback": answers})

        with (patch.object(opencode_skill, "export_current_session", return_value=raw) as export,
              patch.object(opencode_skill, "OpenCodeGoExecutor"),
              patch.object(opencode_skill, "ask_feedback", return_value=answers) as ask,
              patch.object(opencode_skill, "InvocationController") as factory):
            controller = factory.return_value
            controller.cancel_event = threading.Event()
            controller.run.side_effect = run
            exit_code, result = run_cli([], env)
        self.assertEqual(exit_code, 0)
        self.assertEqual(result["submission"]["human_feedback"], answers)
        export.assert_not_called()
        self.assertEqual(ask.call_args.args[:2], (RUNTIME_ID, QUESTIONS))
        self.assertIs(ask.call_args.kwargs["client"], self.service_mock.return_value)
        self.assertIs(ask.call_args.kwargs["cancel_event"], controller.cancel_event)
        self.assertIs(self.monitor_mock.call_args.kwargs["client"], self.service_mock.return_value)
        controller.run.assert_called_once()

    def test_output_permission_failure_precedes_export_and_evaluation(self):
        env = {opencode_skill.SESSION_ENV: RUNTIME_ID}
        with (patch.object(opencode_skill, "preflight_output", side_effect=InputError("output_permission_denied", "failed")),
              patch.object(opencode_skill, "export_current_session") as export,
              patch.object(opencode_skill, "OpenCodeGoExecutor") as executor):
            exit_code, result = run_cli([], env)
        self.assertEqual(exit_code, 1)
        self.assertEqual(result["error_code"], "output_permission_denied")
        export.assert_not_called()
        executor.assert_not_called()

    def test_interrupt_monitor_failure_does_not_evaluate(self):
        env = {opencode_skill.SESSION_ENV: RUNTIME_ID}
        with (patch.object(opencode_skill, "watch_session_interrupt", side_effect=InputError("opencode_interrupt_unavailable")),
              patch.object(opencode_skill, "OpenCodeGoExecutor") as executor):
            exit_code, result = run_cli(["--no-save-submission"], env)
        self.assertEqual(exit_code, 1)
        self.assertEqual(result["error_code"], "opencode_interrupt_unavailable")
        executor.return_value.call.assert_not_called()

    def test_cancelled_result_returns_130(self):
        env = {opencode_skill.SESSION_ENV: RUNTIME_ID}
        with (patch.object(opencode_skill, "OpenCodeGoExecutor"),
              patch.object(opencode_skill, "InvocationController") as factory):
            controller = factory.return_value
            controller.cancel_event = threading.Event()
            controller.run.return_value = WorkflowResult("deferred", error_code="cancelled")
            exit_code, result = run_cli(["--no-save-submission"], env)
        self.assertEqual(exit_code, 130)
        self.assertEqual((result["status"], result["error_code"]), ("deferred", "cancelled"))

    def test_timeout_waits_for_feedback_cleanup_before_returning(self):
        env = {opencode_skill.SESSION_ENV: RUNTIME_ID}
        cleaned = threading.Event()

        def slow_cleanup(_session_id, _questions, _deadline, *, cancel_event=None, client=None):
            cancel_event.wait(2)
            threading.Event().wait(0.05)
            cleaned.set()
            raise opencode_skill.InputError("feedback_required")

        class _Controller(opencode_skill.InvocationController):
            def __init__(self, *args, **kwargs):
                kwargs["feedback_timeout"] = 0.05
                super().__init__(*args, **kwargs)

            def run(self, *_args, **_kwargs):
                try:
                    self._feedback({"timing": {"work_turns": 1}, "scope": {"source_coverage": "partial"},
                                    "work_usage": {}}, QUESTIONS)
                except InputError as error:
                    return WorkflowResult(error.status, error_code=error.code)
                return WorkflowResult("complete")

        with (patch.object(opencode_skill, "InvocationController", _Controller),
              patch.object(opencode_skill, "OpenCodeGoExecutor"),
              patch.object(opencode_skill, "ask_feedback", side_effect=slow_cleanup)):
            exit_code, result = run_cli(["--no-save-submission"], env)
        self.assertEqual(exit_code, 1)
        self.assertEqual((result["status"], result["error_code"]), ("deferred", "feedback_required"))
        self.assertTrue(cleaned.is_set())

    def test_absolute_export_deadline_stops_a_blocked_native_response(self):
        closed = threading.Event()

        class BlockedResponse:
            def read(self, _size):
                closed.wait(1)
                return b""

        client = self.service_mock.return_value
        client.close.side_effect = closed.set
        client.response.return_value = nullcontext(BlockedResponse())
        with self.assertRaisesRegex(InputError, "opencode_export_timeout"):
            opencode_skill.export_current_session(RUNTIME_ID, timeout=0.02)
        self.assertTrue(closed.is_set())

    def test_export_is_bounded_and_uses_only_the_selected_id(self):
        raw = json.dumps({"data": {"info": {"id": RUNTIME_ID}, "messages": []}}).encode()
        client = self.service_mock.return_value
        client.response.side_effect = lambda *_args, **_kwargs: nullcontext(BytesIO(raw))
        self.assertEqual(opencode_skill.export_current_session(RUNTIME_ID), raw)
        self.assertEqual(client.response.call_args.args, ("GET", f"/api/experimental/session/{RUNTIME_ID}/export"))
        with patch.object(opencode_skill, "MAX_BYTES", 5):
            with self.assertRaisesRegex(InputError, "source_too_large"):
                opencode_skill.export_current_session(RUNTIME_ID)
        with self.assertRaisesRegex(InputError, "opencode_export_timeout"):
            opencode_skill.export_current_session(RUNTIME_ID, timeout=0)
        cancelled = threading.Event()
        cancelled.set()
        with self.assertRaisesRegex(InputError, "cancelled"):
            opencode_skill.export_current_session(RUNTIME_ID, cancel_event=cancelled)
        with self.assertRaisesRegex(InputError, "opencode_session_context_required"):
            opencode_skill.export_current_session("../../other/session")


if __name__ == "__main__":
    unittest.main()
