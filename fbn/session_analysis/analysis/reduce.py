"""Exact source validation and conservative, deterministic outcome reduction."""
from copy import deepcopy
from collections import Counter
from datetime import datetime
import re

from fbn.session_analysis.analysis.contracts import ASSESSMENT_SCHEMA, EVIDENCE_SCHEMA, ContractError, unknown_claim, validate
from fbn.session_analysis.analysis.configuration_activity import extract_work_turn_activity, positive_integer
from fbn.session_analysis.analysis.storage import now

VERSION = "reducer-4"
WEAK_ONLY = re.compile(r"^(?:yes|ok|okay|thanks|thankyou|goahead|pleasegoahead|continue|proceed|sure|好的|好|谢谢|继续|可以|行)$", re.I)


def weak_only(text):
    return bool(WEAK_ONLY.fullmatch(re.sub(r"[\s\W_]+", "", text, flags=re.UNICODE)))


def declared_coverage(refs, required, field, optional=()):
    """Require real message coverage while distinguishing harmless known tool refs."""
    counts = Counter(refs)
    required, optional = set(required), set(optional)
    missing = sorted(required - set(counts))
    unknown = sorted(set(counts) - required - optional)
    duplicates = sorted(ref for ref, count in counts.items() if count > 1)
    if missing or unknown or duplicates:
        raise ContractError(
            "%s coverage mismatch: missing=%s; unknown=%s; duplicate=%s. "
            "Return every required message reference exactly once; do not invent references."
            % (field, missing, unknown, duplicates))
    return sorted(set(counts) & optional)


def evidence_entries(normalized, entries, existing=None):
    found, rejected = dict(existing or {}), []
    for entry in entries:
        ref = entry["source_ref"]
        source = normalized["sources"].get(ref)
        quote = entry["quote"]
        if not source or not entry["id"] or not quote.strip():
            rejected.append({"id": entry["id"], "reason": "missing_source_or_quote"})
            continue
        start, cursor = -1, 0
        for _ in range(entry["occurrence"] + 1):
            start = source["text"].find(quote, cursor)
            if start < 0:
                break
            cursor = start + len(quote)
        if start < 0:
            rejected.append({"id": entry["id"], "reason": "quote_not_verbatim"})
            continue
        speaker = entry["speaker_context"]
        if speaker == "own_user_statement" and source["role"] != "user" or speaker == "tool_output" and source["role"] != "tool":
            rejected.append({"id": entry["id"], "reason": "speaker_mismatch"})
            continue
        value = dict(entry, message_key=source["message_key"], message_ref=source["message_ref"],
                     field_pointer=source["field_pointer"], role=source["role"],
                     start=source["base_offset"] + start, end=source["base_offset"] + start + len(quote),
                     timestamp=source["timestamp"], offset_unit="unicode_code_point", verbatim_validated=True)
        if entry["id"] in found and found[entry["id"]] != value:
            rejected.append({"id": entry["id"], "reason": "conflicting_evidence_id"})
            continue
        found[entry["id"]] = value
    return found, rejected


def validate_events(normalized, entries, evidence):
    sources = normalized["sources"]
    positions = {m["ref"]: i for i, m in enumerate(normalized["packet"]["messages"])}
    result, seen_messages, warnings = [], set(), []
    for raw in entries:
        event = deepcopy(raw)
        ref = event["message_ref"]
        if ref not in positions or ref not in sources or sources[ref]["role"] != "user" or ref in seen_messages:
            raise ContractError("Duplicate or invalid event message reference")
        if any(e["id"] == event["id"] for e in result):
            raise ContractError("Duplicate event identity")
        seen_messages.add(ref)
        valid_ids = [q for q in event["evidence_ids"] if q in evidence and evidence[q]["source_ref"] == ref
                     and evidence[q]["speaker_context"] == "own_user_statement"]
        targets_valid = all(t in positions and t in sources and sources[t]["role"] == "assistant"
                            and positions[t] < positions[ref]
                            for t in event["target_output_refs"])
        if not valid_ids or not targets_valid or not event["intents"]:
            event.update(event_types=[], intents=["unknown"], target_output_refs=[])
            warnings.append({"message_ref": ref, "reason": "unsupported_event"})
        if weak_only(sources[ref]["text"]):
            event["event_types"] = [t for t in event["event_types"] if t not in {
                "acceptance", "partial_acceptance", "rejection", "positive_experience", "negative_experience", "success_report"}]
        event["evidence_ids"] = valid_ids
        event.update(message_key=sources[ref]["message_key"], timestamp=sources[ref]["timestamp"])
        result.append(event)
    # Missing coverage is explicit uncertainty, never an invented zero-correction observation.
    users = [m["ref"] for m in normalized["packet"]["messages"] if m["role"] == "user"]
    for ref in users[1:]:
        if ref not in seen_messages:
            result.append({"id": "unresolved-" + ref, "message_ref": ref,
                           "message_key": sources[ref]["message_key"], "timestamp": sources[ref]["timestamp"],
                           "evidence_ids": [], "target_output_refs": [], "event_types": [],
                           "intents": ["unknown"], "target_scope": "unclear", "supersedes": []})
    result.sort(key=lambda e: positions[e["message_ref"]])
    prior = set()
    for event in result:
        if not set(event["supersedes"]) <= prior:
            raise ContractError("Superseded events must exist earlier in the chronology")
        prior.add(event["id"])
    return result, warnings


