import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.request import Request, urlopen

from fbn.dashboard.captured_tasks import Engine
from fbn.app.server import make_server
from fbn.session_analysis.service import SessionAnalyticsService


class SessionAnalyticsHTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        workspace = root / "data" / "local"
        input_dir = workspace / "summaries"
        input_dir.mkdir(parents=True)
        source = Path("data/fixtures/session-fictional.json")
        (input_dir / "session-fictional.json").write_bytes(source.read_bytes())
        self.input_dir, self.output_dir = input_dir, workspace / "analytics"
        analytics = SessionAnalyticsService(root=Path.cwd(), local_root=workspace)
        engine = Engine(root / "engine", root / "none", root / "helper")
        self.server = make_server(engine, port=0, analytics=analytics)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = "http://127.0.0.1:%s" % self.server.server_port

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.tmp.cleanup()

    def request(self, path, body=None, method="GET"):
        data = None if body is None else json.dumps(body).encode()
        request = Request(self.url + path, data=data, method=method,
                          headers={"Content-Type": "application/json"} if data else {})
        with urlopen(request) as response:
            return response.status, json.loads(response.read())

    def test_clear_endpoint_resets_saved_analytics(self):
        code, result = self.request("/api/task-analytics/clear", {}, method="POST")
        self.assertEqual(code, 200)
        self.assertEqual(result["status"], "completed")
        _, latest = self.request("/api/task-analytics/latest")
        self.assertFalse(latest["available"])

    def test_task_analytics_config_prepare_and_status(self):
        code, config = self.request("/api/task-analytics/config")
        self.assertEqual(code, 200)
        self.assertEqual(config["provider"], "codex")
        self.assertEqual((config["model"], config["reasoning"]), ("gpt-6-luna", "medium"))
        code, latest = self.request("/api/task-analytics/latest")
        self.assertEqual(code, 200)
        self.assertFalse(latest["available"])
        self.assertEqual(latest["status"], "missing")
        code, job = self.request("/api/task-analytics/prepare", {
            "input_dir": str(self.input_dir), "output_dir": str(self.output_dir), "expect_count": 1,
        }, method="POST")
        self.assertEqual(code, 202)
        for _ in range(100):
            _, status = self.request("/api/task-analytics/status?job_id=" + job["job_id"])
            if status["status"] in {"completed", "failed"}:
                break
            time.sleep(0.01)
        self.assertEqual(status["status"], "completed", status)
        self.assertIn("output_url", status)
        code, artifact = self.request(status["output_url"])
        self.assertEqual(code, 200)
        self.assertEqual(artifact["network_requests_performed"], 0)


if __name__ == "__main__":
    unittest.main()
