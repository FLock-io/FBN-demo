from fbn.session_analysis.run_state import AnalyticsState
import importlib.util
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fbn.session_analysis.service import SessionAnalyticsService
from fbn.session_analysis.library import SessionLibrary


class LatestSessionAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.local = Path(self.tmp.name) / "data/local"
        self.service = SessionAnalyticsService(root=Path.cwd(), local_root=self.local)
        self.output = self.service._default_output_dir()
        self.output.mkdir(parents=True)
        spec = importlib.util.spec_from_file_location("latest_analytics_fixtures", "tests/task_analytics/test_pipeline.py")
        self.fixtures = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.fixtures)
        self.inputs = self.local / "inputs"
        self.inputs.mkdir()
        self.data = self.fixtures.fixture()
        self.source = self.inputs / "session-fictional.json"
        self.source.write_text(json.dumps(self.data))

    def tearDown(self):
        self.tmp.cleanup()

    def run_fixture(self):
        self.manifest, _ = self.fixtures.run_batch(self.inputs, self.output, self.fixtures.FixtureJudge(self.data))
        return self.manifest

    def save_manifest(self):
        (self.output / "run-manifest.json").write_text(json.dumps(self.manifest))

    def save_feedback(self, digest=None):
        entry = self.manifest["entries"][0]
        item = {"input_file": entry["input_file"], "summary_id": entry["summary_id"], "revision": entry["revision"],
                "source_sha256": digest or entry["input_sha256"],
                "configurations": [{"model": "work-model", "reasoning_effort": "high"}]}
        review = dict(item, will_use=True, happy_with_work="positive", worked_score=4,
                      reviewed_at="2026-10-29T10:00:00+08:00", source="user_review")
        payload = {"schema": "fbn-reviewed-session-feedback-1", "analytics_run_started_at": self.manifest["started_at"],
                   "inputs": [item], "reviews": [review]}
        (self.output / "reviewed-feedback.json").write_text(json.dumps(payload))

    def test_latest_defaults_and_missing(self):
        config = self.service.config()
        self.assertEqual((config["model"], config["reasoning"]), ("gpt-6-luna", "medium"))
        self.assertEqual(self.service._validate_request("prepare", {"input_dir": str(self.inputs), "output_dir": str(self.output)})["model"], "gpt-6-luna")
        self.assertEqual(self.service.latest()["status"], "missing")

    def test_completed_run_survives_service_restart_with_safe_review_projection(self):
        self.run_fixture()
        self.save_feedback()
        restarted = SessionAnalyticsService(root=Path.cwd(), local_root=self.local)
        latest = restarted.latest()
        self.assertTrue(latest["available"], latest)
        self.assertEqual(latest["status"], "completed")
        self.assertEqual(latest["indicators"]["sessions"], 1)
        self.assertEqual(latest["activity"]["coverage"]["sessions"], 1)
        self.assertEqual(latest["feedback"]["overall"]["reviewed_session_summaries"], 1)
        row = latest["sessions"][0]
        self.assertEqual(row["objective"], "Create a weekly usage report")
        self.assertEqual(row["review"]["worked_score"], 4)
        self.assertEqual(row["configurations"], [{"model": "work-model", "reasoning": "high"}])
        self.assertIn("quote", row["evidence"][0])
        encoded = json.dumps(latest)
        self.assertNotIn(str(self.local), encoded)
        self.assertNotIn("input_sha256", encoded)
        self.assertNotIn("executable", encoded)

    def test_partial_terminal_run_is_explicit(self):
        self.run_fixture()
        self.manifest["entries"].append({"input_file": "session-other.json", "summary_id": "other", "revision": 1,
                                         "input_sha256": "f" * 64, "status": "failed"})
        self.manifest.update(selected_input_files=2, eligible_inputs=2)
        self.save_manifest()
        latest = self.service.latest()
        self.assertTrue(latest["available"], latest)
        self.assertEqual((latest["status"], latest["run"]["completed"], latest["run"]["failed"]), ("partial", 1, 1))
        self.assertEqual(latest["indicators"]["processing_coverage"]["denominator"], 2)

    def test_incomplete_manifest_does_not_expose_previous_report(self):
        self.run_fixture()
        self.manifest.pop("finished_at")
        self.manifest["entries"][0]["status"] = "pending"
        self.save_manifest()
        latest = self.service.latest()
        self.assertFalse(latest["available"])
        self.assertEqual(latest["status"], "interrupted")
        self.assertEqual(latest["sessions"], [])
        self.assertIsNone(latest["indicators"])
        self.service._jobs["active"] = {"operation": "run", "status": "running", "output_dir": str(self.output)}
        self.assertEqual(self.service.latest()["status"], "running")

    def test_new_attempt_pointer_blocks_previous_generation_before_new_manifest(self):
        self.run_fixture()
        self.service._remember_latest({"output_dir": str(self.output), "created_at": "2099-01-01T00:00:00+00:00", "job_id": "new"})
        self.assertEqual(self.service.latest()["status"], "interrupted")

    def test_persisted_pointer_restores_a_custom_output_after_restart(self):
        self.run_fixture()
        custom = self.local / "another-output"
        self.output.rename(custom)
        self.service._remember_latest({"output_dir": str(custom), "created_at": self.manifest["started_at"], "job_id": "finished"})
        restarted = SessionAnalyticsService(root=Path.cwd(), local_root=self.local)
        latest = restarted.latest()
        self.assertTrue(latest["available"], latest)
        self.assertEqual(len(latest["sessions"]), 1)

    def test_path_traversal_symlink_and_mismatched_record_are_rejected(self):
        self.run_fixture()
        entry = self.manifest["entries"][0]
        original_name = entry["output_file"]
        entry["output_file"] = "../stolen.json"
        self.save_manifest()
        self.assertEqual(self.service.latest()["status"], "invalid")
        entry["output_file"] = original_name
        self.save_manifest()
        target = self.output / original_name
        original = target.read_text()
        record = json.loads(original)
        record["source"]["file_sha256"] = "0" * 64
        target.write_text(json.dumps(record))
        self.assertEqual(self.service.latest()["status"], "invalid")
        target.unlink()
        outside = self.local / "elsewhere.json"
        outside.write_text(original)
        target.symlink_to(outside)
        self.assertEqual(self.service.latest()["status"], "invalid")

    def test_stale_review_and_old_generation_snapshot_are_not_user_ratings(self):
        self.run_fixture()
        self.save_feedback("0" * 64)
        latest = self.service.latest()
        self.assertIsNone(latest["sessions"][0]["review"])
        self.assertEqual(latest["feedback"]["overall"]["reviewed_session_summaries"], 0)
        self.save_feedback()
        path = self.output / "reviewed-feedback.json"
        payload = json.loads(path.read_text())
        payload["analytics_run_started_at"] = "old"
        path.write_text(json.dumps(payload))
        self.assertIsNone(self.service.latest()["sessions"][0]["review"])

    def test_blank_slate_does_not_resurface_saved_private_analysis(self):
        self.run_fixture()
        self.service.library.save_settings({"start_blank": True})
        self.assertFalse(self.service.latest()["available"])

    def test_corrupt_json_returns_a_safe_unavailable_state(self):
        (self.output / "run-manifest.json").write_text("{broken")
        latest = self.service.latest()
        self.assertEqual(latest["status"], "invalid")
        self.assertEqual(latest["sessions"], [])
        self.assertNotIn(str(self.local), json.dumps(latest))

    def seed_reviewed_library(self):
        content = self.source.read_text()
        self.service.library.add([{"name": self.source.name, "content": content,
                                   "_review_source_folder": str(self.inputs)}])
        entry = self.manifest["entries"][0]
        review = {"summary_id": entry["summary_id"], "revision": entry["revision"],
                  "source_sha256": entry["input_sha256"], "will_use": True,
                  "happy_with_work": "positive", "worked_score": 4,
                  "reviewed_at": "2026-10-29T10:00:00+08:00"}
        sidecar = self.inputs / "batch-review-result.json"
        sidecar.write_text(json.dumps({"schema": "fbn-batch-review-1", "reviews": {self.source.name: review}}))
        self.service.library.save_settings({"default_folder": str(self.inputs)})
        AnalyticsState(self.service.library).mark_analytics_success(self.service.library.digest(), 1)
        return review, sidecar

    def test_config_and_results_share_freshness_read_and_results_cache_is_private(self):
        self.run_fixture()
        with patch.object(self.service.state, "status", wraps=self.service.state.status) as status, \
                patch.object(self.service.results, "_read_latest", wraps=self.service.results._read_latest) as read:
            self.service.config()
            first = self.service.latest()
            first["sessions"][0]["objective"] = "Changed by a caller"
            second = self.service.latest()
        self.assertEqual(status.call_count, 1)
        self.assertEqual(read.call_count, 1)
        self.assertEqual(second["sessions"][0]["objective"], "Create a weekly usage report")

    def test_concurrent_config_and_results_share_one_library_scan(self):
        self.run_fixture()
        with patch.object(self.service.state, "status", wraps=self.service.state.status) as status:
            with ThreadPoolExecutor(max_workers=2) as pool:
                config = pool.submit(self.service.config)
                latest = pool.submit(self.service.latest)
                self.assertEqual(config.result()["model"], "gpt-6-luna")
                self.assertEqual(latest.result()["indicators"]["sessions"], 1)
        self.assertEqual(status.call_count, 1)

    def test_same_size_output_edit_with_restored_mtime_invalidates_cache(self):
        self.run_fixture()
        first = self.service.latest()
        self.assertEqual(first["indicators"]["difficulty_mix"], {"routine": 0, "complex": 0, "unknown": 1})
        path = self.output / self.manifest["entries"][0]["output_file"]
        state = path.stat()
        raw = path.read_text()
        self.assertIn('"difficulty": "unknown"', raw)
        path.write_text(raw.replace('"difficulty": "unknown"', '"difficulty": "routine"'))
        os.utime(path, ns=(state.st_atime_ns, state.st_mtime_ns))
        second = self.service.latest()
        self.assertEqual(second["indicators"]["difficulty_mix"], {"routine": 1, "complex": 0, "unknown": 0})
        record = json.loads(path.read_text())
        record["classification"]["difficulty"] = ["bad"]
        path.write_text(json.dumps(record))
        self.assertEqual(self.service.latest()["indicators"]["difficulty_mix"], {"routine": 0, "complex": 0, "unknown": 1})

    def test_external_review_and_source_changes_invalidate_cached_freshness(self):
        self.run_fixture()
        review, sidecar = self.seed_reviewed_library()
        self.assertFalse(self.service.latest()["stale"])
        before = self.service.config()["library_digest"]
        state = sidecar.stat()
        review["worked_score"] = 5
        sidecar.write_text(json.dumps({"schema": "fbn-batch-review-1", "reviews": {self.source.name: review}}))
        os.utime(sidecar, ns=(state.st_atime_ns, state.st_mtime_ns))
        self.assertNotEqual(self.service.config()["library_digest"], before)
        self.assertTrue(self.service.latest()["stale"])
        AnalyticsState(self.service.library).mark_analytics_success(self.service.library.digest(), 1)
        self.assertFalse(self.service.latest()["stale"])
        self.source.write_text(self.source.read_text().replace("weekly", "daily "))
        self.assertTrue(self.service.latest()["stale"])
        self.assertEqual(self.service.config()["reviewed_feedback_count"], 0)

    def test_other_library_instance_changes_selection_and_blank_state(self):
        self.run_fixture()
        self.seed_reviewed_library()
        self.assertFalse(self.service.latest()["stale"])
        other = SessionLibrary(root=Path.cwd(), library_root=self.service.library.library_root)
        content = self.source.read_text()
        entry = self.manifest["entries"][0]
        other.set_availability([{"name": self.source.name, "content": content,
                                 "source_sha256": entry["input_sha256"]}], False)
        self.assertTrue(self.service.latest()["stale"])
        self.assertEqual(self.service.config()["library_count"], 0)
        other.save_settings({"start_blank": True})
        self.assertFalse(self.service.latest()["available"])

    def test_managed_summary_and_persisted_review_changes_invalidate_cache(self):
        self.run_fixture()
        review, _sidecar = self.seed_reviewed_library()
        self.assertFalse(self.service.latest()["stale"])
        before = self.service.config()["library_digest"]
        other = SessionLibrary(root=Path.cwd(), library_root=self.service.library.library_root)
        other.record_user_review(dict(review, worked_score=5, reviewed_at="2026-10-29T11:00:00+08:00"))
        self.assertNotEqual(self.service.config()["library_digest"], before)
        self.assertTrue(self.service.latest()["stale"])
        AnalyticsState(other).mark_analytics_success(other.digest(), 1)
        self.assertFalse(self.service.latest()["stale"])
        path = other.sessions_root / other.list()["session_summary_files"][0]["id"]
        state = path.stat()
        path.write_text(path.read_text().replace("weekly", "daily "))
        os.utime(path, ns=(state.st_atime_ns, state.st_mtime_ns))
        self.assertTrue(self.service.latest()["stale"])

    def test_cached_results_do_not_hide_new_run_or_corrupt_artifacts(self):
        self.run_fixture()
        self.save_feedback()
        self.assertTrue(self.service.latest()["available"])
        self.manifest.pop("finished_at")
        self.save_manifest()
        self.assertEqual(self.service.latest()["status"], "interrupted")
        self.run_fixture()
        self.assertTrue(self.service.latest()["available"])
        path = self.output / self.manifest["entries"][0]["output_file"]
        path.write_text("{broken")
        self.assertEqual(self.service.latest()["status"], "invalid")

    def test_results_retry_if_output_changes_during_projection(self):
        self.run_fixture()
        path = self.output / self.manifest["entries"][0]["output_file"]
        read = self.service.results._read_latest
        calls = []
        def change_once():
            value = read()
            calls.append(True)
            if len(calls) == 1:
                record = json.loads(path.read_text())
                record["classification"]["difficulty"] = "routine"
                path.write_text(json.dumps(record))
            return value
        with patch.object(self.service.results, "_read_latest", side_effect=change_once):
            result = self.service.latest()
        self.assertEqual(len(calls), 2)
        self.assertEqual(result["indicators"]["difficulty_mix"]["routine"], 1)


if __name__ == "__main__":
    unittest.main()
