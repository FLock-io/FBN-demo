from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import ast
import json
import os
import shutil
import sys
import unittest

from fbn.session_analysis.analysis.contracts import ContractError, unknown_claim, validate
from fbn.session_analysis.transports.codex import CodexJudge, ModelError, codex_executable
from fbn.session_analysis.analysis.normalize import normalize
from fbn.session_analysis.transports.openai import OpenAIResponsesJudge
from fbn.session_analysis.analysis.pipeline import prepare_preview, run_batch, validate_saved
from fbn.session_analysis.analysis.reduce import reduce_assessment, validate_extraction
from fbn.session_analysis.analysis.report import build_indicators
from fbn.session_analysis.analysis.storage import file_digest


def fixture(identity="fictional-report"):
    text = [("user", "Create a weekly usage report."), ("assistant", "The report is ready."),
            ("user", "The dates are wrong. Please fix them."), ("assistant", "The dates are corrected."),
            ("user", "I will use this report. Getting here was frustrating."), ("assistant", "Understood; we will keep this version.")]
    messages = [{"ref": "m%s" % (i + 1), "message_key": "example-key-%s" % i,
                 "role": role, "text": body, "kind": "assistant_final" if role == "assistant" else "task_request" if not i else "followup",
                 "origin": "user_message" if role == "user" else "assistant_message", "turn": i // 2 + 1,
                 "timestamp": "2026-10-25T09:0%s:00+08:00" % i, "attachments": []} for i, (role, body) in enumerate(text)]
    return {"schema": "fbn-session-summary-1", "summary_id": identity, "revision": 2,
            "scope": {"type": "session", "task_segmentation": "not_performed"},
            "capture": {"state": "final", "source": "fictional_fixture", "source_pending_line": False},
            "conversation": {"mode": "detailed", "messages": messages, "tool_events": [],
                             "coverage": {"status": "partial"}, "classification_method": "rules-v3"},
            "session": {"started_at": messages[0]["timestamp"], "ended_at": messages[-1]["timestamp"], "elapsed_minutes": 5},
            "configuration": {"configurations": ["fictional-model"], "config": "fictional-model"},
            "usage": {"resources": {"total_tokens": 9000}, "resource_coverage": {"status": "recorded_turns"}, "cost": None},
            "feedback": {"acceptance": "unknown", "satisfaction": "unknown"}}


def evidence_draft(data):
    messages = data["conversation"]["messages"]
    entries = [{"id": "q1", "source_ref": "m1", "quote": messages[0]["text"], "occurrence": 0, "speaker_context": "own_user_statement"},
               {"id": "q2", "source_ref": "m3", "quote": messages[2]["text"], "occurrence": 0, "speaker_context": "own_user_statement"},
               {"id": "q3", "source_ref": "m5", "quote": "I will use this report.", "occurrence": 0, "speaker_context": "own_user_statement"},
               {"id": "q4", "source_ref": "m5", "quote": "Getting here was frustrating.", "occurrence": 0, "speaker_context": "own_user_statement"}]
    return {"evidence": entries, "events": [
        {"id": "g1", "message_ref": "m3", "evidence_ids": ["q2"], "target_output_refs": ["m2"], "event_types": ["iteration_request", "failure_report"], "intents": ["correction"], "target_scope": "current_session", "supersedes": []},
        {"id": "g2", "message_ref": "m5", "evidence_ids": ["q3", "q4"], "target_output_refs": ["m4"], "event_types": ["acceptance", "negative_experience"], "intents": ["other"], "target_scope": "current_session", "supersedes": []}],
        "inspected_user_refs": ["m1", "m3", "m5"], "unresolved_user_refs": []}


def assessment_draft():
    def claim(label, ids, target):
        return dict(unknown_claim("unused"), label=label, basis="explicit_user_statement", evidence_ids=ids,
                    target_output_refs=target, scope="specific_result", applies_to_latest_scope=True,
                    confidence="high", unknown_reasons=[], rationale="Fictional direct statement")
    return {"classification": {"objective": "Create a weekly usage report", "primary_category": "data", "secondary_categories": [],
                                "task_type": "report_generation", "difficulty": "unknown", "multiple_objectives": False,
                                "evidence_ids": ["q1"], "rationale": "A data report was requested."},
            "assessment": {"acceptance": claim("accepted", ["q3"], ["m4"]),
                           "satisfaction": claim("negative", ["q4"], []),
                           "task_success": unknown_claim("no_success_evidence", ["q3"])},
            "additional_evidence": [], "event_updates": [], "latest_substantive_output_refs": ["m4"],
            "inspected_message_refs": ["m%s" % i for i in range(1, 7)]}


