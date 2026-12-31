"""Build restricted records from an allowlist, never by redacting private data."""
from collections import Counter
from copy import deepcopy
from datetime import date, datetime
import math
import re
from uuid import UUID, uuid4

from fbn.session_analysis.output_policy import SHANGHAI


SCHEMA = "fbn-session-submission-1"
SKILL_VERSION = "1.0.0"
PIPELINE_VERSION = "1.0.0"
MAX_COUNT = 10 ** 15
CATEGORIES = ("coding", "research", "writing", "data", "operations", "other", "unknown")
INTENTS = ("correction", "refinement", "clarification", "new_requirement", "exploration",
           "authorization", "status_request", "topic_change", "other", "unknown")
REACTIONS = ("acceptance", "partial_acceptance", "rejection", "iteration_request",
             "positive_experience", "negative_experience", "success_report", "failure_report", "withdrawal")
EVALUATOR_MODELS = ("unknown", "gpt-6.1-luna", "gpt-6-luna", "gpt-6.1-sol", "gpt-6-sol",
                    "gpt-6-astra", "gpt-6.1-terra", "gpt-5.4", "gpt-5.3-codex", "gpt-5.2-codex",
                    "gpt-5.2", "gpt-5.1-codex", "gpt-5.1-codex-mini", "gpt-5", "gpt-4.1", "gpt-4o",
                    "claude-opus-4-6", "claude-sonnet-4-6", "gemini-3-pro", "gemini-3-flash",
                    "gemini-4-hydrogen", "deepseek-v4.1-flash")
# Accept new work model IDs while excluding paths, prose, and common secret
# prefixes. The final assertion requires a true end in Python and JavaScript.
WORK_MODEL = {
    "type": "string", "maxLength": 100,
    "pattern": (r"^(?!(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-|AKIA[A-Z0-9]{16}))"
                r"(?![a-fA-F0-9]{8}(?:-[a-fA-F0-9]{4}){3}-[a-fA-F0-9]{12}(?![\s\S]))"
                r"[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*(?![\s\S])"),
}
# A recognised model publisher can prefix an OpenCode catalog ID. A single
# publisher segment avoids publishing arbitrary relative paths.
WORK_HARNESSES = ("codex", "claude-code", "claude-chat", "claude-cowork", "gemini-cli", "opencode", "pi", "dsh",
                  "antigravity")
# Claude surfaces evaluate their own visible conversation (claude/ skill).
EVALUATOR_HARNESSES = ("codex", "opencode-go", "claude-chat", "claude-cowork", "claude-code", "antigravity")
# These harnesses record catalog model IDs and free-form provider IDs.
CATALOG_HARNESSES = ("opencode", "pi", "dsh")
OPENCODE_MODEL = {
    **WORK_MODEL,
    "pattern": r"^(?:(?:anthropic|openai|google|meta-llama|deepseek|qwen|mistralai|x-ai|moonshotai|minimax)/)?"
    + WORK_MODEL["pattern"][1:],
}
EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra", "unknown")
PERMISSIONS = ("read-only", "workspace-write", "danger-full-access", "full-access", "external-sandbox",
               "on-request", "never", "untrusted", "on-failure", "user", "auto_review", "unknown")
STATUSES = ("completed", "interrupted", "incomplete", "unknown")
UNKNOWN_REASONS = ("no_feedback", "ambiguous_target", "conflicting_evidence", "latest_result_unreviewed",
                   "multiple_objectives_unresolved", "missing_attachment_content", "incomplete_analysis",
                   "no_process_appraisal", "no_success_evidence", "bounded_check_only", "scope_not_established",
                   "unverified_technical_success", "no_explicit_use_decision", "insufficient_evidence",
                   "unsupported_or_invalid_evidence", "missing_basis", "ambiguous_or_external_scope",
                   "invalid_target", "substantive_result_after_feedback", "no_matching_current_user_statement",
                   "no_explicit_mixed_appraisal", "no_relevant_current_user_reaction", "no_recorded_check_evidence",
                   "checks_do_not_establish_satisfaction", "other")
