"""Re-extract saved session messages without claiming a fresh source-log capture.

Glossary: a snapshot is a saved summary; a revision replaces its interpretation,
not its usage ledger. The input snapshot stays in its original directory.
"""
import copy
import hashlib

from fbn.session_analysis.capture.conversation import ConversationCapture, METHOD, compact_conversation
from fbn.session_analysis.summary.batch import SCHEMA, SCOPE
from fbn.session_analysis.summary.task import INTENTS, canonical, time_iso


def reextract_session(record):
    """Reclassify available saved text; unavailable original metadata stays unknown."""
    if record.get("schema") != SCHEMA or record.get("scope") != SCOPE:
        raise ValueError("Expected a whole-session summary with supported scope.")
    old = record.get("conversation", {})
    if not isinstance(old.get("messages"), list):
        raise ValueError("Expected a detailed saved conversation.")
    capture = ConversationCapture()
    for index, message in enumerate(old["messages"]):
        data = {"role": message["role"], "text": message["text"],
                "phase": "final_answer" if message["kind"] == "assistant_final" else "commentary",
                "_message_key": message["message_key"]}
        # An already extracted goal/question answer is still explicitly sourced.
        capture.message(data, message["turn"], message.get("timestamp"), index, "saved_summary_message")
        source = capture.messages[-1]
        source["attachments"] = copy.deepcopy(message.get("attachments", []))
        source["source_records"] = [{"representation": "saved_summary_message",
            "summary_id": record["summary_id"], "revision": record["revision"],
            "message_ref": message["ref"], "message_key": message["message_key"]}]
        if message.get("origin") in {"user_provided_goal", "question_answer"} and source["text"]:
            source["origin"] = message["origin"]
    # Frozen selected work turns and usage stay intact; this is message extraction,
    # not another pass over control-turn selection or unavailable source logs.
    capture.control_turns = set()
    conversation = capture.project(list(range(1, record["usage"]["turns"] + 1)))
    conversation["tool_events"] = copy.deepcopy(old.get("tool_events", []))
    conversation = compact_conversation(conversation)
    conversation["coverage"].update(status="partial", source_pending_line=old.get("coverage", {}).get("source_pending_line", False),
        prior_excluded_context_records=old.get("coverage", {}).get("excluded_context_records", 0))
    conversation["coverage"]["limitations"].append(
        "Re-extracted saved message text; missing original messages, source metadata and earlier removed text cannot be recovered.")
    result = copy.deepcopy(record)
    result["conversation"] = conversation
    result["revision"] += 1
    result["capture"]["reextraction"] = {"method": METHOD, "processed_at": time_iso(),
        "input_revision": record["revision"],
        "input_summary_sha256": hashlib.sha256(canonical(record).encode()).hexdigest(),
        "source": "saved_summary_messages", "original_source_refreshed": False,
        "source_metadata_coverage": "unavailable_in_legacy_saved_messages"}
    users = [m for m in conversation["messages"] if m["role"] == "user"]
    requests = [m for m in users if m["text"].strip()]
    finals = [m for m in conversation["messages"] if m["kind"] == "assistant_final"]
    result["nature"]["description"] = {
        "source": "recorded_messages", "scope": "session_may_contain_multiple_tasks", "independent_ai_assessment": False,
        "initial_request": requests[0]["text"] if requests else None,
        "subsequent_requests": [m["text"] for m in requests[1:]],
        "recorded_outputs": [m["text"] for m in finals],
        "request_refs": [m["ref"] for m in requests], "output_refs": [m["ref"] for m in finals]}
    # Preserve reviewed intent by stable message identity, never by shifting fN/mN.
    reviewed = {f.get("message_key"): f for f in record["nature"].get("followups", [])}
    followups = []
    for index, message in enumerate(users[1:], 1):
        prior = reviewed.get(message["message_key"], {})
        followups.append({"ref": "f%d" % index, "message_ref": message["ref"], "message_key": message["message_key"],
            "turn": message["turn"], "timestamp": message["timestamp"], "suggested_label": message["classification"]["label"],
            "confidence": None, "label_source": "rule_based_poc", "reviewed_label": prior.get("reviewed_label", "unknown"),
            "reviewed_source": prior.get("reviewed_source")})
    result["nature"]["followups"] = followups
    result["nature"]["suggested_interaction_lens"] = {label: sum(f["suggested_label"] == label for f in followups) for label in INTENTS}
    result["nature"]["interaction_lens"] = {label: sum(f["reviewed_label"] == label for f in followups) for label in INTENTS}
    result["usage"]["user_followups"] = len(followups)
    canonical(result)
    return result
