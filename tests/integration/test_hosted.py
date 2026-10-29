import unittest
from pathlib import Path

from api.demo import exchange
from scripts.build_hosted import build, OUTPUT


class HostedDemoTests(unittest.TestCase):
    def test_feedback_survives_requests_and_is_isolated_between_visitors(self):
        initial = exchange({"path": "/api/data?mode=synthetic"})
        self.assertEqual(len(initial["data"]["sessions"]), 6)
        task = initial["data"]["tasks"][0]
        saved = exchange({"path": f'/api/tasks/{task["id"]}/feedback', "method": "PUT",
                          "body": {"mode": "synthetic", "category": "coding", "outcome": "accepted",
                                   "corrections": 1, "reuse": "yes", "experience_score": 9}, "state": initial["state"]})
        reloaded = exchange({"path": "/api/observatory?mode=synthetic", "state": saved["state"]})
        row = next(t for t in reloaded["data"]["tasks"] if t["id"] == task["id"])
        self.assertEqual(row["feedback"]["experience_score"], 9)
        self.assertEqual(row["feedback"]["outcome"], "accepted")
        other = exchange({"path": "/api/data?mode=synthetic"})
        self.assertEqual(other["data"]["tasks"][0]["feedback"]["outcome"], "unknown")
        self.assertEqual(other["data"]["tasks"][0]["id"], task["id"])

    def test_splits_links_and_interaction_labels_round_trip(self):
        initial = exchange({"path": "/api/data"})
        session = next(s for s in initial["data"]["sessions"] if len(s["turns"]) > 1)
        split = exchange({"path": "/api/split", "method": "POST", "state": initial["state"],
                          "body": {"session_id": session["id"], "turn_id": session["turns"][1]["id"]}})
        data = exchange({"path": "/api/data", "state": split["state"]})
        self.assertEqual(len(data["data"]["tasks"]), len(initial["data"]["tasks"]) + 1)
        own = [t for t in data["data"]["tasks"] if any(m["session_id"] == session["id"] for m in t["members"])]
        linked = exchange({"path": "/api/link", "method": "POST", "state": data["state"],
                           "body": {"member_id": own[1]["members"][0]["member_id"], "target_id": own[0]["id"]}})
        joined = exchange({"path": "/api/data", "state": linked["state"]})
        self.assertEqual(len(joined["data"]["tasks"]), len(initial["data"]["tasks"]))
        event = next(e for s in joined["data"]["sessions"] for e in s["events"] if e["type"] == "user_followup")
        labeled = exchange({"path": "/api/label", "method": "POST", "state": joined["state"],
                            "body": {"event_id": event["id"], "intent": "clarification"}})
        observed = exchange({"path": "/api/observatory", "state": labeled["state"]})
        self.assertTrue(any(e["id"] == event["id"] and e["intent"] == "clarification" for t in observed["data"]["tasks"] for e in t["events"]))

    def test_personal_sources_and_unknown_state_tables_are_rejected(self):
        for request in ({"path": "/api/data?mode=actual"},
                        {"path": "/api/refresh", "method": "POST", "body": {"mode": "actual"}},
                        {"path": "/api/data", "state": {"files": {"private": {}}}},
                        {"path": "/api/data", "state": {"feedback": {"bad": "not an object"}}}):
            with self.assertRaises(ValueError):
                exchange(request)

    def test_hosted_build_only_publishes_browser_assets(self):
        build()
        html = list(OUTPUT.rglob("*.html"))
        self.assertEqual(len(html), 14)
        for page in html:
            if page.name == 'panel.html':
                self.assertNotIn('<script', page.read_text())
                continue
            self.assertIn('<head><script src="/hosted.js"></script>', page.read_text())
        self.assertTrue((OUTPUT / "dashboard/dashboard.js").is_file())
        self.assertTrue((OUTPUT / "redirect.js").is_file())
        self.assertFalse((OUTPUT / "observatory/assets/previews.js").exists())
        self.assertFalse(any(p.suffix in {".sqlite3", ".db", ".py", ".pdf", ".json"} for p in OUTPUT.rglob("*") if p.is_file()))
        source = Path("web/task-analytics/index.html").read_text()
        self.assertNotIn('<script src="/hosted.js">', source)


if __name__ == "__main__":
    unittest.main()
