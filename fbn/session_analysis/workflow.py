"""One invocation: capture, grounded summary, assessment, review and controlled saves."""
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
import json
import os
import uuid

from fbn.session_analysis.analysis.contracts import ASSESSMENT_SCHEMA, ContractError, validate
from fbn.session_analysis.analysis.reduce import reduce_assessment, validate_extraction
from fbn.session_analysis.analysis.storage import fingerprint
from fbn.session_analysis.config import ANTIGRAVITY_HARNESS, GO_HARNESS, SOURCE_EVALUATORS, ModelProfile
from fbn.session_analysis.input import InputError, SessionInput, capture_session, eligible_fingerprint, matched_review, normalize_memory, stable_read
from fbn.session_analysis.narrative import SUMMARY_EVIDENCE_SCHEMA, validate_narrative
from fbn.session_analysis.output_policy import (
    VERSION as SAVE_POLICY_VERSION, OutputPolicyError, atomic_write_json, publish_outputs,
)
from fbn.session_analysis.submission import SubmissionError, attach_feedback, build_submission, validate_submission

ARCHIVE_SCHEMA = "fbn-private-session-archive-1"
WORKFLOW_VERSION = "session-workflow-1"
OUTPUT_POLICY_VERSION = "restricted-output-" + SAVE_POLICY_VERSION
QUESTIONS = (
    {"field": "will_use", "question": "Will I use this result?", "answers": [True, False, None]},
    {"field": "happy_with_work", "question": "Was I happy with the work?", "answers": ["positive", "neutral", "negative", None]},
    {"field": "worked_score", "question": "Did the result actually work?", "answers": [1, 2, 3, 4, 5, None],
     "scale": "1 = did not work, 5 = fully worked"},
)
STAGES = ("capture", "narrative_evidence", "assessment", "submission", "feedback", "publication")


class FeedbackPending(Exception):
    """No reply is available yet; absence is never interpreted as a skip."""


@dataclass
class WorkflowResult:
    status: str
    stages: dict = field(default_factory=lambda: {stage: "pending" for stage in STAGES})
    submission: dict = None
    saved_submission: str = None
    saved_private_archive: str = None
    error_code: str = None
    reused_stages: list = field(default_factory=list)
    # Set by the application layer after publication; the workflow never uploads.
    upload: dict = None

    def as_dict(self):
        return {"status": self.status, "stages": dict(self.stages), "submission": self.submission,
                "saved_submission": self.saved_submission, "saved_private_archive": self.saved_private_archive,
                "error_code": self.error_code, "reused_stages": list(self.reused_stages),
                "upload": deepcopy(self.upload)}

    to_dict = as_dict


def implementation_identity():
    """Include nested capture, prompts, transports, contracts and save-policy code."""
    root = Path(__file__).resolve().parent
    return fingerprint({path.relative_to(root).as_posix(): path.read_bytes().hex()
                        for path in sorted(root.rglob("*")) if path.is_file() and path.suffix in {".py", ".md", ".json"}
                        and "__pycache__" not in path.parts})


def _execution_identity(source):
    identity = implementation_identity()
    adapter = getattr(source, "adapter_identity", None)
    return fingerprint({"implementation": identity, "adapter": adapter}) if adapter else identity


def _profile_identity(profile):
    if isinstance(profile, dict):
        return dict(profile)
    identity = getattr(profile, "identity", None)
    return dict(identity) if isinstance(identity, dict) else {
        key: getattr(profile, key) for key in ("harness", "transport", "model", "reasoning_effort")}


def _reuse_key(normalized, profile, implementation, output_policy_version=OUTPUT_POLICY_VERSION):
    return fingerprint({"workflow": WORKFLOW_VERSION, "implementation": implementation,
                        "output_policy": output_policy_version,
                        "summary_id": normalized["summary"]["summary_id"], "revision": normalized["summary"]["revision"],
                        "eligible_fingerprint": normalized["eligible_fingerprint"],
                        "packet": normalized["packet_sha256"], "profile": _profile_identity(profile)})


def _validate_call_profiles(calls, profile):
    if not isinstance(calls, list) or any(not isinstance(call, dict) for call in calls):
        raise ContractError("Invalid archive model calls")
    for call in calls:
        if "evaluator" in call and call["evaluator"] != profile:
            raise ContractError("Model call profile differs from archive profile")
        if call.get("reported_model") is not None and call["reported_model"] != profile["model"]:
            raise ContractError("Reported model differs from archive profile")


def _evidence(normalized, draft):
    validate(draft, SUMMARY_EVIDENCE_SCHEMA)
    narrative = validate_narrative(draft["narrative"], normalized)
    raw = {key: value for key, value in draft.items() if key != "narrative"}
    return narrative, validate_extraction(normalized, raw)