WARNINGS = ("partial_source_coverage", "partial_usage", "unknown_configuration", "unsupported_event",
            "known_tool_refs_in_message_coverage", "rejected_evidence", "downgraded_claims",
            "attachment_content_unavailable", "excluded_messages", "model_identity_unverified", "other")
TOKEN_KEYS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens", "total_tokens")
LABELS = {"acceptance": ("accepted", "partially_accepted", "rejected", "unknown"),
          "satisfaction": ("positive", "mixed", "negative", "unknown"),
          "task_success": ("succeeded", "partially_succeeded", "failed", "unknown")}


class SubmissionError(ValueError):
    """Only standardized codes escape validation; never offending values/keys."""


def _enum(values):
    return {"type": "string", "enum": list(values)}


def _object(properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _array(item):
    return {"type": "array", "items": item}


COUNT = {"type": ["integer", "null"], "minimum": 0, "maximum": MAX_COUNT}
BOOL = {"type": ["boolean", "null"]}
DURATION = {"type": ["number", "null"], "minimum": 0, "maximum": MAX_COUNT}
TIMING = _object({"elapsed_minutes": DURATION, "first_token_ms": DURATION,
                  "work_turns": COUNT, "subsequent_instructions": COUNT})
# Existing submissions omit these dates.
for field in ("work_start_date", "work_date"):
    TIMING["properties"][field] = {"type": ["string", "null"], "format": "date"}
USAGE = _object(dict({key: COUNT for key in TOKEN_KEYS}, missing={"type": "boolean"}, partial={"type": "boolean"}))
SETUP = _object({"harness": _enum((*WORK_HARNESSES, "unknown")),
                 "provider": WORK_MODEL,
                 "model": OPENCODE_MODEL, "reasoning_effort": _enum(EFFORTS),
                 "runtime_version": {"type": ["string", "null"], "format": "public_version"},
                 "permissions": _array(_enum(PERMISSIONS))})
SETUP["properties"]["variant"] = WORK_MODEL
FEEDBACK = _object({"will_use": BOOL, "happy_with_work": {"type": ["string", "null"],
                    "enum": ["positive", "neutral", "negative", None]},
                    "worked_score": {"type": ["integer", "null"], "minimum": 1, "maximum": 5}})
FEEDBACK["properties"]["source"] = _enum(("user_review",))


EVALUATOR = _object({
    "harness": _enum((*EVALUATOR_HARNESSES, "unknown")),
    "model": _enum(EVALUATOR_MODELS),
    "reasoning_effort": _enum(EFFORTS),
    "model_identity": _enum(("reported_match", "unverified")),
})
EVALUATOR["properties"].update({
    "transport": _enum(("opencode-go-chat", "antigravity-cli")),
    "reasoning_effort_source": _enum(("requested",)),
})


def _claim(labels):
    return _object({"label": _enum(labels), "scope": _enum(("whole_session", "specific_result", "prior_or_external", "unclear")),
                    "applies_to_latest_scope": BOOL, "confidence": _enum(("high", "medium", "low", "unknown")),
                    "basis": _enum(("explicit_user_statement", "contextual_inference", "recorded_check", "none")),
                    "unknown_reasons": _array(_enum(UNKNOWN_REASONS))})


SUBMISSION_SCHEMA = _object({
    "schema": _enum((SCHEMA,)), "record_id": {"type": "string", "format": "uuid4"},
    "revision": {"type": "integer", "minimum": 1, "maximum": MAX_COUNT},
    "scope": _object({"unit": _enum(("session",)), "execution_status": _enum(STATUSES),
                       "interval_complete": BOOL, "source_coverage": _enum(("complete", "partial", "unknown"))}),
    "tools": _object({"total_calls": COUNT, "counts": _object({key: COUNT for key in ("terminal", "file", "search", "browser", "other")}),
                       "counts_complete": BOOL}),
    "work_setup": _array(SETUP),
    "setup_segments": _array(_object({"segment": {"type": "integer", "minimum": 1, "maximum": MAX_COUNT},
                                      "setup": SETUP, "work_turns": COUNT, "usage": USAGE,
                                      "status_counts": _object({key: COUNT for key in STATUSES})})),
    "timing": TIMING,
    "work_usage": USAGE,
    "analytics": _object({
        "classification": _object({"primary_category": _enum(CATEGORIES), "secondary_categories": _array(_enum(CATEGORIES)),
                                    "difficulty": _enum(("routine", "complex", "unknown")), "multiple_objectives": BOOL}),
        "outcomes": _object({key: _claim(values) for key, values in LABELS.items()}),
        "signals": _object({"followup_intent_counts": _object({key: COUNT for key in INTENTS}),
                             "reaction_counts": _object({key: COUNT for key in REACTIONS}),
                             "correction_message_lower_bound": COUNT, "unknown_intent_messages": COUNT,
                             "substantive_followup_messages": COUNT, "correction_count_complete_for_retained_messages": BOOL,
                             "acceptance_after_observed_corrections": BOOL, "explicit_acceptance_delay_minutes": DURATION,
                             "negative_experience_detected": BOOL, "success_report_events": COUNT, "failure_report_events": COUNT,
                             "iteration_ever_requested": BOOL,
                             "iteration_kinds": _array(_enum(("correction", "refinement", "new_requirement"))),
                             "iteration_state": _enum(("unknown", "closed_by_user", "response_recorded_unconfirmed", "open_request"))})}),
    "quality": _object({"processing_status": _enum(("complete",)), "source_coverage": _enum(("complete", "partial", "unknown")),
                        "analysis_coverage": _enum(("all_retained_messages_declared", "partial", "unknown")),
                        "quote_validation": _enum(("passed", "partial", "unknown")),
                        "validated_evidence_count": COUNT, "rejected_evidence_count": COUNT,
                        "downgraded_claim_count": COUNT, "excluded_message_count": COUNT,
                        "retained_message_count": COUNT, "inspected_message_count": COUNT,
                        "tool_event_count": COUNT, "inspected_tool_event_count": COUNT,
                        "omitted_tool_event_count": COUNT,
                        "attachment_reference_count": COUNT, "input_truncated": {"type": "boolean"},
                        "tool_coverage": _enum(("none", "complete", "partial", "unknown")),
                        "warning_codes": _array(_enum(WARNINGS))}),
    "provenance": _object({"skill_version": _enum((SKILL_VERSION,)), "pipeline_version": _enum((PIPELINE_VERSION,)),
                           "submission_contract": _enum((SCHEMA,)),
                           "evaluator": EVALUATOR,
                           "evaluation_usage": USAGE, "model_requests": COUNT}),
    "human_feedback": dict(FEEDBACK, type=["object", "null"]),
})


def _validate(value, schema):
    allowed = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    checks = {"object": lambda v: type(v) is dict, "array": lambda v: type(v) is list,
              "string": lambda v: type(v) is str, "integer": lambda v: type(v) is int,
              "number": lambda v: type(v) in (int, float) and math.isfinite(v),
              "boolean": lambda v: type(v) is bool, "null": lambda v: v is None}
    if not any(checks[t](value) for t in allowed):
        raise SubmissionError("submission_invalid_type")
    if "enum" in schema and value not in schema["enum"]:
        raise SubmissionError("submission_invalid_label")
    if value is None:
        return
    if type(value) in (int, float):
        if not math.isfinite(value) or value < schema.get("minimum", -MAX_COUNT) or value > schema.get("maximum", MAX_COUNT):
            raise SubmissionError("submission_invalid_number")
    if type(value) is str:
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            raise SubmissionError("submission_invalid_label")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            raise SubmissionError("submission_invalid_label")
    if schema.get("format") == "public_version":
        if not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,3}(?:-(?:alpha|beta|rc)\.[0-9]{1,4})?", value):
            raise SubmissionError("submission_invalid_public_version")
    if schema.get("format") == "uuid4":
        try:
            parsed = UUID(value)
            if parsed.version != 4 or str(parsed) != value:
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            raise SubmissionError("submission_invalid_identity") from None
    if schema.get("format") == "date":
        try:
            if date.fromisoformat(value).isoformat() != value:
                raise ValueError()
        except ValueError:
            raise SubmissionError("submission_invalid_date") from None
    if type(value) is dict:
        if not set(schema["required"]) <= set(value) or set(value) - set(schema["properties"]):
            raise SubmissionError("submission_invalid_fields")
        for key, item in value.items():
            _validate(item, schema["properties"][key])
    elif type(value) is list:
        if len(value) > 100000:
            raise SubmissionError("submission_invalid_count")
        for item in value:
            _validate(item, schema["items"])


