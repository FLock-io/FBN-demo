from fbn.session_analysis.run_state import AnalyticsState
import json
import hashlib
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from fbn.session_analysis.library import SessionLibrary


def summary(schema="fbn-session-summary-1", summary_id="one"):
    return json.dumps({"schema": schema, "summary_id": summary_id, "revision": 1}, ensure_ascii=False)


class SessionLibraryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.library = SessionLibrary(root=Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def reviewed_source(self, identity="reviewed"):
        folder = Path(self.tmp.name) / "review-source"
        folder.mkdir(exist_ok=True)
        document = {"schema": "fbn-session-summary-1", "summary_id": identity, "revision": 2,
                    "capture": {"state": "final"}, "configuration": {"segments": [
                        {"configuration": {"model": "model-a", "effort": "medium"}},
                        {"configuration": {"model": "model-b", "effort": "high"}},
                        {"configuration": {"model": "model-a", "effort": "medium"}}]}}
        content = json.dumps(document)
        path = folder / "session-reviewed.json"
        path.write_text(content)
        item = {"name": path.name, "content": content,
                "source_sha256": hashlib.sha256(content.encode()).hexdigest(),
                "_review_source_folder": str(folder)}
        review = {"source_sha256": item["source_sha256"], "summary_id": identity, "revision": 2,
                  "will_use": True, "happy_with_work": "positive", "worked_score": 4,
                  "reviewed_at": "2026-10-29T01:00:00+00:00"}
        sidecar = folder / "batch-review-result.json"
        sidecar.write_text(json.dumps({"schema": "fbn-batch-review-1", "reviews": {path.name: review}}))
        return path, item, review, sidecar

    def test_review_feedback_is_exact_matched_frozen_and_refreshed_without_editing_sources(self):
        source, item, review, sidecar = self.reviewed_source()
        original_source, original_review = source.read_bytes(), sidecar.read_bytes()
        self.library.set_availability([item], True)
        restarted = SessionLibrary(root=Path(self.tmp.name))
        feedback = restarted.reviewed_feedback()
        self.assertEqual(feedback["reviewed_count"], 1)
        self.assertEqual(feedback["reviews"][0]["worked_score"], 4)
        self.assertEqual(feedback["inputs"][0]["configurations"], [
            {"model": "model-a", "reasoning_effort": "medium"},
            {"model": "model-b", "reasoning_effort": "high"}])
        digest = restarted.digest()
        frozen = restarted.snapshot(Path(self.tmp.name) / "feedback-snapshot")
        frozen_feedback = json.loads((frozen / "reviewed-feedback.json").read_text())
        self.assertEqual(frozen_feedback, feedback)
        self.assertEqual(source.read_bytes(), original_source)
        self.assertEqual(sidecar.read_bytes(), original_review)
        review.update(worked_score=2, reviewed_at="2026-10-29T02:00:00+00:00")
        sidecar.write_text(json.dumps({"schema": "fbn-batch-review-1", "reviews": {source.name: review}}))
        self.assertEqual(restarted.reviewed_feedback()["reviews"][0]["worked_score"], 2)
        self.assertNotEqual(restarted.digest(), digest)
        self.assertEqual(json.loads((frozen / "reviewed-feedback.json").read_text())["reviews"][0]["worked_score"], 4)

    def test_legacy_selected_summaries_recover_feedback_only_from_explicit_default(self):
        source, item, review, sidecar = self.reviewed_source()
        self.library.add([{key: item[key] for key in ("name", "content")}])
        self.assertEqual(self.library.reviewed_feedback()["reviewed_count"], 0)
        self.library.save_settings({"default_folder": str(source.parent)})
        self.assertEqual(AnalyticsState(self.library).status()["reviewed_feedback_count"], 1)
        self.library.save_settings({"default_folder": ""})
        self.assertEqual(AnalyticsState(self.library).status()["reviewed_feedback_count"], 1)
        review["source_sha256"] = "0" * 64
        sidecar.write_text(json.dumps({"schema": "fbn-batch-review-1", "reviews": {source.name: review}}))
        feedback = self.library.reviewed_feedback()
        self.assertEqual(feedback["reviewed_count"], 0)
        self.assertEqual(feedback["stale_or_mismatched_count"], 1)
        review["source_sha256"] = item["source_sha256"]
        sidecar.write_text(json.dumps({"schema": "fbn-batch-review-1", "reviews": {source.name: review}}))
        source.write_text(item["content"] + " ")
        self.assertEqual(self.library.reviewed_feedback()["stale_or_mismatched_count"], 1)

    def test_disabled_feedback_not_in_snapshot_and_reset_clears_private_source_registry(self):
        source, item, review, sidecar = self.reviewed_source()
        self.library.set_availability([item], True)
        self.assertTrue(self.library.review_sources_path.exists())
        self.library.set_availability([item], False)
        feedback = self.library.reviewed_feedback()
        self.assertEqual((feedback["summary_count"], feedback["reviewed_count"]), (0, 0))
        self.library.reset()
        self.assertFalse(self.library.review_sources_path.exists())
        self.assertTrue(source.exists())
        self.assertTrue(sidecar.exists())

    def test_browser_reviews_persist_separately_and_latest_exact_review_wins(self):
        source, item, review, sidecar = self.reviewed_source()
        raw = source.read_bytes()
        browser_review = {**review, "worked_score": 2, "reviewed_at": "2026-10-29T02:00:00+00:00"}
        self.library.set_availability([item], True, reviews=[browser_review])
        self.assertEqual(self.library.reviewed_feedback()["reviews"][0]["worked_score"], 2)
        restarted = SessionLibrary(root=Path(self.tmp.name))
        self.assertEqual(restarted.reviewed_feedback()["reviewed_count"], 1)
        review.update(worked_score=5, reviewed_at="2026-10-29T03:00:00+00:00")
        sidecar.write_text(json.dumps({"schema": "fbn-batch-review-1", "reviews": {source.name: review}}))
        self.assertEqual(restarted.reviewed_feedback()["reviews"][0]["worked_score"], 5)
        revised = {**browser_review, "worked_score": 1, "reviewed_at": "2026-10-29T04:00:00+00:00"}
        self.assertTrue(restarted.record_user_review(revised)["saved"])
        self.assertEqual(restarted.reviewed_feedback()["reviews"][0]["worked_score"], 1)
        self.assertEqual(source.read_bytes(), raw)
        restarted.set_availability([item], False)
        self.assertEqual(restarted.reviewed_feedback()["reviews"], [])
        with self.assertRaisesRegex(ValueError, "available for analytics"):
            restarted.record_user_review(revised)
        restarted.reset()
        self.assertFalse(restarted.user_reviews_path.exists())

    def test_invalid_browser_review_rejected_without_selecting_or_altering_summary(self):
        source, item, review, sidecar = self.reviewed_source()
        invalid = {**review, "worked_score": 10}
        with self.assertRaisesRegex(ValueError, "1 to 5"):
            self.library.set_availability([item], True, reviews=[invalid])
        self.assertEqual(self.library.list()["session_summary_count"], 0)
        self.assertFalse(self.library.user_reviews_path.exists())
        self.library.set_availability([item], True)
        with self.assertRaisesRegex(ValueError, "match"):
            self.library.record_user_review({**review, "revision": 3})

    def test_adds_session_and_task_summaries_and_is_idempotent(self):
        first = self.library.add([{"name": "one.json", "content": summary()}])
        self.assertEqual(first["count"], 1)
        self.assertEqual(first["analytics_count"], 1)
        stored = first["added"][0]["id"]
        self.assertTrue(stored.startswith("session-"))
        self.assertEqual(first["added"][0]["original_name"], "one.json")
        again = self.library.add([{"name": "one.json", "content": summary()}])
        self.assertEqual(again["count"], 1)
        self.assertEqual(again["added"], [])
        self.assertEqual([item["id"] for item in again["duplicates"]], [stored])
        task = self.library.add([{"name": "task.json", "content": summary("fbn-task-summary-1", "task") }])
        self.assertEqual(task["count"], 2)
        self.assertEqual(task["analytics_count"], 1)

    def test_conflicts_get_distinct_names_and_remove_only_library_copy(self):
        first = self.library.add([{"name": "same.json", "content": summary(summary_id="one")}])
        second = self.library.add([{"name": "same.json", "content": summary(summary_id="two")}])
        self.assertEqual(second["count"], 2)
        self.assertNotEqual(first["added"][0]["id"], second["added"][0]["id"])
        result = self.library.remove(first["added"][0]["id"])
        self.assertEqual(result["count"], 1)
        with self.assertRaises(ValueError):
            self.library.remove("../same.json")

    def test_rejects_invalid_or_oversized_upload_without_writing(self):
        with self.assertRaises(ValueError):
            self.library.add([{"name": "../secret.json", "content": summary()}])
        with self.assertRaises(ValueError):
            self.library.add([{"name": "bad.json", "content": "not json"}])
        with self.assertRaises(ValueError):
            self.library.add([{"name": "bad.json", "content": json.dumps({"schema": "unknown"})}])
        self.assertEqual(self.library.list()["count"], 0)

    def test_analytics_digest_ignores_task_only_files_and_persists_after_restart(self):
        self.library.add([{"name": "session.json", "content": summary()}])
        self.assertTrue(AnalyticsState(self.library).status()["library_stale"])
        digest = self.library.digest()
        self.assertTrue(AnalyticsState(self.library).mark_analytics_success(digest, 1, "job-one"))
        fresh = SessionLibrary(root=Path(self.tmp.name))
        self.assertFalse(AnalyticsState(fresh).status()["library_stale"])
        self.assertTrue(AnalyticsState(fresh).begin_analytics_attempt(digest, 1, "job-two"))
        self.assertTrue(AnalyticsState(fresh).status()["library_stale"])
        self.assertTrue(AnalyticsState(fresh).finish_analytics_attempt(digest, 1, "job-two", "partial") is False)
        self.assertTrue(AnalyticsState(fresh).status()["library_stale"])
        self.assertTrue(AnalyticsState(fresh).finish_analytics_attempt(digest, 1, "job-three", "completed"))
        self.assertFalse(AnalyticsState(fresh).status()["library_stale"])
        fresh.add([{"name": "task.json", "content": summary("fbn-task-summary-1", "task") }])
        self.assertFalse(AnalyticsState(fresh).status()["library_stale"])
        fresh.add([{"name": "second.json", "content": summary("fbn-session-summary-1", "two")}])
        self.assertTrue(AnalyticsState(fresh).status()["library_stale"])

    def test_removal_is_blocked_for_active_snapshot_then_clears_retained_copy(self):
        added = self.library.add([{"name": "active.json", "content": summary()}])["added"][0]
        snapshot = self.library.snapshot(self.library.library_root / ".analytics-snapshots" / "job-one")
        with self.assertRaisesRegex(ValueError, "Analytics is using this summary"):
            self.library.remove(added["id"])
        self.library.release_snapshot(snapshot)
        result = self.library.remove(added["id"])
        self.assertEqual(result["session_summary_count"], 0)
        self.assertFalse((snapshot / added["id"]).exists())

    def test_availability_persists_exact_content_and_feeds_analytics_snapshot(self):
        from fbn.session_analysis.service import SessionAnalyticsService
        content = summary()
        file = {"name": "selected.json", "content": content,
                "source_sha256": hashlib.sha256(content.encode()).hexdigest()}
        self.assertEqual(self.library.availability([file])["available_count"], 0)
        self.library.set_availability([file], True)
        self.library.set_availability([file], True)
        restarted = SessionLibrary(root=Path(self.tmp.name))
        self.assertEqual(restarted.list()["session_summary_count"], 1)
        self.assertEqual(restarted.availability([file])["available_count"], 1)
        service = SessionAnalyticsService(root=Path(self.tmp.name), local_root=Path(self.tmp.name), library=restarted)
        self.assertEqual(service.config()["library_count"], 1)
        snapshot = restarted.snapshot(Path(self.tmp.name) / "frozen")
        self.assertEqual([p.read_bytes() for p in snapshot.glob("session-*.json")], [content.encode()])
        with self.assertRaisesRegex(ValueError, "Analytics is using"):
            restarted.set_availability([file], False)
        restarted.release_snapshot(snapshot)
        restarted.set_availability([file], False)
        self.assertEqual(service.config()["library_count"], 0)
        self.assertEqual(restarted.availability([file])["available_count"], 0)

    def test_availability_skips_tasks_and_pending_sessions_and_rejects_stale_hash(self):
        def item(name, data):
            content = json.dumps(data)
            return {"name": name, "content": content, "source_sha256": hashlib.sha256(content.encode()).hexdigest()}
        files = [item("ready.json", {"schema": "fbn-session-summary-1", "capture": {"state": "final"}}),
                 item("pending.json", {"schema": "fbn-session-summary-1", "capture": {"state": "pending"}}),
                 item("task.json", {"schema": "fbn-task-summary-1"})]
        state = self.library.set_availability(files, True)
        self.assertEqual((state["total_count"], state["eligible_count"], state["available_count"]), (3, 1, 1))
        self.assertEqual(self.library.list()["count"], 1)
        changed = {**files[0], "content": files[0]["content"] + " "}
        with self.assertRaisesRegex(ValueError, "changed"):
            self.library.set_availability([changed], False)
        self.assertEqual(self.library.list()["count"], 1)
        # Older uploads cannot bypass the same eligibility used by counts and snapshots.
        self.library.add([files[1]])
        self.assertEqual(self.library.list()["session_summary_count"], 1)
        snapshot = self.library.snapshot(Path(self.tmp.name) / "eligible-only")
        self.assertEqual(len(list(snapshot.glob("session-*.json"))), 1)

    def test_disabled_hashes_preserve_copies_across_restart_and_reset_clears_state(self):
        content = summary()
        file = {"name": "one.json", "content": content,
                "source_sha256": hashlib.sha256(content.encode()).hexdigest()}
        self.library.set_availability([file], True)
        stored = self.library.list()["sessions"][0]
        source = self.library.path() / stored["id"]
        before_digest = self.library.digest()
        self.library.set_availability([file], False)
        self.assertEqual(source.read_bytes(), content.encode())
        restarted = SessionLibrary(root=Path(self.tmp.name))
        self.assertEqual(restarted.list()["count"], 1)
        self.assertEqual(restarted.list()["session_summary_count"], 0)
        self.assertFalse(restarted.list()["sessions"][0]["analytics_available"])
        self.assertNotEqual(before_digest, restarted.digest())
        snapshot = restarted.snapshot(Path(self.tmp.name) / "disabled-snapshot")
        self.assertEqual(list(snapshot.glob("session-*.json")), [])
        restarted.release_snapshot(snapshot)
        restarted.set_availability([file], True)
        self.assertEqual(restarted.availability([file])["available_count"], 1)
        restarted.set_availability([file], False)
        restarted.remove(stored["id"])
        restarted.add([file])
        self.assertEqual(restarted.list()["session_summary_count"], 1)
        restarted.set_availability([file], False)
        restarted.reset()
        self.assertFalse(restarted.availability_path.exists())
        restarted.add([file])
        self.assertEqual(restarted.list()["session_summary_count"], 1)

    def test_availability_rolls_back_all_copies_if_index_write_fails(self):
        content = summary()
        files = [{"name": "one.json", "content": content,
                  "source_sha256": hashlib.sha256(content.encode()).hexdigest()}]
        write = self.library._write
        failed = []
        def fail_index_once(path, raw):
            if path == self.library.index_path and not failed:
                failed.append(True)
                raise OSError("simulated index write failure")
            return write(path, raw)
        with patch.object(self.library, "_write", side_effect=fail_index_once):
            with self.assertRaisesRegex(OSError, "simulated"):
                self.library.set_availability(files, True)
        self.assertEqual(self.library.list()["session_summary_count"], 0)
        self.assertEqual(list(self.library.sessions_root.glob("*.json")), [])

    def test_settings_persist_validate_folder_and_support_blank_start(self):
        self.assertEqual(self.library.settings(), {"default_folder": "", "start_blank": False})
        source = Path(self.tmp.name) / "source"
        source.mkdir()
        saved = self.library.save_settings({"default_folder": str(source.resolve())})
        self.assertEqual(saved, {"default_folder": str(source.resolve()), "start_blank": False})
        self.library.save_settings({"start_blank": True})
        restarted = SessionLibrary(root=Path(self.tmp.name))
        self.assertTrue(restarted.settings()["start_blank"])
        self.assertEqual(restarted.save_settings({"start_blank": False})["default_folder"], str(source.resolve()))
        for invalid in ("missing-folder", str(source / "missing"), None):
            with self.assertRaises(ValueError):
                self.library.save_settings({"default_folder": invalid})
        self.assertEqual(self.library.settings()["default_folder"], str(source.resolve()))

    def test_reset_clears_only_managed_data_preserves_sources_and_default(self):
        source = Path(self.tmp.name) / "source"
        source.mkdir()
        original = source / "original.json"
        original.write_text(summary())
        original_review = source / "batch-review-result.json"
        original_review.write_text('{"schema":"fbn-batch-review-1","reviews":{}}')
        self.library.save_settings({"default_folder": str(source.resolve())})
        added = self.library.add([{"name": original.name, "content": original.read_text()}])
        snapshot = self.library.snapshot(self.library.library_root / ".analytics-snapshots" / "job-reset")
        with self.assertRaisesRegex(ValueError, "Analytics is using"):
            self.library.reset()
        self.assertEqual(self.library.list()["count"], 1)
        self.library.release_snapshot(snapshot)
        AnalyticsState(self.library).mark_analytics_success(self.library.digest(), 1, "job-reset")
        (self.library.sessions_root / "batch-review-result.json").write_text(original_review.read_text())
        result = self.library.reset()
        self.assertEqual(result["removed"], 1)
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["default_folder"], str(source.resolve()))
        self.assertTrue(result["start_blank"])
        self.assertTrue(original.exists())
        self.assertTrue(original_review.exists())
        self.assertFalse(snapshot.exists())
        self.assertFalse(self.library.index_path.exists())
        self.assertFalse(self.library.analytics_state_path.exists())
        self.assertFalse((self.library.sessions_root / "batch-review-result.json").exists())
        self.assertFalse(AnalyticsState(self.library).status()["library_stale"])

    def test_reset_rejects_symlinked_sessions_directory(self):
        source = Path(self.tmp.name) / "outside"
        source.mkdir()
        original = source / "original.json"
        original.write_text(summary())
        self.library.sessions_root.rmdir()
        self.library.sessions_root.symlink_to(source, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "unsafe symlink"):
            self.library.reset()
        self.assertTrue(original.exists())


if __name__ == "__main__":
    unittest.main()
