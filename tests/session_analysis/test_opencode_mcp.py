import json
from contextlib import nullcontext
from io import BytesIO
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from fbn.session_analysis import opencode_mcp
from fbn.session_analysis.input import InputError
from fbn.session_analysis.workflow import QUESTIONS, WorkflowResult
from tests.session_analysis.test_opencode_capture import export as fictional_export


RUNTIME_ID = "ses_current_conversation"


def request(method, params=None):
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}


def call(arguments=None, metadata=None):
    params = {"name": "summarize_current_session", "arguments": arguments or {}}
    if metadata is not None:
        params["_meta"] = metadata
    reply = opencode_mcp.dispatch(request("tools/call", params))["result"]
    return reply["isError"], json.loads(reply["content"][0]["text"])


class OpenCodeToolTests(unittest.TestCase):
    def setUp(self):
        self.monitor = patch.object(opencode_mcp, "watch_session_interrupt", return_value=nullcontext())
        self.monitor_mock = self.monitor.start()
        self.addCleanup(self.monitor.stop)
        self.service = patch.object(opencode_mcp, "OpenCodeService")
        self.service_mock = self.service.start()
        self.addCleanup(self.service.stop)

    def test_stdin_handshake_and_tool_schema(self):
        messages = [request("initialize", {"protocolVersion": "2025-06-18"}),
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    request("tools/list")]
        result = subprocess.run([sys.executable, "-B", "-m", "fbn.session_analysis.opencode_mcp"],
                                input="\n".join(map(json.dumps, messages)) + "\n", capture_output=True,
                                text=True, check=True, timeout=15)
        initialize, listing = [json.loads(line)["result"] for line in result.stdout.splitlines()]
        self.assertEqual(initialize["protocolVersion"], "2025-06-18")
        tool, = listing["tools"]
        self.assertEqual(tool["name"], "summarize_current_session")
        self.assertEqual(set(tool["inputSchema"]["properties"]), {"output_directory", "no_save"})
        self.assertFalse(tool["inputSchema"]["additionalProperties"])
        self.assertEqual(result.stderr, "")

    def test_typescript_entry_preserves_stdio_tool_catalog(self):
        node = shutil.which("node")
        self.assertIsNotNone(node, "The TypeScript entry requires a Node.js runtime.")
        entry = Path(__file__).resolve().parents[2] / ".opencode/extensions/fbn-session-analysis.ts"
        messages = [request("initialize", {"protocolVersion": "2025-06-18"}),
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    request("tools/list")]
        result = subprocess.run([node, "--experimental-strip-types", str(entry), "--python", sys.executable],
                                input="\n".join(map(json.dumps, messages)) + "\n", capture_output=True,
                                text=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        initialize, listing = [json.loads(line)["result"] for line in result.stdout.splitlines()]
        self.assertEqual(initialize["protocolVersion"], "2025-06-18")
        tool, = listing["tools"]
        self.assertEqual(tool["name"], "summarize_current_session")
        self.assertEqual(set(tool["inputSchema"]["properties"]), {"output_directory", "no_save"})

    def test_rejects_missing_context_and_model_supplied_source_before_export(self):
        metadata = {opencode_mcp.SESSION_METADATA: RUNTIME_ID}
        with patch.object(opencode_mcp, "export_current_session") as export:
            for arguments, context, code in (
                ({}, None, "opencode_session_context_required"),
                ({}, {opencode_mcp.SESSION_METADATA: "--session-file"}, "opencode_session_context_required"),
                ({"session_id": "ses_old_chat"}, metadata, "invalid_arguments"),
                ({"output_directory": "relative"}, metadata, "invalid_save_destination"),
                ({"output_directory": "/fictional", "no_save": True}, metadata, "invalid_arguments"),
            ):
                with self.subTest(arguments=arguments, context=context):
                    error, result = call(arguments, context)
                    self.assertTrue(error)
                    self.assertEqual(result["error_code"], code)
            export.assert_not_called()

    def test_passes_explicit_live_source_and_start_time_to_controller(self):
        document = fictional_export()
        document["info"]["id"] = RUNTIME_ID
        raw = json.dumps(document).encode()
        metadata = {opencode_mcp.SESSION_METADATA: RUNTIME_ID}
        restricted = {"record_id": "fictional"}
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(opencode_mcp, "export_current_session", return_value=raw) as export,
              patch.object(opencode_mcp.time, "time_ns", return_value=1794276010000_000000),
              patch.object(opencode_mcp, "OpenCodeGoExecutor") as executor,
              patch.object(opencode_mcp, "InvocationController") as factory):
            controller = factory.return_value
            controller.cancel_event = threading.Event()
            controller.run.return_value = WorkflowResult("complete", submission=restricted)
            directory = Path(folder) / "summaries"
            error, result = call({"output_directory": str(directory)}, metadata)
            source, profile, policy = controller.run.call_args.args
            captured = source.capture_normalized()
            captured_again = source.capture_normalized()
            self.assertEqual(captured["eligible_fingerprint"], captured_again["eligible_fingerprint"])
            self.assertEqual(captured["summary"]["usage"]["turns"], 1)
            self.assertEqual(policy.submission_path.parent, directory)
        self.assertFalse(error)
        self.assertEqual(result["coverage"], "completed_turns_before_invocation")
        self.assertEqual(result["submission"], restricted)
        self.assertNotIn(RUNTIME_ID, json.dumps(result))
        self.assertNotIn("fictional session title", json.dumps(result))
        self.assertEqual(export.call_count, 2)
        export.assert_called_with(RUNTIME_ID, cancel_event=controller.cancel_event,
                                  client=self.service_mock.return_value)
        self.assertEqual((source.source_harness, source.mode), ("opencode", "in-session"))
        self.assertEqual(profile.harness, "opencode-go")
        executor.assert_called_once_with(profile, use_desktop_credentials=True)
        self.assertIs(controller.run.call_args.kwargs["executor"], executor.return_value)
        self.assertTrue(callable(factory.call_args.kwargs["feedback_handler"]))
        self.assertTrue(policy.save_submission)
        self.assertFalse(policy.save_private_archive)

    def test_reports_source_error_without_retrying_with_another_source(self):
        with patch.object(opencode_mcp, "export_current_session", side_effect=InputError("opencode_export_failed")) as export:
            error, result = call(metadata={opencode_mcp.SESSION_METADATA: RUNTIME_ID})
        self.assertTrue(error)
        self.assertEqual((result["status"], result["error_code"]), ("deferred", "opencode_export_failed"))
        self.assertIsNone(result["submission"])
        self.assertIsNone(result["saved_submission"])
        self.assertEqual(export.call_args.args, (RUNTIME_ID,))

    def test_workflow_rejects_different_export_id_before_model_or_save(self):
        raw = b'{"info":{"id":"ses_old_conversation"},"messages":[]}'
        with (tempfile.TemporaryDirectory() as folder,
              patch.object(opencode_mcp, "export_current_session", return_value=raw),
              patch.object(opencode_mcp, "OpenCodeGoExecutor") as executor):
            output = Path(folder) / "summaries"
            error, result = call({"output_directory": str(output)}, {opencode_mcp.SESSION_METADATA: RUNTIME_ID})
            self.assertTrue(error)
            self.assertEqual(result["error_code"], "opencode_session_mismatch")
            self.assertFalse(output.exists())
        executor.return_value.call.assert_not_called()

    def test_feedback_callback_uses_the_same_runtime_session(self):
        raw = b'{"fictional":"export"}'
        answers = {"will_use": True, "happy_with_work": None, "worked_score": 4}

        def run(_source, _profile, _policy, *, executor):
            handler = factory.call_args.kwargs["feedback_handler"]
            self.assertEqual(handler({"payload": {"questions": QUESTIONS}}), answers)
            return WorkflowResult("complete", submission={"human_feedback": answers})

        with (patch.object(opencode_mcp, "export_current_session", return_value=raw) as export,
              patch.object(opencode_mcp, "OpenCodeGoExecutor"),
              patch.object(opencode_mcp, "ask_feedback", return_value=answers) as ask,
              patch.object(opencode_mcp, "InvocationController") as factory):
            controller = factory.return_value
            controller.cancel_event = threading.Event()
            controller.run.side_effect = run
            error, result = call(metadata={opencode_mcp.SESSION_METADATA: RUNTIME_ID})
        self.assertFalse(error)
        self.assertEqual(result["submission"]["human_feedback"], answers)
        export.assert_not_called()
        self.assertEqual(ask.call_args.args[:2], (RUNTIME_ID, QUESTIONS))
        self.assertIs(ask.call_args.kwargs["cancel_event"], controller.cancel_event)
        controller.run.assert_called_once()

    def test_output_permission_failure_precedes_export_and_evaluation(self):
        with (patch.object(opencode_mcp, "preflight_output", side_effect=InputError("output_permission_denied", "failed")),
              patch.object(opencode_mcp, "export_current_session") as export,
              patch.object(opencode_mcp, "OpenCodeGoExecutor") as executor):
            error, result = call(metadata={opencode_mcp.SESSION_METADATA: RUNTIME_ID})
        self.assertTrue(error)
        self.assertEqual(result["error_code"], "output_permission_denied")
        export.assert_not_called()
        executor.assert_not_called()

    def test_interrupt_monitor_failure_does_not_evaluate(self):
        with (patch.object(opencode_mcp, "watch_session_interrupt", side_effect=InputError("opencode_interrupt_unavailable")),
              patch.object(opencode_mcp, "OpenCodeGoExecutor") as executor):
            error, result = call({"no_save": True}, {opencode_mcp.SESSION_METADATA: RUNTIME_ID})
        self.assertTrue(error)
        self.assertEqual(result["error_code"], "opencode_interrupt_unavailable")
        executor.return_value.call.assert_not_called()

    def test_native_peer_keeps_form_source_and_cancel_on_one_service(self):
        def run(_source, _profile, _policy, **_kwargs):
            handler = factory.call_args.kwargs["feedback_handler"]
            answers = handler({"payload": {"questions": QUESTIONS}})
            return WorkflowResult("complete", submission={"human_feedback": answers})

        tool = opencode_mcp.OpenCodeSessionTool()
        with (patch.object(opencode_mcp, "InvocationController") as factory,
              patch.object(opencode_mcp, "OpenCodeGoExecutor"),
              patch.object(opencode_mcp, "ask_feedback", return_value={"will_use": True, "happy_with_work": None, "worked_score": 4}) as ask):
            controller = factory.return_value
            controller.cancel_event = threading.Event()
            controller.run.side_effect = run
            result = tool.call({"name": opencode_mcp.TOOL["name"], "arguments": {"no_save": True},
                                "_meta": {opencode_mcp.SESSION_METADATA: RUNTIME_ID}}, 17)
        self.assertEqual(result["submission"]["human_feedback"], {"will_use": True, "happy_with_work": None, "worked_score": 4})
        self.assertEqual(ask.call_args.args[:2], (RUNTIME_ID, QUESTIONS))
        self.assertIs(ask.call_args.kwargs["client"], self.service_mock.return_value)
        self.assertIs(ask.call_args.kwargs["cancel_event"], controller.cancel_event)
        self.assertIs(self.monitor_mock.call_args.kwargs["client"], self.service_mock.return_value)

    def test_native_cancellation_before_registration_prevents_capture(self):
        tool = opencode_mcp.OpenCodeSessionTool()
        tool.cancel("native-call")
        with (patch.object(opencode_mcp, "OpenCodeGoExecutor") as executor,
              patch.object(opencode_mcp, "export_current_session") as export):
            result = tool.call({"name": opencode_mcp.TOOL["name"], "arguments": {"no_save": True},
                                "_meta": {opencode_mcp.SESSION_METADATA: RUNTIME_ID}}, "native-call")
        self.assertEqual((result["status"], result["error_code"]), ("deferred", "cancelled"))
        export.assert_not_called()
        executor.return_value.call.assert_not_called()

    def test_native_close_racing_controller_registration_prevents_capture(self):
        tool = opencode_mcp.OpenCodeSessionTool()
        def close_during_setup(_policy):
            tool.close()
        with (patch.object(opencode_mcp, "preflight_output", side_effect=close_during_setup),
              patch.object(opencode_mcp, "OpenCodeGoExecutor") as executor,
              patch.object(opencode_mcp, "export_current_session") as export):
            result = tool.call({"name": opencode_mcp.TOOL["name"], "arguments": {"no_save": True},
                                "_meta": {opencode_mcp.SESSION_METADATA: RUNTIME_ID}}, "native-call")
        self.assertEqual((result["status"], result["error_code"]), ("deferred", "cancelled"))
        export.assert_not_called()
        executor.return_value.call.assert_not_called()

    def test_absolute_export_deadline_stops_a_blocked_native_response(self):
        closed = threading.Event()
        class BlockedResponse:
            def read(self, _size):
                closed.wait(1)
                return b""
        client = self.service_mock.return_value
        client.close.side_effect = closed.set
        client.response.return_value = nullcontext(BlockedResponse())
        with self.assertRaisesRegex(InputError, "opencode_export_timeout"):
            opencode_mcp.export_current_session(RUNTIME_ID, timeout=0.02)
        self.assertTrue(closed.is_set())

    def test_export_is_bounded_and_uses_only_the_selected_id(self):
        raw = json.dumps({"data": {"info": {"id": RUNTIME_ID}, "messages": []}}).encode()
        client = self.service_mock.return_value
        client.response.side_effect = lambda *_args, **_kwargs: nullcontext(BytesIO(raw))
        self.assertEqual(opencode_mcp.export_current_session(RUNTIME_ID), raw)
        self.assertEqual(client.response.call_args.args, ("GET", f"/api/experimental/session/{RUNTIME_ID}/export"))
        with patch.object(opencode_mcp, "MAX_BYTES", 5):
            with self.assertRaisesRegex(InputError, "source_too_large"):
                opencode_mcp.export_current_session(RUNTIME_ID)
        with self.assertRaisesRegex(InputError, "opencode_export_timeout"):
            opencode_mcp.export_current_session(RUNTIME_ID, timeout=0)
        cancelled = threading.Event()
        cancelled.set()
        with self.assertRaisesRegex(InputError, "cancelled"):
            opencode_mcp.export_current_session(RUNTIME_ID, cancel_event=cancelled)
        with self.assertRaisesRegex(InputError, "opencode_session_context_required"):
            opencode_mcp.export_current_session("../../other/session")


if __name__ == "__main__":
    unittest.main()