def validate_feedback(value):
    _validate(value, dict(FEEDBACK, type=["object", "null"]))
    if value is None:
        return None
    result = deepcopy(value)
    answered = any(result[key] is not None for key in ("will_use", "happy_with_work", "worked_score"))
    if answered:
        result["source"] = "user_review"
    elif "source" in result:
        raise SubmissionError("feedback_source_without_answer")
    return result


def validate_submission(record):
    _validate(record, SUBMISSION_SCHEMA)
    feedback = record["human_feedback"]
    if validate_feedback(feedback) != feedback:
        raise SubmissionError("feedback_source_required")
    if record["quality"]["input_truncated"]:
        raise SubmissionError("submission_incomplete_analysis")
    if [s["segment"] for s in record["setup_segments"]] != list(range(1, len(record["setup_segments"]) + 1)):
        raise SubmissionError("submission_invalid_segments")
    counts = record["tools"]["counts"]
    if record["tools"]["counts_complete"] is True:
        if any(v is None for v in counts.values()) or record["tools"]["total_calls"] != sum(counts.values()):
            raise SubmissionError("submission_invalid_tool_total")
    for usage in [record["work_usage"], record["provenance"]["evaluation_usage"]] + [s["usage"] for s in record["setup_segments"]]:
        if usage["missing"] != all(usage[k] is None for k in TOKEN_KEYS):
            raise SubmissionError("submission_invalid_usage_coverage")
        if usage["cached_input_tokens"] is not None and usage["input_tokens"] is not None and usage["cached_input_tokens"] > usage["input_tokens"]:
            raise SubmissionError("submission_invalid_usage_counts")
        if usage["reasoning_output_tokens"] is not None and usage["output_tokens"] is not None and usage["reasoning_output_tokens"] > usage["output_tokens"]:
            raise SubmissionError("submission_invalid_usage_counts")
    return record


