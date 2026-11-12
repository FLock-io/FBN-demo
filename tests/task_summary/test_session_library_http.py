import json
import hashlib
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from fbn.dashboard.captured_tasks import Engine
from fbn.app.server import make_server
from fbn.session_analysis.service import SessionAnalyticsService
from fbn.session_analysis.library import SessionLibrary


class SessionLibraryHTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.library = SessionLibrary(root=root)
        self.analytics = SessionAnalyticsService(root=Path.cwd(), local_root=root / "data/local", library=self.library)
        self.server = make_server(Engine(root / "engine", root / "none", root / "helper"), port=0,
                                  library=self.library, analytics=self.analytics)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:%s" % self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.tmp.cleanup()

    def request(self, path, body=None, method="GET", headers=None):
        data = None if body is None else json.dumps(body).encode()
        request = Request(self.url + path, data=data, method=method,
                          headers={**({"Content-Type": "application/json"} if data else {}), **(headers or {})})
        with urlopen(request) as response:
            return response.status, json.loads(response.read())

    def test_upload_list_and_remove(self):
        content = json.dumps({"schema": "fbn-session-summary-1", "summary_id": "http-one", "revision": 1})
        code, added = self.request("/api/task-library/upload", {"name": "http-one.json", "content": content}, "POST")
        self.assertEqual(code, 200)
        self.assertEqual(added["count"], 1)
        identifier = added["added"][0]["id"]
        code, listed = self.request("/api/task-library/sessions")
        self.assertEqual(code, 200)
        self.assertEqual(listed["sessions"][0]["id"], identifier)
        code, removed = self.request("/api/task-library/remove", {"id": identifier}, "POST")
        self.assertEqual(code, 200)
        self.assertEqual(removed["count"], 0)

    def test_alias_and_traversal_rejection(self):
        code, config = self.request("/api/task-summary-library/config")
        self.assertEqual(code, 200)
        self.assertTrue(config["folder"].endswith("task-summary-library/sessions"))
        with self.assertRaises(Exception):
            self.request("/api/task-library/remove", {"id": "../outside.json"}, "POST")

    def test_folder_availability_preserves_source_bytes_and_reviews(self):
        source = Path(self.tmp.name) / "reviewed-source"
        source.mkdir()
        original = source / "session-one.json"
        raw = b'{\r\n  "schema":"fbn-session-summary-1", "summary_id":"one", "capture":{"state":"final"}\r\n}\r\n'
        original.write_bytes(raw)
        task = source / "task-one.json"
        task.write_text(json.dumps({"schema": "fbn-task-summary-1"}))
        review = source / "batch-review-result.json"
        review_raw = b'{"schema":"fbn-batch-review-1","reviews":{"session-one.json":{"will_use":true}}}'
        review.write_bytes(review_raw)
        token = self.request("/api/batch-review/config")[1]["token"]
        headers = {"X-Review-Token": token}
        opened = self.request("/api/batch-review/open-folder", {"folder": str(source)}, "POST", headers)[1]
        body = {"batch_id": opened["batch_id"]}
        state = self.request("/api/task-library/availability/status", body, "POST", headers)[1]
        self.assertEqual((state["total_count"], state["eligible_count"], state["available_count"]), (2, 1, 0))
        hashes = {item["filename"]: item["sha256"] for item in state["files"]}
        change = {**body, "filenames": opened["files"], "enabled": True, "source_sha256": hashes}
        state = self.request("/api/task-library/availability", change, "POST", headers)[1]
        self.assertEqual(state["available_count"], 1)
        self.assertEqual(state["global_available_count"], 1)
        stored = self.library.list()["sessions"][0]
        self.assertEqual((self.library.path() / stored["id"]).read_bytes(), raw)
        self.assertEqual(self.request("/api/task-analytics/config")[1]["library_count"], 1)
        change["enabled"] = False
        self.assertEqual(self.request("/api/task-library/availability", change, "POST", headers)[1]["available_count"], 0)
        self.assertEqual(original.read_bytes(), raw)
        self.assertEqual(review.read_bytes(), review_raw)
        with self.assertRaises(Exception):
            self.request("/api/task-library/availability", change, "POST")
        original.write_bytes(raw + b" ")
        change["enabled"] = True
        with self.assertRaises(Exception):
            self.request("/api/task-library/availability", change, "POST", headers)
        self.assertEqual(self.library.list()["session_summary_count"], 0)
        original.unlink()
        with self.assertRaises(Exception):
            self.request("/api/task-library/availability/status", body, "POST", headers)
        outside = Path(self.tmp.name) / "outside.json"
        outside.write_bytes(raw)
        original.symlink_to(outside)
        with self.assertRaises(Exception):
            self.request("/api/task-library/availability", change, "POST", headers)
        self.assertEqual(self.library.list()["session_summary_count"], 0)
        self.assertEqual(outside.read_bytes(), raw)

    def test_deselect_from_managed_folder_preserves_source_and_can_reselect(self):
        content = json.dumps({"schema": "fbn-session-summary-1", "summary_id": "managed", "capture": {"state": "final"}})
        stored = self.library.add([{"name": "managed.json", "content": content}])["added"][0]
        path = self.library.path() / stored["id"]
        review = self.library.path() / "batch-review-result.json"
        review_raw = b'{"schema":"fbn-batch-review-1","reviews":{}}'
        review.write_bytes(review_raw)
        headers = {"X-Review-Token": self.request("/api/batch-review/config")[1]["token"]}
        opened = self.request("/api/batch-review/open-folder", {"folder": str(self.library.path())}, "POST", headers)[1]
        body = {"batch_id": opened["batch_id"], "filenames": [stored["id"]],
                "source_sha256": {stored["id"]: stored["sha256"]}, "enabled": False}
        state = self.request("/api/task-library/availability", body, "POST", headers)[1]
        self.assertEqual(state["available_count"], 0)
        self.assertEqual(path.read_bytes(), content.encode())
        self.assertEqual(review.read_bytes(), review_raw)
        self.assertEqual(self.request("/api/task-analytics/config")[1]["library_count"], 0)
        state = self.request("/api/task-library/availability/status", {"batch_id": opened["batch_id"]}, "POST", headers)[1]
        self.assertEqual(state["total_count"], 1)
        self.assertEqual(state["available_count"], 0)
        body["enabled"] = True
        self.assertEqual(self.request("/api/task-library/availability", body, "POST", headers)[1]["available_count"], 1)
        self.assertEqual(path.read_bytes(), content.encode())
        self.assertEqual(review.read_bytes(), review_raw)

    def test_single_file_availability_requires_content_fingerprint(self):
        content = json.dumps({"schema": "fbn-session-summary-1", "capture": {"state": "final"}})
        files = [{"name": "single.json", "content": content,
                  "source_sha256": hashlib.sha256(content.encode()).hexdigest()}]
        body = {"files": files, "enabled": True}
        self.assertEqual(self.request("/api/task-library/availability", body, "POST")[1]["available_count"], 1)
        self.assertEqual(self.request("/api/task-library/availability/status", {"files": files}, "POST")[1]["available_count"], 1)
        body["enabled"] = False
        self.assertEqual(self.request("/api/task-library/availability", body, "POST")[1]["available_count"], 0)
        files[0]["source_sha256"] = "stale"
        with self.assertRaises(Exception):
            self.request("/api/task-library/availability", body, "POST")

    def test_folder_selection_registers_matching_reviews_and_config_reports_feedback(self):
        folder = Path(self.tmp.name) / "user-reviewed-folder"
        folder.mkdir()
        source = folder / "session-one.json"
        content = json.dumps({"schema": "fbn-session-summary-1", "summary_id": "one", "revision": 1,
                              "capture": {"state": "final"}})
        source.write_text(content)
        digest = hashlib.sha256(content.encode()).hexdigest()
        sidecar = folder / "batch-review-result.json"
        sidecar.write_text(json.dumps({"schema": "fbn-batch-review-1", "reviews": {source.name: {
            "summary_id": "one", "revision": 1, "source_sha256": digest, "will_use": True,
            "happy_with_work": "neutral", "worked_score": 3, "reviewed_at": "2026-10-29T01:00:00+00:00"}}}))
        original_review = sidecar.read_bytes()
        headers = {"X-Review-Token": self.request("/api/batch-review/config")[1]["token"]}
        batch = self.request("/api/batch-review/open-folder", {"folder": str(folder)}, "POST", headers)[1]
        self.request("/api/task-library/availability", {"batch_id": batch["batch_id"], "filenames": [source.name],
                     "source_sha256": {source.name: digest}, "enabled": True}, "POST", headers)
        config = self.request("/api/task-analytics/config")[1]
        self.assertEqual(config["reviewed_feedback_count"], 1)
        self.assertEqual(config["reviewed_feedback_missing_count"], 0)
        self.assertEqual(config["tool_excerpts"], 0)
        restarted = SessionLibrary(root=Path(self.tmp.name))
        self.assertEqual(restarted.reviewed_feedback()["reviews"][0]["worked_score"], 3)
        self.assertEqual(sidecar.read_bytes(), original_review)
        self.assertEqual(source.read_text(), content)

    def test_nested_folder_selects_duplicate_filenames_independently(self):
        root = Path(self.tmp.name) / "nested-summaries"
        first_name = "codex/session.json"
        selected_name = "other tool/second run/session.json"
        for name, summary_id in [(first_name, "first"), (selected_name, "second")]:
            source = root / name
            source.parent.mkdir(parents=True)
            source.write_text(json.dumps({"schema": "fbn-session-summary-1", "summary_id": summary_id,
                                          "revision": 1, "capture": {"state": "final"}}))

        headers = {"X-Review-Token": self.request("/api/batch-review/config")[1]["token"]}
        opened = self.request("/api/batch-review/open-folder", {"folder": str(root)}, "POST", headers)[1]
        self.assertEqual(opened["files"], [first_name, selected_name])
        batch_id = opened["batch_id"]
        document_path = "/api/batch-review/document/" + quote(selected_name, safe="") + "?batch_id=" + batch_id
        loaded = self.request(document_path)[1]
        self.assertEqual(loaded["document"]["summary_id"], "second")
        status = self.request("/api/task-library/availability/status", {"batch_id": batch_id}, "POST", headers)[1]
        self.assertEqual([item["filename"] for item in status["files"]], [first_name, selected_name])
        self.assertEqual(status["files"][1]["sha256"], loaded["sha256"])

        available = self.request("/api/task-library/availability", {
            "batch_id": batch_id, "enabled": True, "filenames": [selected_name],
            "source_sha256": {selected_name: loaded["sha256"]},
        }, "POST", headers)[1]
        self.assertEqual({item["filename"]: item["available"] for item in available["files"]},
                         {first_name: False, selected_name: True})
        self.request("/api/batch-review/review", {
            "batch_id": batch_id, "file": selected_name, "source_sha256": loaded["sha256"],
            "will_use": True, "happy_with_work": "positive", "worked_score": 5,
        }, "POST", headers)
        saved = SessionLibrary(root=Path(self.tmp.name)).reviewed_feedback()["reviews"]
        self.assertEqual([(entry["summary_id"], entry["worked_score"]) for entry in saved], [("second", 5)])
        sidecar = (root / selected_name).with_name("batch-review-result.json")
        self.assertEqual(list(json.loads(sidecar.read_text())["reviews"]), ["session.json"])
        self.assertFalse((root / first_name).with_name("batch-review-result.json").exists())

    def test_upload_cannot_supply_arbitrary_review_source_locations(self):
        content = json.dumps({"schema": "fbn-session-summary-1", "summary_id": "raw", "revision": 1})
        self.request("/api/task-library/availability", {"enabled": True, "files": [{
            "name": "session-raw.json", "content": content,
            "source_sha256": hashlib.sha256(content.encode()).hexdigest(),
            "_review_source_folder": "/untrusted/arbitrary/path"}]}, "POST")
        self.assertEqual(self.library._review_sources(), {})

    def test_single_file_review_capture_and_update_routes(self):
        content = json.dumps({"schema": "fbn-session-summary-1", "summary_id": "browser", "revision": 1})
        digest = hashlib.sha256(content.encode()).hexdigest()
        review = {"source_sha256": digest, "summary_id": "browser", "revision": 1,
                  "will_use": False, "happy_with_work": "negative", "worked_score": 2,
                  "reviewed_at": "2026-10-29T01:00:00+00:00"}
        body = {"files": [{"name": "session-browser.json", "content": content, "source_sha256": digest}],
                "enabled": True, "reviews": [review]}
        self.assertEqual(self.request("/api/task-library/availability", body, "POST")[1]["available_count"], 1)
        self.assertEqual(self.library.reviewed_feedback()["reviews"][0]["worked_score"], 2)
        review.update(will_use=True, happy_with_work="positive", worked_score=5,
                      reviewed_at="2026-10-29T02:00:00+00:00")
        self.assertTrue(self.request("/api/task-library/review", review, "POST")[1]["saved"])
        self.assertEqual(self.library.reviewed_feedback()["reviews"][0]["worked_score"], 5)
        with self.assertRaises(Exception):
            self.request("/api/task-library/review", {**review, "source_sha256": "a" * 64}, "POST")

    def test_settings_and_reset_routes_preserve_source_folder(self):
        source = Path(self.tmp.name) / "source"
        source.mkdir()
        original = source / "one.json"
        original.write_text(json.dumps({"schema": "fbn-session-summary-1"}))
        code, settings = self.request("/api/task-library/settings", {"default_folder": str(source.resolve())}, "POST")
        self.assertEqual(code, 200)
        self.assertEqual(settings["default_folder"], str(source.resolve()))
        self.request("/api/task-library/upload", {"name": original.name, "content": original.read_text()}, "POST")
        config = self.request("/api/task-library/config")[1]
        self.assertEqual(config["default_folder"], str(source.resolve()))
        code, reset = self.request("/api/task-library/reset", {}, "POST")
        self.assertEqual(code, 200)
        self.assertEqual(reset["count"], 0)
        self.assertTrue(reset["start_blank"])
        self.assertEqual(reset["default_folder"], str(source.resolve()))
        self.assertTrue(original.exists())
        self.assertTrue(self.request("/api/task-library/settings")[1]["start_blank"])

    def test_reset_immediately_releases_private_analytics_cache(self):
        self.analytics.results._latest_cache = (("saved",), {"sessions": [{"quote": "private saved conversation"}]})
        self.analytics.results._library_cache = (("saved",), {}, {"sessions": []})
        self.assertEqual(self.request("/api/task-library/reset", {}, "POST")[0], 200)
        self.assertIsNone(self.analytics.results._latest_cache)
        self.assertIsNone(self.analytics.results._library_cache)
        latest = self.request("/api/task-analytics/latest")[1]
        self.assertFalse(latest["available"])
        self.assertEqual(latest["sessions"], [])

    def test_blank_start_setting_immediately_releases_private_analytics_cache(self):
        self.analytics.results._latest_cache = (("saved",), {"sessions": [{"quote": "private saved conversation"}]})
        self.analytics.results._library_cache = (("saved",), {}, {"sessions": []})
        settings = self.request("/api/task-library/settings", {"start_blank": True}, "POST")[1]
        self.assertTrue(settings["start_blank"])
        self.assertIsNone(self.analytics.results._latest_cache)
        self.assertIsNone(self.analytics.results._library_cache)
        self.assertFalse(self.request("/api/task-analytics/latest")[1]["available"])

    def test_rejected_reset_does_not_discard_current_cache(self):
        cached = (("saved",), {"sessions": [{"quote": "private saved conversation"}]})
        self.analytics.results._latest_cache = cached
        self.library.active_snapshots.add(Path(self.tmp.name) / "active-input")
        with self.assertRaises(Exception):
            self.request("/api/task-library/reset", {}, "POST")
        self.assertIs(self.analytics.results._latest_cache, cached)


if __name__ == "__main__":
    unittest.main()
