"""Read a versioned summary contract without importing its producer."""
from pathlib import Path
from hashlib import sha256
import json
import re

from fbn.session_analysis.analysis.storage import fingerprint

VERSION = "packet-1"
SECRET = re.compile(r"-----BEGIN .*PRIVATE KEY-----|\b(?:sk-|ghp_|github_pat_)[A-Za-z0-9_-]{20,}|\bAKIA[A-Z0-9]{16}\b")
CHECK = re.compile(r"\b(?:tests? (?:passed|failed)|passed|failures?[:=]|assertionerror|ran \d+ tests?|exit code|pytest|unittest)\b", re.I)


def string_leaves(value, parts=()):
    if isinstance(value, str):
        yield parts, value
    elif isinstance(value, dict):
        for key, child in value.items():
            if key not in {"arguments", "command", "cwd", "input", "code", "output_aliases"}:
                yield from string_leaves(child, parts + (key,))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from string_leaves(child, parts + (str(index),))


def normalize(path, max_chars=120000, tool_limit=12, tool_chars=2400):
    path = Path(path).resolve()
    raw = path.read_bytes()
    if len(raw) > 64 * 1024 * 1024:
        raise ValueError("Summary exceeds the explicit 64 MiB input limit")
    data = json.loads(raw)
    if data.get("schema") != "fbn-session-summary-1" or data.get("scope", {}).get("type") != "session":
        raise ValueError("Expected fbn-session-summary-1 with session scope")
    identity = data.get("summary_id")
    if not isinstance(identity, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", identity):
        raise ValueError("Invalid summary identity")
    if type(data.get("revision")) is not int or data["revision"] < 0:
        raise ValueError("Invalid revision")
    if data.get("capture", {}).get("state") != "final" or data["capture"].get("source_pending_line"):
        raise ValueError("Only stable finalized snapshots are eligible")
    conversation = data.get("conversation", {})
    if conversation.get("mode") != "detailed" or not isinstance(conversation.get("messages"), list):
        raise ValueError("Detailed retained messages are required")
    sources, messages, excluded = {}, [], 0
    stable_keys = set()
    for index, message in enumerate(conversation["messages"]):
        if not isinstance(message, dict):
            raise ValueError("Malformed message")
        if message.get("origin") in {"injected_context", "unknown"}:
            excluded += 1
            continue
        if message.get("role") not in {"user", "assistant"}:
            raise ValueError("Unsupported retained speaker")
        ref, key, text = message.get("ref"), message.get("message_key"), message.get("text")
        if not isinstance(text, str) or not ref or ref in sources or not key or key in stable_keys:
            raise ValueError("Invalid or duplicate retained message identity")
        stable_keys.add(key)
        if SECRET.search(text):
            raise ValueError("Credential-shaped text found; redact a separate input copy before model analysis")
        sources[ref] = {"text": text, "base_offset": 0, "field_pointer": "/conversation/messages/%s/text" % index,
                        "message_key": key, "message_ref": ref, "role": message["role"],
                        "timestamp": message.get("timestamp"), "turn": message.get("turn"), "source_kind": "message"}
        messages.append({"ref": ref, "role": message["role"], "kind": message.get("kind"),
                         "text": text, "attachment_count": len(message.get("attachments", []))})
    if not any(m["role"] == "user" and m["text"].strip() for m in messages):
        raise ValueError("No substantive user text is available")
    if sum(len(m["text"]) for m in messages) > max_chars:
        raise ValueError("Dialogue exceeds the explicit input bound; chunking is required, never silently truncated")
    candidates = []
    events = conversation.get("tool_events", [])
    for index, event in enumerate(events):
        for parts, text in string_leaves(event.get("detail", {})):
            score = len(CHECK.findall(text))
            if score and not SECRET.search(text):
                candidates.append((score, index, parts, text))
    selected, selected_events, seen_text = [], set(), set()
    for score, index, parts, text in sorted(candidates, key=lambda row: -row[0]):
        if text in seen_text:
            continue
        seen_text.add(text)
        if len(selected) >= tool_limit:
            break
        ref = "tool%s" % (len(selected) + 1)
        start = max(0, len(text) - tool_chars)
        excerpt = text[start:]
        pointer = "/conversation/tool_events/%s/detail/" % index + "/".join(str(p).replace("~", "~0").replace("/", "~1") for p in parts)
        sources[ref] = {"text": excerpt, "base_offset": start, "field_pointer": pointer,
                        "message_key": None, "message_ref": None, "role": "tool",
                        "timestamp": events[index].get("timestamp"), "turn": events[index].get("turn"),
                        "source_kind": "tool", "event_ref": events[index].get("ref")}
        selected.append({"ref": ref, "text": excerpt, "truncated": start > 0,
                         "turn": events[index].get("turn"), "exit_code": events[index].get("detail", {}).get("exit_code")})
        selected_events.add(index)
    packet = {"scope": "retained_session_snapshot", "messages": messages, "tool_excerpts": selected,
              "source_coverage": conversation.get("coverage", {}).get("status", "unknown"),
              "attachment_content_available": False,
              "tool_coverage": {"total_events": len(events), "selected_events": len(selected_events),
                                "omitted_events": len(events) - len(selected_events)}}
    return {"source_path": str(path), "file_sha256": sha256(raw).hexdigest(), "summary": data,
            "sources": sources, "packet": packet, "packet_sha256": fingerprint(packet),
            "excluded_messages": excluded, "normalization_version": VERSION,
            "data_origin": "fictional" if data.get("capture", {}).get("source") == "fictional_fixture" or data.get("provenance", {}).get("account") == "fictional_example_only" else "captured"}
