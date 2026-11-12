import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from fbn.session_analysis import opencode_mcp
from fbn.session_analysis.input import InputError
from fbn.session_analysis.workflow import QUESTIONS, WorkflowResult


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

    def test_passes_runtime_source_and_start_time_to_workflow(self):
        raw = b'{"contains":"private export fixture"}'
        metadata = {opencode_mcp.SESSION_METADATA: RUNTIME_ID}
        restricted = {"record_id": "fictional"}
        with (patch.object(opencode_mcp, "export_current_session", return_value=raw) as export,
              patch.object(opencode_mcp.time, "time_ns", return_value=123_456_789),
              patch.object(opencode_mcp, "OpenCodeGoExecutor") as executor,
              patch.object(opencode_mcp, "run_session_analysis", return_value=WorkflowResult(
                  "complete", submission=restricted)) as run):
            error, result = call({"output_directory": "/fictional/summaries"}, metadata)
        self.assertFalse(error)
        self.assertEqual(result["coverage"], "completed_turns_before_invocation")
        self.assertEqual(result["submission"], restricted)
        self.assertNotIn(RUNTIME_ID, json.dumps(result))
        self.assertNotIn("private export fixture", json.dumps(result))
        export.assert_called_once_with(RUNTIME_ID)
        source, profile, policy = run.call_args.args
        self.assertEqual((source.source_harness, source.opencode_export, source.expected_session_id,
                          source.opencode_completed_before), ("opencode", raw, RUNTIME_ID, 123))
        self.assertEqual(profile.harness, "opencode-go")
        executor.assert_called_once_with(profile, use_desktop_credentials=True)
        self.assertIs(run.call_args.kwargs["executor"], executor.return_value)
        self.assertTrue(callable(run.call_args.kwargs["feedback_prompt"]))
        self.assertEqual(policy.submission_path.parent, Path("/fictional/summaries"))
        self.assertTrue(policy.save_submission)
        self.assertFalse(policy.save_private_archive)

    def test_reports_source_error_without_retrying_with_another_source(self):
        with patch.object(opencode_mcp, "export_current_session", side_effect=InputError("opencode_export_failed")) as export:
            error, result = call(metadata={opencode_mcp.SESSION_METADATA: RUNTIME_ID})
        self.assertTrue(error)
        self.assertEqual(result, {"status": "deferred", "error_code": "opencode_export_failed"})
        export.assert_called_once_with(RUNTIME_ID)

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

        def run(_source, _profile, _policy, *, executor, feedback_prompt):
            self.assertEqual(feedback_prompt({}, QUESTIONS), answers)
            return WorkflowResult("complete", submission={"human_feedback": answers})

        with (patch.object(opencode_mcp, "export_current_session", return_value=raw) as export,
              patch.object(opencode_mcp, "OpenCodeGoExecutor"),
              patch.object(opencode_mcp, "ask_feedback", return_value=answers) as ask,
              patch.object(opencode_mcp, "run_session_analysis", side_effect=run) as analysis):
            error, result = call(metadata={opencode_mcp.SESSION_METADATA: RUNTIME_ID})
        self.assertFalse(error)
        self.assertEqual(result["submission"]["human_feedback"], answers)
        export.assert_called_once_with(RUNTIME_ID)
        self.assertEqual(ask.call_args.args[:2], (RUNTIME_ID, QUESTIONS))
        analysis.assert_called_once()

    def test_export_is_bounded_and_uses_only_the_selected_id(self):
        with tempfile.TemporaryDirectory() as folder:
            fake_cli = Path(folder) / "opencode-cli"
            fake_cli.write_text(f"#!{sys.executable}\nimport sys\nprint(' '.join(sys.argv[1:]))\n")
            fake_cli.chmod(0o700)
            with patch.object(opencode_mcp, "DESKTOP_CLI", str(fake_cli)):
                self.assertEqual(opencode_mcp.export_current_session(RUNTIME_ID),
                                 f"session export {RUNTIME_ID}\n".encode())
                with patch.object(opencode_mcp, "MAX_BYTES", 5):
                    with self.assertRaisesRegex(InputError, "source_too_large"):
                        opencode_mcp.export_current_session(RUNTIME_ID)
                with self.assertRaisesRegex(InputError, "opencode_export_timeout"):
                    opencode_mcp.export_current_session(RUNTIME_ID, timeout=0)


if __name__ == "__main__":
    unittest.main()