def _label(value, choices, default="unknown"):
    return value if type(value) is str and value in choices else default


def recorded_model_id(value, *, opencode=False):
    """Keep an identifier exactly as recorded in the work configuration."""
    schema = OPENCODE_MODEL if opencode else WORK_MODEL
    if type(value) is str and len(value) <= schema["maxLength"] and re.search(schema["pattern"], value):
        return value
    return "unknown"


def _count(value):
    return value if type(value) is int and 0 <= value <= MAX_COUNT else None


def _duration(value):
    return value if type(value) in (int, float) and math.isfinite(value) and 0 <= value <= MAX_COUNT else None


def _work_date(timestamp):
    if not isinstance(timestamp, str):
        return None
    try:
        observed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
        if observed.utcoffset() is not None:
            return observed.astimezone(SHANGHAI).date().isoformat()
    except (ValueError, OverflowError):
        pass
    return None


def _bool(value):
    return value if type(value) is bool else None


def _dict(value):
    return value if isinstance(value, dict) else {}


def _list(value):
    return value if isinstance(value, list) else []


def _length_or_count(value):
    return len(value) if isinstance(value, list) else _count(value)


def _usage(raw, partial=False):
    raw = _dict(raw)
    result = {key: _count(raw.get(key)) for key in TOKEN_KEYS}
    if result["cached_input_tokens"] is None:
        result["cached_input_tokens"] = _count(_dict(raw.get("input_tokens_details")).get("cached_tokens"))
    if result["reasoning_output_tokens"] is None:
        result["reasoning_output_tokens"] = _count(raw.get("reasoning_tokens"))
    if result["reasoning_output_tokens"] is None:
        result["reasoning_output_tokens"] = _count(_dict(raw.get("output_tokens_details")).get("reasoning_tokens"))
    result["missing"] = all(value is None for value in result.values())
    result["partial"] = bool(partial or raw.get("partial") is True or any(result[key] is None for key in TOKEN_KEYS))
    return result