def validate_archive(archive):
    """Check all present stages, including partial archives, before reuse or writing."""
    required = {"schema", "status", "stages", "summary", "narrative_evidence", "assessment_draft", "analysis", "provenance", "human_feedback"}
    if not isinstance(archive, dict) or set(archive) != required or archive.get("schema") != ARCHIVE_SCHEMA:
        raise ContractError("Invalid private archive")
    if archive["status"] not in {"complete", "partial"} or set(archive["stages"]) != set(STAGES):
        raise ContractError("Invalid archive stage state")
    if any(value not in {"pending", "running", "complete", "failed", "deferred"} for value in archive["stages"].values()):
        raise ContractError("Invalid archive stage status")
    provenance = archive["provenance"]
    fields = {"reuse_key", "eligible_fingerprint", "physical_fingerprints", "source_path", "profile", "implementation", "calls", "output_policy_version"}
    if not isinstance(provenance, dict) or set(provenance) != fields or not provenance["physical_fingerprints"]:
        raise ContractError("Invalid archive provenance")
    profile = provenance["profile"]
    if (not isinstance(profile, dict) or set(profile) != {"harness", "transport", "model", "reasoning_effort"}
            or any(not isinstance(value, str) or not value for value in profile.values())):
        raise ContractError("Invalid archive execution profile")
    _validate_call_profiles(provenance["calls"], profile)
    normalized = normalize_memory(archive["summary"], provenance["physical_fingerprints"][0], provenance["source_path"])
    if eligible_fingerprint(archive["summary"]) != provenance["eligible_fingerprint"]:
        raise ContractError("Archive work fingerprint mismatch")
    normalized["eligible_fingerprint"] = provenance["eligible_fingerprint"]
    expected_key = _reuse_key(normalized, profile, provenance["implementation"], provenance["output_policy_version"])
    if provenance["reuse_key"] != expected_key:
        raise ContractError("Archive reuse key differs from its execution provenance")
    draft = archive["narrative_evidence"]
    extracted = None
    if draft is not None:
        _, extracted = _evidence(normalized, draft)
    elif archive["stages"]["narrative_evidence"] == "complete":
        raise ContractError("Archive lacks completed evidence")
    assessment = archive["assessment_draft"]
    if assessment is not None:
        if extracted is None:
            raise ContractError("Archive assessment has no evidence")
        expected = reduce_assessment(normalized, extracted, assessment, provenance["calls"])
        actual = archive["analysis"]
        if not isinstance(actual, dict) or actual.get("schema") != "fbn-session-analytics-1":
            raise ContractError("Archive lacks validated analysis")
        if actual.get("provenance", {}).get("model_calls") != provenance["calls"]:
            raise ContractError("Archive model-call provenance mismatch")
        for key in ("classification", "assessment", "evidence", "events", "signals", "scope", "quality"):
            if actual.get(key) != expected[key]:
                raise ContractError("Archive analysis differs from validated evidence")
    elif archive["analysis"] is not None or archive["stages"]["assessment"] == "complete":
        raise ContractError("Archive lacks completed assessment")
    if archive["human_feedback"] is not None:
        feedback = archive["human_feedback"]
        if not isinstance(feedback, dict) or set(feedback) not in ({"will_use", "happy_with_work", "worked_score"}, {"will_use", "happy_with_work", "worked_score", "source"}):
            raise ContractError("Invalid archive feedback")
        if "source" in feedback and feedback["source"] != "user_review":
            raise ContractError("Invalid archive feedback source")
        if feedback["will_use"] is not None and type(feedback["will_use"]) is not bool:
            raise ContractError("Invalid archive feedback")
        if feedback["happy_with_work"] is not None and feedback["happy_with_work"] not in {"positive", "neutral", "negative"}:
            raise ContractError("Invalid archive feedback")
        if feedback["worked_score"] is not None and (type(feedback["worked_score"]) is not int or not 1 <= feedback["worked_score"] <= 5):
            raise ContractError("Invalid archive feedback")
    if archive["status"] == "complete" and (assessment is None or any(value != "complete" for value in archive["stages"].values())):
        raise ContractError("Incomplete stages cannot be successful archives")
    return archive


