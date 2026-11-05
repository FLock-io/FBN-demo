import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fbn.dashboard.captured_tasks import Engine, metrics, redacted_export, window
from fbn.dashboard.projection import dashboard_data
from fbn.session_analysis.capture.sources import fresh_state, parse_record, read_increment, sanitize_bar


def usage(n):
    return {"input_tokens": n-10, "cached_input_tokens": n-20, "output_tokens": 10,
            "reasoning_output_tokens": 5, "total_tokens": n}


def fixture(raw="fictional-thread", turn="turn-a", n=100):
    ts = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    def record(kind, payload):
        return {"timestamp": ts, "type": kind, "payload": payload}
    return [record("session_meta", {"id": raw, "cwd": "/private/IDENTITY-SENTINEL", "cli_version": "test", "model_provider": "openai"}),
            record("event_msg", {"type": "task_started", "turn_id": turn}),
            record("turn_context", {"turn_id": turn, "model": "gpt-fictional", "effort": "high"}),
            record("response_item", {"type": "message", "role": "user", "content": "PRIVATE-TEXT-SENTINEL"}),
            record("response_item", {"type": "function_call", "name": "example_tool", "arguments": "SECRET-ARGUMENT-SENTINEL"}),
            record("token_usage_record", {"thread_id": raw, "response_id": "response-a", "usage": usage(n)}),
            record("event_msg", {"type": "token_count", "info": {"total_token_usage": usage(n), "last_token_usage": usage(n)}}),
            record("event_msg", {"type": "task_complete", "turn_id": turn})]


class CoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "codex"
        folder = self.home / "sessions"
        folder.mkdir(parents=True)
        self.path = folder / "session.jsonl"
        self.write(fixture())
        self.engine = Engine(self.root/"local", self.home, self.root/"missing-helper")
        self.engine.collect_logs(window())

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, records, append=False):
        with self.path.open("a" if append else "w") as f:
            for r in records:
                f.write(json.dumps(r)+"\n")

    def test_native_and_counter_do_not_double_count_and_reimport_is_idempotent(self):
        self.assertEqual(self.engine.dataset()["metrics"]["token_total"], 100)
        self.engine.collect_logs(window())
        self.assertEqual(self.engine.dataset()["metrics"]["token_total"], 100)
        duplicate = fixture()[5:7]
        self.write(duplicate, append=True)
        self.engine.collect_logs(window())
        self.assertEqual(self.engine.dataset()["metrics"]["token_total"], 100)

    def test_partial_line_restart_and_new_records_keep_feedback(self):
        task = self.engine.dataset()["tasks"][0]
        self.engine.save_feedback(task["id"], {"category": "coding", "outcome": "accepted", "corrections": 0, "reuse": "yes"})
        record=fixture()[5]
        record["payload"].update(response_id="response-b", usage=usage(70))
        with self.path.open("a") as f:
            f.write(json.dumps(record))
        self.engine.collect_logs(window())
        self.assertEqual(self.engine.dataset()["metrics"]["token_total"], 100)
        restarted=Engine(self.root/"local", self.home, self.root/"missing-helper")
        with self.path.open("a") as f:
            f.write("\n")
        restarted.collect_logs(window())
        data=restarted.dataset()
        self.assertEqual(data["metrics"]["token_total"], 170)
        self.assertEqual(data["tasks"][0]["feedback"]["outcome"], "accepted")
        self.assertEqual(data["tasks"][0]["id"], task["id"])

    def test_conflicting_native_identity_is_excluded(self):
        record=fixture()[5];record["payload"]["usage"]=usage(80)
        self.write([record], append=True)
        self.engine.collect_logs(window())
        # A conflicting native record cannot fall back to its duplicate legacy snapshot.
        data=self.engine.dataset()
        self.assertIn("conflicting_native_usage", data["sessions"][0]["issues"])
        self.assertEqual(data["metrics"]["token_total"],0)

    def test_legacy_snapshots_difference_and_reset_marked(self):
        records=fixture();records=[r for r in records if r["type"]!="token_usage_record"]
        self.write(records)
        current=fixture()[6];current["payload"]["info"]["total_token_usage"]=usage(180)
        self.write([current,current],append=True)
        self.engine.collect_logs(window())
        self.assertEqual(self.engine.dataset()["metrics"]["token_total"],180)
        reset=fixture()[6];reset["payload"]["info"]["total_token_usage"]=usage(50);reset["payload"]["info"]["last_token_usage"]=usage(50)
        self.write([reset],append=True);self.engine.collect_logs(window())
        self.assertEqual(self.engine.dataset()["metrics"]["token_total"],230)
        self.assertIn("legacy_counter_reset", self.engine.dataset()["sessions"][0]["issues"])

    def test_truncation_rebuild(self):
        self.write(fixture(n=30));self.engine.collect_logs(window())
        self.assertEqual(self.engine.dataset()["metrics"]["token_total"],30)

    def test_split_link_unlink_and_labels_persist(self):
        records=fixture(turn="turn-b",n=70)[1:]
        for r in records:
            r["timestamp"]=(datetime.now(timezone.utc)+timedelta(seconds=1)).isoformat()
            if r["type"]=="token_usage_record":r["payload"]["response_id"]="response-b"
        self.write(records,append=True);self.engine.collect_logs(window())
        data=self.engine.dataset();s=data["sessions"][0]
        self.engine.split(s["id"],s["turns"][1]["id"])
        data=self.engine.dataset();self.assertEqual(len(data["tasks"]),2)
        target=data["tasks"][0]["id"];member=data["tasks"][1]["members"][0]["member_id"]
        self.engine.link(member,target)
        self.assertEqual(len(self.engine.dataset()["tasks"]),1)
        self.assertEqual(self.engine.dataset()["metrics"]["token_total"],170)
        self.engine.link(member,None)
        self.assertEqual(len(self.engine.dataset()["tasks"]),2)
        ev=next(e for e in s["events"] if e["type"]=="user_followup")
        self.engine.label(ev["id"],"clarification")
        restarted=Engine(self.root/"local", self.home, self.root/"missing-helper")
        self.assertEqual(next(e for e in restarted.dataset()["sessions"][0]["events"] if e["id"]==ev["id"])["intent"],"clarification")

    def test_failed_sources_preserve_healthy_data_and_stale_snapshot(self):
        self.engine.source_result("codexbar_cost",{"totals":{"totalTokens":100,"totalCost":1}})
        self.engine.refresh()
        status=self.engine.status()["sources"]
        self.assertEqual(status["codex_logs"]["status"],"healthy")
        self.assertEqual(status["codexbar_cost"]["status"],"stale")
        self.assertEqual(status["codexbar_cost"]["data"]["totals"]["totalTokens"],100)
        self.assertEqual(self.engine.dataset()["metrics"]["token_total"],100)
        self.assertEqual(status["codexbar_usage"]["status"],"unavailable")

    def test_missing_log_source_preserves_previous_records(self):
        self.engine.codex_home=self.root/"missing-source"
        self.engine.collect_logs(window())
        self.assertEqual(self.engine.status()["sources"]["codex_logs"]["status"],"stale")
        self.assertEqual(len(self.engine.dataset()["sessions"]),1)

    def test_redacted_export_and_normalization_exclude_private_content(self):
        data=self.engine.dataset();normalized=json.dumps(data)
        self.assertNotIn("PRIVATE-TEXT-SENTINEL",normalized)
        self.assertNotIn("SECRET-ARGUMENT-SENTINEL",normalized)
        serialized=json.dumps(redacted_export(data))
        for sentinel in ("IDENTITY-SENTINEL","PRIVATE-TEXT-SENTINEL","SECRET-ARGUMENT-SENTINEL","fictional-thread","/private/","example_tool"):
            self.assertNotIn(sentinel,serialized)
        self.assertNotIn("project",serialized)

    def test_source_allowlist_and_unknown_feedback(self):
        row={"totals":{"totalTokens":100,"account":"PRIVATE-ACCOUNT"},"coverage":{},"account":"PRIVATE-ACCOUNT","daily":[]}
        self.assertNotIn("PRIVATE-ACCOUNT",json.dumps(sanitize_bar(row,"cost")))
        data=self.engine.dataset();self.assertEqual(data["metrics"]["unknown_outcomes"],1)
        self.assertEqual(data["metrics"]["confirmed_share"],0)
        with self.assertRaises(ValueError):self.engine.save_feedback(data["tasks"][0]["id"],{"corrections":-1})

    def test_synthetic_mode_does_not_mix_actual_records(self):
        actual=self.engine.dataset();demo=self.engine.dataset("synthetic")
        self.assertEqual(len(demo["sessions"]),6)
        self.assertFalse({s["id"] for s in actual["sessions"]}&{s["id"] for s in demo["sessions"]})
        self.engine.save_feedback(demo["tasks"][0]["id"],{"category":"research"},"synthetic")
        self.assertEqual(self.engine.dataset()["tasks"][0]["feedback"]["category"],"unknown")

    def test_project_and_date_filters(self):
        self.assertEqual(len(self.engine.dataset(project="wrong")["sessions"]),0)
        self.assertEqual(len(self.engine.dataset(start="2020-01-01",end="2020-01-02")["sessions"]),0)

    def test_linked_task_keeps_other_project_configuration_when_filtered(self):
        other=fixture(raw="other-fictional-thread",turn="other-turn",n=70)
        other[0]["payload"]["cwd"]="/private/OTHER-PROJECT"
        other[2]["payload"]["model"]="gpt-other-fictional"
        (self.home/"sessions/other.jsonl").write_text("".join(json.dumps(r)+"\n" for r in other))
        self.engine.collect_logs(window());data=self.engine.dataset()
        first,second=data["tasks"]
        self.engine.link(second["members"][0]["member_id"],first["id"])
        filtered=self.engine.dataset(project="OTHER-PROJECT")
        self.assertEqual(len(filtered["sessions"]),1)
        self.assertEqual(len(filtered["tasks"]),1)
        self.assertEqual(len(filtered["tasks"][0]["configurations"]),2)
        self.assertEqual(len(filtered["tasks"][0]["members"]),2)
        self.assertEqual(filtered["tasks"][0]["resources"]["total_tokens"],170)
        # A project-filtered projection cannot time the hidden member from a partial interval.
        self.assertIsNone(dashboard_data(filtered)["tasks"][0]["elapsed_minutes"])

    def test_review_usage_is_visible_but_not_an_accepted_user_task(self):
        rows=fixture();rows[2]["payload"]["model"]="codex-auto-review"
        self.write(rows);self.engine.collect_logs(window());data=self.engine.dataset()
        self.assertEqual(data["sessions"][0]["resources"]["total_tokens"],100)
        self.assertEqual(data["metrics"]["excluded"],1)
        self.assertEqual(data["metrics"]["accepted"],0)

    def test_observatory_uses_persisted_enrichment_and_allowlisted_metadata(self):
        task=self.engine.dataset()["tasks"][0]
        self.engine.save_feedback(task["id"],{"category":"coding","difficulty":"complex","outcome":"accepted",
                                                "corrections":1,"reuse":"yes","experience_score":8})
        restarted=Engine(self.root/"local",self.home,self.root/"missing-helper")
        data=dashboard_data(restarted.dataset())
        row=data["tasks"][0]
        self.assertEqual(row["feedback"]["experience_score"],8)
        self.assertEqual(row["feedback"]["category"],"coding")
        self.assertEqual(data["metrics"]["low_repair_accepted"],1)
        self.assertEqual(row["resources"]["total_tokens"],100)
        self.assertIn("view=companion",row["enrich_url"])
        self.assertIn(task["id"],row["enrich_url"])
        self.assertTrue(row["events"])
        for sentinel in ("IDENTITY-SENTINEL","PRIVATE-TEXT-SENTINEL","SECRET-ARGUMENT-SENTINEL","fictional-thread","/private/","example_tool"):
            self.assertNotIn(sentinel,json.dumps(data))
        self.assertIsNone(dashboard_data(self.engine.dataset("synthetic"))["tasks"][0]["feedback"]["experience_score"])

    def test_observatory_groups_mixed_tasks_once_and_omits_excluded_tasks(self):
        data=self.engine.dataset("synthetic")
        first=data["tasks"][0];other=next(t for t in data["tasks"][1:] if t["configurations"]!=first["configurations"])
        self.engine.link(other["members"][0]["member_id"],first["id"],"synthetic")
        projected=dashboard_data(self.engine.dataset("synthetic"))
        self.assertEqual(len(projected["tasks"]),5)
        mixed=next(t for t in projected["tasks"] if t["id"]==first["id"])
        self.assertEqual(mixed["config"],"Mixed configurations")
        self.assertEqual(mixed["linked_segments"],2)
        times=[e["timestamp"] for e in mixed["events"]]
        self.assertEqual(times,sorted(times))
        self.engine.save_feedback(first["id"],{"excluded":True},"synthetic")
        self.assertNotIn(first["id"],{t["id"] for t in dashboard_data(self.engine.dataset("synthetic"))["tasks"]})

    def test_experience_requires_optional_whole_number_from_one_to_ten(self):
        task=self.engine.dataset()["tasks"][0]
        for invalid in (0,11,True,7.5,"8"):
            with self.assertRaises(ValueError):
                self.engine.save_feedback(task["id"],{"experience_score":invalid})
        self.engine.save_feedback(task["id"],{"experience_score":None})
        self.assertIsNone(self.engine.dataset()["tasks"][0]["feedback"]["experience_score"])


if __name__ == "__main__":
    unittest.main()
