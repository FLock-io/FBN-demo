"""Conversation behavior on fictional records, exercising the portable runtime."""
import copy
import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path

from fbn.session_analysis.capture.conversation import ConversationCapture, compact_content, control_reply, skill_invocation
from fbn.session_analysis.capture.sources import fresh_state, parse_record
from fbn.session_analysis.summary.task import canonical, load_snapshot, share_projection
from fbn.session_analysis.summary.cli import SummaryService


def row(kind, payload, minute=0):
    return {"type": kind, "timestamp": "2026-10-22T09:%02d:00+08:00" % minute, "payload": payload}


def message(role, text, minute=0, **kwargs):
    return row("response_item", dict(type="message", role=role, content=[{"type": "input_text", "text": text}], **kwargs), minute)


def turn(identity, prompt, amount, minute, phase="final_answer"):
    return [row("event_msg", {"type": "task_started", "turn_id": identity}, minute),
            row("turn_context", {"turn_id": identity, "model": "gpt-6.1-sol", "effort": "high"}, minute),
            message("user", prompt, minute),
            message("assistant", "Result for " + identity, minute+1, phase=phase),
            row("token_usage_record", {"thread_id": "fictional-detail-session", "turn_id": identity,
                "response_id": "usage-"+identity, "usage": {"input_tokens": amount, "output_tokens": 0, "total_tokens": amount}}, minute+1),
            row("event_msg", {"type": "task_complete", "turn_id": identity}, minute+1)]


