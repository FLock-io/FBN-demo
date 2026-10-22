"""Whole-session behavior using fictional sources and the portable runtime."""
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path
from unittest import mock

BUNDLE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUNDLE/"scripts"))
from fbn_capture import batch_summary
from fbn_capture.batch_summary import BatchSummaryService, process_batch, session_share_projection
from fbn_capture.task_summary import canonical, share_projection
from fbn_capture.task_summary_cli import SummaryService


def row(kind, payload, minute=0):
    return {"type": kind, "timestamp": "2026-10-22T09:%02d:00+08:00" % minute, "payload": payload}


def message(role, text, minute=0, **kwargs):
    return row("response_item", dict(type="message", role=role, content=text, **kwargs), minute)


def turn(raw, prompt, session="example-a", minute=0, amount=100, terminal="task_complete"):
    rows = [row("event_msg", {"type": "task_started", "turn_id": raw}, minute),
            row("turn_context", {"turn_id": raw, "model": "gpt-6.1-sol", "effort": "high"}, minute),
            message("user", prompt, minute),
            message("assistant", "Working on " + raw, minute, phase="commentary"),
            message("assistant", "Output for " + raw, minute+1, phase="final_answer"),
            row("token_usage_record", {"thread_id": session, "turn_id": raw,
                "response_id": "request-"+raw, "usage": {"input_tokens": amount, "output_tokens": 0, "total_tokens": amount}}, minute+1)]
    if terminal:
        rows.append(row("event_msg", {"type": terminal, "turn_id": raw}, minute+1))
    return rows


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.sessions = self.root/"sessions"
        self.sessions.mkdir()
        self.out = self.root/"private-output"

    def tearDown(self):
        self.tmp.cleanup()

    def source(self, name="a.jsonl", identity="example-a", rows=None):
        path = self.sessions/name
        path.parent.mkdir(parents=True, exist_ok=True)
        header = row("session_meta", {"id": identity, "originator": "codex_desktop", "cli_version": "0.162.0", "model_provider": "openai"})
        path.write_text("".join(json.dumps(r)+"\n" for r in [header]+(rows if rows is not None else turn("work", "Write a report", identity))), encoding="utf-8")
        return path

    def append(self, path, rows):
        with path.open("a", encoding="utf-8") as stream:
            stream.write("".join(json.dumps(r)+"\n" for r in rows))

    def run_batch(self):
        return process_batch(self.sessions, self.out)

    def records(self):
        return [json.loads(p.read_text()) for p in sorted(self.out.glob("session-*.json"))]

    def link_list(self, links, name="threads.json"):
        path = self.root/name
        path.write_text(json.dumps(links), encoding="utf-8")
        return path

    def run_links(self, path, **kwargs):
        return process_batch(self.sessions, self.out, input_file=path, **kwargs)

    def test_json_deeplinks_resolve_only_selected_saved_and_archived_sessions(self):
        identity_a = str(uuid.uuid5(uuid.NAMESPACE_URL, "fictional-selected-session-a"))
        identity_b = str(uuid.uuid5(uuid.NAMESPACE_URL, "fictional-selected-session-b"))
        first = self.source(identity=identity_a)
        second = self.source("other.jsonl", identity_b, turn("other", "Plan a trip", identity_b))
        home = self.root/"codex"
        saved = home/"sessions/nested/renamed.jsonl"
        archived = home/"archived_sessions/renamed.jsonl"
        saved.parent.mkdir(parents=True)
        archived.parent.mkdir(parents=True)
        first.rename(saved)
        second.rename(archived)
        unrelated = self.source("unlisted.jsonl", "unlisted")
        unrelated.rename(home/"sessions/unlisted.jsonl")
        (home/"sessions/malformed-unlisted.jsonl").write_text("UNLISTED_PRIVATE_SENTINEL\n")
        links = self.link_list(["codex://threads/"+identity_a, "codex://threads/"+identity_b])
        protected = {p: p.read_bytes() for p in (saved, archived, links)}
        loader = batch_summary.load_snapshot
        with mock.patch.dict(os.environ, {"CODEX_HOME": str(home), "CODEX_THREAD_ID": "unlisted"}), \
             mock.patch.object(batch_summary, "load_snapshot", wraps=loader) as capture:
            result = process_batch(output_dir=self.out, input_file=links)
        self.assertEqual(result["counts"]["created"], 2)
        self.assertEqual(result["counts"]["failed"], 0)
        self.assertEqual({call.args[0] for call in capture.call_args_list}, {saved.resolve(), archived.resolve()})
        self.assertEqual(result["selection"]["mode"], "deeplink_list")
        self.assertEqual([r["input_index"] for r in result["results"]], [1, 2])
        self.assertEqual({p: p.read_bytes() for p in protected}, protected)
        self.assertNotIn("UNLISTED_PRIVATE_SENTINEL", canonical(result))

    def test_csv_deeplinks_allow_header_headerless_bom_quotes_and_extra_metadata(self):
        self.source()
        contents = ["deeplink\r\ncodex://threads/example-a\r\n",
                    '"codex://threads/example-a"\n',
                    '\ufefftitle,deeplink\r\n"A report, with commas",codex://threads/example-a\r\n',
                    "url\n\ncodex://threads/example-a\n"]
        for index, content in enumerate(contents):
            with self.subTest(index=index):
                path = self.root/"threads.CSV"
                path.write_text(content, encoding="utf-8")
                report = self.run_links(path)
                self.assertEqual(report["counts"]["created" if index == 0 else "unchanged"], 1)
                self.assertEqual(report["counts"]["failed"], 0)
        self.assertEqual(len(self.records()), 1)

    def test_duplicate_deeplinks_are_one_summary_with_no_duplicate_usage(self):
        self.source()
        links = self.link_list(["codex://threads/example-a", "codex://threads/example-a/",
                                "codex://threads/example-a?view=review#details"])
        result = self.run_links(links)
        self.assertEqual(result["counts"]["created"], 1)
        self.assertEqual(result["counts"]["skipped"], 2)
        self.assertEqual([r.get("reason") for r in result["results"][1:]], ["duplicate_deeplink"]*2)
        self.assertEqual(self.records()[0]["usage"]["resources"]["total_tokens"], 100)

    def test_invalid_missing_and_active_links_do_not_prevent_valid_summaries(self):
        self.source()
        self.source("active.jsonl", "active", turn("busy", "Continue", "active", terminal=None))
        links = self.link_list(["https://invalid.example/PRIVATE_INPUT_SENTINEL", {"unexpected": "PRIVATE_INPUT_SENTINEL"},
                                "codex://threads/missing", "codex://threads/active", "codex://threads/example-a"])
        result = self.run_links(links)
        self.assertEqual(result["counts"]["created"], 1)
        self.assertEqual(result["counts"]["failed"], 3)
        self.assertEqual(result["counts"]["skipped"], 1)
        self.assertEqual([r.get("reason") for r in result["results"]],
                         ["invalid_deeplink", "invalid_deeplink", "session_not_found", "active_session", None])
        self.assertNotIn("PRIVATE_INPUT_SENTINEL", canonical(result))
        self.assertEqual(len(self.records()), 1)

    def test_link_list_and_directory_share_identity_and_full_history_revisions(self):
        path = self.source()
        original = self.run_batch()["results"][0]
        links = self.link_list(["codex://threads/example-a"])
        same = self.run_links(links)["results"][0]
        self.assertEqual(same["status"], "unchanged")
        self.assertEqual(same["summary_id"], original["summary_id"])
        self.assertEqual(same["revision"], original["revision"])
        self.append(path, turn("next", "Plan a different task", minute=3, amount=40))
        updated = self.run_links(links)["results"][0]
        self.assertEqual(updated["status"], "updated")
        self.assertEqual(updated["summary_id"], original["summary_id"])
        self.assertEqual(updated["revision"], 2)
        self.assertEqual(self.records()[0]["usage"]["resources"]["total_tokens"], 140)
        self.assertEqual(self.records()[0]["session"]["boundary_source"], "explicit_session_selection")

    def test_conflicting_link_sources_fail_while_identical_copies_deduplicate(self):
        path = self.source()
        duplicate = self.sessions/"copy.jsonl"
        duplicate.write_bytes(path.read_bytes())
        self.source("other.jsonl", "example-b", turn("other", "Plan a trip", "example-b"))
        links = self.link_list(["codex://threads/example-a", "codex://threads/example-b"])
        self.assertEqual(self.run_links(links)["counts"]["created"], 2)
        self.append(duplicate, turn("extra", "New work", minute=3))
        result = self.run_links(links)
        self.assertEqual(result["counts"]["failed"], 2)
        self.assertEqual(result["counts"]["unchanged"], 1)
        self.assertTrue(all(r["reason"] == "conflicting_copies_of_session" for r in result["results"] if r["status"] == "failed"))

    def test_bad_list_structure_is_rejected_before_output_or_checkpoint_writes(self):
        self.source()
        for name, text in (("threads.json", "{bad"), ("threads.json", '{}'), ("threads.csv", '"unterminated'),
                           ("threads.txt", "codex://threads/example-a")):
            with self.subTest(text=text):
                path = self.root/name
                path.write_text(text)
                with self.assertRaises(ValueError):
                    self.run_links(path)
                self.assertFalse(self.out.exists())
        path.write_text("[]")
        empty = self.link_list([])
        self.assertEqual(sum(self.run_links(empty)["counts"].values()), 0)

    def test_link_selection_does_not_recover_unlisted_pending_publications(self):
        self.source()
        with mock.patch.object(batch_summary, "atomic_write", side_effect=OSError("failed publication")):
            self.assertEqual(self.run_batch()["counts"]["failed"], 1)
        self.source("other.jsonl", "example-b", turn("other", "Plan a trip", "example-b"))
        links = self.link_list(["codex://threads/example-b"])
        result = self.run_links(links)
        self.assertEqual(result["recovered"], 0)
        self.assertEqual(result["counts"]["created"], 1)
        self.assertEqual(len(self.records()), 1)

    def test_recursive_sessions_are_separate_and_scope_is_explicit(self):
        self.source()
        self.source("nested/renamed.jsonl", "example-b", turn("other", "Plan a trip", "example-b"))
        (self.sessions/"unrelated.txt").write_text("not a source")
        result = self.run_batch()
        self.assertEqual(result["counts"]["created"], 2)
        records = self.records()
        self.assertEqual(len({r["summary_id"] for r in records}), 2)
        for record in records:
            self.assertEqual(record["schema"], "fbn-session-summary-1")
            self.assertEqual(record["scope"]["type"], "session")
            self.assertTrue(record["scope"]["may_contain_multiple_tasks"])
            self.assertIsNone(record["scope"]["task_count"])
            self.assertNotIn("task", record)
            self.assertEqual(record["feedback"]["outcome"], "unknown")
            self.assertEqual(record["feedback"]["acceptance"], "unknown")
            self.assertEqual(record["feedback"]["satisfaction"], "unknown")
            self.assertIsNone(record["feedback"]["experience_score"])
            self.assertIsNone(record["feedback"]["corrections"])
            self.assertEqual(record["feedback"]["reuse"], "unknown")
            self.assertEqual(record["capture"]["source_coverage"]["status"], "partial")

    def test_structured_permission_settings_remain_unknown_in_private_and_shared_records(self):
        rows = turn("work", "Write a report")
        rows[1]["payload"].update(approval_policy={"on_request": None},
                                  approvals_reviewer=["unrecognized"], sandbox_policy={"type": {"custom": True}})
        self.source(rows=rows)
        result = self.run_batch()
        self.assertEqual(result["counts"]["created"], 1)
        record = self.records()[0]
        expected = {"sandbox": "unknown", "approval_policy": "unknown", "reviewer": "unknown"}
        self.assertEqual(record["configuration"]["permission"], [expected])
        self.assertEqual(session_share_projection(record)["configuration"]["permission"], [expected])

    def test_default_rich_capture_and_historical_control_exclusion(self):
        rows = turn("build", "Build FBN-summary-skill batch processing")
        rows[2]["payload"]["content"] = [{"type": "input_text", "text": "Build FBN-summary-skill batch processing"},
                                           {"type": "localImage", "path": "/fictional/chart.png"}]
        rows.insert(3, message("user", "# AGENTS.md instructions\n<INSTRUCTIONS>INJECTED_SENTINEL</INSTRUCTIONS>"))
        rows.insert(4, row("event_msg", {"type": "item_completed", "turn_id": "build", "item": {"type": "CommandExecution", "id": "tool-a",
                          "command": ["python3", "check.py"], "aggregated_output": "TOOL_DETAIL_SENTINEL", "exit_code": 0, "status": "completed"}}))
        rows += turn("invoke", "Use the skill at FBN-summary-skill/SKILL.md", minute=2, amount=800)
        rows += turn("review", '<send_user_message_question_reply>[{"question":"Which range?","answer":"include both"}]</send_user_message_question_reply>', minute=4, amount=700)
        rows += turn("feedback", "outcome: accepted", minute=6, amount=600)
        rows += turn("share", "Please export the summary", minute=8, amount=500)
        rows += turn("fix", "That is wrong; please fix the output", minute=10, amount=30)
        rows += turn("goal", '<codex_internal_context source="goal"><objective>Keep all source logs unchanged</objective>INTERNAL_SENTINEL</codex_internal_context>', minute=12, amount=20)
        path = self.source(rows=rows)
        before = path.read_bytes()
        self.run_batch()
        record = self.records()[0]
        self.assertEqual(record["usage"]["resources"]["total_tokens"], 150)
        self.assertEqual(record["usage"]["turns"], 3)
        self.assertEqual(record["conversation"]["coverage"]["user_instructions"], 3)
        self.assertEqual(record["conversation"]["coverage"]["assistant_messages"], 6)
        self.assertEqual(record["conversation"]["coverage"]["attachment_references"], 1)
        self.assertEqual(record["capture"]["source_coverage"]["excluded_control_turns"], 4)
        self.assertEqual(record["nature"]["suggested_interaction_lens"]["correction"], 1)
        self.assertEqual(record["nature"]["interaction_lens"]["correction"], 0)
        self.assertIsNotNone(record["conversation"]["user_reactions"][0]["responds_to"])
        self.assertIn("TOOL_DETAIL_SENTINEL", canonical(record))
        self.assertIn("Build FBN-summary-skill", record["nature"]["description"]["initial_request"])
        self.assertFalse(record["nature"]["description"]["independent_ai_assessment"])
        for excluded in ("INJECTED_SENTINEL", "INTERNAL_SENTINEL", "outcome: accepted", "Output for invoke", "Output for review", "Output for share"):
            self.assertNotIn(excluded, canonical(record))
        self.assertEqual(path.read_bytes(), before)

    def test_unchanged_then_appended_activity_updates_one_full_history(self):
        path = self.source()
        created = self.run_batch()["results"][0]
        output = Path(created["summary_path"])
        before, modified = output.read_bytes(), output.stat().st_mtime_ns
        with mock.patch.object(batch_summary, "load_snapshot", side_effect=AssertionError("Unchanged files must not be parsed")):
            unchanged = self.run_batch()["results"][0]
        self.assertEqual(unchanged["status"], "unchanged")
        self.assertEqual(output.stat().st_mtime_ns, modified)
        self.assertEqual(output.read_bytes(), before)
        self.append(path, turn("second-task", "Now plan a trip", minute=3, amount=40))
        updated = self.run_batch()["results"][0]
        self.assertEqual(updated["status"], "updated")
        self.assertEqual(updated["summary_id"], created["summary_id"])
        self.assertEqual(updated["revision"], 2)
        record = self.records()[0]
        self.assertEqual(record["usage"]["resources"]["total_tokens"], 140)
        self.assertEqual(record["conversation"]["coverage"]["user_instructions"], 2)
        self.assertEqual(record["created_at"], json.loads(before)["created_at"])
        self.assertEqual(len(self.records()), 1)
        self.assertEqual(self.run_batch()["counts"]["unchanged"], 1)

    def test_rewritten_source_is_detected_even_with_same_size_and_mtime(self):
        path = self.source()
        self.run_batch()
        stat = path.stat()
        path.write_bytes(path.read_bytes().replace(b"Write a report", b"Draft a report"))
        os.utime(str(path), ns=(stat.st_atime_ns, stat.st_mtime_ns))
        self.assertEqual(self.run_batch()["counts"]["updated"], 1)
        self.assertEqual(self.records()[0]["nature"]["description"]["initial_request"], "Draft a report")

    def test_active_partial_unknown_and_malformed_sources_do_not_stop_healthy_ones(self):
        self.source()
        self.source("active.jsonl", "active", turn("busy", "Keep working", "active", terminal=None))
        partial = self.source("partial.jsonl", "partial", turn("work", "Report", "partial"))
        with partial.open("a") as stream:
            stream.write('{"type":"event_msg"')
        self.source("unknown.jsonl", "unknown", [row("turn_context", {"turn_id": "unknown"})])
        malformed = self.source("bad-record.jsonl", "bad-record", turn("work", "Report", "bad-record"))
        with malformed.open("a") as stream:
            stream.write('MALFORMED_CONTENT_SENTINEL\n')
        (self.sessions/"bad-header.jsonl").write_text("MALFORMED_HEADER_SENTINEL\n")
        result = self.run_batch()
        self.assertEqual(result["counts"]["created"], 1)
        self.assertEqual(result["counts"]["skipped"], 3)
        self.assertEqual(result["counts"]["failed"], 2)
        reasons = {r.get("reason") for r in result["results"]}
        self.assertTrue({"active_session", "incomplete_source_line", "incomplete_turn_history", "malformed_source_records", "invalid_or_unreadable_header"} <= reasons)
        self.assertNotIn("MALFORMED_CONTENT_SENTINEL", canonical(result))
        self.assertNotIn("MALFORMED_HEADER_SENTINEL", canonical(result))
        self.assertEqual(len(self.records()), 1)

    def test_interrupted_terminal_is_preserved_and_active_control_is_deferred(self):
        path = self.source(rows=turn("stopped", "Build a report", terminal="turn_aborted"))
        self.assertEqual(self.run_batch()["counts"]["created"], 1)
        record = self.records()[0]
        self.assertEqual(record["session"]["final_status"], "interrupted")
        self.assertEqual(record["session"]["status_counts"], {"interrupted": 1})
        self.assertEqual(record["feedback"]["outcome"], "unknown")
        self.append(path, turn("summary", "$fbn-task-summary", minute=3, terminal=None))
        self.assertEqual(self.run_batch()["results"][0]["reason"], "active_session")
        self.assertEqual(self.records()[0], record)

    def test_active_append_does_not_consume_activity_before_it_finishes(self):
        path = self.source()
        self.run_batch()
        self.append(path, turn("later", "Add an appendix", minute=3, amount=25, terminal=None))
        self.assertEqual(self.run_batch()["counts"]["skipped"], 1)
        self.append(path, [row("event_msg", {"type": "task_complete", "turn_id": "later"}, 5)])
        self.assertEqual(self.run_batch()["counts"]["updated"], 1)
        self.assertEqual(self.records()[0]["usage"]["resources"]["total_tokens"], 125)
        self.assertEqual(self.records()[0]["revision"], 2)

    def test_native_duplicates_and_missing_usage_remain_correctly_scoped(self):
        rows = turn("work", "Write a report")
        rows.append(next(r for r in rows if r["type"] == "token_usage_record"))
        rows += [r for r in turn("missing", "Review the report", minute=3) if r["type"] != "token_usage_record"]
        self.source(rows=rows)
        self.run_batch()
        record = self.records()[0]
        self.assertEqual(record["usage"]["resources"]["total_tokens"], 100)
        self.assertEqual(record["usage"]["resource_coverage"]["status"], "partial_lower_bound")

    def test_duplicate_files_are_not_duplicate_sessions_and_conflicts_fail_closed(self):
        path = self.source()
        duplicate = self.sessions/"nested/copy.jsonl"
        duplicate.parent.mkdir()
        duplicate.write_bytes(path.read_bytes())
        result = self.run_batch()
        self.assertEqual(result["counts"]["created"], 1)
        self.assertEqual(result["results"][1]["reason"], "duplicate_session_source")
        self.append(duplicate, turn("later", "Another objective", minute=3))
        result = self.run_batch()
        self.assertEqual(result["counts"]["failed"], 2)
        self.assertEqual(self.records()[0]["revision"], 1)

    def test_single_task_frozen_range_state_and_source_files_are_unchanged(self):
        path = self.source(rows=turn("first", "Write a report")+turn("second", "Plan a trip", minute=3, amount=40))
        service = SummaryService(self.out, self.root/"codex")
        draft = service.prepare(session_file=path, from_turn="t1", invocation_turn="t2")
        saved = service.save(draft["summary_id"], True, control_turn="none")
        protected = [path, service.store.path, Path(saved["summary_path"])]
        before = {p: p.read_bytes() for p in protected}
        self.run_batch()
        self.assertEqual({p: p.read_bytes() for p in protected}, before)
        self.assertEqual(self.records()[0]["usage"]["resources"]["total_tokens"], 140)
        self.assertEqual(saved["summary"]["usage"]["resources"]["total_tokens"], 100)
        self.assertEqual(service.store.get(saved["summary_id"])["private"]["work_turns"], ["first"])
        amended = service.save(saved["summary_id"], amend=True, control_turn="none")
        self.assertEqual(amended["summary"]["usage"]["resources"]["total_tokens"], 100)

    def test_failed_atomic_publication_is_recovered_without_new_revision(self):
        self.source()
        self.source("b.jsonl", "example-b", turn("other", "Plan a trip", "example-b"))
        original = batch_summary.atomic_write
        writes = []
        def fail_once(path, record):
            writes.append(path)
            if len(writes) == 1:
                raise OSError("PRIVATE_ERROR_SENTINEL")
            return original(path, record)
        with mock.patch.object(batch_summary, "atomic_write", side_effect=fail_once):
            result = self.run_batch()
        self.assertEqual(result["counts"]["failed"], 1)
        self.assertEqual(result["counts"]["created"], 1)
        self.assertNotIn("PRIVATE_ERROR_SENTINEL", canonical(result))
        recovered = self.run_batch()
        self.assertEqual(recovered["recovered"], 1)
        self.assertEqual(recovered["counts"]["unchanged"], 2)
        self.assertEqual(len(self.records()), 2)
        self.assertTrue(all(r["revision"] == 1 for r in self.records()))

    def test_deleted_or_modified_output_is_restored_without_recounting(self):
        self.source()
        result = self.run_batch()["results"][0]
        path = Path(result["summary_path"])
        before = path.read_bytes()
        for mutation in (lambda: path.unlink(), lambda: path.write_text("damaged")):
            mutation()
            self.assertEqual(self.run_batch()["counts"]["restored"], 1)
            self.assertEqual(path.read_bytes(), before)
        self.assertEqual(self.records()[0]["revision"], 1)

    def test_source_change_during_read_is_deferred(self):
        path = self.source()
        load = batch_summary.load_snapshot
        def change_source(*args):
            snapshot = load(*args)
            self.append(path, turn("later", "Another task", minute=3))
            return snapshot
        with mock.patch.object(batch_summary, "load_snapshot", side_effect=change_source):
            self.assertEqual(self.run_batch()["results"][0]["reason"], "source_changed_during_read")
        self.assertFalse(self.records())
        self.assertEqual(self.run_batch()["counts"]["created"], 1)

    def test_private_permissions_and_redacted_projection(self):
        self.source(rows=turn("work", "PRIVATE_PROMPT_SENTINEL"))
        self.run_batch()
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o700)
        self.assertEqual((self.out/".fbn-batch-state.sqlite3").stat().st_mode & 0o777, 0o600)
        record = self.records()[0]
        path = next(self.out.glob("session-*.json"))
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(ValueError):
            share_projection(record)  # A task exporter must not mislabel a session as a task.
        shared = session_share_projection(record)
        self.assertEqual(shared["scope"]["type"], "session")
        self.assertNotIn("task", shared)
        self.assertNotIn("PRIVATE_PROMPT_SENTINEL", canonical(shared))
        self.assertNotIn("source_sha256", canonical(shared))
        self.assertNotIn("tool_names", canonical(shared))

    def test_source_symlinks_are_not_followed_and_output_cannot_overlap_source(self):
        outside = self.root/"outside.jsonl"
        outside.write_bytes(self.source().read_bytes())
        (self.sessions/"linked.jsonl").symlink_to(outside)
        self.assertEqual(self.run_batch()["counts"]["created"], 1)
        self.assertIn("not_regular_source", {r.get("reason") for r in self.run_batch()["results"]})
        with self.assertRaises(ValueError):
            process_batch(self.sessions, self.sessions/"output")
        with self.assertRaises(ValueError):
            process_batch(self.sessions, self.root)

    def test_batch_uses_no_network_subprocess_or_interactive_input(self):
        self.source()
        links = self.link_list(["codex://threads/example-a"])
        with mock.patch.object(socket, "socket", side_effect=AssertionError("No network")), \
             mock.patch.object(subprocess, "run", side_effect=AssertionError("No subprocess")), \
             mock.patch("builtins.input", side_effect=AssertionError("No questions")):
            self.assertEqual(self.run_batch()["counts"]["created"], 1)
            self.assertEqual(self.run_links(links)["counts"]["unchanged"], 1)

    def test_extracted_archive_runs_from_any_working_directory_and_returns_failures(self):
        archive_path = self.root/"skill.zip"
        with zipfile.ZipFile(str(archive_path), "w") as archive:
            for path in BUNDLE.rglob("*"):
                if path.is_file() and path.suffix not in {".zip", ".pyc"} and "__pycache__" not in path.parts:
                    archive.write(str(path), str(Path("fbn-task-summary")/path.relative_to(BUNDLE)))
        extracted = self.root/"extracted"
        with zipfile.ZipFile(str(archive_path)) as archive:
            archive.extractall(str(extracted))
        self.source()
        self.source("nested/b.jsonl", "example-b", turn("work", "Plan a trip", "example-b"))
        (self.sessions/"bad.jsonl").write_text("malformed\n")
        helper = extracted/"fbn-task-summary/scripts/fbn_batch_summary.py"
        env = dict(os.environ, PYTHONPATH="", PYTHONDONTWRITEBYTECODE="1", CODEX_THREAD_ID="unused-active-chat")
        result = subprocess.run([sys.executable, str(helper), "--sessions-dir", str(self.sessions), "--output-dir", str(self.out)],
                                cwd=self.root, env=env, text=True, capture_output=True, input="")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["counts"]["created"], 2)
        self.assertEqual(report["counts"]["failed"], 1)
        (self.sessions/"bad.jsonl").unlink()
        again = subprocess.run([sys.executable, str(helper), "--sessions-dir", str(self.sessions), "--output-dir", str(self.out)],
                               cwd=self.root, env=env, text=True, capture_output=True, input="")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertEqual(json.loads(again.stdout)["counts"]["unchanged"], 2)
        home = self.root/"portable-codex"
        home.mkdir()
        self.sessions.rename(home/"sessions")
        links = self.link_list(["codex://threads/example-a", "codex://threads/example-b"])
        for input_args in ([str(links)], ["--input", str(links)]):
            listed = subprocess.run([sys.executable, str(helper)]+input_args+["--codex-home", str(home), "--output-dir", str(self.out)],
                                    cwd=extracted, env=env, text=True, capture_output=True, input="")
            self.assertEqual(listed.returncode, 0, listed.stderr)
            report = json.loads(listed.stdout)
            self.assertEqual(report["selection"]["mode"], "deeplink_list")
            self.assertEqual(report["counts"]["unchanged"], 2)


if __name__ == "__main__":
    unittest.main()
