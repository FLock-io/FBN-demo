"""Claude Code session logs: dialogue, measurements, format changes and live binding."""
import json
from pathlib import Path
import tempfile
import unittest

from fbn.session_analysis.capture.claude_code import ClaudeSessionError, session_log
from fbn.session_analysis.config import resolve_profile
from fbn.session_analysis.input import InputError, SessionInput, capture_claude_code_session, capture_session
from fbn.session_analysis.submission import _setup, _usage

# Fictional session identifiers, spelled so that the privacy check finds none in the source.
SESSION = "-".join(("0f0e0d0c", "1111", "4222", "8333", "444455556666"))
OTHER_SESSION = SESSION.replace("0f0e0d0c", "a" * 8)


class Log:
    """Build a fictional log with the record shapes Claude Code writes."""

    def __init__(self, session=SESSION):
        self.session, self.rows, self.last, self.clock = session, [], None, 0

    def add(self, kind, message=None, parent=..., **fields):
        self.clock += 1
        key = "00000000-0000-4000-8000-%012d" % (len(self.rows) + 1)
        row = {"type": kind, "uuid": key, "parentUuid": self.last if parent is ... else parent,
               "sessionId": self.session, "isSidechain": False, "version": "2.1.300",
               "timestamp": "2026-03-01T10:%02d:%02d.000Z" % divmod(self.clock, 60)}
        if message is not None:
            row["message"] = message
        row.update(fields)
        self.rows.append(row)
        self.last = key
        return key

    def user(self, content, **fields):
        return self.add("user", {"role": "user", "content": content}, **fields)

    def reply(self, *blocks, request="req-1", stop="end_turn", model="claude-opus-4-8", effort="high", usage=..., **fields):
        """Claude Code writes one record per content block and repeats the usage on each."""
        if usage is ...:
            usage = {"input_tokens": 10, "cache_creation_input_tokens": 20, "cache_read_input_tokens": 70,
                     "output_tokens": 30, "output_tokens_details": {"thinking_tokens": 12}}
        for block in blocks:
            block = {"type": "text", "text": block} if isinstance(block, str) else block
            self.add("assistant", {"id": "msg-" + request, "role": "assistant", "model": model, "content": [block],
                                   "stop_reason": stop, "usage": usage}, requestId=request, effort=effort, **fields)

    def tool(self, name, request="req-1", value=None, result="Fictional output", **fields):
        self.reply({"type": "tool_use", "id": "call-" + request, "name": name, "input": value or {}},
                   request=request, stop="tool_use", **fields)
        self.user([{"type": "tool_result", "tool_use_id": "call-" + request, "content": result}], toolUseResult={})

    def raw(self):
        return "".join(json.dumps(row) + "\n" for row in self.rows).encode()


def capture(log, **options):
    raw = log if isinstance(log, bytes) else log.raw()
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "fictional.jsonl"
        path.write_bytes(raw)
        return capture_session(SessionInput(session_file=path, source_harness="claude-code", **options))["summary"]


def texts(summary):
    return [(row["ref"], row["role"], row["kind"], row["text"]) for row in summary["conversation"]["messages"]]


def two_turns():
    log = Log()
    log.user("Fix the fictional parser.")
    log.reply("Looking now.", stop="tool_use")
    log.tool("Read", value={"file_path": "/fictional/parser.py"})
    log.tool("Bash", request="req-2")
    log.reply("Parser fixed.", request="req-3")
    log.user("Add a test too.")
    log.reply("Test added.", request="req-4", model="claude-sonnet-4-6", effort="low")
    return log


