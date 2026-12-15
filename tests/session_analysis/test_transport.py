import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

from fbn.session_analysis.config import ModelProfile
from fbn.session_analysis.transports.memory_codex import CodexMemoryExecutor, ModelError


SCHEMA = {"type": "object", "properties": {"answer": {"type": "string"}},
          "required": ["answer"], "additionalProperties": False}
CANARY = "FICTIONAL-PRIVATE-TRANSPORT-CANARY"
REQUIRED_HELP = "--ephemeral --ignore-user-config --ignore-rules --output-schema --json"


def response(model=None, answer=None, tools=False):
    events = [{"type": "thread.started", "thread_id": CANARY},
              {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(answer or {"answer": CANARY})}},
              {"type": "turn.completed", "usage": {"input_tokens": 11, "output_tokens": 7,
                                                    "private_marker": CANARY}}]
    if model:
        events[0]["model"] = model
    if tools:
        events.append({"type": "item.completed", "item": {"type": "command_execution", "command": CANARY}})
    return subprocess.CompletedProcess([], 0, "\n".join(json.dumps(event) for event in events), CANARY)


class MemoryTransportTests(unittest.TestCase):
    def test_reconnect_only_recovers_with_a_new_answer_and_successful_completion(self):
        executor = CodexMemoryExecutor(ModelProfile())
        notice = json.dumps({"type": "error", "message": "Reconnecting... 2/5 (stream disconnected)"})
        process = response()
        start, answer, done = process.stdout.splitlines()
        process.stdout = "\n".join([start, notice, notice, answer, done])
        result, meta = executor._response("evidence", process, SCHEMA)
        self.assertEqual(result["answer"], CANARY)
        self.assertEqual(meta["usage"]["total_tokens"], 18)
        for events in ([notice], [notice, answer], [answer, notice, done],
                       [notice, answer, '{"type":"turn.failed"}', done],
                       [notice, '{"type":"error","message":"fatal"}', answer, done]):
            with self.subTest(events=len(events)), self.assertRaises(ModelError) as raised:
                process.stdout = "\n".join([start, *events])
                executor._response("evidence", process, SCHEMA)
            self.assertEqual(raised.exception.code, "transport_failed")

    def test_every_stage_explicit_and_no_content_files(self):
        executor = CodexMemoryExecutor(ModelProfile(), executable="controlled-codex")
        calls = []
        public_files = []
        public_directories = []
        def run(args, **kwargs):
            calls.append(args)
            self.assertEqual(args[0], "controlled-codex")
            self.assertNotIn("sandbox-exec", " ".join(args))
            self.assertEqual(kwargs["env"]["RUST_LOG"], "off")
            if args[-1] == "--help":
                self.assertNotIn("input", kwargs)
                return subprocess.CompletedProcess(args, 0, REQUIRED_HELP, "")
            schema_path = Path(args[args.index("--output-schema") + 1])
            public_directories.append(schema_path.parent)
            self.assertEqual({path.name for path in schema_path.parent.iterdir()}, {"response-schema.json", "base.md"})
            public_files.extend(path.read_text() for path in schema_path.parent.iterdir())
            self.assertIn(CANARY, kwargs["input"])
            self.assertEqual(args[args.index("--model") + 1], "gpt-6-luna")
            self.assertIn('model_reasoning_effort="medium"', args)
            for flag in ("--ephemeral", "--ignore-user-config", "--ignore-rules"):
                self.assertIn(flag, args)
            self.assertIn('history.persistence="none"', args)
            self.assertIn('mcp_servers={}', args)
            self.assertIn('hooks={}', args)
            self.assertIn('otel.log_user_prompt=false', args)
            self.assertIn('feedback.enabled=false', args)
            self.assertIn('web_search="disabled"', args)
            for feature in ("shell_tool", "multi_agent", "plugins", "hooks", "memories", "skill_search"):
                self.assertTrue(any(args[index:index + 2] == ["--disable", feature] for index in range(len(args) - 1)))
            self.assertNotIn('--output-last-message', args)
            self.assertNotIn(CANARY, json.dumps(args))
            return response()
        with patch("subprocess.run", side_effect=run):
            for stage in ("evidence", "assessment"):
                value, call = executor.call(stage, {"messages": CANARY}, SCHEMA)
                self.assertEqual(value["answer"], CANARY)
                self.assertNotIn(CANARY, json.dumps(call))
                self.assertEqual(call["usage"]["total_tokens"], 18)
                self.assertIsNone(call["usage"]["reasoning_output_tokens"])
                self.assertEqual(call["actual_model_status"], "unverified")
                self.assertEqual(call["logging_policy"], "application_no_save")
        self.assertEqual(len(calls), 4)
        self.assertNotIn(CANARY, "".join(public_files))
        self.assertTrue(all(not path.exists() for path in public_directories))

    def test_unsupported_runtime_stops_before_private_request(self):
        executor = CodexMemoryExecutor(ModelProfile())
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, "old runtime", CANARY)) as runner:
            with self.assertRaises(ModelError) as raised:
                executor.call("evidence", {"messages": CANARY}, SCHEMA)
            self.assertEqual(raised.exception.code, "unsupported_codex_runtime")
            runner.assert_called_once()
            self.assertNotIn("input", runner.call_args.kwargs)
            self.assertNotIn(CANARY, str(raised.exception))

    def test_direct_runtime_check_is_platform_independent_and_performs_no_os_probe(self):
        executor = CodexMemoryExecutor(ModelProfile(), executable="controlled-codex")
        with patch("platform.system", return_value="Linux"), patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, REQUIRED_HELP, "")) as runner:
            verified = executor.verify_runtime()
            self.assertEqual(verified["logging_policy"], "application_no_save")
            self.assertEqual(runner.call_args.args[0], ["controlled-codex", "exec", "--help"])
            runner.assert_called_once()
        with patch("subprocess.run", side_effect=OSError(CANARY)):
            with self.assertRaises(ModelError) as raised:
                executor.verify_runtime()
            self.assertEqual(raised.exception.code, "adapter_unavailable")
            self.assertNotIn(CANARY, str(raised.exception))

    def test_unavailable_mismatch_tools_and_invalid_output_sanitized(self):
        executor = CodexMemoryExecutor(ModelProfile())
        failures = [
            (subprocess.CompletedProcess([], 1, CANARY, "Model not available " + CANARY), "model_unavailable"),
            (response(model="private-other-model"), "model_identity_mismatch"),
            (response(tools=True), "unexpected_model_tool_activity"),
            (response(answer={"private_extra": CANARY}), "invalid_model_response"),
        ]
        for process, code in failures:
            with self.assertRaises(ModelError) as raised:
                executor._response("evidence", process, SCHEMA)
            self.assertEqual(str(raised.exception), code)
            self.assertNotIn(CANARY, str(raised.exception))

    def test_permission_failures_are_generic_and_model_access_stays_distinct(self):
        executor = CodexMemoryExecutor(ModelProfile())
        warning = "WARNING: proceeding, even though PATH aliases: Operation not permitted\n"
        for diagnostic, expected in ((warning + "Operation not permitted (os error 1) " + CANARY, "transport_failed"),
                                     (warning + "Requested model not available " + CANARY, "model_unavailable")):
            with self.assertRaises(ModelError) as raised:
                executor._response("evidence", subprocess.CompletedProcess([], 1, "", diagnostic), SCHEMA)
            self.assertEqual(raised.exception.code, expected)

    def test_model_unavailable_in_failed_event_is_terminal_even_with_zero_exit(self):
        executor = CodexMemoryExecutor(ModelProfile())
        event = {"type": "turn.failed", "error": {"message": "Requested model is not supported for this account " + CANARY}}
        with self.assertRaises(ModelError) as raised:
            executor._response("evidence", subprocess.CompletedProcess([], 0, json.dumps(event), CANARY), SCHEMA)
        self.assertEqual(raised.exception.code, "model_unavailable")
        self.assertNotIn(CANARY, str(raised.exception))

    def test_nested_runtime_model_reports_reject_mismatch(self):
        executor = CodexMemoryExecutor(ModelProfile())
        for metadata in ({"turn": {"model": "private-other-model"}},
                         {"item": {"metadata": {"model": "private-other-model"}}},
                         {"session": {"response": {"configurations": [{"model": "private-other-model"}]}}}):
            process = response()
            event = dict(metadata, type="turn.started")
            process.stdout = json.dumps(event) + "\n" + process.stdout
            with self.assertRaises(ModelError) as raised:
                executor._response("evidence", process, SCHEMA)
            self.assertEqual(raised.exception.code, "model_identity_mismatch")
            self.assertNotIn("private-other-model", str(raised.exception))

    def test_nested_matching_report_and_generated_text_stay_distinct(self):
        executor = CodexMemoryExecutor(ModelProfile())
        process = response(answer={"answer": json.dumps({"model": "private-content-model"})})
        event = {"type": "turn.started", "turn": {"metadata": {"model": "gpt-6-luna"}}}
        process.stdout = json.dumps(event) + "\n" + process.stdout
        result, call = executor._response("evidence", process, SCHEMA)
        self.assertIn("private-content-model", result["answer"])
        self.assertEqual(call["reported_model"], "gpt-6-luna")
        self.assertEqual(call["actual_model_status"], "reported")

    def test_timeout_never_exposes_subprocess_input_output(self):
        executor = CodexMemoryExecutor(ModelProfile())
        with patch.object(executor, "verify_runtime", return_value={}), patch("subprocess.run", side_effect=subprocess.TimeoutExpired([CANARY], 1, CANARY, CANARY)):
            with self.assertRaises(ModelError) as raised:
                executor.call("evidence", {"messages": CANARY}, SCHEMA)
        self.assertEqual(str(raised.exception), "model_timeout")
        self.assertTrue(raised.exception.__suppress_context__)

    def test_process_launch_errors_do_not_expose_private_input(self):
        executor = CodexMemoryExecutor(ModelProfile())
        with patch.object(executor, "verify_runtime", return_value={}), patch("subprocess.run", side_effect=OSError(CANARY)):
            with self.assertRaises(ModelError) as raised:
                executor.call("evidence", {"messages": CANARY}, SCHEMA)
        self.assertEqual(str(raised.exception), "transport_failed")
        self.assertTrue(raised.exception.__suppress_context__)


if __name__ == "__main__":
    unittest.main()
