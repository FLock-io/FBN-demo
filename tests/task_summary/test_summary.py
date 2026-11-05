"""Maintained task behavior and standalone portability, using fictional records."""
import copy
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

BUNDLE = Path(__file__).resolve().parents[2]/"fbn/session_analysis/skill"
from fbn.session_analysis.summary import state as skill_state
from fbn.session_analysis.capture.sources import opaque
from fbn.session_analysis.summary.task import apply_feedback, build_summary, canonical, load_snapshot, resolve_session, share_projection, turn_key
from fbn.session_analysis.summary.cli import SummaryService


def tokens(n):
    return {"input_tokens": n, "cached_input_tokens": 0, "output_tokens": 0, "reasoning_output_tokens": 0, "total_tokens": n}


def rec(kind, payload, minute=12):
    return {"type": kind, "timestamp": "2026-10-19T09:%02d:00+08:00" % minute, "payload": payload}


def new_turn(raw, amount=None, complete=False, minute=12):
    result = [rec("event_msg", {"type": "task_started", "turn_id": raw}, minute),
              rec("turn_context", {"turn_id": raw, "model": "gpt-6.1-sol", "effort": "high"}, minute),
              rec("response_item", {"type": "message", "role": "user", "content": "PRIVATE_ADDITIONAL_TEXT"}, minute)]
    if amount is not None:
        result.append(rec("token_usage_record", {"thread_id": "fictional-task-session", "turn_id": raw,
                                                "response_id": "request-"+raw, "usage": tokens(amount)}, minute))
    if complete:
        result.append(rec("event_msg", {"type": "task_complete", "turn_id": raw}, minute))
    return result


class SummaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.source = self.root/"fictional-task-session.jsonl"
        self.source.write_bytes((BUNDLE/"examples/fictional-session.jsonl").read_bytes())
        self.out = self.root/"private-output"
        self.home = self.root/"codex"
        self.service = SummaryService(self.out, self.home)

    def tearDown(self):
        self.tmp.cleanup()

    def records(self):
        return [json.loads(line) for line in self.source.read_text().splitlines()]

    def write(self, records):
        self.source.write_text("".join(json.dumps(r)+"\n" for r in records))

    def append(self, records):
        with self.source.open("a") as stream:
            for row in records:
                stream.write(json.dumps(row)+"\n")

    def draft(self, **kwargs):
        return self.service.prepare(session_file=self.source, **kwargs)

    def saved(self, feedback=None):
        draft = self.draft(from_turn="t1", invocation_turn="t3")
        return self.service.save(draft["summary_id"], True, feedback=feedback, control_turn="t3")

    def test_realistic_example_excludes_control_and_deduplicates_late_usage(self):
        before = hashlib.sha256(self.source.read_bytes()).hexdigest()
        draft = self.draft(from_turn="t1", invocation_turn="t3")
        record = draft["summary"]
        self.assertEqual(record["usage"]["resources"]["total_tokens"], 170)
        self.assertEqual(record["usage"]["resources"]["input_tokens"], 138)
        self.assertEqual(record["usage"]["resources"]["output_tokens"], 32)
        self.assertEqual(record["usage"]["turns"], 2)
        self.assertEqual(record["usage"]["user_followups"], 1)
        self.assertEqual(record["usage"]["tool_calls"], 3)
        self.assertEqual(record["task"]["elapsed_minutes"], 10)
        self.assertEqual(record["configuration"]["config"], "Mixed configurations")
        self.assertEqual(record["configuration"]["segments"][0]["status_counts"], {"interrupted": 1})
        self.assertEqual(record["configuration"]["permission"][0]["reviewer"], "auto_review")
        self.assertEqual(record["feedback"]["outcome"], "unknown")
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(), before)
        self.assertFalse(list(self.out.glob("*.json")))  # Draft remains in private state until review.

    def test_late_completion_and_usage_do_not_move_active_turn(self):
        self.append([rec("event_msg", {"type": "task_complete", "turn_id": "work-b"}, 10),
                     rec("response_item", {"type": "function_call", "name": "control_tool"}, 12)])
        snapshot = load_snapshot(self.source, "test")
        state = snapshot["state"]
        current = turn_key(snapshot, "t3")
        self.assertEqual(state["current_turn"], current)
        self.assertEqual(state["turns"][current]["tools"], {"control_tool": 1})
        self.assertEqual(state["turns"][turn_key(snapshot, "t2")]["tools"].get("control_tool", 0), 0)

    def test_boundary_confirmation_and_adjustment(self):
        draft = self.draft(invocation_turn="t3")
        with self.assertRaisesRegex(ValueError, "confirm-boundary"):
            self.service.save(draft["summary_id"], control_turn="t3")
        adjusted = self.service.prepare(draft_id=draft["summary_id"], from_turn="t2")
        self.assertEqual(adjusted["summary"]["usage"]["resources"]["total_tokens"], 70)
        self.assertEqual(adjusted["summary"]["usage"]["user_followups"], 0)
        with self.assertRaisesRegex(ValueError, "cutoff"):
            self.service.prepare(draft_id=draft["summary_id"], through_turn="t3")

    def test_two_tasks_same_chat_exclude_all_intermediate_control(self):
        first = self.draft(from_turn="t1", invocation_turn="t3")
        self.append(new_turn("feedback-response", 300, False, 13))
        self.service.save(first["summary_id"], True, control_turn="current")
        self.append(new_turn("decline-export", 400, True, 14))
        self.service.mark_control(first["summary_id"], "t5")
        self.append(new_turn("second-work-a", 20, True, 15))
        self.append(new_turn("second-work-b", 30, True, 16))
        self.append(new_turn("second-invocation", 500, False, 17))
        second = self.draft(invocation_turn="current")
        self.assertNotEqual(first["summary_id"], second["summary_id"])
        self.assertEqual(second["work_turns"], ["t6", "t7"])
        self.assertEqual(second["summary"]["usage"]["resources"]["total_tokens"], 50)
        self.assertEqual(second["summary"]["task"]["boundary_source"], "since_last_run")
        self.service.save(second["summary_id"], True)
        self.assertEqual(len(list(self.out.glob("*.json"))), 2)

    def test_repeat_invocation_without_new_work_returns_same_summary(self):
        saved = self.saved()
        self.append(new_turn("repeat-summary", 999, False, 12))
        repeat = self.draft(invocation_turn="current")
        self.assertTrue(repeat["unchanged"])
        self.assertEqual(repeat["summary_id"], saved["summary_id"])
        self.assertEqual(len(list(self.out.glob("*.json"))), 1)

    def test_no_empty_task_and_no_overlapping_saved_task(self):
        with self.assertRaisesRegex(ValueError, "no new work"):
            self.draft(invocation_turn="t1")
        saved = self.saved()
        with self.assertRaisesRegex(ValueError, "overlaps"):
            self.draft(from_turn="t2", through_turn="t2", invocation_turn="none")
        with self.assertRaisesRegex(ValueError, "cannot also"):
            self.service.mark_control(saved["summary_id"], "t1")

    def test_restarts_keep_frozen_draft_and_unknown_feedback(self):
        draft = self.draft(from_turn="t1", invocation_turn="t3")
        restarted = SummaryService(self.out, self.home)
        resumed = restarted.prepare(session_file=self.source, invocation_turn="t3")
        self.assertEqual(resumed["summary_id"], draft["summary_id"])
        saved = restarted.save(draft["summary_id"], True, control_turn="t3")
        self.assertIsNone(saved["summary"]["feedback"]["corrections"])
        self.assertIsNone(saved["summary"]["feedback"]["experience_score"])
        self.assertEqual(saved["summary"]["feedback"]["reuse"], "unknown")

    def test_failed_file_publication_recovers_same_task(self):
        draft = self.draft(from_turn="t1", invocation_turn="t3")
        with mock.patch.object(skill_state, "atomic_write", side_effect=OSError("fictional disk failure")):
            with self.assertRaises(OSError):
                self.service.save(draft["summary_id"], True, control_turn="t3")
        self.assertEqual(self.service.store.get(draft["summary_id"])["status"], "pending")
        self.assertFalse(list(self.out.glob("*.json")))
        restarted = SummaryService(self.out, self.home)
        self.assertEqual(restarted.store.recover(), 1)
        row = restarted.store.get(draft["summary_id"])
        self.assertEqual(row["status"], "saved")
        self.assertEqual(row["record"]["revision"], 1)
        self.assertEqual(len(list(self.out.glob("*.json"))), 1)

    def test_partial_line_and_unfinished_work_do_not_fabricate_timing(self):
        rows = self.records()
        rows = [r for r in rows if not (r["type"] == "event_msg" and r["payload"].get("type") == "task_complete")]
        self.write(rows)
        with self.source.open("a") as stream:
            stream.write('{"type":"token_usage_record"')
        draft = self.draft(from_turn="t1", invocation_turn="t3")
        self.assertIsNone(draft["summary"]["task"]["ended_at"])
        self.assertIsNone(draft["summary"]["task"]["elapsed_minutes"])
        self.assertTrue(draft["summary"]["capture"]["source_pending_line"])
        self.assertEqual(draft["summary"]["usage"]["resources"]["total_tokens"], 170)

    def test_native_conflict_cannot_fall_back_to_duplicate_legacy(self):
        rows = self.records()
        conflict = copy.deepcopy(next(r for r in rows if r["type"] == "token_usage_record"))
        conflict["payload"]["usage"] = tokens(99)
        self.append([conflict])
        draft = self.draft(from_turn="t1", invocation_turn="t3")
        self.assertEqual(draft["summary"]["usage"]["resources"]["total_tokens"], 70)
        self.assertEqual(draft["summary"]["usage"]["resource_coverage"]["status"], "partial_lower_bound")
        self.assertIn("conflicting_native_usage", draft["summary"]["usage"]["issues"])

    def test_legacy_uses_baseline_before_selected_start(self):
        rows = [r for r in self.records() if r["type"] != "token_usage_record"]
        self.write(rows)
        draft = self.draft(from_turn="t2", invocation_turn="t3")
        self.assertEqual(draft["summary"]["usage"]["resources"]["total_tokens"], 60)
        self.assertEqual(draft["summary"]["usage"]["resource_coverage"]["source_counts"], {"legacy_counter": 1})

    def test_zero_and_unavailable_are_distinct(self):
        rows = self.records()
        rows = [r for r in rows if r["type"] != "token_usage_record" and r["payload"].get("type") != "token_count"]
        self.write(rows)
        missing = self.draft(from_turn="t1", invocation_turn="t3")
        self.assertIsNone(missing["summary"]["usage"]["resources"]["total_tokens"])
        self.service.store.discard(missing["summary_id"])
        self.append([rec("token_usage_record", {"thread_id": "fictional-task-session", "turn_id": "work-a", "response_id": "zero", "usage": tokens(0)})])
        zero = self.draft(from_turn="t1", invocation_turn="t3")
        self.assertEqual(zero["summary"]["usage"]["resources"]["total_tokens"], 0)
        self.assertEqual(zero["summary"]["usage"]["resource_coverage"]["known_turns"], 1)

    def test_foreign_usage_not_counted_and_does_not_create_child_turn(self):
        self.append([rec("token_usage_record", {"thread_id": "foreign-child", "turn_id": "child-turn", "root_turn_id": "work-b", "response_id": "foreign", "usage": tokens(2000)})])
        draft = self.draft(from_turn="t1", invocation_turn="t3")
        self.assertEqual(draft["summary"]["usage"]["resources"]["total_tokens"], 170)
        self.assertEqual(draft["summary"]["usage"]["descendant_and_reviewer_coverage"], "unknown")
        self.assertIn("foreign_usage_excluded", draft["summary"]["usage"]["session_issues"])

    def test_suggestions_are_opt_in_and_never_replace_reviewed_feedback(self):
        draft = self.draft(from_turn="t1", invocation_turn="t3")
        suggested = {"category": {"label": "research", "confidence": 0.6}, "followups": {"f1": {"label": "exploration", "confidence": 0.7}}}
        with self.assertRaisesRegex(ValueError, "allow-context"):
            self.service.save(draft["summary_id"], True, suggestions=suggested, control_turn="t3")
        saved = self.service.save(draft["summary_id"], True, feedback={"category": "coding", "outcome": "accepted", "corrections": 2, "experience_score": 8, "reuse": "no"},
                                  intents={"f1": "correction"}, suggestions=suggested, allow_suggestions=True, control_turn="t3")
        record = saved["summary"]
        self.assertEqual(record["nature"]["category"]["suggested_label"], "research")
        self.assertEqual(record["nature"]["category"]["reviewed_label"], "coding")
        self.assertEqual(record["nature"]["interaction_lens"]["correction"], 1)
        self.assertEqual(record["feedback"]["corrections"], 2)  # Independent self-report, not overwritten.
        self.assertEqual(record["feedback"]["reuse"], "no")

    def test_invalid_feedback_and_confidence_rejected_before_publication(self):
        draft = self.draft(from_turn="t1", invocation_turn="t3")
        for value in ({"corrections": True}, {"corrections": 1.5}, {"experience_score": 0}, {"experience_score": 11}, {"category": "secret"}, {"private_path": "/private"}):
            with self.assertRaises(ValueError):
                self.service.save(draft["summary_id"], True, feedback=value, control_turn="t3")
        with self.assertRaises(ValueError):
            self.service.save(draft["summary_id"], True, intents={"f2": "correction"}, control_turn="t3")
        with self.assertRaises(ValueError):
            self.service.save(draft["summary_id"], True, suggestions={"category": {"label": "coding", "confidence": float("nan")}}, allow_suggestions=True, control_turn="t3")
        self.assertEqual(self.service.store.get(draft["summary_id"])["status"], "draft")

    def test_share_is_recursive_allowlist_and_exact_preview_digest(self):
        saved = self.saved({"outcome": "accepted", "experience_score": 8})
        record = saved["summary"]
        self.assertIn("mcp__fictional_private_server__check", canonical(record))
        poisoned = copy.deepcopy(record)
        poisoned["configuration"]["harness"]["private_path"] = "/PRIVATE_SENTINEL"
        poisoned["nature"]["category"]["private_prompt"] = "PRIVATE_SENTINEL"
        poisoned["usage"]["resources"]["private_args"] = "PRIVATE_SENTINEL"
        poisoned["provenance"]["private"] = "PRIVATE_SENTINEL"
        exported = canonical(share_projection(poisoned))
        for private in ("PRIVATE_SENTINEL", "fictional-task-session", "work-a", "summary-invocation", "EXAMPLE_PRIVATE", "mcp__fictional_private_server__check", "tool_names", "source_file", "cwd"):
            self.assertNotIn(private, exported)
        preview = self.service.share(saved["summary_id"], preview=True, control_turn="t3")
        with self.assertRaisesRegex(ValueError, "Preview"):
            self.service.share(saved["summary_id"], "wrong", True, control_turn="t3")
        result = self.service.share(saved["summary_id"], preview["sha256"], True, control_turn="t3")
        content = Path(result["export_path"]).read_bytes()
        self.assertEqual(hashlib.sha256(content).hexdigest(), preview["sha256"])
        self.assertEqual(json.loads(content), preview["payload"])
        self.assertFalse(result["uploaded"])
        self.assertEqual(Path(result["export_path"]).stat().st_mode & 0o777, 0o600)

    def test_private_content_is_local_and_configuration_labels_remain_allowlisted(self):
        rows = self.records()
        rows[0]["payload"].update(originator="PRIVATE_SENTINEL", model_provider="https://PRIVATE_SENTINEL", cli_version="PRIVATE_SENTINEL")
        for row in rows:
            if row["type"] == "turn_context":
                row["payload"].update(model="gpt-6-private-company-sentinel", effort="PRIVATE_SENTINEL", approval_policy="PRIVATE_SENTINEL")
        self.write(rows)
        record = self.saved()["summary"]
        for private in ("PRIVATE_SENTINEL", "gpt-6-private-company-sentinel", "PRIVATE_ROOT"):
            self.assertNotIn(private, canonical(record))
        self.assertIn("EXAMPLE_PRIVATE_TASK_TEXT", canonical(record["conversation"]))
        self.assertIn("EXAMPLE_PRIVATE_ARGUMENT", canonical(record["conversation"]))
        shared = canonical(share_projection(record))
        for private in ("EXAMPLE_PRIVATE_TASK_TEXT", "EXAMPLE_PRIVATE_ARGUMENT", "PRIVATE_ROOT", "conversation", "description"):
            self.assertNotIn(private, shared)

    def test_offline_export_of_saved_summary_does_not_need_source_logs(self):
        saved = self.saved()
        self.source.unlink()
        preview = self.service.share(saved["summary_id"], preview=True, control_turn="none")
        result = self.service.share(saved["summary_id"], preview["sha256"], True, control_turn="none")
        self.assertTrue(Path(result["export_path"]).is_file())

    def test_capture_versions_are_preserved_in_share_projection(self):
        saved = self.saved()
        record = saved["summary"]
        record["capture"].update(parser_version="fbn-local-2", skill_version="0.0.1")
        shared = share_projection(record)
        self.assertEqual(shared["capture"]["parser_version"], "fbn-local-2")
        self.assertEqual(shared["capture"]["skill_version"], "0.0.1")

    def test_late_terminal_after_invocation_does_not_extend_elapsed_interval(self):
        self.append([rec("event_msg", {"type": "task_complete", "turn_id": "work-b"}, 12)])
        record = self.draft(from_turn="t1", invocation_turn="t3")["summary"]
        self.assertIsNone(record["task"]["elapsed_minutes"])
        self.assertIn("terminal_after_invocation", record["usage"]["issues"])

    def test_stale_boundary_writer_cannot_publish_obsolete_selection(self):
        draft = self.draft(from_turn="t1", invocation_turn="t3")
        stale = self.service.store.get(draft["summary_id"])
        self.service.prepare(draft_id=draft["summary_id"], from_turn="t2")
        record = copy.deepcopy(stale["record"])
        record.update(revision=1)
        record["capture"]["state"] = "final"
        with self.assertRaisesRegex(ValueError, "concurrently"):
            self.service.store.publish(stale, record)

    def test_amend_keeps_identity_range_and_invalidates_old_export_preview(self):
        saved = self.saved()
        preview = self.service.share(saved["summary_id"], preview=True, control_turn="t3")
        self.append(new_turn("later-feedback", 900, False, 13))
        amended = self.service.save(saved["summary_id"], feedback={"experience_score": 9}, amend=True)
        self.assertEqual(amended["summary_id"], saved["summary_id"])
        self.assertEqual(amended["summary"]["revision"], 2)
        self.assertEqual(amended["summary"]["usage"]["resources"]["total_tokens"], 170)
        with self.assertRaises(ValueError):
            self.service.share(saved["summary_id"], preview["sha256"], True)

    def test_no_network_or_subprocess_calls_in_capture_save_and_share(self):
        with mock.patch.object(socket, "socket", side_effect=AssertionError("No sockets")), mock.patch.object(subprocess, "run", side_effect=AssertionError("No subprocesses")):
            saved = self.saved()
            preview = self.service.share(saved["summary_id"], preview=True, control_turn="t3")
            self.service.share(saved["summary_id"], preview["sha256"], True, control_turn="t3")

    def test_manual_mode_never_invents_telemetry(self):
        draft = self.service.manual()
        saved = self.service.save(draft["summary_id"], True, feedback={"outcome": "partly_done"}, control_turn="none")
        record = saved["summary"]
        self.assertEqual(record["capture"]["source"], "user_reported_only")
        self.assertIsNone(record["usage"]["turns"])
        self.assertIsNone(record["usage"]["resources"]["total_tokens"])
        self.assertEqual(record["usage"]["resource_coverage"]["source_counts"], {})
        self.assertEqual(record["configuration"]["segments"], [])
        self.assertEqual(record["provenance"]["usage"], "unavailable")
        self.assertIsNone(record["task"]["started_at"])
        self.assertNotIn("None turns", saved["pulse"])

    def test_session_resolution_uses_identity_not_working_directory_or_mtime(self):
        sessions = self.home/"sessions"
        sessions.mkdir(parents=True)
        exact = sessions/self.source.name
        shutil.copyfile(self.source, exact)
        other = sessions/"other-session.jsonl"
        rows = self.records()
        rows[0]["payload"]["id"] = "other-session"
        other.write_text("".join(json.dumps(r)+"\n" for r in rows))
        with mock.patch.dict(os.environ, {"CODEX_THREAD_ID": "fictional-task-session"}):
            selected, _, _ = resolve_session(codex_home=self.home)
        self.assertEqual(selected, exact.resolve())
        archived = self.home/"archived_sessions"
        archived.mkdir()
        shutil.copyfile(exact, archived/exact.name)
        with self.assertRaisesRegex(ValueError, "2 candidates"):
            resolve_session(session_id="fictional-task-session", codex_home=self.home)

    def test_source_archive_move_and_missing_selected_turn(self):
        draft = self.draft(from_turn="t1", invocation_turn="t3")
        archived = self.home/"archived_sessions"
        archived.mkdir(parents=True)
        self.source.rename(archived/self.source.name)
        saved = self.service.save(draft["summary_id"], True, control_turn="t3")
        self.assertEqual(saved["status"], "saved")
        (archived/self.source.name).write_text(canonical({"type": "session_meta", "payload": {"id": "fictional-task-session"}}))
        with self.assertRaises(ValueError):
            self.service.save(draft["summary_id"], amend=True, control_turn="none")

    def test_self_contained_copy_runs_from_unrelated_working_directory(self):
        copied = self.root/"portable-skill"
        from scripts.build_skill import build
        import zipfile
        archive = self.root / "portable.zip"
        build(archive_path=archive)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(self.root / "portable-build")
        shutil.move(str(self.root / "portable-build/fbn-session-analysis"), str(copied))
        helper = copied/"scripts/fbn_summary.py"
        env = dict(os.environ, PYTHONPATH="", PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([sys.executable, str(helper), "prepare", "--session-file", str(copied/"examples/fictional-session.jsonl"),
                                 "--from-turn", "t1", "--invocation-turn", "t3", "--output-dir", str(self.root/"portable-out")],
                                cwd=self.root, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        prepared = json.loads(result.stdout)
        self.assertEqual(prepared["summary"]["usage"]["resources"]["total_tokens"], 170)
        self.assertNotIn("fbn.dashboard.captured_tasks", result.stdout)
        def invoke(*args):
            process = subprocess.run([sys.executable, str(helper)]+list(args)+["--output-dir", str(self.root/"portable-out")],
                                     cwd=self.root, env=env, capture_output=True, text=True)
            self.assertEqual(process.returncode, 0, process.stderr)
            return json.loads(process.stdout)
        summary_id = prepared["summary_id"]
        saved = invoke("save", "--draft-id", summary_id, "--confirm-boundary", "--control-turn", "t3")
        self.assertTrue(Path(saved["summary_path"]).is_file())
        preview = invoke("preview-share", "--summary-id", summary_id, "--control-turn", "t3")
        exported = invoke("export", "--summary-id", summary_id, "--expected-sha256", preview["sha256"], "--confirm-export", "--control-turn", "t3")
        self.assertEqual(json.loads(Path(exported["export_path"]).read_text()), preview["payload"])
        self.assertFalse(exported["uploaded"])

    def test_private_state_and_summary_permissions_and_source_directory_guard(self):
        saved = self.saved()
        self.assertEqual((self.out/".fbn-state.sqlite3").stat().st_mode & 0o777, 0o600)
        self.assertEqual(Path(saved["summary_path"]).stat().st_mode & 0o777, 0o600)
        with self.assertRaisesRegex(ValueError, "outside Codex"):
            SummaryService(self.home/"sessions/output", self.home)


if __name__ == "__main__":
    unittest.main()