class ClaudeCodeCaptureTests(unittest.TestCase):
    def assert_code(self, code, action):
        with self.assertRaises(InputError) as caught:
            action()
        self.assertEqual(caught.exception.code, code)

    def test_reads_dialogue_settings_tools_and_tokens(self):
        summary = capture(two_turns())
        self.assertEqual(texts(summary), [
            ("m1", "user", "task_request", "Fix the fictional parser."), ("m2", "assistant", "assistant_update", "Looking now."),
            ("m3", "assistant", "assistant_final", "Parser fixed."), ("m4", "user", "followup", "Add a test too."),
            ("m5", "assistant", "assistant_final", "Test added.")])
        self.assertEqual(summary["usage"]["tool_names"], {"read_file": 1, "shell": 1})
        self.assertEqual((summary["usage"]["turns"], summary["usage"]["user_followups"]), (2, 1))
        # Records of one request repeat its usage, which must be counted once.
        self.assertEqual(summary["usage"]["resources"], {
            "input_tokens": 400, "cached_input_tokens": 280, "output_tokens": 120,
            "reasoning_output_tokens": 48, "total_tokens": 520})
        self.assertEqual(summary["usage"]["resource_coverage"], {"status": "recorded_turns"})
        segments = summary["configuration"]["segments"]
        self.assertEqual([(row["configuration"]["model"], row["configuration"]["effort"], row["turns"]) for row in segments],
                         [("claude-opus-4-8", "high", 1), ("claude-sonnet-4-6", "low", 1)])
        setup = _setup(segments[0]["configuration"], summary["configuration"]["harness"])
        self.assertEqual((setup["harness"], setup["provider"], setup["runtime_version"]), ("claude-code", "anthropic", "2.1.300"))
        self.assertEqual(summary["session"]["final_status"], "completed")
        self.assertGreater(summary["session"]["elapsed_minutes"], 0)

    def test_leaves_injected_content_out_of_the_dialogue(self):
        log = Log()
        log.user("<command-name>/model</command-name>\n<command-message>model</command-message>\n<command-args></command-args>")
        log.user("<local-command-stdout>Set model</local-command-stdout>")
        log.user([{"type": "text", "text": "<ide_opened_file>The user opened /private/notes.txt</ide_opened_file>"},
                  {"type": "text", "text": "Explain <system-reminder> tags in the docs."},
                  {"type": "image", "source": {}}])
        log.user("Private reminder", isMeta=True)
        log.add("attachment", attachment={"type": "queued_command", "commandMode": "prompt", "prompt": "Private peer note",
                                          "isMeta": True, "origin": {"kind": "peer"}})
        log.reply("Working.", stop="tool_use")
        log.add("attachment", attachment={"type": "queued_command", "commandMode": "prompt",
                                          "prompt": [{"type": "text", "text": "Keep it short."}], "origin": {"kind": "human"}})
        log.reply("Private subagent text", request="side", isSidechain=True)
        log.user("<task-notification>Private result</task-notification>", origin={"kind": "task-notification"})
        log.reply("Explained.", request="req-2")
        log.user("/fictional-skill", isMeta=True)
        log.user("<command-message>review</command-message>\n<command-name>/review</command-name>\n<command-args>the docs</command-args>")
        log.reply("Reviewed.", request="req-3")
        summary = capture(log)
        self.assertEqual([row[3] for row in texts(summary)], [
            "Explain <system-reminder> tags in the docs.", "Working.", "Keep it short.", "Explained.",
            "/review the docs", "Reviewed."])
        self.assertEqual(len(summary["conversation"]["messages"][0]["attachments"]), 1)
        self.assertEqual(summary["usage"]["turns"], 2)
        self.assertNotIn("rivate", json.dumps(summary))

    def test_follows_the_active_branch_across_rewinds_parallel_tools_and_compaction(self):
        log = Log()
        first = log.user("Draft the fictional plan.")
        log.reply({"type": "tool_use", "name": "Read", "input": {}}, stop="tool_use")
        parallel = log.last
        log.reply({"type": "tool_use", "name": "Read", "input": {}}, stop="tool_use")
        log.user([{"type": "tool_result", "content": "one"}], parent=parallel)
        log.user([{"type": "tool_result", "content": "two"}])
        log.reply("Plan drafted.", request="req-2")
        kept = log.last
        log.user("Abandoned request.")
        log.reply("Abandoned answer.", request="req-3")
        log.user("Shorten the plan.", parent=kept)
        log.reply("Plan shortened.", request="req-4")
        log.add("system", parent=None, subtype="compact_boundary", logicalParentUuid=log.last)
        log.user("Private summary", isCompactSummary=True, isVisibleInTranscriptOnly=True)
        log.user("Publish it.")
        log.reply("Published.", request="req-5")
        summary = capture(log)
        self.assertEqual([row[3] for row in texts(summary)], [
            "Draft the fictional plan.", "Plan drafted.", "Shorten the plan.", "Plan shortened.", "Publish it.", "Published."])
        self.assertEqual(summary["usage"]["tool_names"], {"read_file": 2})
        self.assertTrue(summary["capture"]["abandoned_branches"])
        # Rewinding to the first prompt starts over from the root.
        log.user("Start again.", parent=None)
        log.reply("Restarted.", request="req-6")
        self.assertEqual([row[3] for row in texts(capture(log))], ["Start again.", "Restarted."])
        self.assertIsNotNone(first)

    def test_statuses(self):
        log = two_turns()
        log.user("Now rename it.")
        log.tool("Edit", request="req-5")
        log.user([{"type": "text", "text": "[Request interrupted by user for tool use]"}])
        summary = capture(log)
        self.assertEqual(summary["session"]["final_status"], "interrupted")
        self.assertNotIn("interrupted by user", json.dumps(summary["conversation"]))
        log.user("Try again.")
        log.reply("API Error: fictional", request="req-6", model="<synthetic>", isApiErrorMessage=True, stop="stop_sequence")
        summary = capture(log)
        self.assertEqual(summary["session"]["status_counts"], {"completed": 2, "interrupted": 2})
        self.assertNotIn("<synthetic>", json.dumps(summary))
        log.user("Once more.")
        log.tool("Edit", request="req-7")
        self.assert_code("unfinished_work", lambda: capture(log))
        self.assertEqual(capture(log, cutoff_at="2026-03-01T11:00:00Z")["usage"]["turns"], 4)

    def test_changed_fields_become_unknown_instead_of_guessed(self):
        """Anthropic can change the format in any release."""
        log = two_turns()
        for row in log.rows:
            row["version"] = {"major": 3}
            row["timestamp"] = 1700000000
            row["parentUuid"] = {"id": row["parentUuid"]}
            if row["type"] == "assistant":
                row["effort"] = {"level": "high"}
                row["requestId"] = None
                row["message"].update(model=None, usage={"tokens": 5}, stop_reason={"kind": "done"})
        summary = capture(log)
        self.assertEqual(len(texts(summary)), 5)
        self.assertEqual(summary["session"], {"started_at": None, "ended_at": None, "elapsed_minutes": None,
                                              "final_status": None, "interval_complete": True, "status_counts": {"unknown": 2}})
        self.assertTrue(all(value is None for value in summary["usage"]["resources"].values()))
        self.assertEqual(summary["usage"]["resource_coverage"], {"status": "unavailable"})
        setup = _setup(summary["configuration"]["segments"][0]["configuration"], summary["configuration"]["harness"])
        self.assertEqual(setup, {"harness": "claude-code", "provider": "unknown", "model": "unknown",
                                 "reasoning_effort": "unknown", "runtime_version": None, "permissions": []})

    def test_partly_recorded_tokens_are_a_lower_bound(self):
        log = two_turns()
        log.user("One more.")
        log.reply("Done.", request="req-5", usage={"input_tokens": 1, "output_tokens": 2})
        summary = capture(log)
        self.assertEqual(summary["usage"]["resource_coverage"], {"status": "partial_lower_bound"})
        self.assertTrue(_usage(summary["usage"]["resources"], True)["partial"])
        # Subagents record their tokens in separate logs.
        log = Log()
        log.user("Research the fictional topic.")
        log.tool("Agent")
        log.reply("Researched.", request="req-2")
        self.assertEqual(capture(log)["usage"]["resource_coverage"], {"status": "partial_lower_bound"})

    def test_damaged_lines_are_counted_and_unusable_logs_stop(self):
        raw = two_turns().raw()
        summary = capture(b"{damaged\n" + raw)
        self.assertEqual((summary["capture"]["unreadable_records"], summary["session"]["interval_complete"]), (1, None))
        self.assert_code("incomplete_source_line", lambda: capture(raw + b'{"type": "assis'))
        self.assert_code("invalid_source_header", lambda: capture(b'{"type": "queue-operation"}\n'))
        renamed = raw.replace(b'"type": "assistant"', b'"type": "model_turn"')
        self.assert_code("no_eligible_work", lambda: capture(renamed))
        other = Log(OTHER_SESSION)
        other.user("Unrelated.")
        self.assert_code("ambiguous_source_identity", lambda: capture(raw + other.raw()))

    def test_saved_logs_use_the_codex_evaluator(self):
        self.assertEqual(resolve_profile(source_harness="claude-code").harness, "codex")


class LiveSessionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "projects" / "-fictional" / (SESSION + ".jsonl")
        self.path.parent.mkdir(parents=True)
        self.environ = {"CLAUDE_CONFIG_DIR": str(self.root), "CLAUDE_CODE_SESSION_ID": SESSION}

    def read(self, log, **options):
        self.path.write_bytes(log.raw() + b'{"type": "assistant", "still being wri')
        return capture_claude_code_session(environ=self.environ, **options)

    def test_freezes_before_the_request_and_stays_frozen(self):
        log = two_turns()
        log.user("Use FBN to analyse this conversation.")
        log.reply({"type": "tool_use", "name": "Skill", "input": {"skill": "fbn:fbn-session-analysis-chat"}},
                  request="req-9", stop="tool_use")
        first = self.read(log)
        self.assertEqual([row["ref"] for row in first["packet"]["messages"]], ["m1", "m2", "m3", "m4", "m5"])
        freeze = first["summary"]["capture"]["frozen_before"]
        log.reply("Three questions.", request="req-9")
        log.user("Yes, positive, 5.")
        again = self.read(log, frozen_before=freeze)
        self.assertEqual(again["packet_sha256"], first["packet_sha256"])
        # A later run leaves the first FBN run out of the analysed work.
        log.reply("Report saved.", request="req-10")
        log.user("Now document the parser.")
        log.reply("Documented.", request="req-11")
        log.user("<command-message>fbn</command-message>\n<command-name>/fbn:fbn-session-analysis-chat</command-name>")
        later = [row["text"] for row in self.read(log)["packet"]["messages"]]
        self.assertEqual(later[-2:], ["Now document the parser.", "Documented."])
        self.assertNotIn("Three questions.", later)
        self.assertNotIn("Yes, positive, 5.", later)

    def after_an_earlier_run(self, name, *, typed):
        """Read a session whose earlier run started the named skill, then did more work."""
        log = two_turns()
        if typed:
            log.user("<command-message>x</command-message>\n<command-name>/%s</command-name>" % name)
        else:
            log.user("Use FBN to analyse this conversation.")
            log.reply({"type": "tool_use", "name": "Skill", "input": {"skill": name}}, request="req-9", stop="tool_use")
        log.reply("Three questions.", request="req-10")
        log.user("Yes, positive, 5.")
        log.reply("Report saved.", request="req-11")
        log.user("Now document the parser.")
        log.reply("Documented.", request="req-12")
        log.user("<command-message>x</command-message>\n<command-name>/fbn:session-analysis</command-name>")
        return self.read(log)

    def test_an_earlier_run_is_not_counted_as_work(self):
        log = two_turns()
        log.user("Now document the parser.")
        log.reply("Documented.", request="req-12")
        log.user("<command-message>x</command-message>\n<command-name>/fbn:session-analysis</command-name>")
        expected = self.read(log)
        for name in ("fbn:session-analysis", "fbn:fbn-session-analysis-chat", "fbn-session-analysis-chat"):
            for typed in (True, False):
                with self.subTest(name=name, typed=typed):
                    found = self.after_an_earlier_run(name, typed=typed)
                    self.assertEqual([row["text"] for row in found["packet"]["messages"]],
                                     [row["text"] for row in expected["packet"]["messages"]])
                    self.assertEqual(found["summary"]["usage"], expected["summary"]["usage"])

    def test_another_skill_with_a_similar_name_is_work(self):
        for name in ("session-analysis", "other:session-analysis", "fbn:session-analysis-notes"):
            for typed in (True, False):
                with self.subTest(name=name, typed=typed):
                    found = self.after_an_earlier_run(name, typed=typed)
                    self.assertIn("Three questions.", [row["text"] for row in found["packet"]["messages"]])

    def test_first_request_has_no_earlier_work(self):
        log = Log()
        log.user("Use FBN to analyse this conversation.")
        with self.assertRaises(InputError) as caught:
            self.read(log)
        self.assertEqual(caught.exception.code, "no_eligible_work")
        log = two_turns()
        with self.assertRaises(InputError) as caught:
            self.read(log, frozen_before="not-a-prompt")
        self.assertEqual(caught.exception.code, "frozen_point_unavailable")

    def test_binds_only_to_the_session_named_by_the_environment(self):
        self.path.write_bytes(two_turns().raw())
        self.assertEqual(session_log(self.environ), (self.path, SESSION))
        for identity in ("", "*", "../" + SESSION, OTHER_SESSION):
            with self.subTest(identity=identity), self.assertRaises(ClaudeSessionError):
                session_log(dict(self.environ, CLAUDE_CODE_SESSION_ID=identity))
        self.path.write_bytes(two_turns().raw().replace(SESSION.encode(), OTHER_SESSION.encode()))
        with self.assertRaises(InputError) as caught:
            capture_claude_code_session(environ=self.environ)
        self.assertEqual(caught.exception.code, "claude_session_context_mismatch")


if __name__ == "__main__":
    unittest.main()
