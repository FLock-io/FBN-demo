import json
import unittest

from fbn.session_analysis.capture.opencode import OpenCodeExportError, read_export
from fbn.session_analysis.input import InputError, SessionInput, capture_session, normalize_memory


def export():
    messages = [
        {"type": "system", "text": "fictional system marker"},
        {"type": "user", "text": "Draft two short labels.", "files": [{"name": "fictional attachment marker"}]},
        {"type": "assistant", "model": {"providerID": "anthropic", "id": "claude-sonnet", "variant": "high"},
         "content": [{"type": "reasoning", "text": "fictional reasoning marker"},
                     {"type": "tool", "name": "read", "state": {"input": {"path": "fictional tool marker"}}},
                     {"type": "text", "text": "I have drafted the labels."}],
         "tokens": {"input": 12, "output": 5, "reasoning": 3, "cache": {"read": 4, "write": 2}},
         "finish": "tool-calls"},
        {"type": "assistant", "model": {"providerID": "openai", "id": "gpt-5.5"},
         "content": [{"type": "text", "text": "Blue. Green."}],
         "tokens": {"input": 2, "output": 3, "reasoning": 0, "cache": {"read": 0, "write": 0}},
         "finish": "stop"},
        {"type": "idle", "outcome": "succeeded"},
    ]
    for index, message in enumerate(messages):
        message.update(id="msg_fictional_" + str(index), time={"created": 1794276000000 + index * 1000})
    return {"info": {"id": "ses_fictional", "title": "fictional session title"}, "messages": messages}


