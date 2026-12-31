"""Fictional Antigravity batch workflow and evaluator-routing regressions."""
import contextlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fbn.session_analysis.cli import main
from fbn.session_analysis.config import ConfigurationError, resolve_profile
from fbn.session_analysis.input import InputError, SessionInput, capture_session


class AntigravityBatchContractTests(unittest.TestCase):
    def invoke(self, *args):
        output = StringIO()
        with contextlib.redirect_stdout(output):
            code = main(["--source-harness", "antigravity", *args])
        return code, json.loads(output.getvalue())

    def test_prepare_selects_hydrogen_medium_without_execution(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "fictional.jsonl"
            source.write_text("")
            with patch("fbn.session_analysis.transports.gemini.GeminiExecutor") as worker:
                code, result = self.invoke("--session-file", str(source), "--operation", "prepare")
            self.assertEqual(code, 0, result)
            self.assertEqual(result["harness"], "antigravity")
            self.assertEqual(result["model"], "gemini-4-hydrogen")
            self.assertEqual(result["reasoning_effort"], "medium")
            self.assertEqual(result["network_requests_performed"], 0)
            worker.assert_not_called()

    def test_directory_selection_ignores_other_formats(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ("transcript.jsonl", "unrelated.jsonl", "unrelated.json", "unrelated.zip"):
                (root / name).write_text("")
            code, result = self.invoke("--sessions-dir", str(root), "--operation", "prepare")
            self.assertEqual(code, 0, result)
            self.assertEqual(result["selected_count"], 1)

    def test_selected_file_cannot_claim_live_binding_or_cutoff(self):
        for extra in (["--mode", "in-session"], ["--cutoff-at", "2026-12-12T01:00:00Z"]):
            code, result = self.invoke("--session-file", "/fictional/chat.jsonl", *extra)
            self.assertEqual(code, 1)
            self.assertEqual(result["error_code"], "antigravity_export_requires_batch")
        for source in (SessionInput(source_harness="antigravity", mode="in-session"),
                       SessionInput(source_harness="antigravity", cutoff_at="2026-12-12T01:00:00Z")):
            with self.assertRaises(InputError) as caught:
                capture_session(source)
            self.assertEqual(caught.exception.code, "antigravity_export_requires_batch")

    def test_wrong_evaluator_rejected_without_fallback(self):
        for other in ("codex", "opencode-go"):
            with self.assertRaisesRegex(ConfigurationError, "evaluator_source_mismatch"):
                resolve_profile(other, source_harness="antigravity")

    def test_preview_cannot_upload(self):
        code, result = self.invoke("--session-file", "/fictional/chat.jsonl", "--no-save-submission", "--upload")
        self.assertEqual(code, 1)
        self.assertEqual(result["error_code"], "upload_requires_saved_batch_submission")


def fictional_transcript(data):
    rows = []
    for index, message in enumerate(data["conversation"]["messages"]):
        user = message["role"] == "user"
        row = {"step_index": index, "source": "USER_EXPLICIT" if user else "MODEL",
               "type": "USER_INPUT" if user else "PLANNER_RESPONSE", "status": "DONE",
               "created_at": "2026-12-12T00:%02d:00Z" % index, "content": message["text"]}
        if not user:
            row.update(model="gemini-3-pro", input_tokens=10, output_tokens=5, cache_read_tokens=0)
        rows.append(row)
    return b"".join(json.dumps(row).encode() + b"\n" for row in rows)


class AntigravityWorkflowTests(unittest.TestCase):
    def setUp(self):
        from tests.task_analytics.test_pipeline import fixture
        from tests.session_analysis.test_workflow import FakeExecutor
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.data = fixture()
        self.source = self.root / "private-conversation-id" / "transcript.jsonl"
        self.source.parent.mkdir()
        self.source.write_bytes(fictional_transcript(self.data))
        self.worker = FakeExecutor(self.data)
        self.worker.profile = resolve_profile(source_harness="antigravity")

    def invoke(self, *args):
        output = StringIO()
        with contextlib.redirect_stdout(output), patch(
                "fbn.session_analysis.transports.gemini.GeminiExecutor", return_value=self.worker):
            code = main(["--source-harness", "antigravity", "--session-file", str(self.source), *args])
        return code, json.loads(output.getvalue())

    def test_both_stages_save_generic_name_and_restricted_content(self):
        from fbn.session_analysis.submission import validate_submission
        code, result = self.invoke("--submission-root", str(self.root / "reports"))
        self.assertEqual(code, 0, result)
        saved = Path(result["saved_submission"])
        validate_submission(result["submission"])
        self.assertEqual(json.loads(saved.read_bytes()), result["submission"])
        self.assertTrue(saved.name.startswith("antigravity-"), saved)
        self.assertNotIn("private-conversation-id", str(saved))
        self.assertNotIn(self.data["conversation"]["messages"][0]["text"], saved.read_text())
        self.assertEqual([call[0] for call in self.worker.requests], ["evidence", "assessment"])
        self.assertEqual(result["submission"]["work_setup"][0]["harness"], "antigravity")
        self.assertIsNone(result["submission"]["human_feedback"])

    def test_cache_heavy_evaluation_saves_inclusive_counts_for_both_stages(self):
        from fbn.session_analysis.transports.gemini import GeminiExecutor
        from tests.session_analysis.test_gemini_transport import response
        executor = GeminiExecutor(self.worker.profile)
        draft_for = self.worker.call

        def replay(stage, payload, schema):
            draft, _ = draft_for(stage, payload, schema)
            events = response(self.root)
            events[-1]["result"]["structured_output"] = draft
            events[-1]["result"]["usage"]["cache_read_tokens"] = 100 if stage == "evidence" else 3
            return executor._response(stage, events, schema)

        saved = self.root / "report.json"
        with patch.object(self.worker, "call", side_effect=replay):
            code, result = self.invoke("--save-submission", str(saved))
        self.assertEqual(code, 0, result)
        record = json.loads(saved.read_bytes())
        self.assertEqual(record["provenance"]["evaluation_usage"], {
            "input_tokens": 123, "cached_input_tokens": 103, "output_tokens": 46,
            "reasoning_output_tokens": 30, "total_tokens": 169, "missing": False, "partial": False})
        self.assertEqual(record["work_usage"]["cached_input_tokens"], 0)

    def test_preview_writes_no_reports_and_never_prompts(self):
        from fbn.session_analysis.workflow import run_session_analysis
        from fbn.session_analysis.output_policy import OutputPolicy
        prompts = []
        result = run_session_analysis(SessionInput(self.source, source_harness="antigravity"),
                                     self.worker.profile, OutputPolicy(save_submission=False), self.worker,
                                     feedback_prompt=lambda *_: prompts.append(True))
        self.assertEqual(result.status, "complete", result.as_dict())
        self.assertIsNone(result.saved_submission)
        self.assertEqual(prompts, [])
        self.assertEqual(list(self.root.rglob("*.json")), [])

    def test_archive_resume_and_feedback_revision(self):
        archive, saved = self.root / "archive.json", self.root / "report.json"
        code, result = self.invoke("--save-submission", str(saved), "--save-private-archive", str(archive))
        self.assertEqual(code, 0, result)
        self.worker.requests.clear()
        code, reused = self.invoke("--no-save-submission", "--resume-archive", str(archive))
        self.assertEqual(code, 0, reused)
        self.assertEqual(set(reused["reused_stages"]), {"narrative_evidence", "assessment"})
        self.assertEqual(self.worker.requests, [])
        feedback = {"will_use": True, "happy_with_work": None, "worked_score": 4}
        code, revised = self.invoke("--operation", "feedback", "--submission-file", str(saved),
                                    "--feedback-json", json.dumps(feedback))
        self.assertEqual(code, 0, revised)
        self.assertEqual(revised["submission"]["human_feedback"], dict(feedback, source="user_review"))
        self.assertEqual(revised["submission"]["revision"], result["submission"]["revision"] + 1)

    def test_explicit_upload_uses_isolated_fake_service_and_retains_saved_file(self):
        import os
        from tests.session_analysis.test_upload import FakeService, FAKE_KEY, created, _file_part
        fake = FakeService([(201, {}, created)])
        self.addCleanup(fake.close)
        with patch.dict(os.environ, {"FBN_CONFIG_DIR": str(self.root / "upload-config"),
                                     "FBN_BASE_URL": fake.url, "FBN_API_KEY": FAKE_KEY}):
            code, result = self.invoke("--save-submission", str(self.root / "report.json"), "--upload")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["upload"]["status"], "uploaded")
        self.assertTrue(Path(result["saved_submission"]).exists())
        self.assertEqual(len(fake.requests), 1)
        sent = json.loads(_file_part(fake.requests[0]["body"]))
        self.assertEqual(sent, result["submission"])
        self.assertEqual(sent["work_setup"][0]["harness"], "antigravity")

    def test_control_only_append_reuses_eligible_work(self):
        archive = self.root / "archive.json"
        code, result = self.invoke("--no-save-submission", "--save-private-archive", str(archive))
        self.assertEqual(code, 0, result)
        before = capture_session(SessionInput(self.source, source_harness="antigravity"))
        rows = [json.loads(line) for line in self.source.read_bytes().splitlines()]
        with self.source.open("a", encoding="utf-8") as output:
            for i, (role, text) in enumerate([("USER_INPUT", "/fbn-session-analysis-antigravity"),
                                             ("PLANNER_RESPONSE", "Saved.")], start=len(rows)):
                row = dict(rows[-1], step_index=i, type=role, content=text,
                           source="USER_EXPLICIT" if role == "USER_INPUT" else "MODEL")
                output.write(json.dumps(row) + "\n")
        after = capture_session(SessionInput(self.source, source_harness="antigravity"))
        self.assertNotEqual(before["file_sha256"], after["file_sha256"])
        self.assertEqual(before["eligible_fingerprint"], after["eligible_fingerprint"])
        self.worker.requests.clear()
        code, result = self.invoke("--no-save-submission", "--resume-archive", str(archive))
        self.assertEqual(code, 0, result)
        self.assertEqual(set(result["reused_stages"]), {"narrative_evidence", "assessment"})
        self.assertEqual(self.worker.requests, [])

    def test_upload_rejection_preserves_valid_local_report(self):
        import os
        from tests.session_analysis.test_upload import FakeService, FAKE_KEY
        fake = FakeService([(401, {}, {"error": "fictional rejected credential"})])
        self.addCleanup(fake.close)
        saved = self.root / "report.json"
        with patch.dict(os.environ, {"FBN_CONFIG_DIR": str(self.root / "upload-config"),
                                     "FBN_BASE_URL": fake.url, "FBN_API_KEY": FAKE_KEY}):
            code, result = self.invoke("--save-submission", str(saved), "--upload")
        self.assertEqual(code, 0, result)
        self.assertEqual(result["upload"]["status"], "unauthorized")
        self.assertEqual(json.loads(saved.read_bytes()), result["submission"])
        self.assertEqual(len(fake.requests), 1)
