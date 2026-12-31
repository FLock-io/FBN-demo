import contextlib
from copy import deepcopy
from errno import EPERM
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fbn.session_analysis.config import resolve_profile
from fbn.session_analysis import upload_config, upload
from tests.session_analysis.test_upload import FakeService, FAKE_KEY, created, duplicate, _file_part
from fbn.session_analysis.dsh_skill import main
from fbn.session_analysis.submission import validate_submission
from tests.session_analysis.test_dsh_capture import _ID, _index, _response, _row, _user
from tests.session_analysis.test_workflow import FakeExecutor
from tests.task_analytics.test_pipeline import fixture


def _capture(data):
    messages = data["conversation"]["messages"]
    rows = [_row("session/created", {})]
    for turn, (user, assistant) in enumerate(zip(messages[::2], messages[1::2]), 1):
        rows.extend([
            _row("turn/start", {"turn": turn}),
            _user(user["text"]),
            _row("step/start", {"turn": turn, "step": 1}),
            _row("request/header", {"header": {"config": {"provider": "fictional", "model": "fictional-model",
                                                          "reasoningEffort": "medium"}}}),
            _response(turn, 1, [{"type": "text", "text": assistant["text"]}],
                      {"inputTokens": 10, "outputTokens": 5, "cacheReadTokens": 2,
                       "cacheWriteTokens": 0, "reasoningTokens": 1}),
            _row("turn/end", {"turn": turn, "reason": {"kind": "completed"}}),
        ])
    return {"snapshot": {"session_id": _ID, "events": _index(rows)}, "session_id": _ID, "completed_before": len(rows)}


class DshSkillTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = fixture()
        self.capture = _capture(self.data)
        self.worker = FakeExecutor(self.data)
        self.worker.profile = resolve_profile(source_harness="dsh")

    def invoke(self, argv, capture=None):
        output = StringIO()
        with contextlib.redirect_stdout(output), patch(
            "fbn.session_analysis.dsh_skill.capture_current_session", return_value=capture or self.capture
        ), patch("fbn.session_analysis.dsh_skill.OpenCodeGoExecutor", return_value=self.worker) as executor:
            code = main(argv)
        return code, json.loads(output.getvalue()), executor

    def inspect(self, *output_options):
        code, inspected, executor = self.invoke(["inspect", *(output_options or ("--preview",))])
        self.assertEqual(code, 0, inspected)
        self.assertEqual(inspected["status"], "ready")
        self.assertRegex(inspected["checkpoint"], r"^[0-9a-f]{64}$")
        self.assertEqual(inspected["cutoff"], self.capture["completed_before"])
        self.assertEqual([question["field"] for question in inspected["questions"]],
                         ["will_use", "happy_with_work", "worked_score"])
        self.assertNotIn(_ID, json.dumps(inspected))
        self.assertNotIn(self.data["conversation"]["messages"][0]["text"], json.dumps(inspected))
        executor.assert_not_called()
        return ["run", "--cutoff", str(inspected["cutoff"]), "--checkpoint", inspected["checkpoint"]]

    def test_inspect_collect_answers_and_save_restricted_report(self):
        command = self.inspect("--output-directory", str(self.root))
        feedback = {"will_use": True, "happy_with_work": "neutral", "worked_score": 4}
        code, result, executor = self.invoke(command + ["--feedback-json", json.dumps(feedback),
                                                         "--output-directory", str(self.root)])
        self.assertEqual(code, 0, result)
        self.assertEqual(result["coverage"], "completed_turns_before_invocation")
        executor.assert_called_once_with(self.worker.profile, use_desktop_credentials=True)
        self.assertEqual(self.worker.profile.identity, resolve_profile(source_harness="opencode").identity)
        self.assertEqual([call[0] for call in self.worker.requests], ["evidence", "assessment"])
        saved = Path(result["saved_submission"])
        self.assertEqual(list(self.root.iterdir()), [saved])
        self.assertNotIn(_ID, saved.name)
        serialized = saved.read_text()
        self.assertNotIn(_ID, serialized)
        self.assertNotIn(self.data["conversation"]["messages"][0]["text"], serialized)
        submission = json.loads(serialized)
        validate_submission(submission)
        self.assertEqual(submission, result["submission"])
        self.assertEqual(submission["human_feedback"], dict(feedback, source="user_review"))
        self.assertEqual(submission["timing"]["work_turns"], 3)
        self.assertEqual(submission["work_usage"]["total_tokens"], 51)
        self.assertEqual(submission["provenance"]["evaluator"]["reasoning_effort"], "high")

    def test_auto_upload_preflight_checks_history_before_evaluator(self):
        variables = {"FBN_CONFIG_DIR": str(self.root / "config"), "FBN_BASE_URL": "http://127.0.0.1:9"}
        with patch.dict("os.environ", variables):
            upload_config.save_settings(mode="auto")
            with patch("fbn.session_analysis.upload_config.check_ledger_writable",
                       side_effect=upload_config.UploadConfigError("upload_history_permission_denied")):
                code, result, executor = self.invoke(["inspect", "--output-directory", str(self.root)])
                self.assertEqual((code, result["error_code"]), (1, "upload_history_permission_denied"))
                executor.assert_not_called()
                # Preview is still available without any upload or save.
                self.assertEqual(self.invoke(["inspect", "--preview"])[0], 0)

    def test_accepted_send_with_late_history_denial_keeps_saved_report_and_receipt(self):
        fake = FakeService([(201, {}, created), (200, {}, duplicate)])
        self.addCleanup(fake.close)
        variables = {"FBN_CONFIG_DIR": str(self.root / "config"), "FBN_BASE_URL": fake.url, "FBN_API_KEY": FAKE_KEY}
        with patch.dict("os.environ", variables):
            upload_config.save_settings(mode="auto")
            reports = self.root / "reports"
            reports.mkdir()
            destination = ["--output-directory", str(reports)]
            command = self.inspect(*destination)
            with patch("fbn.session_analysis.upload_config.record_upload", side_effect=PermissionError()):
                code, result, _ = self.invoke(command + ["--feedback-json", "null", *destination])
            self.assertEqual((code, result["status"]), (0, "complete"))
            self.assertEqual(result["upload"]["status"], "uploaded")
            self.assertEqual(result["upload"]["receipt_id"], "cmfictional01")
            self.assertEqual(result["upload"]["history_status"], "not_recorded")
            path = Path(result["saved_submission"])
            self.assertEqual(result["upload"]["file"], str(path))
            self.assertEqual(len(list(reports.iterdir())), 1)
            self.assertEqual(len(fake.requests), 1)
            # No rerun of evaluation; retry the same saved report.
            retry = upload.retry_reviewed(path, fingerprint=result["upload"]["fingerprint"])
            self.assertEqual(retry["status"], "duplicate")
            self.assertEqual(len(fake.requests), 2)
            self.assertEqual(json.loads(_file_part(fake.requests[0]["body"])),
                             json.loads(_file_part(fake.requests[1]["body"])))
            self.assertEqual([call[0] for call in self.worker.requests], ["evidence", "assessment"])

    def test_malformed_upload_error_keeps_completed_analysis_and_saved_report(self):
        variables = {"FBN_CONFIG_DIR": str(self.root / "config"), "FBN_BASE_URL": "http://127.0.0.1:9",
                     "FBN_API_KEY": FAKE_KEY}
        with patch.dict("os.environ", variables):
            upload_config.save_settings(mode="auto")
            for status, malformed, expected in ((409, {}, "conflict"), (422, [], "rejected")):
                with self.subTest(status=status), contextlib.redirect_stderr(StringIO()) as stderr:
                    reports = self.root / str(status)
                    reports.mkdir()
                    destination = ["--output-directory", str(reports)]
                    body = json.dumps({"code": malformed, "error": "PRIVATE_MESSAGE"}).encode()
                    with patch.object(upload.Uploader, "_request", return_value=(status, {}, body)) as request:
                        command = self.inspect(*destination)
                        code, result, _ = self.invoke(command + ["--feedback-json", "null", *destination])
                    request.assert_called_once()
                    self.assertEqual((code, result["status"]), (0, "complete"))
                    self.assertEqual(result["upload"]["status"], expected)
                    if status == 422:
                        self.assertEqual(result["upload"]["rejection_code"], "unknown")
                    self.assertNotIn("PRIVATE_MESSAGE", json.dumps(result))
                    self.assertNotIn("PRIVATE_MESSAGE", stderr.getvalue())
                    saved = Path(result["saved_submission"])
                    self.assertEqual(list(reports.iterdir()), [saved])
                    record = json.loads(saved.read_text())
                    validate_submission(record)
                    self.assertEqual(record, result["submission"])

    def test_explicit_skip_with_preview(self):
        command = self.inspect()
        code, result, _ = self.invoke(command + ["--feedback-json", "null", "--preview"])
        self.assertEqual(code, 0, result)
        self.assertIsNone(result["saved_submission"])
        self.assertIsNone(result["submission"]["human_feedback"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_inspect_checks_save_permission_before_returning_feedback_questions(self):
        denial = PermissionError(EPERM, "protected test path")
        with patch("tempfile.mkstemp", side_effect=denial):
            code, result, executor = self.invoke(["inspect", "--output-directory", str(self.root)])
        self.assertEqual(code, 1, result)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error_code"], "output_permission_denied")
        self.assertNotIn("questions", result)
        self.assertNotIn(denial.strerror, json.dumps(result))
        self.assertEqual(list(self.root.iterdir()), [])
        executor.assert_not_called()

    def test_run_checks_save_permission_again_before_evaluation(self):
        destination = ["--output-directory", str(self.root)]
        command = self.inspect(*destination)
        denial = PermissionError(EPERM, "protected test path")
        with patch("tempfile.mkstemp", side_effect=denial):
            code, result, executor = self.invoke(command + ["--feedback-json", "null", *destination])
        self.assertEqual(code, 1, result)
        self.assertEqual(result["error_code"], "output_permission_denied")
        self.assertNotIn(denial.strerror, json.dumps(result))
        self.assertEqual(list(self.root.iterdir()), [])
        executor.assert_not_called()

    def test_save_permission_lost_after_inspect_is_reported_as_a_publication_failure(self):
        destination = ["--output-directory", str(self.root)]
        code, inspected, executor = self.invoke(["inspect", *destination])
        self.assertEqual(code, 0, inspected)
        self.assertEqual(list(self.root.iterdir()), [])
        executor.assert_not_called()
        command = ["run", "--cutoff", str(inspected["cutoff"]), "--checkpoint", inspected["checkpoint"],
                   "--feedback-json", "null", *destination]
        denial = PermissionError(EPERM, "protected test path")
        with patch("fbn.session_analysis.output_policy._stage_bytes", side_effect=denial):
            code, result, _ = self.invoke(command)
        self.assertEqual(code, 1, result)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error_code"], "output_permission_denied")
        self.assertEqual(result["stages"]["publication"], "failed")
        self.assertEqual([call[0] for call in self.worker.requests], ["evidence", "assessment"])
        self.assertIsNone(result["saved_submission"])
        self.assertNotIn(denial.strerror, json.dumps(result))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_different_session_or_changed_prefix_defers_before_evaluation(self):
        command = self.inspect() + ["--feedback-json", "null", "--preview"]
        other_session = deepcopy(self.capture)
        other_session["session_id"] = other_session["snapshot"]["session_id"] = "different-session"
        changed_prefix = deepcopy(self.capture)
        changed_prefix["snapshot"]["events"][2]["data"]["content"][0]["text"] += " Changed."
        for captured in (other_session, changed_prefix):
            code, result, executor = self.invoke(command, capture=captured)
            self.assertEqual(code, 1, result)
            self.assertEqual(result, {"status": "deferred", "error_code": "source_changed_after_inspect"})
            executor.assert_not_called()

    def test_invalid_or_missing_feedback_does_not_run_evaluator(self):
        command = self.inspect()
        invalid_score = '{"will_use":true,"happy_with_work":"positive","worked_score":7}'
        for arguments in ([], ["--feedback-json", "dismissed"], ["--feedback-json", invalid_score]):
            code, result, executor = self.invoke(command + arguments + ["--preview"])
            self.assertEqual(code, 1, result)
            self.assertEqual(result["status"], "failed")
            self.assertIn(result["error_code"], {"invalid_dsh_skill_arguments", "invalid_feedback"})
            executor.assert_not_called()

    def test_live_log_appends_during_feedback_keep_the_model_input_frozen(self):
        local_home = self.root / "dsh"
        source_dir = local_home / "sessions" / "fictional-project" / _ID
        source_dir.mkdir(parents=True)
        source = source_dir / "session.v4.jsonl"
        rows = deepcopy(self.capture["snapshot"]["events"])
        rows += [_row("turn/start", {"turn": 4}), _user("New prompt asks for the skill.")]
        rows = _index(rows)
        header = {"type": "session", "id": _ID, "version": 4}
        source.write_text("".join(json.dumps(row) + "\n" for row in [header, *rows]))
        variables = {"DSH_SHELL": "1", "DSH_HOME": str(local_home), "DSH_SESSION_ID": _ID}
        inspected, output = StringIO(), StringIO()
        with patch.dict("os.environ", variables), patch(
            "fbn.session_analysis.dsh_skill.OpenCodeGoExecutor", return_value=self.worker
        ):
            with contextlib.redirect_stdout(inspected):
                self.assertEqual(main(["inspect", "--preview"]), 0)
            checkpoint = json.loads(inspected.getvalue())
            rows.append(_row("tool/result", {"turn": 4, "step": 1}))
            with source.open("a") as add_events:
                add_events.write(json.dumps(_index(rows)[-1]) + "\n")
            with contextlib.redirect_stdout(output):
                command = ["run", "--cutoff", str(checkpoint["cutoff"]), "--checkpoint", checkpoint["checkpoint"],
                           "--feedback-json", "null", "--preview"]
                self.assertEqual(main(command), 0)
        submission = json.loads(output.getvalue())["submission"]
        self.assertEqual(submission["timing"]["work_turns"], 3)
        self.assertIsNone(submission["human_feedback"])
        retained = self.worker.requests[0][1]
        self.assertNotIn("New prompt asks for the skill.", json.dumps(retained))