class OpenCodeCaptureTests(unittest.TestCase):
    def test_desktop_export_preserves_model_segments_and_filters_context(self):
        document = export()
        result = read_export(document, "fictional-fingerprint")
        packet = normalize_memory(result, "fictional-fingerprint")["packet"]
        self.assertEqual([message["text"] for message in packet["messages"]],
                         ["Draft two short labels.", "I have drafted the labels.", "Blue. Green."])
        self.assertEqual(packet["messages"][0]["attachment_count"], 1)
        self.assertEqual(packet["tool_coverage"], {"total_events": 1, "selected_events": 0, "omitted_events": 1})
        self.assertEqual(result["usage"]["turns"], 1)
        self.assertEqual(result["usage"]["resources"], {"input_tokens": 20, "cached_input_tokens": 4,
                         "output_tokens": 11, "reasoning_output_tokens": 3, "total_tokens": 31})
        self.assertEqual(result["configuration"]["harness"]["name"], "opencode")
        segments = result["configuration"]["segments"]
        self.assertEqual([segment["turns"] for segment in segments], [1, 0])
        self.assertEqual([segment["configuration"]["model"] for segment in segments], ["claude-sonnet", "gpt-5.5"])
        self.assertEqual(segments[0]["configuration"]["variant"], "high")
        self.assertEqual(segments[0]["configuration"]["effort"], "unknown")
        self.assertNotIn("marker", json.dumps(result))
        self.assertNotIn("ses_fictional", json.dumps(result))
        self.assertEqual(result["summary_id"], read_export(document, "other-fingerprint")["summary_id"])

    def test_missing_usage_remains_partial(self):
        document = export()
        document["messages"][3]["tokens"] = {"cache": {"read": 50}, "reasoning": 50}
        result = read_export(document, "fictional-fingerprint")
        self.assertEqual(result["usage"]["resource_coverage"]["status"], "partial_lower_bound")
        self.assertEqual(result["usage"]["resources"], {"input_tokens": 68, "cached_input_tokens": 54,
                         "output_tokens": 58, "reasoning_output_tokens": 53, "total_tokens": 126})
        segments = result["configuration"]["segments"]
        self.assertEqual(segments[0]["resources"]["total_tokens"], 26)
        self.assertEqual(segments[0]["resource_coverage"]["status"], "recorded_turns")
        self.assertEqual(segments[1]["resources"]["total_tokens"], 100)
        self.assertEqual(segments[1]["resource_coverage"]["status"], "partial_lower_bound")

    def test_missing_requests_do_not_blank_recorded_usage(self):
        document = export()
        del document["messages"][3]["tokens"]
        result = read_export(document, "fictional-fingerprint")
        self.assertEqual(result["usage"]["resources"]["total_tokens"], 26)
        self.assertEqual(result["usage"]["resource_coverage"]["status"], "partial_lower_bound")
        self.assertIsNone(result["configuration"]["segments"][1]["resources"]["total_tokens"])

        del document["messages"][2]["tokens"]
        result = read_export(document, "fictional-fingerprint")
        self.assertIsNone(result["usage"]["resources"]["total_tokens"])
        self.assertEqual(result["usage"]["resource_coverage"]["status"], "unavailable")

        document["messages"][2]["tokens"] = {"input": 0}
        result = read_export(document, "fictional-fingerprint")
        self.assertEqual(result["usage"]["resources"]["total_tokens"], 0)
        self.assertEqual(result["usage"]["resource_coverage"]["status"], "partial_lower_bound")

    def test_defers_unfinished_session_and_rejects_malformed_export(self):
        document = export()
        document["messages"].pop()
        with self.assertRaises(OpenCodeExportError) as error:
            read_export(document, "fictional-fingerprint")
        self.assertEqual((error.exception.code, error.exception.status), ("unfinished_work", "deferred"))
        document = export()
        document["messages"][1]["id"] = document["messages"][0]["id"]
        with self.assertRaisesRegex(OpenCodeExportError, "^invalid_opencode_export$"):
            read_export(document, "fictional-fingerprint")

    def test_runtime_capture_checks_identity_before_reading_the_transcript(self):
        raw = json.dumps({"info": {"id": "ses_different"}, "messages": None}).encode()
        source = SessionInput(source_harness="opencode", opencode_export=raw,
                              expected_session_id="ses_fictional", opencode_completed_before=1794276005000)
        with self.assertRaisesRegex(InputError, "^opencode_session_mismatch$"):
            capture_session(source)

    def test_runtime_capture_freezes_completed_prefix(self):
        document = export()
        document["messages"].append({"id": "msg_invocation", "time": {"created": 1794276005000},
                                     "type": "user", "text": "Summarize this conversation.", "files": []})

        def capture():
            return capture_session(SessionInput(
                source_harness="opencode", opencode_export=json.dumps(document).encode(),
                expected_session_id="ses_fictional", opencode_completed_before=1794276006000))

        active = capture()
        document["messages"].append({"id": "msg_invocation_idle", "type": "idle",
                                     "outcome": "succeeded", "time": {"created": 1794276006000}})
        later = capture()
        self.assertEqual(active["eligible_fingerprint"], later["eligible_fingerprint"])
        self.assertEqual(active["summary"]["usage"]["turns"], 1)
        self.assertNotIn("Summarize this conversation", json.dumps(active["packet"]))
        self.assertNotIn("ses_fictional", json.dumps(active["packet"]))

    def test_runtime_capture_with_no_prior_closed_turn_defers(self):
        document = export()
        document["messages"].pop()
        with self.assertRaises(OpenCodeExportError) as error:
            read_export(document, "fictional-fingerprint", expected_session_id="ses_fictional",
                        completed_before=1794276005000)
        self.assertEqual((error.exception.code, error.exception.status), ("no_eligible_work", "deferred"))

    def test_prior_native_fbn_tool_turn_is_not_assessed_as_work(self):
        document = export()
        original = read_export(document, "fictional-fingerprint")
        appended = [
            {"type": "user", "text": "Summarize this conversation with FBN.", "files": []},
            {"type": "assistant", "content": [{"type": "tool", "name": "fbn_summarize_current_session",
                                                 "state": {"input": {}, "output": "fictional restricted result"}}],
             "tokens": {"input": 99, "output": 99}, "finish": "tool-calls"},
            {"type": "assistant", "content": [{"type": "text", "text": "Fictional feedback complete."}], "finish": "stop"},
            {"type": "idle", "outcome": "succeeded"},
        ]
        for index, message in enumerate(appended, len(document["messages"])):
            document["messages"].append({**message, "id": "msg_fictional_" + str(index),
                                         "time": {"created": 1794276000000 + index * 1000}})
        result = read_export(document, "other-fingerprint")
        self.assertEqual(result["usage"], original["usage"])
        self.assertEqual(result["conversation"]["messages"], original["conversation"]["messages"])
        self.assertEqual(result["session"], original["session"])

    def test_prior_local_skill_fbn_turn_is_not_assessed_as_work(self):
        for tool_part in (
            {"type": "tool", "name": "skill", "state": {"input": {"id": "fbn-session-analysis-opencode"}}},
            {"type": "tool", "name": "shell", "state": {"input": {
                "command": "python3 -B /fictional/fbn/session_analysis/skill/scripts/fbn_opencode_session.py --no-save-submission"}}},
            {"type": "tool", "name": "shell", "state": {"input": {
                "command": "python3 -B -m fbn.session_analysis.opencode_skill"}}},
        ):
            with self.subTest(tool=tool_part["name"]):
                document = export()
                original = read_export(document, "fictional-fingerprint")
                appended = [
                    {"type": "user", "text": "@fbn-session-analysis-opencode", "files": []},
                    {"type": "assistant", "content": [tool_part],
                     "tokens": {"input": 99, "output": 99}, "finish": "tool-calls"},
                    {"type": "assistant", "content": [{"type": "text", "text": "Fictional feedback complete."}], "finish": "stop"},
                    {"type": "idle", "outcome": "succeeded"},
                ]
                for index, message in enumerate(appended, len(document["messages"])):
                    document["messages"].append({**message, "id": "msg_fictional_" + str(index),
                                                 "time": {"created": 1794276000000 + index * 1000}})
                result = read_export(document, "other-fingerprint")
                self.assertEqual(result["usage"], original["usage"])
                self.assertEqual(result["conversation"]["messages"], original["conversation"]["messages"])
                self.assertEqual(result["session"], original["session"])

    def test_summary_request_without_native_fbn_tool_is_genuine_work(self):
        document = export()
        document["messages"][1]["text"] = "Write a summary about the FBN project."
        document["messages"][2]["content"].append(
            {"type": "tool", "name": "shell", "state": {"input": {"command": "cat fbn_opencode_session.py"}}})
        result = read_export(document, "fictional-fingerprint")
        self.assertEqual(result["usage"]["turns"], 1)
        self.assertIn("Write a summary about the FBN project.", str(result["conversation"]["messages"]))

    def test_installation_and_binding_debugging_remain_original_work(self):
        for prompt in (
            "Debug and repair the FBN OpenCode skill installation; inspect its session binding.",
            "Install fbn-session-analysis-opencode and test the launcher.",
            "Inspect the OpenCode session binding without running analysis.",
            "Use fbn-session-analysis-opencode to debug its installation.",
            "Use fbn-session-analysis-opencode to inspect its session binding.",
        ):
            for tool_part in (
                {"type": "tool", "name": "skill", "state": {"input": {"id": "fbn-session-analysis-opencode"}}},
                {"type": "tool", "name": "shell", "state": {"input": {
                    "command": "python3 -B -m fbn.session_analysis.opencode_skill --inspect"}}},
            ):
                with self.subTest(prompt=prompt, tool=tool_part["name"]):
                    document = export()
                    original_usage = read_export(document, "before")["usage"]
                    document["messages"][1]["text"] = prompt
                    document["messages"][2]["content"].append(tool_part)
                    result = read_export(document, "after")
                    self.assertEqual(result["usage"]["resources"], original_usage["resources"])
                    self.assertEqual(result["usage"]["turns"], 1)
                    self.assertEqual(result["usage"]["tool_calls"], 2)
                    self.assertIn(prompt, str(result["conversation"]["messages"]))

    def test_explicit_analysis_request_and_executed_helper_exclude_control_turn(self):
        for prompt in (
            "Please analyse this conversation using FBN.",
            "Summarize the current session.",
            "Please use fbn-session-analysis-opencode to analyse this conversation.",
            "Use FBN to analyse this conversation.",
            "@fbn-session-analysis-opencode --no-save-submission",
            "@fbn-session-analysis-opencode /fictional/reports",
        ):
            for command in (
                "python3 -B -m fbn.session_analysis.opencode_skill --no-save-submission",
                "cd /fictional && python3 -B '/fictional path/fbn_opencode_session.py'",
                "cd /fictional\npython3 -B /fictional/fbn_opencode_session.py",
            ):
                with self.subTest(prompt=prompt, command=command):
                    document = export()
                    document["messages"][1]["text"] = "Debug and repair the FBN OpenCode skill installation."
                    document["messages"][2]["content"].append({"type": "tool", "name": "skill", "state": {
                        "input": {"name": "fbn-session-analysis-opencode"}}})
                    original = read_export(document, "before")
                    appended = [
                        {"type": "user", "text": prompt, "files": []},
                        {"type": "assistant", "content": [{"type": "tool", "name": "shell", "state": {
                            "input": {"command": command}}}], "tokens": {"input": 99, "output": 99}, "finish": "tool-calls"},
                        {"type": "idle", "outcome": "succeeded"},
                    ]
                    for index, message in enumerate(appended, len(document["messages"])):
                        document["messages"].append({**message, "id": "msg_fictional_" + str(index),
                                                     "time": {"created": 1794276000000 + index * 1000}})
                    result = read_export(document, "after")
                    self.assertEqual(result["usage"], original["usage"])
                    self.assertEqual(result["conversation"], original["conversation"])

    def test_printed_helper_examples_do_not_remove_summary_work(self):
        for command in (
            "echo 'python3 -B -m fbn.session_analysis.opencode_skill'",
            "printf '%s' 'example; python3 -B /fictional/fbn_opencode_session.py'",
            "printf '%s' ';' 'python3' '-B' '/fictional/fbn_opencode_session.py'",
            "echo example # ignored; python3 -B /fictional/fbn_opencode_session.py",
            "python3 -c 'print(\"/fictional/fbn_opencode_session.py\")'",
        ):
            with self.subTest(command=command):
                document = export()
                document["messages"][1]["text"] = "Summarize this conversation."
                document["messages"][2]["content"].append(
                    {"type": "tool", "name": "shell", "state": {"input": {"command": command}}})
                result = read_export(document, "fictional-fingerprint")
                self.assertEqual(result["usage"]["turns"], 1)
                self.assertEqual(result["usage"]["resources"]["total_tokens"], 31)


if __name__ == "__main__":
    unittest.main()
