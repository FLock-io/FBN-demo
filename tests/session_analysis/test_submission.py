"""Persistence and privacy boundaries of restricted session records."""
from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from fbn.session_analysis.output_policy import OutputPolicy, OutputPolicyError, atomic_write_json, publish_outputs, save_submission_record
from fbn.session_analysis.submission import (SubmissionError, SUBMISSION_SCHEMA, attach_feedback,
                                             build_submission, validate_feedback, validate_submission)


MARKER = "PRIVATE-CANARY-account" + chr(64) + "example.invalid"


def sample():
    summary = {"schema": "fbn-session-summary-1", "summary_id": MARKER,
               "created_at": "2026-10-10T12:00:00Z", "conversation": {"messages": [{"text": MARKER}]},
               "session": {"final_status": "completed", "interval_complete": True, "elapsed_minutes": 9},
               "configuration": {"harness": {"name": "codex", "runtime": "0.106.0", "host": MARKER},
                                 "segments": [{"configuration": {"model": MARKER, "effort": "medium", "permission": MARKER},
                                               "turns": 2, "status_counts": {"completed": 2},
                                               "resources": {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}}]},
               "usage": {"turns": 2, "user_followups": 1, "tool_calls": 3,
                         "tool_names": {"exec_command": 2, MARKER: 1},
                         "resources": {"input_tokens": 100, "output_tokens": 20, "total_tokens": 120},
                         "issues": [MARKER]}}
    analysis = {"schema": "fbn-session-analytics-1", "source": {"path": MARKER}, "evidence": [{"quote": MARKER}],
                "classification": {"objective": MARKER, "primary_category": "coding", "secondary_categories": ["data"],
                                   "task_type": MARKER, "difficulty": "complex", "multiple_objectives": False},
                "assessment": {key: {"label": "unknown", "basis": "none", "scope": "unclear", "confidence": "unknown",
                                      "unknown_reasons": [MARKER], "rationale": MARKER} for key in
                               ("acceptance", "satisfaction", "task_success")},
                "events": [{"message_ref": MARKER, "intents": ["correction"], "event_types": ["iteration_request"]}],
                "quality": {"processing_status": "complete", "source_coverage": {"status": "partial", "secret": MARKER},
                            "analysis_coverage": "all_retained_messages_declared", "quote_validation": "passed",
                            "validated_evidence_count": 1, "rejected_evidence": [], "downgraded_claims": [],
                            "excluded_messages": [], "attachment_references": 0, "input_truncated": False,
                            "warnings": [{"reason": MARKER}], "tool_coverage": {"status": "partial"}},
                "signals": {"correction_message_lower_bound": 1, "explicit_acceptance_timestamp": "2026-10-10T12:00:00Z"}}
    profile = {"harness": "codex", "model": "gpt-6-luna", "reasoning_effort": "medium", "path": MARKER}
    calls = [{"usage": {"input_tokens": 15, "output_tokens": 2, "total_tokens": 17}, "stderr": MARKER}]
    return summary, analysis, profile, calls