class ConversationTests(unittest.TestCase):
    def test_control_replies_are_whole_words(self):
        for text in ("Yes, positive, 5.", "no", "Confirmed", "skip"):
            self.assertTrue(control_reply(text, "human"), text)
        # Regression: these were dropped from the analysed work as answers to FBN.
        for text in ("Now document the parser.", "Notes are missing", "Yesterday's build broke"):
            self.assertFalse(control_reply(text, "human"), text)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = self.root/"session.jsonl"
        self.service = SummaryService(self.root/"out", self.root/"codex")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rows):
        header = row("session_meta", {"id": "fictional-detail-session", "cli_version": "0.162.0", "originator": "codex_desktop"})
        self.path.write_text("".join(json.dumps(r)+"\n" for r in [header]+rows))

    def prepare(self, **kwargs):
        return self.service.prepare(session_file=self.path, **kwargs)

    def test_default_capture_recovers_goals_filters_context_and_preserves_reactions(self):
        rows = turn("work-a", "Build a task capture tool", 100, 0)
        rows.insert(2, message("user", '# AGENTS.md instructions\n<INSTRUCTIONS>INJECTED_PRIVATE_BODY</INSTRUCTIONS>'))
        rows.insert(3, message("user", '<external_codex_apps_open_page>{"page_id":null}</external_codex_apps_open_page>'))
        rows += [row("event_msg", {"type": "thread_goal_updated", "goal": {"objective": "Please implement the tool", "status": "active"}}, 2)]
        rows += turn("work-b", '<codex_internal_context source="goal"><objective>Please implement the tool</objective>INTERNAL_GOAL_CONTROL</codex_internal_context>', 70, 2)
        rows += turn("work-c", "That is wrong; please fix the filter", 30, 4, phase="final")
        rows += turn("summary", "$fbn-task-summary", 900, 6)
        self.write(rows)
        record = self.prepare(invocation_turn="t4")["summary"]
        self.assertEqual(record["conversation"]["coverage"]["user_instructions"], 3)
        self.assertEqual(record["conversation"]["coverage"]["assistant_finals"], 3)
        self.assertEqual(record["usage"]["user_followups"], 2)
        self.assertEqual(record["nature"]["suggested_interaction_lens"]["correction"], 1)
        self.assertEqual(record["nature"]["interaction_lens"]["correction"], 0)
        self.assertEqual(record["feedback"]["outcome"], "unknown")
        self.assertIsNone(record["feedback"]["corrections"])
        self.assertEqual(record["conversation"]["user_reactions"][1]["responds_to"], "m4")
        for excluded in ("INJECTED_PRIVATE_BODY", "INTERNAL_GOAL_CONTROL", "$fbn-task-summary", "Result for summary"):
            self.assertNotIn(excluded, canonical(record))

    def test_offline_capture_automatically_excludes_skill_invocation_and_review_turns(self):
        rows = turn("work-a", "Build a report", 100, 0)
        rows += turn("summary", "Use the skill at FBN-summary-skill/SKILL.md to summarise this task", 900, 2)
        reply = '<send_user_message_question_reply>[{"question":"Which task should the summary cover?","answer":"include both"}]</send_user_message_question_reply>'
        rows += turn("review", reply, 800, 4)
        rows += turn("work-b", "Please add the weekly view", 70, 6)
        self.write(rows)
        draft = self.prepare(from_turn="t1", through_turn="t4", invocation_turn="none")
        self.assertEqual(draft["work_turns"], ["t1", "t4"])
        self.assertEqual(draft["summary"]["usage"]["resources"]["total_tokens"], 170)
        self.assertEqual(draft["summary"]["usage"]["user_followups"], 1)
        text = canonical(draft["summary"]["conversation"])
        for excluded in ("Result for summary", "Result for review", "include both", "summarise this task"):
            self.assertNotIn(excluded, text)

    def test_building_the_summary_skill_is_task_work(self):
        self.assertTrue(skill_invocation("Use the skill at fbn/task_summary/skill/SKILL.md to summarise this task"))
        self.assertTrue(skill_invocation("Use the skill at FBN-summary-skill/SKILL.md to summarise this task"))
        prompt = "Please build FBN-summary-skill according to the plan; include usage instructions and tests."
        self.assertFalse(skill_invocation(prompt))
        self.assertFalse(skill_invocation("Please implement $fbn-task-summary and test its capture helper"))
        self.assertFalse(skill_invocation("Build a tool that will use FBN-summary-skill to summarise tasks"))
        self.assertTrue(skill_invocation("Use the skill at /fictional/.codex/fbn/task_summary/skill/SKILL.md"))
        self.write(turn("work", prompt, 100, 0)+turn("summary", "$fbn-task-summary", 900, 2))
        record = self.prepare(invocation_turn="t2")["summary"]
        self.assertEqual(record["usage"]["resources"]["total_tokens"], 100)
        self.assertEqual(record["nature"]["description"]["objective"], prompt)

    def test_mirrored_messages_deduplicate_but_repeated_user_text_survives(self):
        capture = ConversationCapture()
        rows = [row("event_msg", {"type": "task_started", "turn_id": "a"}),
                message("user", "Please fix this", id="raw-a"),
                row("event_msg", {"type": "item_completed", "turn_id": "a", "item": {"type": "UserMessage", "id": "typed-a", "content": [{"type": "text", "text": "Please fix this"}]}}),
                message("user", "Please fix this", id="raw-b"),
                row("event_msg", {"type": "item_completed", "turn_id": "a", "item": {"type": "UserMessage", "id": "typed-b", "content": [{"type": "text", "text": "Please fix this"}]}}),
                message("assistant", "Done\n<oai-mem-citation>HOST_METADATA</oai-mem-citation>", phase="final_answer"),
                row("event_msg", {"type": "item_completed", "turn_id": "a", "item": {"type": "AgentMessage", "id": "typed-final", "content": "Done\n", "phase": "final_answer"}})]
        for i, r in enumerate(rows):
            capture.add(r, i)
        conversation = capture.finish().project(["a"])
        self.assertEqual(conversation["coverage"]["user_instructions"], 2)
        self.assertEqual(conversation["coverage"]["assistant_finals"], 1)
        self.assertNotIn("HOST_METADATA", canonical(conversation))

    def test_visible_tool_details_and_attachments_are_local_and_reasoning_is_omitted(self):
        rows = turn("work", '<in-app-browser-context>AMBIENT_URL</in-app-browser-context>\n## My request:\nAnalyse the attached chart', 100, 0)
        rows[2]["payload"]["content"].append({"type": "localImage", "path": "/fictional/chart.png"})
        rows.insert(3, row("response_item", {"type": "reasoning", "summary": "HIDDEN_REASONING", "encrypted_content": "ENCRYPTED_SENTINEL"}))
        rows.insert(4, row("event_msg", {"type": "item_completed", "turn_id": "work", "started_at_ms": 1, "completed_at_ms": 5,
            "item": {"type": "CommandExecution", "id": "cmd-a", "command": ["python3", "check.py"], "status": "failed", "exit_code": 1, "aggregated_output": "FICTIONAL_PRIVATE_TOOL_OUTPUT"}}))
        rows += turn("summary", "$fbn-task-summary", 900, 2)
        self.write(rows)
        draft = self.prepare(invocation_turn="t2")
        saved = self.service.save(draft["summary_id"], True, control_turn="none")
        record = saved["summary"]
        self.assertEqual(record["conversation"]["coverage"]["attachment_references"], 1)
        self.assertEqual(record["conversation"]["tool_events"][0]["detail"]["exit_code"], 1)
        self.assertIn("FICTIONAL_PRIVATE_TOOL_OUTPUT", canonical(record))
        for excluded in ("HIDDEN_REASONING", "ENCRYPTED_SENTINEL", "AMBIENT_URL"):
            self.assertNotIn(excluded, canonical(record))
        shared = canonical(share_projection(record))
        for excluded in ("FICTIONAL_PRIVATE_TOOL_OUTPUT", "/fictional/chart.png", "Analyse the attached chart"):
            self.assertNotIn(excluded, shared)
        self.assertEqual((Path(saved["summary_path"]).stat().st_mode & 0o777), 0o600)

    def test_narrative_and_reviewed_labels_survive_amendment_without_inventing_acceptance(self):
        self.write(turn("work-a", "Create a report", 100, 0)+turn("work-b", "Please fix the dates", 70, 2)+turn("summary", "$fbn-task-summary", 900, 4))
        draft = self.prepare(invocation_turn="t3")
        narrative = {"objective": "Create a report with complete days", "requirements": ["Fix the date range"], "work_summary": "A revised report was produced", "outputs": ["report.csv"], "unresolved": []}
        saved = self.service.save(draft["summary_id"], True, intents={"f1": "clarification"}, narrative=narrative, control_turn="none")
        amended = self.service.save(saved["summary_id"], amend=True, feedback={"experience_score": 8}, control_turn="none")
        self.assertEqual(amended["summary"]["nature"]["description"]["objective"], narrative["objective"])
        self.assertEqual(amended["summary"]["nature"]["followups"][0]["reviewed_label"], "clarification")
        self.assertEqual(amended["summary"]["nature"]["followups"][0]["suggested_label"], "correction")
        self.assertEqual(amended["summary"]["feedback"]["outcome"], "unknown")
        self.assertNotIn("revised report", canonical(share_projection(amended["summary"])))
        with self.assertRaises(ValueError):
            self.service.save(saved["summary_id"], amend=True, narrative={"objective": []}, control_turn="none")

    def test_new_summary_omits_images_and_duplicate_output_but_keeps_evidence(self):
        rows = turn("work", "Check this chart", 100, 0)
        rows[2]["payload"]["content"].append({"type": "input_image", "image_url": {"url": "data:image/png;base64,ATTACHMENT_BYTES"}})
        rows.insert(3, row("event_msg", {"type": "item_completed", "turn_id": "work", "item": {
            "type": "CommandExecution", "id": "cmd", "stdout": "test passed", "aggregated_output": "test passed",
            "formatted_output": "wrapper: test passed", "stderr": "test passed", "exit_code": 0}}))
        rows.insert(4, row("event_msg", {"type": "item_completed", "turn_id": "work", "item": {
            "type": "McpToolCall", "id": "screen", "result": {"content": [
                {"type": "image", "mimeType": "image/png", "data": "SCREEN_BYTES"},
                {"type": "text", "text": "Useful chart description"},
                {"image_url": {"url": "data:image/png;base64,URL_BYTES"}}]}}}))
        rows += turn("summary", "$fbn-task-summary", 900, 2)
        self.write(rows)
        record = self.prepare(invocation_turn="t2")["summary"]
        content = canonical(record)
        for omitted in ("ATTACHMENT_BYTES", "SCREEN_BYTES", "URL_BYTES", "data:image/"):
            self.assertNotIn(omitted, content)
        self.assertIn("Useful chart description", content)
        cmd = record["conversation"]["tool_events"][0]["detail"]
        self.assertEqual(cmd["stdout"], "test passed")
        self.assertEqual(cmd["stderr"], "test passed")
        self.assertEqual(cmd["formatted_output"], "wrapper: test passed")
        self.assertEqual(cmd["output_aliases"], {"aggregated_output": "stdout"})
        self.assertNotIn("aggregated_output", cmd)
        self.assertEqual(record["usage"]["resources"]["total_tokens"], 100)

    def test_nested_raw_tool_json_is_compacted_idempotently_without_changing_source(self):
        raw = {"output": json.dumps({"images": [{"type": "base64", "media_type": "image/png", "data": "RAW_BYTES"}],
            "stdout": "different", "aggregated_output": "different", "stderr": "error"}),
            "arguments": {"path": "/fictional/chart.png"}}
        before = copy.deepcopy(raw)
        result = compact_content(raw)
        self.assertEqual(raw, before)
        self.assertEqual(compact_content(result), result)
        self.assertNotIn("RAW_BYTES", canonical(result))
        self.assertEqual(json.loads(result["output"])["stderr"], "error")
        self.assertEqual(result["arguments"], raw["arguments"])
        self.assertEqual(compact_content({"stdout": "one", "aggregated_output": "two"}),
                         {"stdout": "one", "aggregated_output": "two"})

    def test_bare_encoded_images_and_images_inside_text_are_omitted(self):
        for header in (b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff', b'GIF89a', b'RIFF1234WEBP'):
            image = base64.b64encode(header+b'x'*100).decode()
            self.assertEqual(compact_content(image), '[image bytes omitted]')
            self.assertEqual(compact_content('image="'+image+'"; done'), 'image="[image bytes omitted]"; done')
        text = base64.b64encode(b'ordinary command output '*10).decode()
        self.assertEqual(compact_content(text), text)
        self.assertEqual(compact_content('iVBORw0KGgo is a PNG prefix'), 'iVBORw0KGgo is a PNG prefix')
        self.assertEqual(compact_content('CiVBORw0KGgoAAAANSUhEUgAA'+'A'*16+'...'), 'C[image bytes omitted]...')

    def test_old_schema_can_still_be_exported(self):
        self.write(turn("work", "Build a report", 100, 0)+turn("summary", "$fbn-task-summary", 900, 2))
        draft = self.prepare(invocation_turn="t2")
        old = copy.deepcopy(self.service.save(draft["summary_id"], True, control_turn="none")["summary"])
        old["schema"] = "fbn-task-summary-0"
        old.pop("conversation")
        self.assertEqual(share_projection(old)["usage"]["resources"]["total_tokens"], 100)

    def test_parser_recognizes_both_final_phase_spellings(self):
        state = fresh_state("fictional", "test")
        for i, r in enumerate(turn("work", "Write a report", 100, 0)+[message("assistant", "Second final", 2, phase="final")]):
            parse_record(state, r, i, "test")
        self.assertEqual(sum(e["type"] == "assistant_final" for e in state["events"]), 2)


if __name__ == "__main__":
    unittest.main()
