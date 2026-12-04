"""Fixture tests for native-smoke assertions, not evidence of live operation."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import sys
from tempfile import TemporaryDirectory
import unittest

from fbn.session_analysis.config import ModelProfile
from fbn.session_analysis.submission import TOKEN_KEYS, build_submission
from fbn.session_analysis.workflow import QUESTIONS, STAGES
from fbn.session_analysis.codex_adapter import _feedback_schema
from tests.task_analytics.test_pipeline import fixture


PATH = Path(__file__).resolve().parents[2] / "integrations/codex/smoke.py"
SPEC = importlib.util.spec_from_file_location("fbn_codex_smoke_assertions", PATH)
smoke = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = smoke
SPEC.loader.exec_module(smoke)


def fictional_record(effort, feedback):
    summary = fixture()
    summary["conversation"]["messages"] = summary["conversation"]["messages"][:2]
    summary["configuration"] = {"harness": {"name": "codex", "provider": "openai"},
                                "model": "gpt-6-luna", "effort": effort}
    tokens = {"input_tokens": 100, "cached_input_tokens": 0, "output_tokens": 11,
              "reasoning_output_tokens": 0, "total_tokens": 111}
    summary["usage"] = {"turns": 1, "resources": tokens, "resource_coverage": {"status": "complete"}}
    analysis = {"schema": "fbn-session-analytics-1", "quality": {
        "processing_status": "complete", "source_coverage": "partial",
        "analysis_coverage": "all_retained_messages_declared", "input_truncated": False,
        "quote_validation": "passed", "tool_coverage": {"total_events": 0, "selected_events": 0, "omitted_events": 0}}}
    profile = ModelProfile()
    calls = [{"stage": stage, "evaluator": profile.identity, "reported_model": profile.model,
              "usage": {"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 5,
                        "reasoning_output_tokens": 0, "total_tokens": 15}}
             for stage in ("evidence", "assessment")]
    return build_submission(summary, analysis, profile, calls, feedback), tokens


class CodexSmokeAssertionTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.expectations, self.items, self.forms, self.records = [], [], [], []
        for label, effort, feedback, choices in (
            ("alpha", "low", {"will_use": True, "happy_with_work": "neutral", "worked_score": 4},
             {"will_use": "Yes", "happy_with_work": "Neutral", "worked_score": "4"}),
            ("beta", "medium", {"will_use": False, "happy_with_work": "positive", "worked_score": 2},
             {"will_use": "No", "happy_with_work": "Positive", "worked_score": "2"}),
        ):
            record, tokens = fictional_record(effort, feedback)
            output = self.root / "reports" if label == "alpha" else None
            expected = smoke.ExpectedRun(label, "fictional-thread-" + label, "fictional-turn-" + label,
                "gpt-6-luna", effort, tokens, "partial", feedback, choices,
                ("FBN-CODEX-FICTIONAL-ALPHA", "FBN-CODEX-FICTIONAL-BETA", "fictional-thread-alpha", "fictional-thread-beta"), output)
            path = None
            if output is not None:
                output.mkdir()
                path = output / "fictional-report.json"
                path.write_text(json.dumps(record))
            envelope = {"status": "complete", "stages": dict.fromkeys(STAGES, "complete"),
                "error_code": None, "submission": record, "saved_private_archive": None,
                "saved_submission": str(path) if path else None, "reused_stages": []}
            item = {"server": "fbn", "tool": "summarize_current_session", "status": "completed", "error": None,
                "_test_thread_id": expected.thread_id, "_test_turn_id": expected.turn_id,
                "arguments": {"output_directory": str(output)} if output else {"no_save": True},
                "result": {"isError": False, "content": [{"type": "text", "text": json.dumps(envelope)}]}}
            self.expectations.append(expected)
            self.items.append(item)
            self.records.append(record)
            self.forms.append({"thread": expected.thread_id, "fields": [q["field"] for q in QUESTIONS], "choices": choices})
        self.client = SimpleNamespace(forms=self.forms, tool_results=self.items)
        self.outcomes = dict.fromkeys((run.thread_id for run in self.expectations), {"status": "completed"})

    def tearDown(self):
        self.temp.cleanup()

    def mutate(self, index, callback):
        content = self.items[index]["result"]["content"][0]
        envelope = json.loads(content["text"])
        callback(envelope)
        content["text"] = json.dumps(envelope)

    def test_validated_pair_requires_actual_saved_file_and_distinct_source_feedback(self):
        records = smoke.verify_native_runs(self.client, self.expectations, self.outcomes)
        self.assertEqual([record["human_feedback"]["worked_score"] for record in records], [4, 2])
        self.assertEqual([record["work_setup"][0]["reasoning_effort"] for record in records], ["low", "medium"])
        self.assertNotEqual(records[0]["record_id"], records[1]["record_id"])

    def test_two_forms_do_not_hide_a_failed_tool_or_incomplete_workflow(self):
        self.items[1]["result"]["isError"] = True
        with self.assertRaisesRegex(RuntimeError, "native_tool_failed"):
            smoke.verify_native_runs(self.client, self.expectations, self.outcomes)
        self.items[1]["result"]["isError"] = False
        self.mutate(1, lambda envelope: envelope.update(status="failed", error_code="model_unavailable"))
        with self.assertRaisesRegex(RuntimeError, "native_workflow_incomplete"):
            smoke.verify_native_runs(self.client, self.expectations, self.outcomes)

    def test_wrong_profile_request_count_usage_and_scope_fail(self):
        cases = (
            (lambda envelope: envelope["submission"]["provenance"]["evaluator"].update(model="gpt-6.1-luna"), "evaluator_profile_mismatch"),
            (lambda envelope: envelope["submission"]["provenance"].update(model_requests=3), "unexpected_evaluator_request_count"),
            (lambda envelope: envelope["submission"]["work_usage"].update(total_tokens=30), "original_work_usage_mismatch"),
            (lambda envelope: envelope["submission"]["timing"].update(work_turns=2), "invocation_or_feedback_entered_work"),
            (lambda envelope: envelope["stages"].update(assessment="failed"), "native_stages_incomplete"),
        )
        original = deepcopy(self.items[1])
        for mutation, code in cases:
            self.items[1] = deepcopy(original)
            self.mutate(1, mutation)
            with self.subTest(code=code), self.assertRaisesRegex(RuntimeError, code):
                smoke.verify_native_result(self.items[1], self.expectations[1])

    def test_source_swap_between_threads_is_detected_even_when_both_forms_exist(self):
        a, b = self.items
        a["result"], b["result"] = b["result"], a["result"]
        with self.assertRaisesRegex(RuntimeError, "original_work_profile_mismatch"):
            smoke.verify_native_runs(self.client, self.expectations, self.outcomes)

    def test_private_marker_in_schema_valid_label_is_rejected(self):
        self.mutate(1, lambda envelope: envelope["submission"]["work_setup"][0].update(provider="FBN-CODEX-FICTIONAL-ALPHA"))
        with self.assertRaisesRegex(RuntimeError, "source_content_in_submission"):
            smoke.verify_native_result(self.items[1], self.expectations[1])

    def test_saved_file_must_exist_and_match_the_tool_submission(self):
        path, = self.expectations[0].output_directory.iterdir()
        path.write_text(json.dumps(self.records[1]))
        with self.assertRaisesRegex(RuntimeError, "saved_report_differs_from_tool_result"):
            smoke.verify_native_result(self.items[0], self.expectations[0])
        path.unlink()
        with self.assertRaisesRegex(RuntimeError, "saved_report_outside_requested_directory"):
            smoke.verify_native_result(self.items[0], self.expectations[0])

    def test_no_save_result_cannot_claim_a_saved_path(self):
        self.mutate(1, lambda envelope: envelope.update(saved_submission=str(self.root / "unexpected.json")))
        with self.assertRaisesRegex(RuntimeError, "preview_was_saved"):
            smoke.verify_native_result(self.items[1], self.expectations[1])

    def test_form_reply_uses_thread_specific_declared_answers(self):
        client = smoke.Client.__new__(smoke.Client)
        client.feedback_choices = {run.thread_id: run.choices for run in self.expectations}
        client.forms = []
        sent = []
        client.send = sent.append
        beta = self.expectations[1]
        params = {"serverName": "fbn", "threadId": beta.thread_id,
                  "mode": "form", "requestedSchema": _feedback_schema(QUESTIONS)}
        client.handle({"id": 1, "method": "mcpServer/elicitation/request", "params": params})
        self.assertEqual(sent[0]["result"]["content"], beta.choices)
        for changes, code in (({"threadId": "foreign-thread"}, "unexpected_feedback_owner"),
                              ({"serverName": "unrelated"}, "unexpected_feedback_server")):
            with self.assertRaisesRegex(RuntimeError, code):
                client.handle({"id": 2, "method": "mcpServer/elicitation/request", "params": dict(params, **changes)})
        self.assertEqual(len(sent), 1)

    def test_correct_forms_are_insufficient_without_two_completed_tool_calls(self):
        self.client.tool_results = []
        with self.assertRaisesRegex(RuntimeError, "unexpected_native_tool_call_count"):
            smoke.verify_native_runs(self.client, self.expectations, self.outcomes)


if __name__ == "__main__":
    unittest.main()
