"""Run fictional Antigravity chats through review, publication and upload consent."""
from email import policy
from email.parser import BytesParser
from io import StringIO
import json
import os
from pathlib import Path
import socket
import subprocess
import unittest
from unittest.mock import patch

from fbn.session_analysis import output_policy, upload, upload_cli, upload_config
from fbn.session_analysis.analysis.storage import fingerprint
from fbn.session_analysis.submission import attach_feedback, validate_submission
from tests.antigravity_acceptance.isolation import child_environment
from tests.session_analysis import test_antigravity_live as live
from tests.session_analysis.test_upload import FAKE_KEY, FakeService, created
from tests.session_analysis.test_workflow import MARKER


def strings(value):
    """Search decoded values, including quotes, newlines and escaped Unicode."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


class SessionUploadTests(unittest.TestCase):
    def setUp(self):
        # Reuse the simulated App and evaluator without inheriting its unit tests.
        host = self.host = live.AntigravityLiveTests()
        self.addCleanup(host.doCleanups)
        host.setUp()
        self.addCleanup(host.tearDown)
        host.options = []
        self.markers = [f"PrivateExcerpt{i}" for i in range(6)]
        for row, marker in zip(host.rows, self.markers):
            row["content"] += f'\n"fictional Ω \\ {marker}"'
        host.write()
        # Exercise the default dated destination under a disposable checkout.
        module = host.root / "fbn/session_analysis/output_policy.py"
        host.stack.enter_context(patch.object(output_policy, "__file__", str(module)))
        self.reports = host.root / "data/local"
        self.service = FakeService([])
        self.addCleanup(self.service.close)
        env = child_environment(host.home, service=self.service.url)
        env.update(host.environment, FBN_API_KEY=FAKE_KEY)
        host.stack.enter_context(patch.dict(os.environ, env, clear=True))
        connect = socket.create_connection

        def local_only(address, *args, **kwargs):
            self.assertEqual(address, self.service.server.server_address)
            return connect(address, *args, **kwargs)

        host.stack.enter_context(patch("socket.create_connection", local_only))
        # Restore the actual post-save hook, including its normal retry policy.
        host.stack.enter_context(patch.object(live.skill, "after_save", upload.after_save))

    def review(self, answers=("No", "Neutral", "2")):
        host = self.host
        previous = set(self.reports.rglob("*.json"))
        calls = len(host.worker.requests)
        sent = len(self.service.requests)
        code, inspection = host.invoke("inspect")
        self.assertEqual((code, inspection["status"], inspection["work_turns"]), (0, "ready", 3))
        self.assertEqual(inspection["questions"], [
            {"question": "Will I use this result?", "options": ["Yes", "No", "Skip"], "is_multi_select": False},
            {"question": "Was I happy with the work?", "options": ["Positive", "Neutral", "Negative", "Skip"],
             "is_multi_select": False},
            {"question": "Did the result actually work?", "options": ["1", "2", "3", "4", "5", "Skip"],
             "is_multi_select": False},
        ])
        if not calls:
            host.factory.assert_not_called()
        self.assertEqual(len(host.worker.requests), calls)
        self.assertEqual(set(self.reports.rglob("*.json")), previous)
        self.assertEqual(len(self.service.requests), sent)

        checkpoint = inspection["checkpoint"]
        host.add("GENERIC", json.dumps(inspection))
        host.add_call("ask_question", {"questions": inspection["questions"]})
        host.add("GENERIC", "Created At: fictional\nCompleted At: fictional\n" +
                 "\n".join(f"A{i}: {answer}" for i, answer in enumerate(answers, 1)))
        host.add_call("run_command", {"CommandLine": "python3 /fictional/fbn_antigravity_session.py run "
                                                    "--checkpoint " + checkpoint})
        host.write()
        host.set_step()
        code, result = host.invoke("run", checkpoint)
        self.assertEqual((code, result["status"]), (0, "complete"), result.get("error_code"))
        self.assertEqual([call[0] for call in host.worker.requests[calls:]], ["evidence", "assessment"])
        self.assertIsNone(result["saved_private_archive"])
        self.record = validate_submission(result["submission"])
        self.assertEqual(self.record["work_setup"][0]["harness"], "antigravity")
        self.private = [host.chat, checkpoint, str(host.root), FAKE_KEY, MARKER, *self.markers,
                        *(m["text"] for m in host.data["conversation"]["messages"])]
        dialogue = "\n".join(strings(host.worker.requests[calls][1]["messages"]))
        for marker in self.markers:
            self.assertIn(marker, dialogue)
        decoded = "\n".join(strings(self.record))
        for private in self.private:
            self.assertNotIn(private, decoded)

        # Feedback deliberately differs from the evaluator's reading of the dialogue.
        outcomes = self.record["analytics"]["outcomes"]
        self.assertEqual({name: item["label"] for name, item in outcomes.items()},
                         {"acceptance": "accepted", "satisfaction": "negative", "task_success": "unknown"})
        quality = self.record["quality"]
        self.assertEqual((quality["processing_status"], quality["quote_validation"]), ("complete", "passed"))
        self.assertEqual((quality["retained_message_count"], quality["inspected_message_count"]), (6, 6))
        self.assertEqual((quality["validated_evidence_count"], quality["rejected_evidence_count"]), (4, 0))

        block = result["upload"]
        if "--no-save-submission" in host.options:
            self.assertIsNone(result["saved_submission"])
            self.assertEqual(set(self.reports.rglob("*.json")), previous)
            return block
        self.path = Path(result["saved_submission"])
        self.assertEqual(set(self.reports.rglob("*.json")) - previous, {self.path})
        self.assertEqual(self.path.parent.parent, self.reports)
        self.assertRegex(self.path.parent.name, r"^task-summary-\d{4}-\d{2}-\d{2}$")
        self.assertRegex(self.path.name, r"^antigravity-[0-9a-f]{12}\.json$")
        self.original = self.path.read_bytes()
        self.assertEqual(json.loads(self.original), self.record)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        if block.get("question"):
            self.assertEqual(block["file"], str(self.path))
            self.assertEqual(block["fingerprint"], fingerprint(self.record))
            self.assertEqual(len(self.service.requests), sent)
        return block

    def ask(self):
        upload_config.save_settings(mode="ask")
        block = self.review()
        self.assertEqual(block["status"], "awaiting_decision")
        return block

    def decide(self, block, label, expected_code=0):
        question = block["question"]
        value = upload.answer_value(question, label)
        self.assertIsNotNone(value)
        output = StringIO()
        code = upload_cli.main(["decide", "--file", block["file"], "--field", question["field"],
                                "--value", value, "--fingerprint", block["fingerprint"]], stdout=output)
        self.assertNotIn(FAKE_KEY, output.getvalue())
        self.assertEqual(code, expected_code)
        return json.loads(output.getvalue())

    def assert_single_upload(self):
        self.assertEqual(len(self.service.requests), 1)
        request = self.service.requests[0]
        self.assertEqual((request["method"], request["path"]), ("POST", "/api/v1/submissions"))
        self.assertEqual(request["headers"]["Authorization"], "Bearer " + FAKE_KEY)
        header = "Content-Type: " + request["headers"]["Content-Type"] + "\r\n\r\n"
        message = BytesParser(policy=policy.default).parsebytes(header.encode() + request["body"])
        self.assertEqual(message.get_content_type(), "multipart/form-data")
        self.assertFalse(message.preamble or message.epilogue or message.defects)
        parts = list(message.iter_parts())
        self.assertEqual(len(parts), 1)
        part = parts[0]
        self.assertEqual(part.get_param("name", header="content-disposition"), "file")
        self.assertEqual(part.get_filename(), self.record["record_id"] + ".json")
        self.assertEqual(part.get_content_type(), "application/json")
        self.assertEqual(json.loads(part.get_payload(decode=True)), self.record)
        for private in self.private:
            self.assertNotIn(private.encode(), request["body"])
        self.assertEqual(upload_config.confirmed_revision(self.record["record_id"]), self.record["revision"])
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_first_run_asks_then_uploads_only_the_saved_submission(self):
        self.service.responses.append((201, {}, created))
        setup = self.review()
        self.assertEqual(self.record["human_feedback"], {
            "source": "user_review", "will_use": False, "happy_with_work": "neutral", "worked_score": 2})
        self.assertEqual((setup["status"], setup["question"]["field"]), ("setup_required", "upload_mode"))
        block = self.decide(setup, "Ask me each time")
        self.assertEqual(block["fingerprint"], setup["fingerprint"])
        self.assertEqual(block["status"], "awaiting_decision")
        self.assertEqual(block["question"]["field"], "share")
        self.assertEqual(block["question"]["question"], "Upload this summary to FBN?")
        self.assertEqual(block["file"], str(self.path))
        self.assertEqual(self.service.requests, [])
        self.assertEqual(self.decide(block, "Upload")["status"], "uploaded")
        self.assert_single_upload()

    def test_browser_accepts_actual_saved_report(self):
        self.ask()
        subprocess.run(["node", "-e", """
            const fs = require('node:fs'), vm = require('node:vm');
            const context = {window: {}};
            vm.runInNewContext(fs.readFileSync('web/task-summary/review.js', 'utf8'), context);
            context.window.FBNRestrictedRecords.validate(JSON.parse(fs.readFileSync(0, 'utf8')));
        """], cwd=Path(__file__).resolve().parents[2], input=self.path.read_bytes(), check=True,
                       env=child_environment(self.host.home), timeout=15)

    def test_ask_mode_requires_a_new_choice_for_each_save(self):
        self.service.responses.append((201, {}, created))
        first = self.ask()
        self.assertEqual(self.decide(first, "Upload")["status"], "uploaded")
        self.assert_single_upload()
        host = self.host
        host.add("GENERIC", "Complete")
        host.add("USER_INPUT", "/fbn-session-analysis-antigravity", source="USER_EXPLICIT")
        host.add_call("run_command", {"CommandLine": "python3 /fictional/fbn_antigravity_session.py inspect"})
        host.write()
        host.set_step()
        second = self.review()
        self.assertEqual(second["status"], "awaiting_decision")
        self.assertNotEqual(first["file"], second["file"])
        self.assertNotEqual(first["fingerprint"], second["fingerprint"])
        self.assertEqual(self.decide(second, "Don't upload")["status"], "declined")
        self.assertEqual(len(self.service.requests), 1)
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_preview_under_automatic_upload_never_writes_or_sends(self):
        upload_config.save_settings(mode="auto")
        self.host.options = ["--no-save-submission"]
        self.assertEqual(self.review()["status"], "not_saved")
        self.assertEqual(self.service.requests, [])

    def test_first_run_auto_sends_explicit_skips_as_unknown(self):
        self.service.responses.append((201, {}, created))
        setup = self.review(("Skip", "Skip", "Skip"))
        self.assertIsNone(self.record["human_feedback"])
        self.assertEqual(self.decide(setup, "Upload automatically")["status"], "uploaded")
        self.assertEqual(upload_config.load_settings().mode, "auto")
        self.assert_single_upload()

    def test_first_run_never_keeps_report_local(self):
        setup = self.review()
        self.assertEqual(self.decide(setup, "Never upload (keep local)")["status"], "off")
        self.assertEqual(upload_config.load_settings().mode, "never")
        self.assertEqual(self.service.requests, [])
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_never_mode_does_not_prompt_or_send(self):
        upload_config.save_settings(mode="never")
        block = self.review()
        self.assertEqual(block["status"], "off")
        self.assertNotIn("question", block)
        self.assertEqual(self.service.requests, [])

    def test_existing_auto_mode_uploads_only_the_new_report(self):
        upload_config.save_settings(mode="auto")
        self.service.responses.append((201, {}, created))
        block = self.review()
        self.assertEqual(block["status"], "uploaded")
        self.assertNotIn("question", block)
        self.assert_single_upload()

    def test_auto_mode_without_key_keeps_report_local(self):
        upload_config.save_settings(mode="auto")
        os.environ.pop("FBN_API_KEY")
        self.assertEqual(self.review()["status"], "setup_incomplete")
        self.assertEqual(self.service.requests, [])
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_shared_resolver_dismissal_of_setup_or_share_sends_nothing(self):
        setup = self.review()
        self.assertEqual(upload.resolve_interactively(setup, lambda _: None)["status"], "no_answer")
        self.assertIsNone(upload_config.load_settings().mode)
        share = self.decide(setup, "Ask me each time")
        self.assertEqual(upload.resolve_interactively(share, lambda _: None)["status"], "no_answer")
        self.assertEqual(self.service.requests, [])
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_private_field_added_after_review_blocks_upload(self):
        block = self.ask()
        self.path.write_text(json.dumps(dict(self.record, transcript="fictional private content")))
        self.assertEqual(self.decide(block, "Upload", expected_code=1)["status"], "invalid_local")
        self.assertEqual(self.service.requests, [])

    def test_edited_submission_requires_new_consent(self):
        block = self.ask()
        revised = attach_feedback(self.record, {"will_use": True, "happy_with_work": "positive", "worked_score": 5})
        self.path.write_text(json.dumps(revised))
        self.assertEqual(self.decide(block, "Upload", expected_code=1)["status"], "submission_changed")
        self.assertEqual(self.service.requests, [])
        self.assertEqual(upload_config.read_ledger(), {})
        self.assertEqual(json.loads(self.path.read_bytes()), revised)

    def test_rejection_preserves_the_local_submission(self):
        self.service.responses.append((401, {}, {"error": "fictional rejection"}))
        block = self.ask()
        self.assertEqual(self.decide(block, "Upload", expected_code=1)["status"], "unauthorized")
        self.assertEqual(len(self.service.requests), 1)
        self.assertIsNone(upload_config.confirmed_revision(self.record["record_id"]))
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_server_failures_and_unreachable_service_leave_saved_file_intact(self):
        block = self.ask()
        self.service.responses.extend([(500, {}, {})] * 3)
        with patch.dict(upload.IN_SESSION, sleep=lambda _: None):
            self.assertEqual(self.decide(block, "Upload", expected_code=1)["status"], "server_error")
            self.assertEqual(len(self.service.requests), 3)
            with patch.object(socket, "create_connection", side_effect=ConnectionRefusedError) as connect:
                self.assertEqual(self.decide(block, "Upload", expected_code=1)["status"], "unreachable")
                self.assertEqual(connect.call_count, 3)
        self.assertIsNone(upload_config.confirmed_revision(self.record["record_id"]))
        self.assertEqual(self.path.read_bytes(), self.original)
