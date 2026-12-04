from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fbn.session_analysis.codex_context import resolve_codex_context
from fbn.session_analysis.input import InputError
from tests.session_analysis.test_capture import controls, rollout


class CodexContextTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.session = "fictional-memory-session"
        self.path = self.home / "sessions" / ("rollout-" + self.session + ".jsonl")
        self.path.parent.mkdir()
        self.rows = rollout() + controls()[:-1]
        self.write()

    def write(self, rows=None):
        self.path.write_text("".join(json.dumps(row) + "\n" for row in (self.rows if rows is None else rows)))

    def resolve(self, **values):
        environment = {"CODEX_THREAD_ID": self.session, "CODEX_HOME": str(self.home)}
        environment.update(values)
        return resolve_codex_context(environ=environment)

    def test_exact_runtime_thread_freezes_entire_invocation_outside_work(self):
        context = self.resolve()
        self.assertEqual((context.path, context.session_id, context.turn_id), (self.path.resolve(), self.session, "invocation"))
        captured = context.reader()
        self.assertEqual(captured["summary"]["usage"]["turns"], 1)
        self.assertEqual(len(captured["packet"]["messages"]), 2)
        self.assertNotIn("Will I use", json.dumps(captured["packet"]))
        self.assertNotIn(self.session, repr(context))
        self.assertEqual(list(self.home.rglob("*.jsonl")), [self.path])

    def test_missing_invalid_or_conflicting_runtime_identity_is_rejected(self):
        for environment in ({}, {"CODEX_THREAD_ID": "../secret"},
                            {"CODEX_THREAD_ID": self.session, "CODEX_SESSION_ID": "other"}):
            with self.subTest(environment=environment), self.assertRaises(InputError) as error:
                resolve_codex_context(environ=environment, codex_home=self.home)
            self.assertNotIn("secret", str(error.exception))
        self.assertEqual(self.resolve(CODEX_SESSION_ID=self.session).session_id, self.session)

    def test_missing_or_ambiguous_exact_transcript_never_selects_newest(self):
        with self.assertRaises(InputError):
            self.resolve(CODEX_THREAD_ID="unlisted")
        archived = self.home / "archived_sessions"
        archived.mkdir()
        (archived / self.path.name).write_bytes(self.path.read_bytes())
        with self.assertRaises(InputError) as error:
            self.resolve()
        self.assertEqual(error.exception.code, "codex_transcript_unavailable")
        self.assertNotIn(str(self.path), str(error.exception))

    def test_mismatched_header_and_subagent_sources_are_rejected(self):
        for updates in ({"id": "other"}, {"source": "subagent"}, {"source": {"subagent": {"parent_thread_id": "other"}}}):
            rows = deepcopy(self.rows)
            rows[0]["payload"].update(updates)
            self.write(rows)
            with self.subTest(updates=updates), self.assertRaises(InputError):
                self.resolve()

    def test_completed_aborted_missing_or_ambiguous_current_boundary_is_rejected(self):
        cases = [rollout(), rollout() + controls(), self.rows[:6] + self.rows[7:],
                 self.rows + [deepcopy(self.rows[6])],
                 self.rows + [{"type": "event_msg", "payload": {"type": "task_started", "turn_id": "other"}}],
                 self.rows + [{"type": "turn_context", "payload": {"turn_id": "other"}}]]
        for event in ("task_aborted", "turn_aborted"):
            cases.append(self.rows + [{"type": "event_msg", "payload": {"type": event, "turn_id": "invocation"}}])
        for rows in cases:
            with self.subTest(rows=rows):
                self.write(rows)
                with self.assertRaises(InputError) as error:
                    self.resolve()
                self.assertEqual(error.exception.code, "codex_invocation_boundary_unavailable")

    def test_missing_turn_context_or_unclosed_earlier_work_is_rejected(self):
        for rows in (self.rows[:7] + self.rows[8:], self.rows[:5] + self.rows[6:]):
            self.write(rows)
            with self.assertRaises(InputError):
                self.resolve()

    def test_reread_permits_later_feedback_turns_without_expanding_work(self):
        context = self.resolve()
        original = context.reader()
        later = deepcopy(controls())
        for row in later:
            if "turn_id" in row["payload"]:
                row["payload"]["turn_id"] = "feedback"
        self.write(rollout() + controls() + later)
        self.assertEqual(context.reader()["packet"], original["packet"])

    def test_reread_rejects_changed_prefix_boundary_identity_or_deleted_source(self):
        context = self.resolve()
        for row_index, field, value in ((3, "content", "Changed prior work"), (6, "turn_id", "other"), (0, "id", "other")):
            rows = deepcopy(self.rows)
            rows[row_index]["payload"][field] = value
            self.write(rows)
            with self.subTest(index=row_index), self.assertRaises(InputError):
                context.reader()
        rows = deepcopy(self.rows)
        rows[6]["timestamp"] = "2026-11-05T09:02:00+08:00"
        self.write(rows)
        with self.assertRaisesRegex(InputError, "codex_source_changed"):
            context.reader()
        self.path.unlink()
        with self.assertRaisesRegex(InputError, "codex_transcript_unavailable"):
            context.reader()

    def test_incomplete_or_malformed_records_never_expose_source(self):
        for raw in (b"private-source", self.path.read_bytes() + b"{bad}\n"):
            self.path.write_bytes(raw)
            with self.assertRaises(InputError) as error:
                self.resolve()
            self.assertNotIn("private-source", str(error.exception))

    def test_reader_forwards_evidence_limit(self):
        with self.assertRaisesRegex(InputError, "evidence_too_large"):
            self.resolve().reader(max_chars=1)


if __name__ == "__main__":
    unittest.main()