class FixtureJudge:
    identity = {"transport": "fictional-test", "model": "fictional"}
    def __init__(self, data, hook=None):
        self.data, self.calls, self.hook = data, 0, hook
    def call(self, stage, payload, schema, directory):
        self.calls += 1
        if self.hook:
            self.hook(stage)
        value = evidence_draft(self.data) if stage == "evidence" else assessment_draft()
        return value, {"stage": stage, "usage": {}, "reused": False}


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.inputs = self.root / "inputs"
        self.inputs.mkdir()
        self.path = self.inputs / "session-fictional.json"
        self.data = fixture()
        self.save()
    def tearDown(self):
        self.temp.cleanup()
    def save(self):
        self.path.write_text(json.dumps(self.data, ensure_ascii=False))
    def result(self, first=None, second=None):
        packet = normalize(self.path)
        extracted = validate_extraction(packet, first or evidence_draft(self.data))
        return reduce_assessment(packet, extracted, second or assessment_draft(), [])
    def test_independent_acceptance_and_negative_satisfaction(self):
        result = self.result()
        self.assertEqual(result["assessment"]["acceptance"]["label"], "accepted")
        self.assertEqual(result["assessment"]["satisfaction"]["label"], "negative")
        self.assertEqual(result["assessment"]["task_success"]["label"], "unknown")
        self.assertEqual(result["assessment"]["iteration"]["latest_state"], "closed_by_user")
        self.assertEqual(result["signals"]["correction_message_lower_bound"], 1)
        self.assertEqual(result["data_origin"], "fictional")
    def test_authorization_and_courtesy_cannot_be_acceptance(self):
        for wording in ("Go ahead", "Thanks", "好的", "继续"):
            self.data["conversation"]["messages"][4]["text"] = wording
            self.save()
            draft = evidence_draft(self.data)
            draft["evidence"][2]["quote"] = wording
            result = self.result(first=draft)
            self.assertEqual(result["assessment"]["acceptance"]["label"], "unknown")
    def test_new_result_after_feedback_does_not_inherit_acceptance(self):
        second = assessment_draft()
        second["latest_substantive_output_refs"] = ["m6"]
        result = self.result(second=second)
        self.assertEqual(result["assessment"]["acceptance"]["label"], "unknown")
        self.assertIn("substantive_result_after_feedback", result["assessment"]["acceptance"]["unknown_reasons"])
        self.assertTrue(any("acceptance" in e["event_types"] for e in result["events"]))

    def test_initial_question_is_not_feedback_on_the_answer(self):
        first, second = evidence_draft(self.data), assessment_draft()
        messages = self.data["conversation"]["messages"]
        del messages[2:]
        messages[0]["text"], messages[1]["text"] = "What is 27 plus 15?", "42"
        self.save()
        first.update(events=[], inspected_user_refs=["m1"], evidence=[
            dict(first["evidence"][0], quote=messages[0]["text"]),
            dict(first["evidence"][1], source_ref="m2", quote="42", speaker_context="assistant_claim")])
        second.update(latest_substantive_output_refs=["m2"], inspected_message_refs=["m1", "m2"])
        second["classification"].update(objective="Compute the total", primary_category="other",
                                        task_type="arithmetic", rationale="Simple addition")
        second["assessment"].update(acceptance=unknown_claim("no_feedback"), satisfaction=unknown_claim("no_feedback"))
        success = second["assessment"]["task_success"]
        success.update(label="succeeded", basis="contextual_inference", scope="whole_session",
                       applies_to_latest_scope=True, confidence="high", target_output_refs=["m2"],
                       unknown_reasons=[], rationale="The answer matches the sum.")
        for ids in (["q1", "q2"], ["q2"]):
            with self.subTest(evidence=ids):
                success["evidence_ids"] = ids
                result = self.result(first, second)
                self.assertEqual(result["events"], [])
                self.assertEqual(result["quality"]["downgraded_claims"], [])
                self.assertEqual(result["assessment"]["task_success"]["label"], "succeeded")
                self.assertEqual(result["assessment"]["acceptance"]["label"], "unknown")

        # The evaluator still claims success, but cites only the request.
        messages[1]["text"] = first["evidence"][1]["quote"] = "17"
        self.save()
        success["evidence_ids"] = ["q1"]
        claim = self.result(first, second)["assessment"]["task_success"]
        self.assertEqual((claim["label"], claim["confidence"]), ("unknown", "unknown"))
        self.assertEqual(claim["unknown_reasons"], ["no_success_evidence"])

    def test_contextual_success_needs_evidence_of_the_current_result(self):
        first, second = evidence_draft(self.data), assessment_draft()
        claim = second["assessment"]["task_success"]
        claim.update(label="succeeded", basis="contextual_inference", scope="specific_result",
                     applies_to_latest_scope=True, confidence="high", target_output_refs=["m4"],
                     unknown_reasons=[], rationale="The revised report has the correct dates.")
        for ref, quote, context in (("m2", "The report is ready.", "assistant_claim"),
                                    ("m4", "The dates are corrected.", "assistant_claim")):
            second["additional_evidence"].append(dict(first["evidence"][0], id=ref, source_ref=ref,
                                                       quote=quote, speaker_context=context))
        for ref, expected in (("m2", "unknown"), ("m4", "succeeded"), ("q3", "unknown")):
            with self.subTest(citation=ref):
                claim["evidence_ids"] = [ref]
                self.assertEqual(self.result(first, second)["assessment"]["task_success"]["label"], expected)

        # A user can report success separately from willingness to use the result.
        first["events"][1]["event_types"].append("success_report")
        first["events"][1]["evidence_ids"].append("q5")
        first["evidence"].append(dict(first["evidence"][2], id="q5", quote="The dates are right now."))
        self.data["conversation"]["messages"][4]["text"] += " The dates are right now."
        self.save()
        claim["evidence_ids"] = ["q5"]
        for label, expected in (("succeeded", "succeeded"), ("partially_succeeded", "partially_succeeded"),
                                ("failed", "unknown"), ("unknown", "unknown")):
            with self.subTest(label=label):
                claim["label"] = label
                self.assertEqual(self.result(first, second)["assessment"]["task_success"]["label"], expected)
        claim.update(label="succeeded", applies_to_latest_scope=False)
        self.assertEqual(self.result(first, second)["assessment"]["task_success"]["label"], "unknown")

    def test_tool_check_must_cover_the_current_result(self):
        first, second = evidence_draft(self.data), assessment_draft()
        check = {"detail": {"stdout": "Date check passed"}}
        self.data["conversation"]["tool_events"] = [check]
        second["additional_evidence"] = [dict(id="check", source_ref="tool1", occurrence=0,
                                              quote="Date check passed", speaker_context="tool_output")]
        claim = second["assessment"]["task_success"]
        claim.update(label="succeeded", scope="specific_result", applies_to_latest_scope=True,
                     confidence="high", evidence_ids=["check"], unknown_reasons=[], rationale="Dates verified.")
        # m2 is the first draft in turn 1, m4 the revision in turn 2.
        for basis in ("contextual_inference", "recorded_check"):
            for turn, targets, expected in ((1, ["m4"], "unknown"), (1, [], "unknown"),
                                             (None, ["m4"], "unknown"), (2, ["m2"], "unknown"),
                                             (2, ["m4"], "succeeded"), (3, [], "succeeded")):
                with self.subTest(basis=basis, turn=turn, targets=targets):
                    check["turn"] = turn
                    self.save()
                    claim.update(basis=basis, target_output_refs=targets)
                    self.assertEqual(self.result(first, second)["assessment"]["task_success"]["label"], expected)

    def test_later_unrelated_quote_cannot_extend_feedback_to_a_new_result(self):
        first, second = evidence_draft(self.data), assessment_draft()
        second["assessment"]["task_success"] = dict(
            second["assessment"]["acceptance"], label="failed", evidence_ids=["q2", "q3"], target_output_refs=["m2"])
        # The later user accepted the revised report but did not report another failure.
        result = self.result(first, second)
        self.assertEqual(result["assessment"]["task_success"]["unknown_reasons"], ["substantive_result_after_feedback"])
        self.assertEqual(result["assessment"]["acceptance"]["label"], "accepted")

        self.data["conversation"]["messages"][4]["text"] = "What time is it?"
        self.save()
        first["evidence"][2:] = [dict(first["evidence"][2], quote="What time is it?")]
        first["events"][1].update(evidence_ids=["q3"], intents=["topic_change"], event_types=[],
                                  target_output_refs=[])
        second["assessment"]["acceptance"].update(basis="contextual_inference")
        second["assessment"]["satisfaction"] = unknown_claim("no_feedback")
        result = self.result(first, second)
        self.assertEqual(result["assessment"]["task_success"]["unknown_reasons"], ["substantive_result_after_feedback"])
        self.assertEqual(result["assessment"]["acceptance"]["unknown_reasons"], ["no_relevant_current_user_reaction"])

    def test_report_keeps_scoped_signals_and_embedded_context_separate(self):
        first = evidence_draft(self.data)
        first['evidence'][1]['speaker_context'] = 'quoted_or_embedded'
        second = assessment_draft()
        second['latest_substantive_output_refs'] = ['m6']
        result = self.result(first=first, second=second)
        indicators = build_indicators([result], {'eligible_inputs': 1, 'selected_input_files': 1,
                                                'entries': [{'status': 'complete'}]})
        self.assertEqual(indicators['explicit_acceptance_detected']['numerator'], 0)
        self.assertEqual(indicators['sessions_with_scoped_acceptance_signals']['numerator'], 1)
        self.assertEqual(indicators['observed_corrective_messages'], 0)
        self.assertEqual(indicators['followup_evidence_coverage'], {
            'retained_user_role_messages': 2, 'with_own_user_evidence': 1, 'embedded_context_only': 1})
    def test_multi_objective_partial_scope_is_not_whole_session_acceptance(self):
        second = assessment_draft()
        second["classification"]["multiple_objectives"] = True
        self.assertEqual(self.result(second=second)["assessment"]["acceptance"]["label"], "unknown")
    def test_unindexed_user_event_is_rejected_during_validation(self):
        data = normalize(self.path)
        # An inconsistent source map must not reach the feedback chronology lookup.
        data["sources"]["missing"] = dict(data["sources"]["m5"])
        draft = evidence_draft(self.data)
        draft["events"][1]["message_ref"] = "missing"
        draft["evidence"][2]["source_ref"] = "missing"
        with self.assertRaisesRegex(ContractError, "invalid event message reference"):
            validate_extraction(data, draft)

    def test_quoted_example_is_not_own_user_feedback(self):
        first = evidence_draft(self.data)
        first["evidence"][2]["speaker_context"] = "quoted_or_embedded"
        claim = self.result(first=first)["assessment"]["acceptance"]
        self.assertEqual(claim["label"], "unknown")
        self.assertIn("no_matching_current_user_statement", claim["unknown_reasons"])

    def test_invalid_quote_preserves_unknown_correction_count(self):
        first = evidence_draft(self.data)
        first["evidence"][1]["quote"] = "A fabricated correction"
        result = self.result(first=first)
        self.assertEqual(result["signals"]["unknown_intent_messages"], 1)
        self.assertFalse(result["signals"]["correction_count_complete_for_retained_messages"])
        self.assertEqual(len(result["quality"]["rejected_evidence"]), 1)
    def test_unicode_offsets_resolve_in_original_text(self):
        self.data["conversation"]["messages"][0]["text"] = "前缀🐈 请整理数据"
        self.save()
        first = evidence_draft(self.data)
        first["evidence"][0]["quote"] = "请整理数据"
        result = self.result(first=first)
        quote = result["evidence"][0]
        self.assertEqual(quote["start"], 4)
        self.assertEqual(self.data["conversation"]["messages"][0]["text"][quote["start"]:quote["end"]], quote["quote"])
    def test_missing_inspection_is_processing_error(self):
        first = evidence_draft(self.data)
        first["inspected_user_refs"].pop()
        with self.assertRaises(ContractError):
            self.result(first=first)
    def test_known_tool_refs_do_not_reject_complete_message_coverage(self):
        self.data["conversation"]["tool_events"] = [
            {"ref": "raw-tool-1", "detail": {"stdout": "1 test passed"}},
            {"ref": "raw-tool-2", "detail": {"stdout": "2 tests passed"}},
        ]
        self.save()
        packet = normalize(self.path, tool_limit=2)
        first = validate_extraction(packet, evidence_draft(self.data))
        draft = assessment_draft()
        draft["inspected_message_refs"] += ["tool1", "tool2"]
        result = reduce_assessment(packet, first, draft, [])
        self.assertEqual(result["assessment"]["acceptance"]["label"], "accepted")
        self.assertEqual(result["quality"]["analysis_coverage"], "all_retained_messages_declared")
        self.assertIn({"reason": "known_tool_refs_in_message_coverage", "source_refs": ["tool1", "tool2"]},
                      result["quality"]["warnings"])
        self.assertEqual(draft["inspected_message_refs"][-2:], ["tool1", "tool2"])
    def test_coverage_reports_missing_unknown_and_duplicate_refs_separately(self):
        cases = [
            (["m1", "m2", "m3", "m4", "m5"], "missing=['m6']"),
            (["m1", "m2", "m3", "m4", "m5", "m6", "tool99"], "unknown=['tool99']"),
            (["m1", "m2", "m3", "m4", "m5", "m6", "m1"], "duplicate=['m1']"),
        ]
        for refs, expected in cases:
            with self.subTest(expected=expected):
                draft = assessment_draft()
                draft["inspected_message_refs"] = refs
                with self.assertRaises(ContractError) as error:
                    self.result(second=draft)
                self.assertIn(expected, str(error.exception))
    def test_known_tool_refs_cannot_replace_missing_messages_or_repeat(self):
        self.data["conversation"]["tool_events"] = [{"ref": "raw-tool", "detail": {"stdout": "1 test passed"}}]
        self.save()
        packet = normalize(self.path, tool_limit=1)
        first = validate_extraction(packet, evidence_draft(self.data))
        for refs, expected in [(["m1", "m2", "m3", "m4", "m5", "tool1"], "missing=['m6']"),
                               (["m1", "m2", "m3", "m4", "m5", "m6", "tool1", "tool1"], "duplicate=['tool1']")]:
            draft = assessment_draft()
            draft["inspected_message_refs"] = refs
            with self.assertRaises(ContractError) as error:
                reduce_assessment(packet, first, draft, [])
            self.assertIn(expected, str(error.exception))
    def test_retry_receives_actionable_coverage_diagnostics(self):
        repairs = []
        class RepairJudge(FixtureJudge):
            def call(inner, stage, payload, schema, directory):
                value, call = super().call(stage, payload, schema, directory)
                if stage == "assessment":
                    repairs.append(payload.get("contract_repair"))
                    if len(repairs) == 1:
                        value["inspected_message_refs"].remove("m6")
                return value, call
        manifest, result = run_batch(self.inputs, self.root / "repaired", RepairJudge(self.data), workers=1)
        self.assertEqual(result["sessions"], 1)
        self.assertIsNone(repairs[0])
        self.assertIn("missing=['m6']", repairs[1])
    def test_declared_unresolved_intent_prevents_an_exact_count(self):
        first = evidence_draft(self.data)
        first["unresolved_user_refs"] = ["m3"]
        result = self.result(first=first)
        self.assertEqual(result["signals"]["unknown_intent_messages"], 1)
        self.assertFalse(result["signals"]["correction_count_complete_for_retained_messages"])
    def test_duplicate_event_cannot_double_count_corrections(self):
        first = evidence_draft(self.data)
        first["events"].append(dict(first["events"][0], id="duplicate"))
        with self.assertRaises(ContractError):
            self.result(first=first)
    def test_false_is_not_an_integer(self):
        with self.assertRaises(ContractError):
            validate(False, {"type": "integer"})
    def test_batch_preserves_sources_feedback_and_usage_and_reuses_results(self):
        before = self.path.read_bytes()
        judge = FixtureJudge(self.data)
        manifest, indicators = run_batch(self.inputs, self.root / "out", judge, workers=1)
        self.assertEqual(judge.calls, 2)
        self.assertEqual(indicators["explicit_acceptance_detected"]["numerator"], 1)
        self.assertEqual(indicators["resource_context"]["recorded_tokens"], 9000)
        manifest, again = run_batch(self.inputs, self.root / "out", judge, workers=1)
        self.assertEqual(judge.calls, 2)
        self.assertTrue(manifest["entries"][0]["reused"])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(validate_saved(self.root / "out")["errors"], [])

    def test_reused_record_tracks_a_new_immutable_source_snapshot(self):
        judge = FixtureJudge(self.data)
        run_batch(self.inputs, self.root / "out", judge, workers=1)
        replacement = self.root / "replacement-input"
        replacement.mkdir()
        replacement_path = replacement / self.path.name
        shutil.copyfile(self.path, replacement_path)
        run_batch(replacement, self.root / "out", judge, workers=1)
        record = json.loads((self.root / "out" / "analysis-fictional-report.json").read_text())
        self.assertEqual(record["source"]["path"], str(replacement_path.resolve()))
        self.assertEqual(validate_saved(self.root / "out")["errors"], [])
    def test_missing_baseline_reports_validation_failure(self):
        run_batch(self.inputs, self.root / "out", FixtureJudge(self.data), workers=1)
        self.path.unlink()
        result = validate_saved(self.root / "out")
        self.assertFalse(result["baseline_unchanged"])
        self.assertEqual(result["verified_quotes"], 0)
        self.assertEqual(len(result["errors"]), 1)
    def test_output_cannot_overlap_baseline(self):
        with self.assertRaises(ValueError):
            run_batch(self.inputs, self.inputs / "nested", FixtureJudge(self.data))
    def test_failure_is_not_an_unknown_outcome(self):
        self.path.write_text("invalid JSON")
        manifest, result = run_batch(self.inputs, self.root / "out", FixtureJudge(self.data))
        self.assertEqual(result["failures"], 1)
        self.assertEqual(result["sessions"], 0)
        self.assertIsNone(result["explicit_acceptance_detected"]["fraction"])
    def test_source_change_defers_publication(self):
        def change(stage):
            if stage == "assessment":
                self.data["revision"] = 3
                self.save()
        manifest, result = run_batch(self.inputs, self.root / "out", FixtureJudge(self.data, change), workers=1)
        self.assertEqual(result["deferred"], 1)
        self.assertFalse(manifest["baseline_unchanged"])
        self.assertEqual(list((self.root / "out").glob("analysis-*.json")), [])
    def test_preview_has_no_model_calls_and_exact_outgoing_messages(self):
        preview = prepare_preview(self.inputs, self.root / "preview", "gpt-6.1-sol", expect_count=1,
                                  reasoning="high", provider="openai-responses")
        self.assertEqual(preview["network_requests_performed"], 0)
        self.assertEqual((preview["model"], preview["reasoning"], preview["provider"]),
                         ("gpt-6.1-sol", "high", "openai-responses"))
        packet = json.loads(next((self.root / "preview/outgoing-packets").glob("*.json")).read_text())
        self.assertEqual(packet["messages"][0]["text"], self.data["conversation"]["messages"][0]["text"])
        self.assertTrue(preview["baseline_unchanged"])
    def test_pilot_style_defaults_use_conversation_without_tool_excerpts(self):
        self.data["conversation"]["tool_events"] = [{"ref": "raw-tool", "detail": {"stdout": "1 test passed"}}]
        self.save()
        before = self.path.read_bytes()
        preview = prepare_preview(self.inputs, self.root / "preview", "fictional-model")
        packet = json.loads(next((self.root / "preview/outgoing-packets").glob("*.json")).read_text())
        self.assertEqual(preview["analysis_mode"], "conversation_only")
        self.assertEqual(packet["tool_excerpts"], [])
        captured = []
        class RecordingJudge(FixtureJudge):
            def call(inner, stage, payload, schema, directory):
                captured.append(payload if stage == "evidence" else payload["dialogue"])
                return super().call(stage, payload, schema, directory)
        manifest, result = run_batch(self.inputs, self.root / "out", RecordingJudge(self.data), workers=1)
        self.assertEqual(manifest["analysis_mode"], "conversation_only")
        self.assertEqual(result["sessions"], 1)
        self.assertTrue(all(packet["tool_excerpts"] == [] for packet in captured))
        explicit = prepare_preview(self.inputs, self.root / "with-tools", "fictional-model", tool_limit=1)
        self.assertEqual(explicit["analysis_mode"], "conversation_with_optional_tool_excerpts")
        self.assertGreater(explicit["sessions"][0]["tool_excerpt_characters"], 0)
        self.assertEqual(self.path.read_bytes(), before)
    def test_report_escapes_injected_html(self):
        class HtmlJudge(FixtureJudge):
            def call(inner, stage, payload, schema, directory):
                value, call = super().call(stage, payload, schema, directory)
                if stage == "assessment":
                    value["classification"]["objective"] = "<script>alert(1)</script>"
                return value, call
        run_batch(self.inputs, self.root / "out", HtmlJudge(self.data), workers=1)
        text = (self.root / "out/report.html").read_text()
        self.assertNotIn("<script>", text)
        self.assertIn("&lt;script&gt;", text)
    def test_no_summary_or_demo_imports(self):
        package = Path(__file__).resolve().parents[2] / "fbn/session_analysis/analysis"
        paths = sorted(package.rglob("*.py"))
        self.assertTrue(paths)
        for path in paths:
            for node in ast.walk(ast.parse(path.read_text())):
                names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) and node.level == 0 else []
                self.assertFalse(any(n.startswith(("fbn.session_analysis.summary", "fbn.session_analysis.capture", "fbn.dashboard", "fbn.app", "collector", "web")) for n in names), path.name)
    def test_model_transport_is_tool_disabled_and_caches_structured_response(self):
        answer = evidence_draft(self.data)
        events = [{"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(answer)}},
                  {"type": "turn.completed", "usage": {"input_tokens": 10, "output_tokens": 20}}]
        process = SimpleNamespace(returncode=0, stdout="\n".join(json.dumps(e) for e in events), stderr="")
        from fbn.session_analysis.analysis.contracts import EVIDENCE_SCHEMA
        with patch("fbn.session_analysis.transports.codex.subprocess.run", return_value=process) as run:
            judge = CodexJudge("fictional-model", reasoning="high")
            result, call = judge.call("evidence", {}, EVIDENCE_SCHEMA, self.root / "call")
            result, cached = judge.call("evidence", {}, EVIDENCE_SCHEMA, self.root / "call")
            self.assertEqual(run.call_count, 1)
            self.assertTrue(cached["reused"])
            args = run.call_args[0][0]
            self.assertIn("--ephemeral", args)
            self.assertIn("shell_tool", args)
            self.assertIn('model_reasoning_effort="high"', args)
            self.assertEqual(len(list((self.root / "call").glob("call-*.json"))), 1)
    def test_codex_runtime_prefers_bundled_app_and_respects_overrides(self):
        with patch.dict(os.environ, {}, clear=True), patch("fbn.session_analysis.transports.codex.BUNDLED_CODEX", (self.root / "bundled-codex",)):
            self.assertEqual(codex_executable(), "codex")
            binary = self.root / "bundled-codex"
            binary.write_text("#!/bin/sh\n")
            binary.chmod(0o700)
            self.assertEqual(codex_executable(), str(binary))
            with patch.dict(os.environ, {"FBN_CODEX_EXECUTABLE": "/explicit/codex"}):
                self.assertEqual(codex_executable(), "/explicit/codex")
                self.assertEqual(CodexJudge("fictional-model", executable="/argument/codex").executable, "/argument/codex")
    def api_response(self, model="gpt-6.1-sol", status="completed"):
        data = {"id": "fictional-response", "model": model, "status": status,
                "usage": {"input_tokens": 10, "output_tokens": 20},
                "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(evidence_draft(self.data))}]}]}
        class Response:
            def __enter__(inner):
                return inner
            def __exit__(inner, *args):
                return False
            def read(inner):
                return json.dumps(data).encode()
        return Response()
    def test_api_missing_key_makes_no_network_request(self):
        with patch.dict(os.environ, {}, clear=True), patch("fbn.session_analysis.transports.openai.urlopen") as send:
            with self.assertRaisesRegex(ValueError, "no API request was sent"):
                OpenAIResponsesJudge("gpt-6.1-sol", "high")
            send.assert_not_called()
    def test_api_sets_exact_model_high_and_strict_schema_without_persisting_key(self):
        from fbn.session_analysis.analysis.contracts import EVIDENCE_SCHEMA
        secret = "unit-test-credential-not-a-real-key"
        with patch.dict(os.environ, {"ANALYTICS_TEST_KEY": secret}), patch("fbn.session_analysis.transports.openai.urlopen", return_value=self.api_response()) as send:
            judge = OpenAIResponsesJudge("gpt-6.1-sol", "high", api_key_env="ANALYTICS_TEST_KEY")
            judge.call("evidence", {}, EVIDENCE_SCHEMA, self.root / "api")
            result, cached = judge.call("evidence", {}, EVIDENCE_SCHEMA, self.root / "api")
            self.assertEqual(send.call_count, 1)
            self.assertTrue(cached["reused"])
            body = json.loads(send.call_args[0][0].data)
            self.assertEqual(body["model"], "gpt-6.1-sol")
            self.assertEqual(body["reasoning"], {"effort": "high"})
            self.assertTrue(body["text"]["format"]["strict"])
            self.assertFalse(body["store"])
            self.assertNotIn("tools", body)
            for path in (self.root / "api").glob("*.json"):
                self.assertNotIn(secret, path.read_text())
    def test_api_rejects_a_substitute_model(self):
        from fbn.session_analysis.analysis.contracts import EVIDENCE_SCHEMA
        with patch.dict(os.environ, {"ANALYTICS_TEST_KEY": "fictional"}), patch("fbn.session_analysis.transports.openai.urlopen", return_value=self.api_response(model="gpt-5.6-sol")):
            judge = OpenAIResponsesJudge("gpt-6.1-sol", "high", api_key_env="ANALYTICS_TEST_KEY")
            with self.assertRaisesRegex(ModelError, "differs from the requested model"):
                judge.call("evidence", {}, EVIDENCE_SCHEMA, self.root / "api")
            self.assertFalse((self.root / "api/result.json").exists())
    def test_api_rejects_incomplete_responses(self):
        from fbn.session_analysis.analysis.contracts import EVIDENCE_SCHEMA
        with patch.dict(os.environ, {"ANALYTICS_TEST_KEY": "fictional"}), patch("fbn.session_analysis.transports.openai.urlopen", return_value=self.api_response(status="incomplete")):
            judge = OpenAIResponsesJudge("gpt-6.1-sol", "high", api_key_env="ANALYTICS_TEST_KEY")
            with self.assertRaisesRegex(ModelError, "not completed"):
                judge.call("evidence", {}, EVIDENCE_SCHEMA, self.root / "api")
    def test_api_http_error_does_not_copy_credential_details(self):
        from fbn.session_analysis.analysis.contracts import EVIDENCE_SCHEMA
        from urllib.error import HTTPError
        secret = "unit-test-credential"
        error = HTTPError("https://api.openai.com/v1/responses", 401, secret, {}, None)
        with patch.dict(os.environ, {"ANALYTICS_TEST_KEY": secret}), patch("fbn.session_analysis.transports.openai.urlopen", side_effect=error):
            judge = OpenAIResponsesJudge("gpt-6.1-sol", "high", api_key_env="ANALYTICS_TEST_KEY")
            with self.assertRaisesRegex(ModelError, "HTTP 401"):
                judge.call("evidence", {}, EVIDENCE_SCHEMA, self.root / "api")
            for path in (self.root / "api").glob("*.json"):
                self.assertNotIn(secret, path.read_text())


if __name__ == "__main__":
    unittest.main()