def _setup(raw, harness=None, permissions=None):
    raw, harness = _dict(raw), _dict(harness)
    name = _label(harness.get("name"), WORK_HARNESSES)
    model = recorded_model_id(raw.get("model"), opencode=name in CATALOG_HARNESSES)
    recorded_provider = raw.get("provider") or harness.get("provider")
    if name in CATALOG_HARNESSES:
        provider = recorded_model_id(recorded_provider)
    else:
        provider = _label(recorded_provider, ("openai", "anthropic", "google"))
        if provider == "unknown" and model.startswith("gpt-"):
            provider = "openai"
    version = harness.get("runtime") or harness.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,3}(?:-(?:alpha|beta|rc)\.[0-9]{1,4})?", version):
        version = None
    permission_values = permissions if isinstance(permissions, list) else [raw.get("permission")]
    permission_values = [v for item in permission_values for v in (item.values() if isinstance(item, dict) else [item])]
    setup = {"harness": name, "provider": provider, "model": model,
             "reasoning_effort": _label(raw.get("effort", raw.get("reasoning_effort")), EFFORTS),
             "runtime_version": version,
             "permissions": list(dict.fromkeys(_label(v, PERMISSIONS) for v in permission_values))}
    if name in {"opencode", "dsh"}:
        variant = recorded_model_id(raw.get("variant"))
        if variant != "unknown":
            setup["variant"] = variant
            if setup["reasoning_effort"] == "unknown":
                setup["reasoning_effort"] = _label(variant, EFFORTS)
    return setup


def _coverage(value):
    value = value.get("status") if isinstance(value, dict) else value
    return _label(value, ("complete", "partial"))


def _claim_projection(raw, labels):
    raw = _dict(raw)
    return {"label": _label(raw.get("label"), labels),
            "scope": _label(raw.get("scope"), ("whole_session", "specific_result", "prior_or_external", "unclear"), "unclear"),
            "applies_to_latest_scope": _bool(raw.get("applies_to_latest_scope")),
            "confidence": _label(raw.get("confidence"), ("high", "medium", "low", "unknown")),
            "basis": _label(raw.get("basis"), ("explicit_user_statement", "contextual_inference", "recorded_check", "none"), "none"),
            "unknown_reasons": list(dict.fromkeys(_label(v, UNKNOWN_REASONS, "other") for v in _list(raw.get("unknown_reasons"))))}


