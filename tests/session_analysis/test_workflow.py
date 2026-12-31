from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import os
import unittest

from fbn.session_analysis.config import ModelProfile, resolve_profile
from fbn.session_analysis.input import SessionInput
from fbn.session_analysis.output_policy import OutputPolicy
from fbn.session_analysis.workflow import FeedbackPending, QUESTIONS, run_session_analysis, validate_archive
from tests.task_analytics.test_pipeline import fixture, evidence_draft, assessment_draft
from tests.session_analysis.test_capture import rollout, controls


MARKER = "FICTIONAL_PRIVATE_MARKER_WORKFLOW"


def narrative():
    return {"schema": "fbn-session-narrative-1", "objective": {"text": MARKER, "source_refs": ["m1"]},
            "requirements": [], "work": [], "outputs": [], "unresolved_items": []}


class FakeExecutor:
    def __init__(self, data=None, hook=None):
        self.data = data or fixture()
        self.hook, self.requests = hook, []
        self.profile = ModelProfile()

    def call(self, stage, payload, schema):
        self.requests.append((stage, deepcopy(payload), deepcopy(schema), self.profile.identity))
        if self.hook:
            self.hook(stage, self)
        draft = evidence_draft(self.data) if stage == "evidence" else assessment_draft()
        if stage == "evidence":
            draft["narrative"] = narrative()
        return draft, {"stage": stage, "usage": {"input_tokens": 10, "output_tokens": 5, "total_tokens": 15},
                       "reported_model": None, "evaluator": self.profile.identity}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = fixture()
        self.source = SessionInput(summary=self.data)
        self.profile = ModelProfile()

    def tearDown(self):
        self.temp.cleanup()

    def run_workflow(self, executor=None, source=None, policy=None, **kwargs):
        return run_session_analysis(source or self.source, self.profile, policy or OutputPolicy(save_submission=False),
                                    executor or FakeExecutor(self.data), **kwargs)

    def test_normalized_opencode_session_cannot_run_with_codex(self):
        self.data.setdefault("configuration", {})["harness"] = {"name": "opencode"}
        executor = FakeExecutor(self.data)
        result = self.run_workflow(executor)
        self.assertEqual(result.error_code, "evaluator_source_mismatch")
        self.assertEqual(executor.requests, [])

    def test_complete_two_stage_workflow_no_saves_and_original_dialogue(self):
        worker = FakeExecutor(self.data)
        result = self.run_workflow(worker)
        self.assertEqual(result.status, "complete", result.as_dict())
        self.assertEqual([entry[0] for entry in worker.requests], ["evidence", "assessment"])
        self.assertEqual(worker.requests[0][3], worker.requests[1][3])
        self.assertEqual(worker.requests[1][1]["dialogue"]["messages"], worker.requests[0][1]["messages"])
        serialized = json.dumps(result.as_dict())
        self.assertNotIn(MARKER, serialized)
        self.assertNotIn(self.data["conversation"]["messages"][0]["text"], serialized)
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(result.submission["work_usage"]["total_tokens"], 9000)
        self.assertEqual(result.submission["provenance"]["evaluation_usage"]["total_tokens"], 30)

    def test_invalid_usage_reports_safe_code_without_publication(self):
        self.data["usage"]["resources"].update(input_tokens=2, cached_input_tokens=3)
        result = self.run_workflow(policy=OutputPolicy(True, self.root / "report.json"))
        self.assertEqual(result.error_code, "submission_invalid_usage_counts")
        self.assertEqual(result.stages["submission"], "failed")
        self.assertEqual(result.stages["publication"], "pending")
        self.assertIsNone(result.submission)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_unrecognized_submission_error_does_not_expose_details(self):
        from fbn.session_analysis.submission import SubmissionError
        with patch("fbn.session_analysis.workflow.build_submission", side_effect=SubmissionError(MARKER)):
            result = self.run_workflow()
        self.assertEqual(result.error_code, "submission_validation_failed")
        self.assertNotIn(MARKER, json.dumps(result.as_dict()))

    def test_in_session_prompts_three_questions_once_before_saving(self):
        prompts = []
        path = self.root / "submission.json"
        def prompt(preview, questions):
            self.assertFalse(path.exists())
            self.assertNotIn(MARKER, json.dumps(preview))
            prompts.append(questions)
            return {"will_use": True, "happy_with_work": "neutral", "worked_score": 4}
        source = SessionInput(summary=self.data, mode="in-session", cutoff_at="2026-10-25T10:00:00+08:00")
        result = self.run_workflow(source=source, policy=OutputPolicy(True, path), feedback_prompt=prompt)
        self.assertEqual(result.status, "complete", result.as_dict())
        self.assertEqual(len(prompts), 1)
        self.assertEqual([item["question"] for item in prompts[0]], ["Will I use this result?", "Was I happy with the work?", "Did the result actually work?"])
        saved = json.loads(path.read_text())
        self.assertEqual(saved["human_feedback"]["worked_score"], 4)
        self.assertEqual(saved["timing"]["work_start_date"], "2026-10-25")
        self.assertEqual(saved["timing"]["work_date"], "2026-10-25")
        self.assertEqual(saved["timing"]["elapsed_minutes"], 5)

    def test_feedback_preserves_restricted_preview_identity(self):
        identities = []
        def prompt(preview, _):
            identities.append((preview["record_id"], preview["revision"]))
            return {"will_use": True, "happy_with_work": "positive", "worked_score": 5}
        source = SessionInput(summary=self.data, mode="in-session", cutoff_at="2026-10-25T10:00:00+08:00")
        result = self.run_workflow(source=source, feedback_prompt=prompt)
        self.assertEqual(result.status, "complete")
        self.assertEqual(result.submission["record_id"], identities[0][0])
        self.assertEqual(result.submission["revision"], identities[0][1] + 1)

    def test_opencode_current_session_collects_feedback_before_publication(self):
        messages = []

        def append(kind, **fields):
            index = len(messages)
            messages.append({"id": f"msg_fictional_{index}", "type": kind,
                             "time": {"created": 1794276000000 + index * 1000}, **fields})

        for message in self.data["conversation"]["messages"]:
            if message["role"] == "user":
                append("user", text=message["text"])
            else:
                append("assistant", content=[{"type": "text", "text": message["text"]}], finish="stop")
                append("idle", outcome="succeeded")
        append("user", text="Summarize this conversation.")
        source = SessionInput(source_harness="opencode", expected_session_id="ses_fictional",
                              opencode_completed_before=1794276000000 + len(messages) * 1000,
                              opencode_export=json.dumps({"info": {"id": "ses_fictional"},
                                                          "messages": messages}).encode())
        profile = resolve_profile(source_harness="opencode")
        path = self.root / "submission.json"
        policy = OutputPolicy(True, path)
        previews = []
        answers = {"will_use": True, "happy_with_work": "neutral", "worked_score": 4}

        def prompt(preview, questions):
            self.assertFalse(path.exists())
            self.assertEqual(questions, QUESTIONS)
            self.assertIsNone(preview["human_feedback"])
            previews.append(preview)
            return answers

        def cancel(*_):
            raise FeedbackPending()

        for callback in (cancel, prompt):
            worker = FakeExecutor(self.data)
            worker.profile = profile
            result = run_session_analysis(source, profile, policy, worker, feedback_prompt=callback)
            self.assertEqual([request[0] for request in worker.requests], ["evidence", "assessment"])
            self.assertNotIn("Summarize this conversation.", json.dumps(worker.requests[0][1]))
            if callback is cancel:
                self.assertEqual((result.status, result.error_code), ("deferred", "feedback_required"))
                self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(result.status, "complete", result.as_dict())
        self.assertEqual(len(previews), 1)
        self.assertEqual(list(self.root.iterdir()), [path])
        saved = json.loads(path.read_text())
        self.assertEqual(saved, result.submission)
        self.assertEqual(saved["record_id"], previews[0]["record_id"])
        self.assertEqual(saved["human_feedback"], {**answers, "source": "user_review"})

    def test_exact_archive_reuse_retains_feedback_unless_review_selected(self):
        archive = self.root / "reviewed.json"
        source = SessionInput(summary=self.data, mode="in-session", cutoff_at="2026-10-25T10:00:00+08:00")
        answers = {"will_use": True, "happy_with_work": "positive", "worked_score": 5}
        first = self.run_workflow(source=source, policy=OutputPolicy(save_submission=False, save_private_archive=True, private_archive_path=archive), feedback_prompt=lambda *_: answers)
        self.assertEqual(first.status, "complete", first.as_dict())
        worker = FakeExecutor(self.data)
        reused = self.run_workflow(worker, SessionInput(summary=self.data, resume_archive=archive))
        self.assertEqual(reused.status, "complete", reused.as_dict())
        self.assertEqual(reused.submission["human_feedback"], first.submission["human_feedback"])
        self.assertEqual(worker.requests, [])
        stale = {"source": "user_review", "summary_id": self.data["summary_id"], "revision": self.data["revision"] - 1,
                 "source_sha256": "0" * 64, **answers}
        worker = FakeExecutor(self.data)
        result = self.run_workflow(worker, SessionInput(summary=self.data, resume_archive=archive, review=stale))
        self.assertEqual(result.status, "complete")
        self.assertIsNone(result.submission["human_feedback"])
        self.assertEqual(worker.requests, [])
        stored = json.loads(archive.read_text())
        fresh = dict(stale, revision=self.data["revision"],
                     source_sha256=stored["provenance"]["physical_fingerprints"][0], worked_score=2)
        worker = FakeExecutor(self.data)
        result = self.run_workflow(worker, SessionInput(summary=self.data, resume_archive=archive, review=fresh))
        self.assertEqual(result.status, "complete")
        self.assertEqual(result.submission["human_feedback"]["worked_score"], 2)
        self.assertEqual(worker.requests, [])
        changed = deepcopy(self.data)
        changed["conversation"]["messages"][0]["text"] += " More detail."
        worker = FakeExecutor(changed)
        result = self.run_workflow(worker, SessionInput(summary=changed, resume_archive=archive))
        self.assertEqual(result.status, "complete")
        self.assertIsNone(result.submission["human_feedback"])
        self.assertEqual(len(worker.requests), 2)
        # In-session invocations always collect their own explicit reply/skip.
        prompts = []
        worker = FakeExecutor(self.data)
        source = SessionInput(summary=self.data, mode="in-session", cutoff_at="2026-10-25T10:00:00+08:00", resume_archive=archive)
        result = self.run_workflow(worker, source, feedback_prompt=lambda *_: prompts.append(True))
        self.assertEqual(result.status, "complete")
        self.assertEqual(prompts, [True])
        self.assertIsNone(result.submission["human_feedback"])
        self.assertEqual(worker.requests, [])

    def test_skip_is_explicit_and_absent_feedback_does_not_save(self):
        source = SessionInput(summary=self.data, mode="in-session", cutoff_at="2026-10-25T10:00:00+08:00")
        path = self.root / "submission.json"
        result = self.run_workflow(source=source, policy=OutputPolicy(True, path))
        self.assertEqual((result.status, result.error_code), ("deferred", "feedback_required"))
        self.assertIsNone(result.submission)
        self.assertFalse(path.exists())
        skipped = self.run_workflow(source=source, feedback_prompt=lambda *_: None)
        self.assertEqual(skipped.status, "complete")
        self.assertIsNone(skipped.submission["human_feedback"])
        unanswered = self.run_workflow(source=source, feedback_prompt=lambda *_: {"will_use": None, "happy_with_work": None, "worked_score": None})
        self.assertEqual(unanswered.status, "complete")
        self.assertEqual(unanswered.submission["human_feedback"], {"will_use": None, "happy_with_work": None, "worked_score": None})

    def test_feedback_pending_exception_and_single_session_batch_never_prompts(self):
        def pending(*_):
            raise FeedbackPending()
        result = self.run_workflow(feedback_prompt=pending)
        self.assertEqual(result.status, "complete")
        source = SessionInput(summary=self.data, mode="in-session", cutoff_at="2026-10-25T10:00:00+08:00")
        self.assertEqual(self.run_workflow(source=source, feedback_prompt=pending).error_code, "feedback_required")

    def test_retries_do_not_repeat_feedback_and_private_exceptions_are_sanitized(self):
        count = []
        def hook(stage, executor):
            if stage == "assessment" and sum(item[0] == stage for item in executor.requests) == 1:
                raise RuntimeError(MARKER)
        worker = FakeExecutor(self.data, hook)
        source = SessionInput(summary=self.data, mode="in-session", cutoff_at="2026-10-25T10:00:00+08:00")
        result = self.run_workflow(worker, source, feedback_prompt=lambda *_: count.append(True))
        self.assertEqual(result.status, "complete")
        self.assertEqual(count, [True])
        self.assertEqual([item[0] for item in worker.requests], ["evidence", "assessment", "assessment"])
        worker = FakeExecutor(self.data, lambda *_: (_ for _ in ()).throw(RuntimeError(MARKER)))
        failed = self.run_workflow(worker)
        self.assertEqual(failed.status, "failed")
        self.assertNotIn(MARKER, json.dumps(failed.as_dict()))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_terminal_access_failure_no_repeated_probes(self):
        from fbn.session_analysis.transports.memory_codex import ModelError
        worker = FakeExecutor(self.data, lambda *_: (_ for _ in ()).throw(ModelError("model_unavailable")))
        result = self.run_workflow(worker)
        self.assertEqual(result.error_code, "model_unavailable")
        self.assertEqual(len(worker.requests), 1)

    def test_invalid_narrative_reference_retries_without_assessment(self):
        class Invalid(FakeExecutor):
            def call(self, *args):
                draft, call = super().call(*args)
                draft["narrative"]["objective"]["source_refs"] = ["missing"]
                return draft, call
        worker = Invalid(self.data)
        result = self.run_workflow(worker)
        self.assertEqual(result.error_code, "model_contract_failed")
        self.assertEqual([request[0] for request in worker.requests], ["evidence", "evidence"])

    def test_independent_save_permissions_and_archive_mode(self):
        submission, archive = self.root / "submission.json", self.root / "private.json"
        result = self.run_workflow(policy=OutputPolicy(save_submission=False, submission_path=submission, private_archive_path=archive))
        self.assertEqual(result.status, "complete")
        self.assertEqual(list(self.root.iterdir()), [])
        result = self.run_workflow(policy=OutputPolicy(save_submission=True, submission_path=submission, private_archive_path=archive))
        self.assertEqual(result.status, "complete")
        self.assertFalse(archive.exists())
        self.assertNotIn(MARKER, submission.read_text())
        result = self.run_workflow(policy=OutputPolicy(save_submission=False, save_private_archive=True, private_archive_path=archive))
        self.assertEqual(result.status, "complete", result.as_dict())
        self.assertIn(MARKER, archive.read_text())
        self.assertEqual(archive.stat().st_mode & 0o777, 0o600)
        self.assertEqual(validate_archive(json.loads(archive.read_text()))["status"], "complete")

    def test_partial_archive_resumes_valid_evidence_without_reasking_model(self):
        archive = self.root / "private.json"
        def fail_assessment(stage, _):
            if stage == "assessment":
                raise RuntimeError(MARKER)
        failed = self.run_workflow(FakeExecutor(self.data, fail_assessment), policy=OutputPolicy(save_submission=False, save_private_archive=True, private_archive_path=archive))
        self.assertEqual(failed.status, "failed")
        self.assertTrue(archive.exists(), failed.as_dict())
        saved = validate_archive(json.loads(archive.read_text()))
        self.assertEqual(saved["status"], "partial")
        worker = FakeExecutor(self.data)
        result = self.run_workflow(worker, SessionInput(summary=self.data, resume_archive=archive))
        self.assertEqual(result.status, "complete", result.as_dict())
        self.assertEqual([request[0] for request in worker.requests], ["assessment"])
        self.assertEqual(result.reused_stages, ["narrative_evidence"])
        # Reading the partial archive did not grant a new detailed save permission.
        self.assertEqual(json.loads(archive.read_text())["status"], "partial")

    def test_failure_preserves_previous_successful_archive(self):
        archive = self.root / "private.json"
        policy = OutputPolicy(save_submission=False, save_private_archive=True, private_archive_path=archive)
        self.assertEqual(self.run_workflow(policy=policy).status, "complete")
        original = archive.read_bytes()
        self.data["conversation"]["messages"][0]["text"] += " New requirement."
        def fail(*_):
            raise RuntimeError(MARKER)
        result = self.run_workflow(FakeExecutor(self.data, fail), policy=policy)
        self.assertEqual(result.status, "failed")
        self.assertEqual(archive.read_bytes(), original)
        self.assertTrue(archive.with_name("private.partial.json").exists())

    def test_source_changed_during_model_prevents_publication(self):
        def change(stage, _):
            if stage == "assessment":
                self.data["conversation"]["messages"][0]["text"] += " Changed source."
        path = self.root / "submission.json"
        result = self.run_workflow(FakeExecutor(deepcopy(self.data), change), policy=OutputPolicy(True, path))
        self.assertEqual((result.status, result.error_code), ("deferred", "source_or_review_changed"))
        self.assertFalse(path.exists())

    def test_implementation_or_profile_change_invalidates_reuse(self):
        archive = self.root / "private.json"
        with patch("fbn.session_analysis.workflow.implementation_identity", return_value="first"):
            self.assertEqual(self.run_workflow(policy=OutputPolicy(save_submission=False, save_private_archive=True, private_archive_path=archive)).status, "complete")
        worker = FakeExecutor(self.data)
        with patch("fbn.session_analysis.workflow.implementation_identity", return_value="second"):
            result = self.run_workflow(worker, SessionInput(summary=self.data, resume_archive=archive))
        self.assertEqual(result.status, "complete")
        self.assertEqual(len(worker.requests), 2)
        config = self.root / "models.json"
        from fbn.session_analysis.config import DEFAULT_CONFIG
        config.write_bytes(DEFAULT_CONFIG.read_bytes())
        profile = resolve_profile(config_path=config)
        def change(stage, _):
            if stage == "assessment":
                config.write_bytes(config.read_bytes() + b"\n")
        result = run_session_analysis(self.source, profile, OutputPolicy(save_submission=False), FakeExecutor(self.data, change))
        self.assertEqual(result.error_code, "execution_settings_changed")

    def test_no_archive_recomputes_after_restart_and_cancellation_does_not_write(self):
        for _ in range(2):
            worker = FakeExecutor(self.data)
            self.assertEqual(self.run_workflow(worker).status, "complete")
            self.assertEqual(len(worker.requests), 2)
        def cancel(*_):
            raise KeyboardInterrupt()
        result = self.run_workflow(FakeExecutor(self.data, cancel))
        self.assertEqual(result.error_code, "cancelled")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_control_only_append_reuses_exact_archived_summary_version(self):
        from fbn.session_analysis.analysis.contracts import unknown_claim
        class Generic(FakeExecutor):
            def call(self, stage, payload, schema):
                self.requests.append((stage, payload, schema, self.profile.identity))
                messages = payload["messages"] if stage == "evidence" else payload["dialogue"]["messages"]
                if stage == "evidence":
                    draft = {"evidence": [{"id": "q1", "source_ref": messages[0]["ref"], "quote": messages[0]["text"], "occurrence": 0, "speaker_context": "own_user_statement"}],
                             "events": [], "inspected_user_refs": [m["ref"] for m in messages if m["role"] == "user"], "unresolved_user_refs": [], "narrative": narrative()}
                else:
                    draft = {"classification": {"objective": "Fictional report", "primary_category": "writing", "secondary_categories": [], "task_type": "fictional", "difficulty": "unknown", "multiple_objectives": False, "evidence_ids": ["q1"], "rationale": "Fictional request"},
                             "assessment": {key: unknown_claim("no_feedback") for key in ("acceptance", "satisfaction", "task_success")},
                             "additional_evidence": [], "event_updates": [], "latest_substantive_output_refs": [m["ref"] for m in messages if m["role"] == "assistant"], "inspected_message_refs": [m["ref"] for m in messages]}
                return draft, {"stage": stage, "usage": {}}
        path, archive = self.root / "source.jsonl", self.root / "archive.json"
        path.write_text("".join(json.dumps(row) + "\n" for row in rollout()))
        policy = OutputPolicy(save_submission=False, save_private_archive=True, private_archive_path=archive)
        first = self.run_workflow(Generic(), SessionInput(path), policy)
        self.assertEqual(first.status, "complete", first.as_dict())
        original = json.loads(archive.read_text())
        path.write_text("".join(json.dumps(row) + "\n" for row in rollout() + controls()))
        worker = Generic()
        second = self.run_workflow(worker, SessionInput(path, resume_archive=archive), policy)
        self.assertEqual(second.status, "complete", second.as_dict())
        self.assertEqual(worker.requests, [])
        current = json.loads(archive.read_text())
        self.assertEqual(original["summary"], current["summary"])
        self.assertEqual(len(current["provenance"]["physical_fingerprints"]), 2)

    def test_atomic_submission_failure_preserves_successful_destinations(self):
        submission, archive = self.root / "submission.json", self.root / "archive.json"
        policy = OutputPolicy(True, submission, True, archive)
        self.assertEqual(self.run_workflow(policy=policy).status, "complete")
        original_submission, original_archive = submission.read_bytes(), archive.read_bytes()
        with patch("fbn.session_analysis.workflow.publish_outputs", side_effect=OSError(MARKER)):
            result = self.run_workflow(policy=policy)
        self.assertEqual(result.status, "failed")
        self.assertNotIn(MARKER, json.dumps(result.as_dict()))
        self.assertEqual(submission.read_bytes(), original_submission)
        self.assertEqual(archive.read_bytes(), original_archive)
        self.assertTrue(archive.with_name("archive.partial.json").exists())

    def test_source_collision_and_hardlink_alias_rejected_before_model(self):
        path = self.root / "source.json"
        path.write_text(json.dumps(self.data))
        original = path.read_bytes()
        alias = self.root / "alias.json"
        os.link(path, alias)
        for destination in (path, alias):
            for policy in (OutputPolicy(True, destination), OutputPolicy(save_submission=False, save_private_archive=True, private_archive_path=destination)):
                worker = FakeExecutor(self.data)
                result = self.run_workflow(worker, SessionInput(path), policy)
                self.assertEqual(result.error_code, "output_source_collision")
                self.assertEqual(worker.requests, [])
                self.assertEqual(path.read_bytes(), original)
        source = self.root / "archive.partial.json"
        source.write_text(json.dumps(self.data))
        result = self.run_workflow(source=SessionInput(source), policy=OutputPolicy(save_submission=False, save_private_archive=True, private_archive_path=self.root / "archive.json"))
        self.assertEqual(result.error_code, "output_source_collision")

    def test_archive_profile_tamper_and_call_profile_mismatch_are_rejected(self):
        from fbn.session_analysis.analysis.contracts import ContractError
        archive = self.root / "archive.json"
        self.assertEqual(self.run_workflow(policy=OutputPolicy(save_submission=False, save_private_archive=True, private_archive_path=archive)).status, "complete")
        original = json.loads(archive.read_text())
        changed = deepcopy(original)
        changed["provenance"]["profile"]["model"] = "gpt-6.1-luna"
        with self.assertRaises(ContractError):
            validate_archive(changed)
        changed = deepcopy(original)
        changed["provenance"]["calls"][0]["evaluator"]["reasoning_effort"] = "high"
        with self.assertRaises(ContractError):
            validate_archive(changed)
        changed = deepcopy(original)
        changed["analysis"]["provenance"]["model_calls"][0]["evaluator"]["model"] = "gpt-6.1-luna"
        with self.assertRaises(ContractError):
            validate_archive(changed)

    def test_stored_reuse_key_is_recomputed_and_valid_old_profile_is_stale(self):
        from fbn.session_analysis.analysis.contracts import ContractError
        from fbn.session_analysis.input import normalize_memory, eligible_fingerprint
        from fbn.session_analysis.workflow import _reuse_key
        archive = self.root / "archive.json"
        self.assertEqual(self.run_workflow(policy=OutputPolicy(save_submission=False, save_private_archive=True, private_archive_path=archive)).status, "complete")
        original = json.loads(archive.read_text())
        # Changing an implementation or output-policy label without updating the
        # persisted key cannot reuse unrelated model results.
        for key in ("implementation", "output_policy_version"):
            changed = deepcopy(original)
            changed["provenance"][key] = "different-version"
            with self.assertRaises(ContractError):
                validate_archive(changed)
        # A self-consistent old execution remains readable private data, but
        # never reuses its stages under the current exact requested profile.
        changed = deepcopy(original)
        provenance = changed["provenance"]
        provenance["profile"]["model"] = "gpt-6.1-luna"
        for call in provenance["calls"]:
            call["evaluator"]["model"] = "gpt-6.1-luna"
        changed["analysis"]["provenance"]["model_calls"] = deepcopy(provenance["calls"])
        normalized = normalize_memory(changed["summary"], provenance["physical_fingerprints"][0], provenance["source_path"])
        normalized["eligible_fingerprint"] = eligible_fingerprint(changed["summary"])
        provenance["reuse_key"] = _reuse_key(normalized, provenance["profile"], provenance["implementation"], provenance["output_policy_version"])
        validate_archive(changed)
        archive.write_text(json.dumps(changed))
        worker = FakeExecutor(self.data)
        result = self.run_workflow(worker, SessionInput(summary=self.data, resume_archive=archive))
        self.assertEqual(result.status, "complete", result.as_dict())
        self.assertEqual(result.reused_stages, [])
        self.assertEqual([request[0] for request in worker.requests], ["evidence", "assessment"])

    def test_reported_per_call_profile_mismatch_stops_without_retry(self):
        class Mismatch(FakeExecutor):
            def call(self, *args):
                draft, call = super().call(*args)
                call["evaluator"] = dict(self.profile.identity, model="gpt-6.1-luna")
                return draft, call
        worker = Mismatch(self.data)
        result = self.run_workflow(worker)
        self.assertEqual(result.error_code, "model_identity_mismatch")
        self.assertEqual(len(worker.requests), 1)


if __name__ == "__main__":
    unittest.main()
