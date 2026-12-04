from copy import deepcopy
import io
import importlib.util
import inspect
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

from fbn.session_analysis.codex_adapter import (
    BINDING_TTL, CANONICAL_TOOL, CodexSessionTool, StdioServer, _Binding,
    _feedback_answers, _feedback_schema, _metadata, _source_reader,
)
from fbn.session_analysis.input import InputError
from fbn.session_analysis.workflow import FeedbackPending, QUESTIONS, WorkflowResult
from fbn.session_analysis.config import ModelProfile
from fbn.session_analysis.invocation import InvocationController
from fbn.session_analysis.transports.memory_codex import CodexMemoryExecutor
from fbn.session_analysis.workflow import STAGES, run_session_analysis
from tests.session_analysis.test_capture import rollout, controls
from tests.session_analysis.test_workflow import FakeExecutor
from tests.task_analytics.test_pipeline import fixture


def metadata(session="fictional-memory-session", turn="invocation", call="call_fictional"):
    return {"threadId": session, "sessionId": session, "callId": call,
            "x-codex-turn-metadata": {"session_id": session, "turn_id": turn}}


def binding(path, session="fictional-memory-session", turn="invocation", call="call_fictional"):
    return {"_meta": {"threadId": session}, "arguments": {
        "session_id": session, "turn_id": turn, "tool_use_id": call,
        "transcript_path": str(path), "tool_name": CANONICAL_TOOL}}


