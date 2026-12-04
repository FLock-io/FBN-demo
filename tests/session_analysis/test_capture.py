from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from fbn.session_analysis.config import ModelProfile
from fbn.session_analysis.input import InputError, SessionInput, capture_session, matched_review
from fbn.session_analysis.submission import build_submission
from tests.task_analytics.test_pipeline import fixture


def rollout():
    rows = [
        {"type": "session_meta", "payload": {"id": "fictional-memory-session", "model_provider": "openai", "originator": "codex_cli_rs", "cli_version": "0.162.0"}},
        {"type": "event_msg", "payload": {"type": "task_started", "turn_id": "work"}},
        {"type": "turn_context", "payload": {"turn_id": "work", "model": "gpt-6.1-sol", "effort": "high"}},
        {"type": "response_item", "payload": {"type": "message", "role": "user", "content": "Write a fictional report."}},
        {"type": "response_item", "payload": {"type": "message", "role": "assistant", "phase": "final", "content": "The fictional draft is ready."}},
        {"type": "event_msg", "payload": {"type": "task_complete", "turn_id": "work"}},
    ]
    for index, row in enumerate(rows):
        row["timestamp"] = "2026-11-05T09:00:%02d+08:00" % index
    return rows


def controls():
    rows = [
        {"type": "event_msg", "payload": {"type": "task_started", "turn_id": "invocation"}},
        {"type": "turn_context", "payload": {"turn_id": "invocation", "model": "gpt-6-astra", "effort": "max"}},
        {"type": "response_item", "payload": {"type": "message", "role": "user", "content": "$fbn-session-analysis"}},
        {"type": "response_item", "payload": {"type": "message", "role": "assistant", "phase": "final", "content": "Will I use this result?"}},
        {"type": "event_msg", "payload": {"type": "task_complete", "turn_id": "invocation"}},
    ]
    for index, row in enumerate(rows):
        row["timestamp"] = "2026-11-05T09:01:%02d+08:00" % index
    return rows


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / "source.jsonl"

    def tearDown(self):
        self.temp.cleanup()

    def write(self, rows):
        self.path.write_text("".join(json.dumps(row) + "\n" for row in rows))

    def test_raw_capture_stays_in_memory_and_cutoff_excludes_invocation(self):
        self.write(rollout() + controls())
        result = capture_session(SessionInput(self.path, mode="in-session", cutoff_at="2026-11-05T09:01:00+08:00"))
        self.assertEqual(result["summary"]["usage"]["turns"], 1)
        self.assertEqual(len(result["packet"]["messages"]), 2)
        self.assertNotIn("Will I use", json.dumps(result["packet"]))
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_recorded_work_model_survives_capture_and_submission(self):
        analysis = {"schema": "fbn-session-analytics-1", "quality": {"processing_status": "complete"}}
        for model in ("gpt-5.6-luna", "gpt-5.5", "Future-model-v7.4-preview"):
            with self.subTest(model=model):
                rows = rollout()
                rows[2]["payload"]["model"] = model
                self.write(rows)
                summary = capture_session(SessionInput(self.path))["summary"]
                record = build_submission(summary, analysis, ModelProfile(), [])
                self.assertEqual(record["work_setup"][0]["model"], model)
                self.assertEqual(record["setup_segments"][0]["setup"]["model"], model)
                self.assertEqual(record["provenance"]["evaluator"]["model"], "gpt-6-luna")
                self.assertNotIn("unknown_configuration", record["quality"]["warning_codes"])

    def test_completed_control_only_append_retains_eligible_fingerprint(self):
        self.write(rollout())
        first = capture_session(SessionInput(self.path))
        self.write(rollout() + controls())
        second = capture_session(SessionInput(self.path))
        self.assertNotEqual(first["file_sha256"], second["file_sha256"])
        self.assertEqual(first["eligible_fingerprint"], second["eligible_fingerprint"])
        self.assertEqual(first["packet"], second["packet"])

    def test_native_fbn_calls_exclude_prior_control_turn_without_skill_text(self):
        self.write(rollout())
        original = capture_session(SessionInput(self.path))
        tool_records = (
            {"type": "response_item", "payload": {"type": "function_call",
             "name": "mcp__fbn__summarize_current_session", "call_id": "fictional-call", "arguments": "{}"}},
            {"type": "event_msg", "payload": {"type": "item_completed", "item": {
             "type": "McpToolCall", "id": "fictional-call", "server": "fbn", "tool": "summarize_current_session"}}},
        )
        for tool_record in tool_records:
            with self.subTest(record_type=tool_record["type"]):
                previous = controls()
                previous[2]["payload"]["content"] = "Please summarise this conversation now."
                tool_record["timestamp"] = "2026-11-05T09:01:03+08:00"
                previous.insert(-1, tool_record)
                self.write(rollout() + previous)
                actual = capture_session(SessionInput(self.path))
                self.assertEqual(actual["summary"]["usage"]["turns"], 1)
                self.assertEqual(actual["packet"], original["packet"])
                self.assertEqual(actual["eligible_fingerprint"], original["eligible_fingerprint"])

    def test_discussing_native_fbn_tool_or_testing_it_through_shell_is_work(self):
        rows = controls()
        rows[2]["payload"]["content"] = "Explain how mcp__fbn__summarize_current_session is implemented."
        rows.insert(-1, {"type": "response_item", "timestamp": "2026-11-05T09:01:03+08:00", "payload": {
            "type": "function_call", "name": "exec_command", "call_id": "fictional-test-call",
            "arguments": json.dumps({"cmd": "python3 -m unittest tests_for_mcp__fbn__summarize_current_session"})}})
        self.write(rollout() + rows)
        actual = capture_session(SessionInput(self.path))
        self.assertEqual(actual["summary"]["usage"]["turns"], 2)
        self.assertEqual(len(actual["packet"]["messages"]), 4)

    def test_active_control_turn_does_not_block_but_unfinished_work_does(self):
        self.write(rollout() + controls()[:-1])
        self.assertEqual(capture_session(SessionInput(self.path))["summary"]["usage"]["turns"], 1)
        self.write(rollout()[:-1])
        with self.assertRaises(InputError) as caught:
            capture_session(SessionInput(self.path))
        self.assertEqual(caught.exception.code, "unfinished_work")

    def test_explicit_cutoff_required_and_never_marks_active_work_complete(self):
        self.write(rollout())
        with self.assertRaises(InputError) as caught:
            capture_session(SessionInput(self.path, mode="in-session"))
        self.assertEqual(caught.exception.code, "explicit_cutoff_required")
        with self.assertRaises(InputError) as caught:
            capture_session(SessionInput(self.path, mode="in-session", cutoff_at="2026-11-05T09:00:05+08:00"))
        self.assertEqual(caught.exception.code, "unfinished_work")

    def test_overlong_source_deferred_without_truncation(self):
        data = fixture()
        data["conversation"]["messages"][0]["text"] = "x" * 100
        with self.assertRaises(InputError) as caught:
            capture_session(SessionInput(summary=data), max_chars=50)
        self.assertEqual(caught.exception.code, "evidence_too_large")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_saved_summary_stable_identity_and_matching_reviews(self):
        data = fixture()
        normalized = capture_session(SessionInput(summary=data))
        review = {"source": "user_review", "summary_id": data["summary_id"], "revision": data["revision"],
                  "source_sha256": normalized["file_sha256"], "will_use": True, "happy_with_work": "positive", "worked_score": 5}
        source = SessionInput(summary=data, review=review)
        self.assertEqual(matched_review(source, normalized)["worked_score"], 5)
        stale = dict(review, revision=1)
        self.assertIsNone(matched_review(SessionInput(summary=data, review=stale), normalized))

    def test_task_summary_cannot_be_relabelled_and_malformed_lines_are_safe(self):
        data = fixture()
        data["schema"] = "fbn-task-summary-1"
        with self.assertRaises(InputError) as caught:
            capture_session(SessionInput(summary=data))
        self.assertEqual(caught.exception.code, "session_scope_required")
        self.write(rollout())
        with self.path.open("a") as stream:
            stream.write("FICTIONAL_PRIVATE_MARKER\n")
        with self.assertRaises(InputError) as caught:
            capture_session(SessionInput(self.path))
        self.assertNotIn("FICTIONAL_PRIVATE_MARKER", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
