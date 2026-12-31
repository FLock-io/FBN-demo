"""Exercise the signed-in Antigravity command protocol with fictional responses."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from fbn.session_analysis.analysis.contracts import obj, string
from fbn.session_analysis.config import ConfigurationError, ModelProfile, resolve_profile
from fbn.session_analysis.transports.gemini import GeminiExecutor, _cleanup
from fbn.session_analysis.transports.memory_codex import ModelError
from fbn.session_analysis.transports.opencode_go import OpenCodeGoExecutor

SCHEMA = obj({"answer": string()})
PROFILE = {"harness": "antigravity", "transport": "antigravity-cli",
           "model": "gemini-4-hydrogen", "reasoning_effort": "medium"}
SLUG = "gemini-4-hydrogen-medium"


def response(directory):
    chat = str(uuid4())
    return [
        {"event": "init", "conversation_id": chat,
         "init": {"model": SLUG, "cwd": str(directory), "permission_mode": "strict"}},
        {"event": "step_update", "step_update": {"conversation_id": chat, "step_type": "agent_response",
                                                  "state": "DONE", "text_delta": "fictional draft"}},
        {"event": "result", "result": {"status": "SUCCESS", "conversation_id": chat,
                                      "structured_output": {"answer": "ok"},
                                      "usage": {"input_tokens": 10, "output_tokens": 23, "cache_read_tokens": 3,
                                                "thinking_tokens": 15, "total_tokens": 33}}},
    ]


def completed(events):
    return subprocess.CompletedProcess([], 0, "\n".join(map(json.dumps, events)), "")


class GeminiTransportTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        home = patch.object(Path, "home", return_value=self.home)
        home.start()
        self.addCleanup(home.stop)
        self.executor = GeminiExecutor(resolve_profile(source_harness="antigravity"), executable=sys.executable)

    def test_isolated_profile_preserves_other_defaults(self):
        self.assertEqual(self.executor.profile.identity, PROFILE)
        for name in ("dsh", "opencode"):
            profile = resolve_profile(source_harness=name)
            self.assertEqual((profile.model, profile.reasoning_effort), ("deepseek-v4.1-flash", "high"))
            with self.assertRaisesRegex(ModelError, "invalid_execution_profile"):
                GeminiExecutor(profile)
        for name in ("pi", "codex"):
            self.assertEqual(resolve_profile(source_harness=name), ModelProfile())
        with self.assertRaisesRegex(ModelError, "invalid_execution_profile"):
            OpenCodeGoExecutor(self.executor.profile)
        with self.assertRaisesRegex(ConfigurationError, "unsupported_execution_profile"):
            ModelProfile(**dict(PROFILE, reasoning_effort="high"))

    def test_both_requests_pin_medium_and_isolate_the_parent_session(self):
        directories = []
        def send(args, line, *, environment, directory):
            directories.append(directory)
            self.assertTrue(directory.is_dir())
            self.assertEqual(args[args.index("--model")+1], SLUG)
            self.assertEqual(json.loads(args[args.index("--json-schema")+1]), SCHEMA)
            self.assertNotIn("--continue", args)
            self.assertNotIn("--conversation", args)
            self.assertIn("--disable-slash-commands", args)
            self.assertIn("--sandbox", args)
            options = json.loads(args[args.index("--settings")+1])
            self.assertEqual(options["modelProvider"], "")
            self.assertEqual(options["toolPermission"], "strict")
            self.assertIn("command(*)", options["permissions"]["deny"])
            self.assertIn("mcp(*)", options["permissions"]["deny"])
            self.assertNotIn("fictional work", str(args))
            self.assertNotIn("fixture-secret", str(environment))
            message = json.loads(line)
            self.assertEqual(message["event"], "user")
            self.assertIn("fictional work", message["message"]["content"])
            return completed(response(directory))

        with patch.dict(os.environ, {name: "fixture-secret" for name in
                ("GEMINI_API_KEY", "GOOGLE_API_KEY", "FBN_API_KEY", "FBN_OPENCODE_GO_API_KEY",
                 "ANTIGRAVITY_CONVERSATION_ID", "ANTIGRAVITY_SOURCE_METADATA", "AGY_ADC_AUTH")}), \
                patch.object(self.executor, "_execute", side_effect=send) as opened:
            for stage in ("evidence", "assessment"):
                draft, call = self.executor.call(stage, {"work": "fictional work"}, SCHEMA)
                self.assertEqual(draft, {"answer": "ok"})
                self.assertNotIn("fictional", str(call))
                self.assertEqual(call["usage"], {"input_tokens": 13, "cached_input_tokens": 3,
                                                "output_tokens": 23, "reasoning_output_tokens": 15,
                                                "total_tokens": 36})
                self.assertEqual(call["stage"], stage)
                self.assertEqual(call["evaluator"], PROFILE)
                self.assertEqual(call["reported_model"], PROFILE["model"])
            self.assertEqual(opened.call_count, 2)
        self.assertNotEqual(*directories)
        self.assertFalse(any(d.exists() for d in directories))

    def test_missing_client_or_sign_in_stops_without_a_fallback(self):
        with patch.dict(os.environ, {"FBN_AGY_EXECUTABLE": "relative-path"}):
            worker = GeminiExecutor(self.executor.profile)
            with self.assertRaisesRegex(ModelError, "^adapter_unavailable$"):
                worker.call("evidence", {}, SCHEMA)
        failed = subprocess.CompletedProcess([], 1, "", "Please sign in (fictional private error)")
        with patch.object(self.executor, "_execute", return_value=failed):
            with self.assertRaisesRegex(ModelError, "^model_access_denied$"):
                self.executor.call("evidence", {}, SCHEMA)

    def test_cancellation_and_timeout_are_content_free(self):
        event = threading.Event()
        self.executor.set_cancellation(event)
        event.set()
        with patch("subprocess.Popen") as launch:
            with self.assertRaisesRegex(ModelError, "^cancelled$"):
                self.executor.call("assessment", {}, SCHEMA)
            launch.assert_not_called()
        event.clear()
        with patch.object(self.executor, "_execute", side_effect=subprocess.TimeoutExpired("private", 1)):
            with self.assertRaisesRegex(ModelError, "^model_timeout$"):
                self.executor.call("assessment", {}, SCHEMA)

    def test_cache_reads_are_additive_and_missing_counters_stay_partial(self):
        for raw, expected in [
            (dict(input_tokens=4, cache_read_tokens=90, output_tokens=2, total_tokens=6), (94, 90, 96)),
            (dict(input_tokens=4, cache_read_tokens=90, output_tokens=2, total_tokens=96), (94, 90, 96)),
            (dict(input_tokens=4, cache_read_tokens=90, output_tokens=2), (94, 90, 96)),
            (dict(input_tokens=0, cache_read_tokens=7, total_tokens=0), (7, 7, 7)),
            (dict(input_tokens=4, cache_read_tokens=0, total_tokens=6), (4, 0, 6)),
            (dict(input_tokens=4, total_tokens=6), (4, None, 6)),
            (dict(input_tokens=4, cache_read_tokens=-1), (4, None, None)),
            (dict(input_tokens=4, cache_read_tokens=True), (4, None, None)),
            (dict(input_tokens=4, cache_read_tokens="5"), (4, None, None)),
            (dict(input_tokens=4, cache_read_tokens=1.5), (4, None, None)),
            (dict(cache_read_tokens=7), (7, 7, None)),
            (dict(cache_read_tokens=0), (None, 0, None)),
        ]:
            with self.subTest(raw=raw):
                events = response(self.home)
                events[-1]["result"]["usage"] = raw
                _, call = self.executor._response("assessment", events, SCHEMA)
                usage = call["usage"]
                self.assertEqual((usage["input_tokens"], usage["cached_input_tokens"], usage["total_tokens"]), expected)

    def test_contradictory_total_uses_components_and_flags_partial_usage(self):
        events = response(self.home)
        events[-1]["result"]["usage"]["total_tokens"] = 999
        _, call = self.executor._response("assessment", events, SCHEMA)
        self.assertEqual(call["usage"]["total_tokens"], 36)
        self.assertTrue(call["usage"]["partial"])

    def test_missing_usage_is_unknown(self):
        events = response(self.home)
        del events[-1]["result"]["usage"]
        with patch.object(self.executor, "_execute", return_value=completed(events)):
            _, call = self.executor.call("evidence", {}, SCHEMA)
        self.assertTrue(all(value is None for value in call["usage"].values()))

    def test_reject_mismatched_model_effort_session_tools_and_malformed_responses(self):
        for index, field, value in [
                (0, "model", "gemini-4-hydrogen-high"), (0, "model", "gemini-4-neon-medium"),
                (0, "permission_mode", "auto"), (1, "step_type", "run_command"),
                (2, "status", "ERROR"), (2, "structured_output", {}), (2, "conversation_id", str(uuid4()))]:
            events = response(self.home)
            events[index][events[index]["event"]][field] = value
            code = "model_identity_mismatch" if field == "model" else "invalid_model_response"
            with self.subTest(field=field), patch.object(self.executor, "_execute", return_value=completed(events)):
                with self.assertRaisesRegex(ModelError, "^" + code + "$"):
                    self.executor.call("evidence", {}, SCHEMA)

    def test_cleanup_needs_owned_transcript_and_matching_output_session(self):
        events = response(self.home)
        chat = events[0]["conversation_id"]
        path = self.home / ".gemini/antigravity-cli/brain" / chat / ".system_generated/logs/transcript.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"step_index": 0, "type": "USER_INPUT", "source": "USER_EXPLICIT",
                                    "content": "fictional marker"}) + "\n")
        with patch("subprocess.run") as clean:
            _cleanup("agy", events, self.home, "missing marker", {})
            _cleanup("agy", events, self.home / "other", "fictional marker", {})
            clean.assert_not_called()
            _cleanup("agy", events, self.home, "fictional marker", {})
            clean.assert_called_once()
            self.assertEqual(clean.call_args.args[0], ["agy", "conversations", "clean", "--yes", chat])
            events[-1]["result"]["conversation_id"] = str(uuid4())
            _cleanup("agy", events, self.home, "fictional marker", {})
            clean.assert_called_once()