class CodexAdapterTests(unittest.TestCase):
    def test_registration_deadline_covers_default_evaluation_and_human_wait(self):
        path = Path(__file__).resolve().parents[2] / "integrations/codex/smoke.py"
        spec = importlib.util.spec_from_file_location("fbn_codex_registration_resource", path)
        resource = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(resource)
        overrides = resource.registration_overrides()
        server = next(value for value in overrides if value.startswith("mcp_servers.fbn="))
        budget = int(re.search(r"\btool_timeout_sec=(\d+)\b", server).group(1))
        stage_count = sum(stage in {"narrative_evidence", "assessment"} for stage in STAGES)
        attempts = inspect.signature(run_session_analysis).parameters["attempts"].default
        evaluation = stage_count * attempts * CodexMemoryExecutor(ModelProfile()).timeout
        feedback = inspect.signature(InvocationController).parameters["feedback_timeout"].default
        self.assertGreaterEqual(budget, evaluation + feedback + 120)
        self.assertNotIn("approval_policy", " ".join(overrides))
        self.assertNotIn("sandbox", " ".join(overrides))
        self.assertIn(".codex/extensions/fbn-session-analysis.ts", server)
        self.assertIn("--experimental-strip-types", server)
        custom = resource.registration_overrides(["-B", "/fictional/fixture_server.py"])
        self.assertIn(".codex/extensions/fbn-session-analysis.ts", " ".join(custom))
        self.assertIn("--python-arg=/fictional/fixture_server.py", " ".join(custom))

    @unittest.skipUnless(shutil.which("node"), "Node.js is required for the maintained TypeScript entry")
    def test_typescript_entry_forwards_real_backend_catalog_without_debug_output(self):
        root = Path(__file__).resolve().parents[2]
        rows = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                    "protocolVersion": "2025-11-25", "capabilities": {}}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}]
        response = subprocess.run([shutil.which("node"), "--experimental-strip-types",
            str(root / ".codex/extensions/fbn-session-analysis.ts"), "--python", sys.executable],
            input="\n".join(map(json.dumps, rows)) + "\n", cwd=root,
            capture_output=True, text=True, timeout=15)
        self.assertEqual(response.returncode, 0, response.stderr)
        replies = [json.loads(line) for line in response.stdout.splitlines()]
        self.assertEqual([reply["id"] for reply in replies], [1, 2])
        self.assertEqual({tool["name"] for tool in replies[1]["result"]["tools"]},
                         {"summarize_current_session", "bind_current_session"})
        self.assertNotIn("Traceback", response.stderr)

    def test_runtime_bound_tool_uses_shared_workflow_and_saves_only_restricted_result(self):
        data = fixture()
        rows = [rollout()[0]]
        for index in range(3):
            pair = data["conversation"]["messages"][index * 2:index * 2 + 2]
            work = deepcopy(rollout()[1:])
            for row in work:
                if "turn_id" in row["payload"]:
                    row["payload"]["turn_id"] = "work-%d" % index
            work[2]["payload"]["content"] = pair[0]["text"]
            work[3]["payload"]["content"] = pair[1]["text"]
            rows.extend(work)
        for index, row in enumerate(rows):
            row["timestamp"] = "2026-11-05T09:00:%02d+08:00" % index
        rows.extend(controls())
        with TemporaryDirectory() as folder:
            source = Path(folder) / "fictional-source.jsonl"
            source.write_text("".join(json.dumps(row) + "\n" for row in rows))
            calls = []
            def request(method, payload, parent_id, cancelled):
                calls.append((method, payload, parent_id))
                self.assertEqual(payload["requestedSchema"]["required"], ["will_use", "happy_with_work", "worked_score"])
                self.assertNotIn("acceptance", json.dumps(payload))
                return {"action": "accept", "content": {"will_use": "Yes", "happy_with_work": "Neutral", "worked_score": "4"}}
            tool = CodexSessionTool(lambda _: None, request)
            tool.bind(binding(source))
            worker = FakeExecutor(data)
            output = Path(folder) / "reports"
            with patch("fbn.session_analysis.transports.memory_codex.CodexMemoryExecutor", return_value=worker):
                result = tool.summarize({"_meta": metadata(), "arguments": {"output_directory": str(output)}}, 91)
            self.assertEqual(result["status"], "complete", result)
            self.assertEqual([entry[0] for entry in worker.requests], ["evidence", "assessment"])
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0][0], "elicitation/create")
            self.assertEqual(calls[0][2], 91)
            saved, = output.glob("*.json")
            record = json.loads(saved.read_text())
            self.assertEqual(record["human_feedback"]["worked_score"], 4)
            self.assertNotIn(data["conversation"]["messages"][0]["text"], saved.read_text())
            self.assertNotIn("fictional-memory-session", saved.read_text())
            self.assertEqual(record["provenance"]["evaluator"]["model"], "gpt-6-luna")
            self.assertEqual(tool._bindings, {})
            self.assertEqual(tool._controllers, {})

    def test_normal_model_calls_cannot_register_source_bindings(self):
        tool = CodexSessionTool(lambda _: None, lambda *_: None)
        request = binding(Path("/fictional/source.jsonl"))
        request["_meta"] = metadata()
        with self.assertRaisesRegex(InputError, "codex_hook_context_required"):
            tool.bind(request)
        self.assertEqual(tool._bindings, {})

    def test_hook_metadata_and_model_metadata_must_have_same_owner(self):
        request = binding(Path("/fictional/source.jsonl"))
        request["arguments"]["session_id"] = "fictional-other-session"
        tool = CodexSessionTool(lambda _: None, lambda *_: None)
        with self.assertRaisesRegex(InputError, "codex_session_context_mismatch"):
            tool.bind(request)
        for alteration in (
            {"sessionId": "fictional-other-session"},
            {"x-codex-turn-metadata": {"session_id": "fictional-other-session", "turn_id": "invocation"}},
            {"x-codex-turn-metadata": {"session_id": "fictional-memory-session", "turn_id": "invocation", "subagent_kind": "worker"}},
        ):
            value = metadata()
            value.update(alteration)
            with self.assertRaisesRegex(InputError, "codex_session_context_mismatch"):
                _metadata({"_meta": value})

    def test_exact_call_binding_is_single_use_and_cannot_cross_sessions(self):
        tool = CodexSessionTool(lambda _: None, lambda *_: None)
        tool.bind(binding(Path("/fictional/source.jsonl")))
        with self.assertRaisesRegex(InputError, "codex_session_context_required"):
            tool.summarize({"_meta": metadata(session="fictional-other-session"), "arguments": {}}, 1)
        self.assertEqual(len(tool._bindings), 1)
        with self.assertRaisesRegex(InputError, "codex_session_context_required"):
            tool.summarize({"_meta": metadata(call="call_other"), "arguments": {}}, 1)
        self.assertEqual(len(tool._bindings), 1)

    def test_model_cannot_select_source_or_change_binding_through_arguments(self):
        tool = CodexSessionTool(lambda _: None, lambda *_: None)
        tool.bind(binding(Path("/fictional/source.jsonl")))
        for args in ({"session_id": "fictional-other-session"}, {"transcript_path": "/fictional/other.jsonl"}):
            with self.assertRaisesRegex(InputError, "invalid_arguments"):
                tool.summarize({"_meta": metadata(), "arguments": args}, 1)
        self.assertEqual(len(tool._bindings), 1)

    def test_expired_binding_fails_before_evaluation(self):
        tool = CodexSessionTool(lambda _: None, lambda *_: None)
        tool.bind(binding(Path("/fictional/source.jsonl")))
        with patch("fbn.session_analysis.codex_adapter.time.monotonic", return_value=time.monotonic() + BINDING_TTL + 1):
            with self.assertRaisesRegex(InputError, "codex_session_context_required"):
                tool.summarize({"_meta": metadata(), "arguments": {}}, 1)
        self.assertEqual(tool._bindings, {})

    def test_source_header_and_entire_invocation_turn_are_checked(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "fictional.jsonl"
            rows = rollout() + controls()
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            owner = _Binding("fictional-memory-session", "invocation", "call_fictional", path, time.monotonic())
            captured = _source_reader(owner, 120000)
            self.assertEqual(captured["summary"]["usage"]["turns"], 1)
            self.assertEqual(len(captured["packet"]["messages"]), 2)
            self.assertNotIn("Will I use", json.dumps(captured["packet"]))
            first_fingerprint = captured["eligible_fingerprint"]
            path.write_text(path.read_text() + json.dumps({"type": "event_msg", "timestamp": "2026-11-05T09:02:00+08:00", "payload": {"type": "task_started", "turn_id": "later"}}) + "\n")
            self.assertEqual(_source_reader(owner, 120000)["eligible_fingerprint"], first_fingerprint)
            with self.assertRaisesRegex(InputError, "codex_session_context_mismatch"):
                _source_reader(_Binding("other-session", "invocation", "call", path, 0), 120000)
            with self.assertRaisesRegex(InputError, "codex_invocation_boundary_unavailable"):
                _source_reader(_Binding(owner.session_id, "missing-turn", "call", path, 0), 120000)

    def test_missing_or_duplicated_invocation_boundary_is_rejected(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "fictional.jsonl"
            owner = _Binding("fictional-memory-session", "invocation", "call", path, 0)
            for rows in (rollout(), rollout() + controls() + [controls()[0]]):
                path.write_text("".join(json.dumps(row) + "\n" for row in rows))
                with self.assertRaisesRegex(InputError, "codex_invocation_boundary_unavailable"):
                    _source_reader(owner, 120000)

    def test_exact_turn_boundary_retains_earlier_work_with_tied_timestamps(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "fictional.jsonl"
            rows = rollout() + controls()
            # The completed work event precedes the invocation marker in the
            # append-only log even when coarse host timestamps are identical.
            rows[len(rollout()) - 1]["timestamp"] = controls()[0]["timestamp"]
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            owner = _Binding("fictional-memory-session", "invocation", "call", path, 0)
            captured = _source_reader(owner, 120000)
            self.assertEqual(captured["summary"]["usage"]["turns"], 1)
            self.assertEqual(len(captured["packet"]["messages"]), 2)

    def test_exact_turn_boundary_excludes_later_events_with_earlier_timestamps(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "fictional.jsonl"
            rows = rollout() + controls()
            later = deepcopy(rollout()[1:])
            for index, row in enumerate(later):
                if "turn_id" in row["payload"]:
                    row["payload"]["turn_id"] = "later-work"
                row["timestamp"] = "2026-11-05T09:00:%02d+08:00" % (40 + index)
            rows.extend(later)
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            owner = _Binding("fictional-memory-session", "invocation", "call", path, 0)
            captured = _source_reader(owner, 120000)
            self.assertEqual(captured["summary"]["usage"]["turns"], 1)
            self.assertEqual(len(captured["packet"]["messages"]), 2)

    def test_native_form_groups_questions_and_preserves_order(self):
        schema = _feedback_schema(QUESTIONS)
        self.assertEqual(schema["required"], ["will_use", "happy_with_work", "worked_score"])
        self.assertEqual(schema["properties"]["worked_score"]["enum"], ["1", "2", "3", "4", "5", "Skip"])
        answers = _feedback_answers({"action": "accept", "content": {
            "will_use": "Yes", "happy_with_work": "Neutral", "worked_score": "4"}})
        self.assertEqual(answers, {"will_use": True, "happy_with_work": "neutral", "worked_score": 4})
        self.assertEqual(_feedback_answers({"action": "accept", "content": dict.fromkeys(schema["required"], "Skip")}),
                         dict.fromkeys(schema["required"]))

    def test_dismissal_and_partial_form_are_not_fabricated_answers(self):
        for value in (None, {"action": "decline"}, {"action": "cancel"}):
            with self.assertRaises(FeedbackPending):
                _feedback_answers(value)
        for content in ({}, {"will_use": "Yes"}, {"will_use": True, "happy_with_work": "Neutral", "worked_score": "4"}):
            with self.assertRaisesRegex(InputError, "codex_feedback_invalid"):
                _feedback_answers({"action": "accept", "content": content})

    def test_stdio_handshake_exposes_save_controls_without_source_selection(self):
        rows = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25", "capabilities": {"elicitation": {"form": {}}}}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
        output = io.StringIO()
        server = StdioServer(io.StringIO("".join(json.dumps(row) + "\n" for row in rows)), output)
        self.assertEqual(server.serve(), 0)
        replies = [json.loads(line) for line in output.getvalue().splitlines()]
        tool = replies[1]["result"]["tools"][0]
        self.assertEqual(set(tool["inputSchema"]["properties"]), {"no_save", "output_directory"})
        self.assertFalse(tool["inputSchema"]["additionalProperties"])
        self.assertTrue(server.client_elicitation)

    def test_close_cancels_owned_runs_and_clears_only_own_bindings(self):
        tool = CodexSessionTool(lambda _: None, lambda *_: None)
        tool.bind(binding(Path("/fictional/source.jsonl")))
        with patch("fbn.session_analysis.codex_adapter.InvocationController") as factory:
            controller = factory.return_value
            tool._controllers[7] = controller
            tool.cancel(6)
            controller.cancel.assert_not_called()
            tool.close()
            controller.cancel.assert_called_once()
        self.assertEqual(tool._bindings, {})


if __name__ == "__main__":
    unittest.main()