def build_submission(summary, analysis, profile, calls, feedback=None):
    """Project allowlisted dates, numbers and labels from validated stages."""
    summary, analysis = _dict(summary), _dict(analysis)
    if analysis.get("schema") != "fbn-session-analytics-1" or _dict(analysis.get("quality")).get("processing_status") != "complete":
        raise SubmissionError("submission_incomplete_analysis")
    feedback = validate_feedback(feedback)
    session, usage = _dict(summary.get("session")), _dict(summary.get("usage"))
    configuration = _dict(summary.get("configuration"))
    harness = _dict(configuration.get("harness"))
    segments = []
    for index, segment in enumerate(_list(configuration.get("segments")), 1):
        segment = _dict(segment)
        statuses = _dict(segment.get("status_counts"))
        coverage = _dict(segment.get("resource_coverage")).get("status")
        segments.append({"segment": index, "setup": _setup(segment.get("configuration"), harness),
                         "work_turns": _count(segment.get("turns")),
                         "usage": _usage(segment.get("resources"), coverage in {"partial", "partial_lower_bound"}),
                         "status_counts": {name: _count(statuses.get("active" if name == "incomplete" else name)) for name in STATUSES}})
    setups = []
    for segment in segments:
        if segment["setup"] not in setups:
            setups.append(deepcopy(segment["setup"]))
    if not setups:
        setups = [_setup(configuration, harness, configuration.get("permission"))]
    tool_counts = dict.fromkeys(("terminal", "file", "search", "browser", "other"), 0)
    known_tools = {"exec_command": "terminal", "write_stdin": "terminal", "exec": "terminal", "shell": "terminal",
                   "functions.exec_command": "terminal", "functions.write_stdin": "terminal", "functions.exec": "terminal",
                   "apply_patch": "file", "read_file": "file", "write_file": "file", "view_image": "file",
                   "functions.apply_patch": "file", "functions.view_image": "file",
                   "search_query": "search", "search": "search", "web": "search",
                   "browser": "browser", "cua_repl": "browser", "mcp__cua_repl.js": "browser"}
    raw_tools = usage.get("tool_names")
    if isinstance(raw_tools, dict) and all(_count(v) is not None for v in raw_tools.values()):
        for name, count in raw_tools.items():
            category = known_tools.get(name, "other")
            tool_counts[category] += count
        tool_complete = _count(usage.get("tool_calls")) == sum(tool_counts.values())
    else:
        tool_counts = dict.fromkeys(tool_counts, None)
        tool_complete = None
    classification = _dict(analysis.get("classification"))
    assessments, signals, quality = (_dict(analysis.get(k)) for k in ("assessment", "signals", "quality"))
    tool_coverage = _dict(quality.get("tool_coverage"))
    tool_status = _label(tool_coverage.get("status"), ("none", "complete", "partial"))
    if tool_status == "unknown" and _count(tool_coverage.get("total_events")) is not None:
        if tool_coverage["total_events"] == 0:
            tool_status = "none"
        elif tool_coverage.get("selected_events") == tool_coverage["total_events"]:
            tool_status = "complete"
        else:
            tool_status = "partial"
    excluded_count = _length_or_count(quality.get("excluded_messages"))
    retained_count = max(0, len(_list(_dict(summary.get("conversation")).get("messages"))) - (excluded_count or 0))
    iteration = _dict(assessments.get("iteration"))
    events = _list(analysis.get("events"))
    intent_counts, reaction_counts = Counter(), Counter()
    for event in events:
        event = _dict(event)
        intent_counts.update(v for v in _list(event.get("intents")) if v in INTENTS)
        reaction_counts.update(v for v in _list(event.get("event_types")) if v in REACTIONS)
    warnings = set()
    for item in _list(quality.get("warnings")):
        reason = item.get("reason") if isinstance(item, dict) else item
        warnings.add(_label(reason, WARNINGS, "other"))
    if _coverage(quality.get("source_coverage")) != "complete":
        warnings.add("partial_source_coverage")
    if any(setup["model"] == "unknown" for setup in setups):
        warnings.add("unknown_configuration")
    if _list(quality.get("rejected_evidence")):
        warnings.add("rejected_evidence")
    if _list(quality.get("downgraded_claims")):
        warnings.add("downgraded_claims")
    calls = _list(calls)
    evaluation_usages = [_usage(_dict(call).get("usage")) for call in calls]
    totals = {key: sum(u[key] for u in evaluation_usages if u[key] is not None)
              if any(u[key] is not None for u in evaluation_usages) else None for key in TOKEN_KEYS}
    evaluation_usage = _usage(totals, any(u["partial"] for u in evaluation_usages))
    work_usage = _usage(usage.get("resources"), _dict(usage.get("resource_coverage")).get("status") in {"partial", "partial_lower_bound"})
    if work_usage["partial"]:
        warnings.add("partial_usage")
    def setting(key, fallback=None):
        return profile.get(key, fallback) if isinstance(profile, dict) else getattr(profile, key, fallback)
    model = _label(setting("model"), EVALUATOR_MODELS)
    effort = _label(setting("reasoning_effort", setting("reasoning")), EFFORTS)
    reported = [_dict(call).get("reported_model") for call in calls]
    if any(value is not None and value != setting("model") for value in reported):
        raise SubmissionError("model_identity_mismatch")
    verified = bool(calls) and all(value == setting("model") for value in reported)
    if not verified:
        warnings.add("model_identity_unverified")
    evaluator = {"harness": _label(setting("harness"), EVALUATOR_HARNESSES),
                 "model": model, "reasoning_effort": effort,
                 "model_identity": "reported_match" if verified else "unverified"}
    if evaluator["harness"] in {"opencode-go", "antigravity"}:
        evaluator["transport"] = setting("transport")
        evaluator["reasoning_effort_source"] = "requested"
    projected_signals = {key: _count(signals.get(key)) for key in
                         ("correction_message_lower_bound", "unknown_intent_messages", "substantive_followup_messages", "success_report_events", "failure_report_events")}
    projected_signals.update({key: _bool(signals.get(key)) for key in
                             ("correction_count_complete_for_retained_messages", "acceptance_after_observed_corrections", "negative_experience_detected")})
    projected_signals.update(followup_intent_counts={key: intent_counts[key] if events else None for key in INTENTS},
                             reaction_counts={key: reaction_counts[key] if events else None for key in REACTIONS},
                             explicit_acceptance_delay_minutes=_duration(signals.get("explicit_acceptance_delay_minutes")),
                             iteration_ever_requested=_bool(iteration.get("ever_requested")),
                             iteration_kinds=[v for v in _list(iteration.get("kinds")) if v in {"correction", "refinement", "new_requirement"}],
                             iteration_state=_label(iteration.get("latest_state"), ("unknown", "closed_by_user", "response_recorded_unconfirmed", "open_request")))
    result = {"schema": SCHEMA, "record_id": str(uuid4()), "revision": 1,
              "scope": {"unit": "session", "execution_status": _label(session.get("final_status"), STATUSES, "incomplete" if session.get("final_status") == "active" else "unknown"),
                        "interval_complete": _bool(session.get("interval_complete")), "source_coverage": _coverage(quality.get("source_coverage"))},
              "tools": {"total_calls": _count(usage.get("tool_calls")), "counts": tool_counts, "counts_complete": tool_complete},
              "work_setup": setups, "setup_segments": segments,
              "timing": {"elapsed_minutes": _duration(session.get("elapsed_minutes")), "first_token_ms": _duration(usage.get("first_token_ms")),
                         "work_turns": _count(usage.get("turns")), "subsequent_instructions": _count(usage.get("user_followups")),
                         "work_start_date": _work_date(session.get("started_at")),
                         "work_date": _work_date(session.get("ended_at"))},
              "work_usage": work_usage,
              "analytics": {"classification": {"primary_category": _label(classification.get("primary_category"), CATEGORIES),
                                                  "secondary_categories": [v for v in _list(classification.get("secondary_categories")) if v in CATEGORIES],
                                                  "difficulty": _label(classification.get("difficulty"), ("routine", "complex", "unknown")),
                                                  "multiple_objectives": _bool(classification.get("multiple_objectives"))},
                            "outcomes": {key: _claim_projection(assessments.get(key), labels) for key, labels in LABELS.items()},
                            "signals": projected_signals},
              "quality": {"processing_status": "complete", "source_coverage": _coverage(quality.get("source_coverage")),
                          "analysis_coverage": _label(quality.get("analysis_coverage"), ("all_retained_messages_declared", "partial")),
                          "quote_validation": _label(quality.get("quote_validation"), ("passed", "partial")),
                          "validated_evidence_count": _count(quality.get("validated_evidence_count")),
                          "rejected_evidence_count": len(_list(quality.get("rejected_evidence"))),
                          "downgraded_claim_count": len(_list(quality.get("downgraded_claims"))),
                          "excluded_message_count": excluded_count,
                          "retained_message_count": retained_count,
                          "inspected_message_count": retained_count if quality.get("analysis_coverage") == "all_retained_messages_declared" else None,
                          "tool_event_count": _count(tool_coverage.get("total_events")),
                          "inspected_tool_event_count": _count(tool_coverage.get("selected_events")),
                          "omitted_tool_event_count": _count(tool_coverage.get("omitted_events")),
                          "attachment_reference_count": _count(quality.get("attachment_references")),
                          "input_truncated": quality.get("input_truncated") is True,
                          "tool_coverage": tool_status,
                          "warning_codes": sorted(warnings)},
              "provenance": {"skill_version": SKILL_VERSION, "pipeline_version": PIPELINE_VERSION, "submission_contract": SCHEMA,
                             "evaluator": evaluator,
                             "evaluation_usage": evaluation_usage, "model_requests": len(calls)},
              "human_feedback": deepcopy(feedback)}
    return validate_submission(result)


def attach_feedback(record, feedback):
    validate_submission(record)
    feedback = validate_feedback(feedback)
    result = deepcopy(record)
    result["human_feedback"] = deepcopy(feedback)
    result["revision"] += 1
    return validate_submission(result)
