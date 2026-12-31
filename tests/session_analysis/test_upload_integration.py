"""Each host route reports or resolves the upload step after a committed save."""
from contextlib import nullcontext
import io
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock

from fbn.session_analysis import cli, codex_adapter, invocation, opencode_forms, upload, upload_config
from fbn.session_analysis.analysis.storage import fingerprint
from fbn.session_analysis.workflow import FeedbackPending, WorkflowResult
from tests.session_analysis.test_upload import FAKE_KEY, FakeService, _file_part, duplicate, fictional_record


ROOT = Path(__file__).resolve().parents[2]


class ControllerTests(unittest.TestCase):
    def run_controller(self, handler, status="complete"):
        events = []
        controller = invocation.InvocationController("fictional:upload", event_sink=events.append,
                                                     upload_handler=handler)
        fixed = WorkflowResult(status, saved_submission="/fictional/report.json" if status == "complete" else None)
        with mock.patch.object(invocation, "run_session_analysis", return_value=fixed):
            result = controller.run(object(), object(), object())
        return result, events

    def test_completed_event_carries_the_upload_block(self):
        seen = []
        result, events = self.run_controller(lambda value: seen.append(value) or {"mode": "ask", "status": "declined"})
        self.assertEqual(seen[0]["saved_submission"], "/fictional/report.json")
        self.assertEqual(result.upload, {"mode": "ask", "status": "declined"})
        self.assertEqual(events[-1]["event"], "completed")
        self.assertEqual(events[-1]["payload"]["upload"], {"mode": "ask", "status": "declined"})

    def test_upload_failure_never_changes_the_saved_result(self):
        def broken(_value):
            raise RuntimeError("PRIVATE_DETAIL")
        result, events = self.run_controller(broken)
        self.assertEqual((result.status, result.upload["status"]), ("complete", "upload_failed"))
        self.assertNotIn("PRIVATE_DETAIL", json.dumps(events))

    def test_unfinished_runs_never_reach_the_upload_step(self):
        called = []
        result, _events = self.run_controller(called.append, status="deferred")
        self.assertEqual((called, result.upload), ([], None))


class CommandLineTests(unittest.TestCase):
    def test_auto_feedback_recovery_uses_the_revised_report_destination(self):
        fake = FakeService([(201, {}, {}), (200, {}, duplicate)])
        self.addCleanup(fake.close)
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(
                os.environ, FBN_CONFIG_DIR=folder, FBN_BASE_URL=fake.url, FBN_API_KEY=FAKE_KEY):
            source, target = Path(folder) / "original.json", Path(folder) / "revised.json"
            original = fictional_record()
            source.write_text(json.dumps(original))
            upload_config.save_settings(mode="auto")
            upload_config.record_upload(original["record_id"], original["revision"], "uploaded")
            answers = {"will_use": True, "happy_with_work": None, "worked_score": 4}
            with mock.patch.object(sys, "stdout", io.StringIO()) as output:
                code = cli.main(["--operation", "feedback", "--submission-file", str(source),
                                 "--feedback-json", json.dumps(answers), "--save-submission", str(target)])
            self.assertEqual(code, 0)
            result = json.loads(output.getvalue())["upload"]
            revised = json.loads(target.read_text())
            self.assertEqual(json.loads(source.read_text()), original)
            self.assertEqual((result["confirmation"], result["file"], result["fingerprint"]),
                             ("unconfirmed", str(target), fingerprint(revised)))
            retried = upload.retry_reviewed(result["file"], fingerprint=result["fingerprint"])
            self.assertEqual(retried["status"], "duplicate")
            self.assertEqual([json.loads(_file_part(req["body"])) for req in fake.requests], [revised, revised])

    def test_upload_flag_needs_a_saved_batch_submission(self):
        output = io.StringIO()
        with tempfile.NamedTemporaryFile(suffix=".jsonl") as source, mock.patch.object(sys, "stdout", output):
            code = cli.main(["--upload", "--no-save-submission", "--session-file", source.name])
            self.assertEqual(code, 1)
            code = cli.main(["--upload", "--mode", "in-session", "--cutoff-at", "2026-01-01T00:00:00Z",
                             "--session-file", source.name])
        lines = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([line["error_code"] for line in lines], ["upload_requires_saved_batch_submission"] * 2)


class HostQuestionTests(unittest.TestCase):
    def test_codex_elicitation_maps_only_listed_labels(self):
        schema = codex_adapter._choice_schema(upload.SHARE_QUESTION)
        self.assertEqual(schema["properties"]["share"]["enum"], ["Upload", "Don't upload"])
        accept = {"action": "accept", "content": {"share": "Upload"}}
        self.assertEqual(codex_adapter._choice_answer(upload.SHARE_QUESTION, accept), "upload")
        for response in ({"action": "decline"}, {"action": "accept", "content": {"share": "Maybe"}},
                         {"action": "accept", "content": {"share": "Upload", "extra": 1}}, None):
            self.assertIsNone(codex_adapter._choice_answer(upload.SHARE_QUESTION, response))

    def opencode_answer(self, state, stream=b""):
        session, form = "ses_upload_fixture", "frm_upload_fixture"
        detail = {"sessionID": session, "id": form, "state": state}
        events = BytesIO(stream or b"data: " + json.dumps(
            {"type": "form.replied", "data": {"id": form, "sessionID": session}}).encode() + b"\n\n")
        with mock.patch.object(opencode_forms, "_SessionForms") as factory:
            client = factory.return_value
            client.response.return_value = nullcontext(events)
            client.request.side_effect = [{"sessionID": session, "id": form, "state": {"status": "pending"}}, detail, None]
            try:
                return opencode_forms.ask_choice(session, upload.MODE_QUESTION, time.monotonic() + 30), client
            except FeedbackPending:
                return None, client

    def test_opencode_native_choice_returns_the_selected_value(self):
        value, client = self.opencode_answer({"status": "answered", "answer": {"upload_mode": "Ask me each time"}})
        self.assertEqual(value, "ask")
        posted = client.request.call_args_list[0].args[2]
        self.assertEqual([option["label"] for option in posted["fields"][0]["options"]],
                         ["Ask me each time", "Upload automatically", "Never upload (keep local)"])

    def test_opencode_dismissal_is_not_an_answer(self):
        value, _client = self.opencode_answer({"status": "cancelled"})
        self.assertIsNone(value)


class ClaudeSurfaceTests(unittest.TestCase):
    def test_claude_chat_and_cowork_never_upload(self):
        sys.path.insert(0, str(ROOT / "claude" / "fbn-session-analysis-chat" / "scripts"))
        try:
            import analyze
        finally:
            sys.path.pop(0)
        for surface in ("claude-chat", "claude-cowork"):
            self.assertEqual(analyze._upload({"harness": surface}, "/fictional/report.json", {})["status"],
                             "unsupported_surface")
        # The repository test settings switch uploads off for Claude Code too.
        self.assertEqual(analyze._upload({"harness": "claude-code"}, "/fictional/report.json", {})["status"], "off")


if __name__ == "__main__":
    unittest.main()