def _archive(normalized, stages, first, second, analysis, profile, implementation, calls, feedback, physicals):
    return {"schema": ARCHIVE_SCHEMA, "status": "complete" if all(value == "complete" for value in stages.values()) else "partial",
            "stages": dict(stages), "summary": normalized["summary"], "narrative_evidence": first,
            "assessment_draft": second, "analysis": analysis, "human_feedback": feedback,
            "provenance": {"reuse_key": _reuse_key(normalized, profile, implementation),
                           "eligible_fingerprint": normalized["eligible_fingerprint"], "physical_fingerprints": physicals,
                           "source_path": normalized["source_path"], "profile": _profile_identity(profile),
                           "implementation": implementation, "calls": calls, "output_policy_version": OUTPUT_POLICY_VERSION}}


def _archive_destination(path, partial):
    """A failed later job cannot replace the previous successful archive."""
    path = Path(path)
    if partial and path.exists():
        try:
            old = json.loads(stable_read(path))
        except (ValueError, OSError):
            old = {}
        if old.get("status") == "complete":
            partial_path = path.with_name(path.stem + ".partial" + path.suffix)
            if partial_path.exists():
                try:
                    prior_partial = json.loads(stable_read(partial_path))
                except (ValueError, OSError):
                    prior_partial = {}
                if prior_partial.get("status") == "complete":
                    return path.with_name(path.stem + ".partial-" + uuid.uuid4().hex + path.suffix)
            return partial_path
    return path


def _same_file(left, right):
    left, right = Path(left).expanduser().resolve(), Path(right).expanduser().resolve()
    if left == right:
        return True
    try:
        return os.path.samefile(left, right)
    except OSError:
        return False


def _protect_source_destinations(source, policy, extra_archive_destination=None):
    """Save permission does not authorize replacing an input, even through aliases."""
    destinations = []
    if policy.save_submission and policy.submission_path is not None:
        destinations.append((policy.submission_path, "submission"))
    if policy.save_private_archive:
        archive = Path(policy.private_archive_path)
        destinations.extend(((archive, "archive"), (archive.with_name(archive.stem + ".partial" + archive.suffix), "archive")))
        if extra_archive_destination is not None:
            destinations.append((extra_archive_destination, "archive"))
    for destination, kind in destinations:
        if source.session_file is not None and _same_file(destination, source.session_file):
            raise InputError("output_source_collision", "failed")
        if kind == "submission" and source.resume_archive is not None and _same_file(destination, source.resume_archive):
            raise InputError("output_source_collision", "failed")
    if policy.save_submission and policy.submission_path is not None and policy.save_private_archive and _same_file(policy.submission_path, policy.private_archive_path):
        raise InputError("save_destinations_must_differ", "failed")
    if policy.save_submission and policy.submission_path is not None and any(kind == "archive" and _same_file(policy.submission_path, destination)
                                      for destination, kind in destinations):
        raise InputError("save_destinations_must_differ", "failed")


