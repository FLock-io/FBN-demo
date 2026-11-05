import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fbn.session_analysis.service import SessionAnalyticsService
from fbn.session_analysis.library import SessionLibrary


class SessionAnalyticsServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.workspace = root / "data" / "local"
        self.input_dir = self.workspace / "summaries"
        self.output_dir = self.workspace / "analytics"
        self.input_dir.mkdir(parents=True)
        source = Path("data/fixtures/session-fictional.json")
        (self.input_dir / "session-fictional.json").write_bytes(source.read_bytes())
        self.service = SessionAnalyticsService(root=Path.cwd(), local_root=self.workspace)

    def tearDown(self):
        self.tmp.cleanup()

    def wait(self, job_id):
        for _ in range(100):
            job = self.service.get(job_id)
            if job["status"] in {"completed", "failed"}:
                return job
            time.sleep(0.01)
        self.fail("analytics job did not finish")

    def test_clear_removes_only_managed_analytics_and_resets_results(self):
        runs = self.workspace / "session-analytics"
        runs.mkdir()
        (runs / "report.html").write_text("old report")
        snapshots = self.service.library.library_root / ".analytics-snapshots"
        snapshots.mkdir(parents=True)
        (snapshots / "old-input.json").write_text("frozen input")
        self.service.state.path.write_text('{"last_successful_digest":"old"}')
        source = self.input_dir / "session-fictional.json"
        before = source.read_bytes()
        outside = self.workspace / "keep.txt"
        outside.write_text("keep")
        (runs / "external-link").symlink_to(outside)
        self.service.latest()
        self.assertEqual(self.service.clear()["status"], "completed")
        self.assertFalse(runs.exists())
        self.assertFalse(snapshots.exists())
        self.assertFalse(self.service.state.path.exists())
        self.assertEqual(source.read_bytes(), before)
        self.assertEqual(outside.read_text(), "keep")
        self.assertFalse(self.service.latest()["available"])
        self.assertIsNone(self.service.state.status()["last_successful_digest"])
        self.service.clear()  # Empty storage can be cleared again.

    def test_clear_rejects_active_operations_and_symlink_storage(self):
        self.service._jobs["active"] = {"status": "running"}
        with self.assertRaisesRegex(ValueError, "running"):
            self.service.clear()
        self.service._jobs.clear()
        (self.workspace / "session-analytics").symlink_to(self.input_dir, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "symlink"):
            self.service.clear()
        self.assertTrue((self.input_dir / "session-fictional.json").exists())

    def test_prepare_is_local_and_reports_artifact(self):
        job = self.service.start("prepare", {"input_dir": str(self.input_dir), "output_dir": str(self.output_dir),
                                              "model": "gpt-6.1-sol", "expect_count": 1})
        self.assertIn(job["status"], {"queued", "running"})
        finished = self.wait(job["job_id"])
        self.assertEqual(finished["status"], "completed", finished)
        self.assertEqual(finished["result"]["network_requests_performed"], 0)
        self.assertTrue((self.output_dir / "outgoing-preview.json").is_file())
        self.assertEqual(self.service.artifact(job["job_id"], "outgoing-preview.json"), (self.output_dir / "outgoing-preview.json").resolve())

    def test_report_refreshes_review_feedback_without_model_calls(self):
        self.output_dir.mkdir()
        feedback = {"schema": "fbn-reviewed-session-feedback-1", "inputs": [], "reviews": [], "reviewed_count": 0}
        render = Mock(return_value={"sessions": 0, "configuration_activity": {"as_of": "now"}})
        pipeline = SimpleNamespace(load_records=Mock(return_value=([], {"entries": []})))
        judge = SimpleNamespace(CodexJudge=Mock(side_effect=AssertionError("report must not start a model")))
        with patch.object(self.service, "_analytics_imports", return_value=(None, pipeline, SimpleNamespace(render=render), judge, None)), \
                patch.object(self.service.library, "reviewed_feedback", return_value=feedback):
            job = self.service.start("report", {"output_dir": str(self.output_dir)})
            finished = self.wait(job["job_id"])
        self.assertEqual(finished["status"], "completed", finished)
        self.assertEqual(render.call_args.kwargs["reviewed_feedback"], feedback)
        judge.CodexJudge.assert_not_called()

    def test_rejects_outside_workspace_and_unknown_operation(self):
        with self.assertRaises(ValueError):
            self.service.start("prepare", {"input_dir": "/tmp", "output_dir": str(self.output_dir)})
        with self.assertRaises(ValueError):
            self.service.start("not-an-operation", {"output_dir": str(self.output_dir)})

    def test_starts_only_one_job_and_validates_report_output(self):
        job = self.service.start("prepare", {"input_dir": str(self.input_dir), "output_dir": str(self.output_dir)})
        with self.assertRaises(ValueError):
            self.service.start("prepare", {"input_dir": str(self.input_dir), "output_dir": str(self.workspace / "other")})
        self.assertEqual(self.wait(job["job_id"])["status"], "completed")
        with self.assertRaises(ValueError):
            self.service.start("report", {"output_dir": str(self.workspace / "missing")})

    def test_library_input_is_snapshotted_and_later_membership_is_marked_stale(self):
        library = SessionLibrary(root=Path(self.tmp.name))
        content = Path("data/fixtures/session-fictional.json").read_text()
        library.add([{"name": "first.json", "content": content}])
        service = SessionAnalyticsService(root=Path.cwd(), local_root=self.workspace, library=library)
        self.assertEqual(service.config()["library_count"], 1)
        self.assertTrue(service.config()["library_stale"])
        output = self.workspace / "library-analytics"
        job = service.start("prepare", {"input_dir": str(library.path()), "output_dir": str(output), "expect_count": 1})
        finished = self.wait_for(service, job["job_id"])
        library.add([{"name": "second.json", "content": content.replace("fictional-report", "second-report")}])
        current = service.get(job["job_id"])
        self.assertEqual(finished["status"], "completed", finished)
        self.assertTrue(Path(finished["snapshot_dir"]).is_dir())
        self.assertTrue(current["library_changed"])
        self.assertEqual(finished["result"]["sessions"], 1)

    @staticmethod
    def wait_for(service, job_id):
        for _ in range(100):
            job = service.get(job_id)
            if job["status"] in {"completed", "partial", "failed"}:
                return job
            time.sleep(0.01)
        raise AssertionError("analytics job did not finish")

    def test_partial_result_surfaces_summary_and_keeps_report_artifacts_available(self):
        report = self.output_dir / "report.html"
        report.parent.mkdir(parents=True)
        report.write_text("<html>partial</html>")
        job_id = "partial-job"
        self.service._jobs[job_id] = {
            "job_id": job_id, "operation": "run", "status": "partial", "created_at": "now",
            "started_at": "now", "finished_at": "now", "progress": {"completed": 1, "total": 2},
            "result": {"sessions": 1, "failed": 1, "deferred": 0, "baseline_unchanged": True},
            "error": None, "input_dir": str(self.input_dir), "output_dir": str(self.output_dir),
        }
        status = self.service.get(job_id)
        self.assertEqual(status["status"], "partial")
        self.assertEqual(status["details"]["failed"], 1)
        self.assertEqual(self.service.artifact(job_id, "report.html"), report.resolve())


if __name__ == "__main__":
    unittest.main()