class SubmissionTests(unittest.TestCase):
    def test_opencode_work_setup_preserves_recorded_model_provider_and_variant(self):
        summary, analysis, profile, calls = sample()
        configuration = summary["configuration"]
        configuration["harness"].update(name="opencode", provider="opencode")
        segment = configuration["segments"][0]
        segment["configuration"].update(model="anthropic/claude-sonnet-4.6",
                                        provider="openrouter", variant="deep", effort=None)

        record = build_submission(summary, analysis, profile, calls)
        setup = record["work_setup"][0]
        self.assertEqual(record["setup_segments"][0]["setup"], setup)
        self.assertEqual(setup["harness"], "opencode")
        self.assertEqual(setup["provider"], "openrouter")
        self.assertEqual(setup["model"], "anthropic/claude-sonnet-4.6")
        self.assertEqual(setup["variant"], "deep")
        self.assertEqual(setup["reasoning_effort"], "unknown")
        self.assertEqual(record["provenance"]["evaluator"]["harness"], "codex")

        for path in ("Users/private", "anthropic/../../private", "anthropic/sk-credential"):
            with self.subTest(path=path):
                segment["configuration"].update(model=path, variant=path, provider=path)
                setup = build_submission(summary, analysis, profile, calls)["work_setup"][0]
                self.assertEqual(setup["model"], "unknown")
                self.assertEqual(setup["provider"], "unknown")
                self.assertNotIn("variant", setup)

    def test_opencode_go_evaluator_preserves_pinned_profile_and_requested_effort(self):
        summary, analysis, profile, calls = sample()
        profile.update(harness="opencode-go", transport="opencode-go-chat",
                       model="deepseek-v4.1-flash", reasoning_effort="high")
        calls[0]["reported_model"] = "deepseek-v4.1-flash"

        record = build_submission(summary, analysis, profile, calls)
        self.assertEqual(record["work_setup"][0]["harness"], "codex")
        self.assertEqual(record["provenance"]["evaluator"], {
            "harness": "opencode-go",
            "transport": "opencode-go-chat",
            "model": "deepseek-v4.1-flash",
            "reasoning_effort": "high",
            "reasoning_effort_source": "requested",
            "model_identity": "reported_match",
        })

    def test_claude_chat_surfaces_survive_as_work_and_evaluator_harness(self):
        # Regression: the claude/ skill helper rejected every preview because
        # the evaluator harness collapsed to "unknown".
        for surface in ("claude-chat", "claude-cowork", "claude-code"):
            with self.subTest(surface=surface):
                summary, analysis, profile, _calls = sample()
                summary["configuration"] = {"harness": {"name": surface, "provider": "anthropic"},
                                            "model": "unknown", "reasoning_effort": "unknown", "permission": []}
                profile.update(harness=surface, model="unknown", reasoning_effort="unknown")

                record = build_submission(summary, analysis, profile, [])
                self.assertEqual(record["work_setup"][0]["harness"], surface)
                self.assertEqual(record["work_setup"][0]["provider"], "anthropic")
                self.assertEqual(record["provenance"]["evaluator"], {
                    "harness": surface, "model": "unknown", "reasoning_effort": "unknown",
                    "model_identity": "unverified"})
                validate_submission(record)

    def test_preserves_ultra_reasoning_for_original_work(self):
        summary, analysis, profile, calls = sample()
        summary["configuration"]["segments"][0]["configuration"]["effort"] = "ultra"
        record = build_submission(summary, analysis, profile, calls)
        self.assertEqual(record["work_setup"][0]["reasoning_effort"], "ultra")
        self.assertEqual(record["setup_segments"][0]["setup"]["reasoning_effort"], "ultra")
        self.assertEqual(record["provenance"]["evaluator"]["reasoning_effort"], "medium")

    def test_projection_omits_all_private_fields_and_normalizes_aliases(self):
        record = build_submission(*sample())
        encoded = json.dumps(record)
        self.assertNotIn(MARKER, encoded)
        self.assertNotIn("2026-10-10", encoded)
        self.assertNotIn("source_sha256", encoded)
        self.assertEqual(record["work_setup"][0]["model"], "unknown")
        self.assertEqual(record["work_setup"][0]["permissions"], ["unknown"])
        self.assertEqual(record["tools"]["counts"], {"terminal": 2, "file": 0, "search": 0, "browser": 0, "other": 1})
        self.assertEqual(record["analytics"]["outcomes"]["acceptance"]["unknown_reasons"], ["other"])
        self.assertEqual(record["work_usage"]["total_tokens"], 120)
        self.assertEqual(record["provenance"]["evaluation_usage"]["total_tokens"], 17)
        self.assertIsNone(record["work_usage"]["cached_input_tokens"])
        self.assertTrue(record["work_usage"]["partial"])
        self.assertIsNone(record["human_feedback"])

    def test_malformed_work_model_is_excluded_from_submissions(self):
        summary, analysis, profile, calls = sample()
        for model in ("/local/path", "gpt-5.5\n", "not a model ID", "sk-" + "x" * 25,
                      "x" * 101, str(uuid4())):
            with self.subTest(model=model):
                summary["configuration"]["segments"][0]["configuration"]["model"] = model
                record = build_submission(summary, analysis, profile, calls)
                self.assertEqual(record["work_setup"][0]["model"], "unknown")
                record["work_setup"][0]["model"] = model
                with self.assertRaisesRegex(SubmissionError, "submission_invalid_label"):
                    validate_submission(record)

    def test_work_dates_use_shanghai_days_and_preserve_legacy_compatibility(self):
        summary, analysis, profile, calls = sample()
        summary["session"].update(started_at="2026-11-05T15:55:00Z", ended_at="2026-11-05T16:04:00Z")
        record = build_submission(summary, analysis, profile, calls)
        timing = record["timing"]
        self.assertEqual(timing["work_start_date"], "2026-11-05")
        self.assertEqual(timing["work_date"], "2026-11-06")
        self.assertEqual(timing["elapsed_minutes"], 9)
        self.assertNotIn(summary["session"]["ended_at"], json.dumps(record))

        for invalid in ("2026-02-30", "20261106", "2026-11-06T00:04:00+08:00"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(SubmissionError, "submission_invalid_date"):
                validate_submission({**record, "timing": {**timing, "work_date": invalid}})
        legacy = {**record, "timing": {key: value for key, value in timing.items()
                                      if key not in {"work_start_date", "work_date"}}}
        self.assertEqual(validate_submission(legacy), legacy)
        summary["session"]["ended_at"] = "2026-11-05T16:04:00"
        self.assertIsNone(build_submission(summary, analysis, profile, calls)["timing"]["work_date"])

    def test_rejects_extra_fields_at_every_object_depth(self):
        original = build_submission(*sample())
        def visit(value, path=()):
            if isinstance(value, dict):
                copy = deepcopy(original)
                target = copy
                for key in path:
                    target = target[key]
                target[MARKER] = MARKER
                with self.assertRaisesRegex(SubmissionError, "^submission_invalid_fields$"):
                    validate_submission(copy)
                for key, item in value.items():
                    visit(item, path + (key,))
            elif isinstance(value, list):
                for index, item in enumerate(value):
                    visit(item, path + (index,))
        visit(original)
        original["human_feedback"] = {"will_use": None, "happy_with_work": None, "worked_score": None}
        visit(original)

    def test_schema_every_object_is_closed(self):
        def visit(schema):
            kind = schema.get("type")
            if kind == "object" or isinstance(kind, list) and "object" in kind:
                self.assertIs(schema["additionalProperties"], False)
                self.assertLessEqual(set(schema["required"]), set(schema["properties"]))
                for item in schema["properties"].values():
                    visit(item)
            if kind == "array":
                visit(schema["items"])
        visit(SUBMISSION_SCHEMA)

    def test_feedback_is_strict_and_revises_same_record(self):
        record = build_submission(*sample())
        feedback = {"will_use": False, "happy_with_work": "neutral", "worked_score": 1}
        updated = attach_feedback(record, feedback)
        self.assertEqual(updated["record_id"], record["record_id"])
        self.assertEqual(updated["revision"], 2)
        self.assertEqual(updated["human_feedback"]["source"], "user_review")
        self.assertIsNone(record["human_feedback"])
        for field, value in (("will_use", 1), ("worked_score", True), ("worked_score", 0), ("worked_score", 6),
                             ("happy_with_work", MARKER)):
            bad = dict(feedback, **{field: value})
            with self.assertRaises(SubmissionError):
                validate_feedback(bad)
        with self.assertRaises(SubmissionError):
            validate_feedback(dict(feedback, comment=MARKER))
        self.assertIsNone(validate_feedback(None))
        validate_feedback(dict.fromkeys(feedback))

    def test_missing_and_measured_zero_are_distinct(self):
        summary, analysis, profile, calls = sample()
        summary["usage"]["resources"] = {"input_tokens": 0}
        record = build_submission(summary, analysis, profile, [])
        self.assertEqual(record["work_usage"]["input_tokens"], 0)
        self.assertIsNone(record["work_usage"]["total_tokens"])
        self.assertFalse(record["work_usage"]["missing"])
        self.assertTrue(record["provenance"]["evaluation_usage"]["missing"])

    def test_excluded_message_counts_accept_reducer_integer_count(self):
        summary, analysis, profile, calls = sample()
        summary["conversation"]["messages"] = [{"text": MARKER}] * 3
        analysis["quality"]["excluded_messages"] = 1
        record = build_submission(summary, analysis, profile, calls)
        self.assertEqual(record["quality"]["excluded_message_count"], 1)
        self.assertEqual(record["quality"]["retained_message_count"], 2)
        self.assertEqual(record["quality"]["inspected_message_count"], 2)

    def test_invalid_numbers_types_and_public_config_rejected(self):
        record = build_submission(*sample())
        for field, value in (("elapsed_minutes", float("nan")), ("elapsed_minutes", float("inf")),
                             ("elapsed_minutes", -1), ("work_turns", True)):
            bad = deepcopy(record)
            bad["timing"][field] = value
            with self.assertRaises(SubmissionError):
                validate_submission(bad)
        bad = deepcopy(record)
        bad["work_setup"][0]["runtime_version"] = MARKER
        with self.assertRaises(SubmissionError):
            validate_submission(bad)
        bad = deepcopy(record)
        bad["work_usage"]["cached_input_tokens"] = 101
        with self.assertRaises(SubmissionError):
            validate_submission(bad)

    def test_incomplete_analysis_and_model_mismatch_cannot_submit(self):
        summary, analysis, profile, calls = sample()
        analysis["quality"]["processing_status"] = "failed"
        with self.assertRaisesRegex(SubmissionError, "submission_incomplete_analysis"):
            build_submission(summary, analysis, profile, calls)
        summary, analysis, profile, calls = sample()
        calls[0]["reported_model"] = "gpt-6.1-luna"
        with self.assertRaisesRegex(SubmissionError, "model_identity_mismatch"):
            build_submission(summary, analysis, profile, calls)

    def test_independent_save_permissions_and_private_mode(self):
        record = build_submission(*sample())
        with tempfile.TemporaryDirectory() as folder:
            submission = Path(folder) / "submission.json"
            archive = Path(folder) / "archive.json"
            policy = OutputPolicy(save_submission=False, submission_path=submission, private_archive_path=archive)
            self.assertIsNone(save_submission_record(record, policy))
            self.assertEqual(list(Path(folder).iterdir()), [])
            save_submission_record(record, OutputPolicy(True, submission))
            self.assertTrue(submission.is_file())
            self.assertFalse(archive.exists())
            self.assertEqual(submission.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(MARKER, submission.read_text())
            archive_only = OutputPolicy(False, None, True, archive)
            self.assertIsNone(save_submission_record(record, archive_only))
            self.assertFalse(archive.exists())
            with self.assertRaises(OutputPolicyError):
                OutputPolicy(True, submission, True, submission).validate()
            with self.assertRaises(OutputPolicyError):
                OutputPolicy(save_submission=False, save_private_archive=True).validate()

    def test_failed_replacement_keeps_previous_success_and_cleans_temp(self):
        record = build_submission(*sample())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "submission.json"
            save_submission_record(record, OutputPolicy(True, path))
            previous = path.read_bytes()
            with patch("fbn.session_analysis.output_policy.os.replace", side_effect=OSError(MARKER)):
                with self.assertRaisesRegex(OutputPolicyError, "^output_publication_failed$"):
                    save_submission_record(attach_feedback(record, None), OutputPolicy(True, path))
            self.assertEqual(path.read_bytes(), previous)
            self.assertEqual([p.name for p in Path(folder).iterdir()], ["submission.json"])
            invalid = deepcopy(record)
            invalid["narrative"] = MARKER
            with self.assertRaises(SubmissionError):
                save_submission_record(invalid, OutputPolicy(True, path))
            self.assertEqual(path.read_bytes(), previous)

    def test_source_alias_and_hardlink_cannot_be_output(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            source, alias = root / "source.json", root / "alias.json"
            source.write_text("fictional private source")
            os.link(source, alias)
            for destination in (source, alias, root / "other" / ".." / "source.json"):
                with self.assertRaisesRegex(OutputPolicyError, "^output_conflicts_with_source$"):
                    OutputPolicy(True, destination).validate(source_paths=[source])
            with self.assertRaisesRegex(OutputPolicyError, "^save_destinations_must_differ$"):
                OutputPolicy(True, source, True, alias).validate()
            self.assertEqual(source.read_text(), "fictional private source")

    def test_two_outputs_roll_back_both_previous_artifacts(self):
        record = build_submission(*sample())
        for previous_submission in (False, True):
            with self.subTest(previous_submission=previous_submission), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                submission, archive = root / "submission.json", root / "archive.json"
                old_submission = json.dumps(record).encode()
                old_archive = json.dumps({"previous_narrative": MARKER}).encode()
                if previous_submission:
                    submission.write_bytes(old_submission)
                archive.write_bytes(old_archive)
                real_replace = os.replace
                def fail_second(source, destination):
                    if Path(destination) == archive:
                        raise OSError(MARKER)
                    return real_replace(source, destination)
                with patch("fbn.session_analysis.output_policy.os.replace", side_effect=fail_second):
                    with self.assertRaisesRegex(OutputPolicyError, "^output_publication_failed$"):
                        publish_outputs(record, {"narrative": MARKER}, OutputPolicy(True, submission, True, archive), lambda _: None)
                if previous_submission:
                    self.assertEqual(submission.read_bytes(), old_submission)
                else:
                    self.assertFalse(submission.exists())
                self.assertEqual(archive.read_bytes(), old_archive)
                self.assertFalse(any(path.name.startswith(".fbn-publish-") for path in root.iterdir()))

    def test_validates_every_requested_output_before_staging_any_content(self):
        record = build_submission(*sample())
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def invalid(_):
                raise ValueError("fictional validation failure")
            with patch("fbn.session_analysis.output_policy.tempfile.mkstemp") as stage:
                with self.assertRaises(ValueError):
                    publish_outputs(record, {"narrative": MARKER}, OutputPolicy(True, root / "s.json", True, root / "a.json"), invalid)
                stage.assert_not_called()
            self.assertEqual(list(root.iterdir()), [])

    def test_disabled_archive_never_serialized_and_success_files_owner_only(self):
        record = build_submission(*sample())
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            submission, archive = root / "s.json", root / "a.json"
            saved = publish_outputs(record, {"private": object()}, OutputPolicy(True, submission), lambda _: None)
            self.assertEqual(saved, (submission, None))
            self.assertEqual(list(root.iterdir()), [submission])
            saved = publish_outputs(record, {"narrative": MARKER}, OutputPolicy(True, submission, True, archive), lambda _: None)
            self.assertEqual(saved, (submission, archive))
            self.assertEqual(submission.stat().st_mode & 0o777, 0o600)
            self.assertEqual(archive.stat().st_mode & 0o777, 0o600)

    def test_submission_save_rejects_foreign_content_before_creating_backup(self):
        record = build_submission(*sample())
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "legacy-private.json"
            target.write_text(json.dumps({"conversation": MARKER}))
            previous = target.read_bytes()
            with patch("fbn.session_analysis.output_policy.tempfile.mkstemp") as stage:
                with self.assertRaisesRegex(OutputPolicyError, "^output_destination_contract_mismatch$"):
                    save_submission_record(record, OutputPolicy(True, target))
                stage.assert_not_called()
            self.assertEqual(target.read_bytes(), previous)


if __name__ == "__main__":
    unittest.main()