def run_session_analysis(source, profile, output_policy, executor=None, feedback_prompt=None, attempts=2, max_chars=120000, lifecycle=None):
    """Return a restricted projection; detailed values never escape through errors."""
    result = WorkflowResult("running")
    normalized, first, second, analysis, feedback, previous = None, None, None, None, None, None
    calls, physicals = [], []
    active = "capture"
    implementation = None
    review_signature = fingerprint(source.review) if isinstance(source, SessionInput) else None
    def checkpoint(stage):
        if lifecycle is not None:
            lifecycle.checkpoint(stage)
    try:
        checkpoint(active)
        output_policy.validate()
        _protect_source_destinations(source, output_policy)
        if type(attempts) is not int or not 1 <= attempts <= 3:
            raise InputError("invalid_retry_bound", "failed")
        if not isinstance(profile, ModelProfile):
            raise InputError("invalid_model_profile", "failed")
        implementation = _execution_identity(source)
        result.stages[active] = "running"
        normalized = capture_session(source, max_chars=max_chars)
        configuration = normalized["summary"].get("configuration", {})
        recorded_harness = configuration.get("harness", {}).get("name")
        source_harness = recorded_harness if recorded_harness in {"opencode", "dsh", "antigravity"} else source.source_harness
        if profile.harness != SOURCE_EVALUATORS[source_harness]:
            raise InputError("evaluator_source_mismatch", "failed")
        physicals = [normalized["file_sha256"]]
        result.stages[active] = "complete"
        if source.resume_archive is not None:
            previous = validate_archive(json.loads(stable_read(source.resume_archive)))
            prior = previous["provenance"]
            if (prior["eligible_fingerprint"] == normalized["eligible_fingerprint"]
                    and previous["summary"]["summary_id"] == normalized["summary"]["summary_id"]):
                # Reuse the exact reviewed summary version for control-only physical changes.
                current_path, eligible = normalized["source_path"], normalized["eligible_fingerprint"]
                current_physical = normalized["file_sha256"]
                normalized = normalize_memory(deepcopy(previous["summary"]), prior["physical_fingerprints"][0], current_path, max_chars)
                normalized["eligible_fingerprint"] = eligible
                physicals = list(dict.fromkeys(prior["physical_fingerprints"] + [current_physical]))
            elif (normalized.get("source_kind") in {"rollout", "opencode", "pi", "dsh", "antigravity"}
                  and previous["summary"]["summary_id"] == normalized["summary"]["summary_id"]):
                normalized["summary"]["revision"] = previous["summary"]["revision"] + 1
                if "created_at" in previous["summary"]:
                    normalized["summary"]["created_at"] = previous["summary"]["created_at"]
            if prior["profile"] == _profile_identity(profile) and prior["reuse_key"] == _reuse_key(normalized, profile, implementation):
                first, second, analysis = deepcopy(previous["narrative_evidence"]), deepcopy(previous["assessment_draft"]), deepcopy(previous["analysis"])
                calls = deepcopy(prior["calls"])
                if first is not None:
                    result.reused_stages.append("narrative_evidence")
                if analysis is not None:
                    result.reused_stages.append("assessment")
        if executor is None:
            if profile.harness == GO_HARNESS:
                from fbn.session_analysis.transports.opencode_go import OpenCodeGoExecutor
                executor = OpenCodeGoExecutor(profile)
            elif profile.harness == ANTIGRAVITY_HARNESS:
                from fbn.session_analysis.transports.gemini import GeminiExecutor
                executor = GeminiExecutor(profile)
            else:
                from fbn.session_analysis.transports.memory_codex import CodexMemoryExecutor
                executor = CodexMemoryExecutor(profile)
        if lifecycle is not None and hasattr(executor, "set_cancellation"):
            executor.set_cancellation(lifecycle.cancel_event)
            if hasattr(executor, "cancel"):
                lifecycle.on_cancel(executor.cancel)
        executor_profile = getattr(executor, "profile", profile)
        if _profile_identity(executor_profile) != _profile_identity(profile):
            raise InputError("executor_profile_mismatch", "failed")

        def stage(name, payload, schema, checker):
            last_code = "model_stage_failed"
            for attempt in range(attempts):
                try:
                    checkpoint(active)
                    draft, call = executor.call(name, payload, schema)
                    if lifecycle is not None:
                        lifecycle.check_cancelled()
                    if isinstance(call, dict):
                        reported = call.get("reported_model")
                        if ((reported is not None and reported != profile.model)
                                or ("evaluator" in call and call["evaluator"] != _profile_identity(profile))):
                            raise InputError("model_identity_mismatch", "failed")
                        calls.append(call)
                    checked = checker(draft)
                    return draft, checked
                except InputError:
                    raise
                except Exception as error:
                    if lifecycle is not None:
                        lifecycle.check_cancelled()
                    code = getattr(error, "code", None)
                    public_codes = {"model_unavailable", "model_access_denied", "model_identity_mismatch", "adapter_unavailable", "unsupported_codex_runtime", "model_timeout", "model_stage_failed", "invalid_model_response", "transport_failed"}
                    last_code = code if code in public_codes else "model_contract_failed" if isinstance(error, ContractError) else "model_stage_failed"
                    if last_code in {"model_unavailable", "model_access_denied", "model_identity_mismatch", "adapter_unavailable", "unsupported_codex_runtime"}:
                        break
            raise InputError(last_code, "failed")

        active = "narrative_evidence"
        result.stages[active] = "running"
        if first is None:
            payload = dict(normalized["packet"], narrative_request={
                "contract": "fbn-session-narrative-1",
                "instruction": "Write the objective, requirements, work, outputs and unresolved items. Each text item requires supporting source_refs from the retained dialogue. Do not invent completed work or outcomes."})
            first, (_, extracted) = stage("evidence", payload, SUMMARY_EVIDENCE_SCHEMA, lambda draft: _evidence(normalized, draft))
        else:
            _, extracted = _evidence(normalized, first)
        result.stages[active] = "complete"
        active = "assessment"
        result.stages[active] = "running"
        if analysis is None:
            evidence_keys = {"id", "source_ref", "quote", "occurrence", "speaker_context"}
            event_keys = {"id", "message_ref", "evidence_ids", "target_output_refs", "event_types", "intents", "target_scope", "supersedes"}
            payload = {"dialogue": normalized["packet"],
                       "candidate_evidence": [{key: value for key, value in entry.items() if key in evidence_keys} for entry in extracted["evidence"]],
                       "candidate_events": [{key: value for key, value in entry.items() if key in event_keys} for entry in extracted["events"]],
                       "unresolved_user_refs": extracted["unresolved_user_refs"]}
            second, analysis = stage("assessment", payload, ASSESSMENT_SCHEMA,
                                     lambda draft: reduce_assessment(normalized, extracted, draft, calls))
        result.stages[active] = "complete"
        active = "submission"
        checkpoint(active)
        result.stages[active] = "running"
        feedback = matched_review(source, normalized) if source.mode == "batch" else None
        if (source.mode == "batch" and source.review is None and previous is not None
                and set(result.reused_stages) == {"narrative_evidence", "assessment"}
                and previous["stages"]["feedback"] == "complete"):
            # The private archive retains the exact reviewed summary/evidence.
            # A selected stale review must never fall back to these old answers.
            feedback = deepcopy(previous["human_feedback"])
        preview = build_submission(normalized["summary"], analysis, profile, calls, feedback=feedback)
        validate_submission(preview)
        # These hosts name source files with private conversation identifiers.
        filename_source = None if source_harness in {"dsh", "antigravity"} else source.session_file
        if source_harness == "antigravity" and output_policy.session_name is None:
            from dataclasses import replace
            output_policy = replace(output_policy, session_name="antigravity")
        output_policy = output_policy.resolve_submission(preview, session_file=filename_source)
        _protect_source_destinations(source, output_policy)
        result.stages[active] = "complete"
        active = "feedback"
        checkpoint(active)
        result.stages[active] = "running"
        if source.requires_feedback(feedback_prompt):
            if feedback_prompt is None:
                raise FeedbackPending()
            feedback = feedback_prompt(deepcopy(preview), deepcopy(QUESTIONS))
            preview = attach_feedback(preview, feedback)
            feedback = deepcopy(preview["human_feedback"])
        result.stages[active] = "complete"
        active = "publication"
        checkpoint(active)
        result.stages[active] = "running"
        if _execution_identity(source) != implementation or (hasattr(profile, "is_current") and not profile.is_current()):
            raise InputError("execution_settings_changed")
        current = capture_session(source, max_chars=max_chars)
        if current["eligible_fingerprint"] != normalized["eligible_fingerprint"] or fingerprint(source.review) != review_signature:
            raise InputError("source_or_review_changed")
        physicals = list(dict.fromkeys(physicals + [current["file_sha256"]]))
        current = None
        validate_submission(preview)
        # Validation is complete before either independent publication path is entered.
        archive = None
        if output_policy.save_private_archive:
            publication_stages = dict(result.stages, publication="complete")
            archive = _archive(normalized, publication_stages, first, second, analysis, profile, implementation, calls, feedback, physicals)
            validate_archive(archive)
        def publish():
            return publish_outputs(preview, archive, output_policy, archive_validator=validate_archive)
        saved, saved_archive = lifecycle.publication(publish) if lifecycle is not None else publish()
        result.stages[active] = "complete"
        result.saved_submission = str(saved) if saved is not None else None
        result.saved_private_archive = str(saved_archive) if saved_archive is not None else None
        result.submission, result.status = preview, "complete"
    except FeedbackPending:
        result.status, result.error_code, result.stages[active] = "deferred", "feedback_required", "deferred"
    except InputError as error:
        result.status, result.error_code, result.stages[active] = error.status, error.code, error.status
    except OutputPolicyError as error:
        result.status, result.error_code, result.stages[active] = "failed", str(error), "failed"
    except SubmissionError as error:
        # Only expose known diagnostics, never arbitrary exception text.
        code = str(error)
        if code not in {"submission_invalid_usage_counts", "submission_invalid_usage_coverage"}:
            code = "submission_validation_failed"
        result.status, result.error_code, result.stages[active] = "failed", code, "failed"
    except (KeyboardInterrupt, GeneratorExit):
        result.status, result.error_code, result.stages[active] = "deferred", "cancelled", "deferred"
    except Exception:
        result.status, result.error_code, result.stages[active] = "failed", "session_processing_failed", "failed"
    finally:
        if result.status != "complete" and normalized is not None and output_policy.save_private_archive:
            try:
                archive = _archive(normalized, result.stages, first, second, analysis, profile, implementation, calls, feedback, physicals)
                validate_archive(archive)
                destination = _archive_destination(output_policy.private_archive_path, True)
                _protect_source_destinations(source, output_policy, destination)
                atomic_write_json(destination, archive, validator=validate_archive)
                result.saved_private_archive = str(destination)
            except Exception:
                # A failed archive save never publishes a success or reveals its exception.
                pass
        # Do not retain content-bearing state on result objects or module-level caches.
        normalized = first = second = analysis = previous = feedback = None
        calls.clear()
    return result