def validate_extraction(normalized, draft):
    validate(draft, EVIDENCE_SCHEMA)
    expected = [m["ref"] for m in normalized["packet"]["messages"] if m["role"] == "user"]
    declared_coverage(draft["inspected_user_refs"], expected, "Evidence inspected_user_refs")
    if not set(draft["unresolved_user_refs"]) <= set(expected):
        raise ContractError("Unknown unresolved user reference")
    evidence, rejected = evidence_entries(normalized, draft["evidence"])
    events, warnings = validate_events(normalized, draft["events"], evidence)
    return {"evidence": list(evidence.values()), "events": events,
            "inspected_user_refs": expected, "unresolved_user_refs": draft["unresolved_user_refs"],
            "rejected_evidence": rejected, "warnings": warnings}


def _has_current_check(cited, outputs, sources):
    """A tool check can support a result from its own turn or an earlier turn."""
    turns = [sources.get(ref, {}).get("turn") for ref in outputs]
    if not turns or not all(positive_integer(turn) for turn in turns):
        return False
    latest_turn = max(turns)
    for item in cited:
        if item["speaker_context"] == "tool_output":
            turn = sources[item["source_ref"]].get("turn")
            if positive_integer(turn) and turn >= latest_turn:
                return True
    return False


def reduce_assessment(normalized, extracted, draft, calls):
    validate(draft, ASSESSMENT_SCHEMA)
    messages, sources = normalized["packet"]["messages"], normalized["sources"]
    positions = {m["ref"]: i for i, m in enumerate(messages)}
    tool_refs = {ref for ref, source in sources.items() if source.get("source_kind") == "tool"}
    inspected_tools = declared_coverage(draft["inspected_message_refs"], positions,
                                       "Assessment inspected_message_refs", tool_refs)
    evidence, rejected = evidence_entries(normalized, draft["additional_evidence"],
                                           {e["id"]: e for e in extracted["evidence"]})
    # Updates are replacements, joined by source message, never additive correction events.
    event_map = {e["message_ref"]: e for e in extracted["events"]}
    for event in draft["event_updates"]:
        event_map[event["message_ref"]] = event
    events, warnings = validate_events(normalized, list(event_map.values()), evidence)
    if inspected_tools:
        warnings.append({"reason": "known_tool_refs_in_message_coverage", "source_refs": inspected_tools})
    classification = deepcopy(draft["classification"])
    classification["evidence_ids"] = [q for q in classification["evidence_ids"] if q in evidence]
    if not classification["evidence_ids"]:
        classification.update(primary_category="unknown", difficulty="unknown")
    classification.update(basis="contextual_inference", reviewed=False)
    latest = draft["latest_substantive_output_refs"]
    if any(ref not in positions or sources[ref]["role"] != "assistant" for ref in latest):
        raise ContractError("Invalid substantive output reference")
    current = [e for e in events if e["target_scope"] == "current_session" and e["evidence_ids"]]
    # Validation allows one event per user message. Requests and intent-only
    # events can explain the objective without being reactions to a result.
    reactions = {q: e for e in current if e["event_types"] for q in e["evidence_ids"]}
    required_types = {"accepted": {"acceptance"}, "partially_accepted": {"partial_acceptance"},
                      "rejected": {"rejection"}, "positive": {"positive_experience"},
                      "negative": {"negative_experience"}, "mixed": {"positive_experience", "negative_experience"},
                      "succeeded": {"success_report"}, "partially_succeeded": {"success_report", "failure_report"},
                      "failed": {"failure_report"}}
    assessments, downgraded = {}, []
    for name, raw in draft["assessment"].items():
        claim, reasons = deepcopy(raw), []
        valid_ids = [q for q in claim["evidence_ids"] if q in evidence]
        if claim["label"] == "unknown":
            claim.update(basis="none", confidence="unknown", evidence_ids=valid_ids,
                         unknown_reasons=claim["unknown_reasons"] or ["insufficient_evidence"])
            assessments[name] = claim
            continue
        if not valid_ids or len(valid_ids) != len(claim["evidence_ids"]):
            reasons.append("unsupported_or_invalid_evidence")
        if claim["basis"] == "none":
            reasons.append("missing_basis")
        if claim["scope"] in {"prior_or_external", "unclear"}:
            reasons.append("ambiguous_or_external_scope")
        if classification["multiple_objectives"] is not False and claim["scope"] != "whole_session":
            reasons.append("multiple_objectives_unresolved")
        if any(t not in sources or sources[t]["role"] != "assistant" for t in claim["target_output_refs"]):
            reasons.append("invalid_target")
        feedback = [reactions[q] for q in valid_ids if q in reactions]
        if claim["basis"] == "explicit_user_statement":
            feedback = [e for e in feedback if required_types[claim["label"]].intersection(e["event_types"])]
            if not feedback:
                reasons.append("no_matching_current_user_statement")
            matched = {t for e in feedback for t in e["event_types"]}
            if claim["label"] == "mixed" and not required_types["mixed"] <= matched:
                reasons.append("no_explicit_mixed_appraisal")
        if name in {"acceptance", "task_success"}:
            if claim["applies_to_latest_scope"] is not True:
                reasons.append("latest_result_unreviewed")
            feedback_positions = [positions[e["message_ref"]] for e in feedback]
            if feedback_positions and latest and max(positions[t] for t in latest) > max(feedback_positions):
                reasons.append("substantive_result_after_feedback")
        if claim["basis"] == "contextual_inference" and name in {"acceptance", "satisfaction"}:
            if not feedback:
                reasons.append("no_relevant_current_user_reaction")
        if name == "task_success" and claim["basis"] in {"contextual_inference", "recorded_check"}:
            # A request describes the goal. Naming an output does not cite its result.
            targets = claim["target_output_refs"]
            outputs = set(latest or targets)
            if targets:
                outputs.intersection_update(targets)
            cited = [evidence[q] for q in valid_ids]
            result_cited = any(e["source_ref"] in outputs and e["speaker_context"] == "assistant_claim"
                               for e in cited)
            check_cited = _has_current_check(cited, outputs, sources)
            report_cited = any(required_types[claim["label"]].intersection(e["event_types"])
                               and (not e["target_output_refs"] or outputs.intersection(e["target_output_refs"]))
                               for e in feedback)
            if targets and not outputs:
                reasons.append("latest_result_unreviewed")
            elif claim["basis"] == "recorded_check" and not check_cited:
                reasons.append("no_recorded_check_evidence")
            elif not (result_cited or check_cited or report_cited):
                reasons.append("no_success_evidence")
        elif claim["basis"] == "recorded_check":
            reasons.append("no_recorded_check_evidence")
        if name == "satisfaction" and claim["basis"] == "recorded_check":
            reasons.append("checks_do_not_establish_satisfaction")
        if reasons:
            downgraded.append({"dimension": name, "proposed_label": claim["label"], "reasons": reasons})
            assessments[name] = unknown_claim(reasons[0], valid_ids)
            assessments[name]["unknown_reasons"] = sorted(set(reasons))
        else:
            claim["unknown_reasons"] = []
            assessments[name] = claim
    users = [m["ref"] for m in messages if m["role"] == "user"]
    followups = [e for e in events if e["message_ref"] in users[1:]]
    unresolved = set(extracted["unresolved_user_refs"]) - {e["message_ref"] for e in draft["event_updates"]}
    unknown = sum("unknown" in e["intents"] or not e["evidence_ids"] or e["target_scope"] == "unclear"
                  or e["message_ref"] in unresolved for e in followups)
    corrective = [e for e in current if "correction" in e["intents"] and e["message_ref"] in users[1:]]
    iterations = [e for e in current if "iteration_request" in e["event_types"] and "topic_change" not in e["intents"]]
    iteration_state = "unknown"
    if iterations:
        last = iterations[-1]
        closing = [e for e in current if positions[e["message_ref"]] > positions[last["message_ref"]]
                   and {"acceptance", "withdrawal"}.intersection(e["event_types"])]
        accepted = assessments["acceptance"]
        if closing and (accepted["label"] == "accepted" or "withdrawal" in closing[-1]["event_types"]):
            iteration_state = "closed_by_user"
        elif any(m["role"] == "assistant" and positions[m["ref"]] > positions[last["message_ref"]] for m in messages):
            iteration_state = "response_recorded_unconfirmed"
        else:
            iteration_state = "open_request"
    ever_requested = True if iterations else None if unknown else False
    acceptance = assessments["acceptance"]
    explicit = acceptance["label"] == "accepted" and acceptance["basis"] == "explicit_user_statement"
    accepted_at = max((evidence[q]["timestamp"] for q in acceptance["evidence_ids"]
                       if q in evidence and evidence[q]["role"] == "user" and evidence[q]["timestamp"]), default=None) if explicit else None
    elapsed = None
    if accepted_at and classification["multiple_objectives"] is False:
        try:
            elapsed = (datetime.fromisoformat(accepted_at.replace("Z", "+00:00")) -
                       datetime.fromisoformat(normalized["summary"]["session"]["started_at"].replace("Z", "+00:00"))).total_seconds() / 60
            if elapsed < 0:
                elapsed = None
        except (ValueError, TypeError, KeyError):
            pass
    data = normalized["summary"]
    after_corrections = None
    if explicit:
        accepted_position = max(positions[evidence[q]["source_ref"]] for q in acceptance["evidence_ids"] if evidence[q]["role"] == "user")
        after_corrections = any(positions[e["message_ref"]] < accepted_position for e in corrective)
    all_rejected = extracted["rejected_evidence"] + rejected
    result = {
        "schema": "fbn-session-analytics-1", "data_origin": normalized["data_origin"], "generated_at": now(),
        "source": {"summary_id": data["summary_id"], "revision": data["revision"],
                   "file_sha256": normalized["file_sha256"], "path": normalized["source_path"],
                   "source_schema": data["schema"], "extraction_method": data["conversation"].get("classification_method"),
                   "content_policy": data["conversation"].get("content_policy"),
                   "snapshot_end": data.get("session", {}).get("ended_at")},
        "scope": {"unit": "session", "session_proxy": True, "task_segmentation": "not_performed",
                  "multiple_objectives": classification["multiple_objectives"]},
        "classification": classification, "evidence": list(evidence.values()), "events": events,
        "assessment": dict(assessments, iteration={"ever_requested": ever_requested,
                            "kinds": sorted({i for e in iterations for i in e["intents"] if i in {"correction", "refinement", "new_requirement"}}),
                            "latest_state": iteration_state, "evidence_ids": sorted({q for e in iterations for q in e["evidence_ids"]})}),
        "scoped_model_assessment": draft["assessment"],
        "signals": {"correction_message_lower_bound": len(corrective), "unknown_intent_messages": unknown,
                    "substantive_followup_messages": len(users) - 1,
                    "correction_count_complete_for_retained_messages": unknown == 0 and not normalized["excluded_messages"],
                    "acceptance_after_observed_corrections": after_corrections,
                    "explicit_acceptance_timestamp": accepted_at, "explicit_acceptance_delay_minutes": elapsed,
                    "negative_experience_detected": any("negative_experience" in e["event_types"] for e in current),
                    "success_report_events": sum("success_report" in e["event_types"] for e in current),
                    "failure_report_events": sum("failure_report" in e["event_types"] for e in current)},
        "configuration": deepcopy(data.get("configuration", {})), "resources": deepcopy(data.get("usage", {})),
        "work_turn_activity": extract_work_turn_activity(data),
        "session_interval": deepcopy(data.get("session", {})),
        "quality": {"processing_status": "complete", "source_coverage": normalized["packet"]["source_coverage"],
                    "analysis_coverage": "all_retained_messages_declared", "quote_validation": "passed" if not all_rejected else "partial",
                    "validated_evidence_count": len(evidence), "rejected_evidence": all_rejected,
                    "downgraded_claims": downgraded, "warnings": extracted["warnings"] + warnings,
                    "tool_coverage": normalized["packet"]["tool_coverage"], "input_truncated": False,
                    "excluded_messages": normalized["excluded_messages"],
                    "attachment_references": sum(m["attachment_count"] for m in messages),
                    "limitations": ["Unreviewed LLM interpretation of partial retained history.",
                                    "Declared inspection is not a measurement of semantic accuracy.",
                                    "Selected tool excerpts are bounded evidence; attachment contents are not inspected."]},
        "provenance": {"method": "llm_inference", "reviewed": False, "pipeline_version": "0.1.0",
                       "reducer_version": VERSION, "normalization_version": normalized["normalization_version"],
                       "input_packet_sha256": normalized["packet_sha256"], "model_calls": calls},
        "dashboard_eligibility": {"view": "automatic_session_analytics", "session_row": True,
                                  "configuration_cohort": "single_reported_configuration" if len(data.get("configuration", {}).get("configurations", [])) == 1 else "mixed_or_unknown_configuration",
                                  "confirmed_low_manual_repair": False, "community_rating": False},
    }
    return result
