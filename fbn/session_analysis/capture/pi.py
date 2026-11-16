"""Read one pi session file in memory without modifying it.

pi stores a session as JSON lines: a ``session`` header followed by entries that
form a tree through ``id``/``parentId``. The last entry in the file is the
current position, so the analysed conversation is the path from that entry back
to the root. Abandoned branches, model-generated summaries and extension
messages are not part of the analysed dialogue.
"""
from collections import Counter
from datetime import datetime, timezone
import json
import re
import uuid

from .conversation import control_reply
from .sources import TOKEN_KEYS, opaque, stamp


class PiSessionError(ValueError):
    """A public error code; never source content or a path."""
    def __init__(self, code="malformed_source_records", status="failed"):
        super().__init__(code)
        self.code = code
        self.status = status


SUPPORTED_VERSIONS = (1, 2, 3)
# pi thinking levels; "off" is recorded as no reasoning.
EFFORTS = {"off": "none", "minimal": "minimal", "low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh"}
# A turn closes when the agent stops without requesting another tool call.
_CLOSING = {"stop": "completed", "length": "interrupted", "error": "interrupted", "aborted": "interrupted"}
_TOOL_NAMES = {"bash": "shell", "read": "read_file", "grep": "read_file", "find": "read_file", "ls": "read_file",
               "write": "write_file", "edit": "apply_patch"}
# pi expands /skill:name into this block; only the text after it was typed by the user.
_SKILL = re.compile(r'^<skill name="([^"]*)" location="[^"]*">\n[\s\S]*?\n</skill>(?:\n\n([\s\S]*))?$')
_FBN_SKILL = "fbn-session-analysis"


def _records(raw):
    if not raw:
        raise PiSessionError("invalid_source_header")
    if not raw.endswith(b"\n"):
        raise PiSessionError("incomplete_source_line", "deferred")
    records = []
    for line in raw.split(b"\n")[:-1]:
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except (ValueError, UnicodeError):
            raise PiSessionError("malformed_source_records" if records else "invalid_source_header") from None
        if not isinstance(value, dict):
            raise PiSessionError("malformed_source_records" if records else "invalid_source_header")
        records.append(value)
    if not records:
        raise PiSessionError("invalid_source_header")
    return records


def _header(record):
    identity = record.get("id")
    version = record.get("version", 1)
    if record.get("type") != "session" or not isinstance(identity, str) or not identity:
        raise PiSessionError("invalid_source_header")
    if type(version) is not int or version not in SUPPORTED_VERSIONS:
        raise PiSessionError("unsupported_source_version")
    return identity, version


def _entries(records, version, cutoff):
    """Validate entries, apply the cutoff and return them in file order."""
    entries, seen = [], set()
    previous = None
    for index, entry in enumerate(records):
        if entry.get("type") == "session" or not isinstance(entry.get("type"), str):
            raise PiSessionError()
        moment = stamp(entry.get("timestamp"))
        if moment is None:
            raise PiSessionError("cutoff_time_unavailable" if cutoff is not None else "malformed_source_records")
        if version == 1:
            # Version 1 files are linear; pi assigns the same parent chain when migrating them.
            identity, parent = "v1-%s" % index, previous
        else:
            identity, parent = entry.get("id"), entry.get("parentId")
            if not isinstance(identity, str) or not identity or not (parent is None or isinstance(parent, str)):
                raise PiSessionError()
        if identity in seen:
            raise PiSessionError()
        seen.add(identity)
        previous = identity
        if cutoff is not None and moment >= cutoff:
            continue
        entries.append({"id": identity, "parent": parent, "at": moment, "entry": entry})
    return entries


def _active_path(entries):
    """Walk from the last entry (pi's current position) back to the root."""
    if not entries:
        return [], False
    by_id = {row["id"]: row for row in entries}
    path, visited, row = [], set(), entries[-1]
    while row is not None:
        if row["id"] in visited:
            raise PiSessionError()
        visited.add(row["id"])
        path.append(row)
        parent = row["parent"]
        if parent is None:
            row = None
        elif parent in by_id:
            row = by_id[parent]
        else:
            raise PiSessionError()
    path.reverse()
    return path, len(path) != len(entries)


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _sum_recorded(values):
    recorded = [value for value in values if value is not None]
    return sum(recorded) if recorded else None


def _usage(message):
    """pi records uncached input, cache reads/writes and output (which includes reasoning)."""
    usage = message.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    raw_input, output, cache_read, cache_write = (_count(usage.get(key)) for key in ("input", "output", "cacheRead", "cacheWrite"))
    inputs = _sum_recorded((raw_input, cache_read, cache_write))
    # Reasoning output is included in output but not reported separately, so it stays unknown.
    resources = dict(zip(TOKEN_KEYS, (inputs, cache_read, output, None, _sum_recorded((inputs, output)))))
    return resources, None in (raw_input, output, cache_read, cache_write)


def _totals(rows):
    return {key: _sum_recorded(row[key] for row in rows) for key in TOKEN_KEYS}


def _resource_coverage(resources, partial):
    if all(resources[key] is None for key in TOKEN_KEYS if key != "reasoning_output_tokens"):
        return {"status": "unavailable"}
    return {"status": "partial_lower_bound" if partial else "recorded_turns"}


def _text(content):
    """Return (text, attachment count) for string or block content."""
    if isinstance(content, str):
        return content, 0
    if not isinstance(content, list):
        raise PiSessionError()
    texts, attachments = [], 0
    for block in content:
        if not isinstance(block, dict):
            raise PiSessionError()
        if block.get("type") == "text":
            if not isinstance(block.get("text"), str):
                raise PiSessionError()
            texts.append(block["text"])
        elif block.get("type") == "image":
            attachments += 1
    return "\n".join(texts), attachments


def _user_text(message):
    """Separate typed words from an expanded skill block, whose body is injected instructions."""
    text, attachments = _text(message.get("content"))
    match = _SKILL.match(text)
    if match:
        return match.group(2) or "", attachments, match.group(1)
    return text, attachments, None


def _assistant_parts(message):
    content = message.get("content")
    if not isinstance(content, list):
        raise PiSessionError()
    texts, tools = [], []
    for block in content:
        if not isinstance(block, dict):
            raise PiSessionError()
        kind = block.get("type")
        if kind == "text":
            if not isinstance(block.get("text"), str):
                raise PiSessionError()
            texts.append(block["text"])
        elif kind == "toolCall":
            name = block.get("name")
            if not isinstance(name, str):
                raise PiSessionError()
            tools.append(_TOOL_NAMES.get(name, "other"))
    return "\n".join(texts), tools


def _turns(path):
    """Group the active path into work turns: a user request through the agent's closing reply."""
    turns, current = [], None
    selected = {}
    effort = "unknown"
    for row in path:
        entry = row["entry"]
        kind = entry["type"]
        if kind == "model_change":
            provider, model = entry.get("provider"), entry.get("modelId")
            selected = {key: value for key, value in (("provider", provider), ("model", model))
                        if isinstance(value, str) and value}
            continue
        if kind == "thinking_level_change":
            effort = EFFORTS.get(entry.get("thinkingLevel"), "unknown")
            continue
        if kind != "message":
            # Compaction and branch summaries are model-generated; custom entries are extension data.
            continue
        message = entry.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("role"), str):
            raise PiSessionError()
        role = message["role"]
        if role == "user":
            # A message sent while the agent is still working steers the same turn.
            if current is None or current["status"] is not None:
                current = {"steps": [], "status": None, "start": row["at"], "end": row["at"],
                           "tools": [], "requests": [], "selected": dict(selected, effort=effort)}
                turns.append(current)
            current["steps"].append((row, message))
            current["end"] = max(current["end"], row["at"])
        elif role == "assistant":
            if current is None:
                current = {"steps": [], "status": None, "start": row["at"], "end": row["at"],
                           "tools": [], "requests": [], "selected": dict(selected, effort=effort)}
                turns.append(current)
            # An assistant reply after a closed turn (for example an automatic retry) continues that turn.
            configuration = {"effort": effort, "permission": {}}
            for key, value in (("provider", message.get("provider")), ("model", message.get("model"))):
                value = value if isinstance(value, str) and value else selected.get(key)
                if value:
                    configuration[key] = value
            current["requests"].append((configuration, _usage(message)))
            current["steps"].append((row, message))
            current["status"] = _CLOSING.get(message.get("stopReason"))
            current["end"] = max(current["end"], row["at"])
        elif role in {"toolResult", "bashExecution"}:
            if current is not None:
                current["end"] = max(current["end"], row["at"])
                if role == "bashExecution":
                    current["tools"].append("shell")
        # Extension messages and summaries are injected context, not dialogue.
    return turns


def _first_user_text(turn):
    for _, message in turn["steps"]:
        if message["role"] == "user":
            return _user_text(message)
    return "", 0, None


def _eligible(turns, is_invocation):
    """Exclude turns that ran FBN itself and the short replies that controlled it."""
    eligible, controlling = [], False
    for turn in turns:
        text, _, skill = _first_user_text(turn)
        invocation = skill == _FBN_SKILL or bool(is_invocation and text and is_invocation(text))
        if invocation or (controlling and text and control_reply(text, "human")):
            controlling = True
            continue
        controlling = False
        eligible.append(turn)
    return eligible


def _iso(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="milliseconds")


def read_session(raw, physical_fingerprint, *, cutoff=None, is_invocation=None):
    """Return an in-memory whole-session summary of the completed active branch.

    ``cutoff`` is a POSIX timestamp. Entries at or after it are ignored, and an
    unfinished final turn is excluded instead of deferring the run.
    """
    records = _records(raw)
    identity, version = _header(records[0])
    if any(record.get("type") == "session" for record in records[1:]):
        raise PiSessionError("ambiguous_source_identity")
    path, branched = _active_path(_entries(records[1:], version, cutoff))
    turns = _turns(path)
    if turns and turns[-1]["status"] is None:
        if cutoff is None:
            raise PiSessionError("unfinished_work", "deferred")
        turns.pop()
    turns = _eligible(turns, is_invocation)
    if not turns:
        raise PiSessionError("no_eligible_work", "deferred")

    summary_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "fbn-session-summary:pi:" + identity))
    dialogue, tool_events, segments, requests = [], [], [], []
    statuses, tools = Counter(), Counter()
    human_messages, partial_usage = 0, False
    for number, turn in enumerate(turns, 1):
        statuses[turn["status"]] += 1
        for row, message in turn["steps"]:
            if message["role"] == "user":
                body, attachments, _ = _user_text(message)
                if not (body.strip() or attachments):
                    continue
                kind = "followup" if human_messages else "task_request"
                human_messages += 1
                role = "user"
            else:
                body, names = _assistant_parts(message)
                for name in names:
                    tool_events.append({"turn": number, "name": name})
                    tools[name] += 1
                if not body.strip():
                    continue
                attachments = 0
                kind = "assistant_update" if message.get("stopReason") == "toolUse" else "assistant_final"
                role = "assistant"
            dialogue.append({"ref": "m" + str(len(dialogue) + 1), "turn": number,
                             "message_key": opaque(summary_id, row["id"]),
                             "timestamp": _iso(row["at"]), "role": role, "kind": kind,
                             "origin": "human" if role == "user" else "assistant",
                             "text": body, "attachments": [{} for _ in range(attachments)]})
        for name in turn["tools"]:
            tool_events.append({"turn": number, "name": name})
            tools[name] += 1
        turn_requests = turn["requests"] or [(dict(turn["selected"], permission={}), _usage({}))]
        for index, (configuration, (usage, request_partial)) in enumerate(turn_requests):
            requests.append(usage)
            partial_usage |= request_partial
            if not segments or segments[-1]["configuration"] != configuration:
                segments.append({"configuration": configuration, "turns": 0, "status_counts": Counter(),
                                 "_usage": [], "_partial_usage": False})
            segment = segments[-1]
            segment["_usage"].append(usage)
            segment["_partial_usage"] |= request_partial
            # One closing reply defines a work turn, even if several models answered during it.
            if index == 0:
                segment["turns"] += 1
                segment["status_counts"][turn["status"]] += 1

    for segment in segments:
        segment["resources"] = _totals(segment.pop("_usage"))
        segment["resource_coverage"] = _resource_coverage(segment["resources"], segment.pop("_partial_usage"))
        segment["status_counts"] = dict(segment["status_counts"])
    resources = _totals(requests)
    labels = list(dict.fromkeys((segment["configuration"].get("model", "unknown"), segment["configuration"]["effort"])
                                for segment in segments))
    start, end = min(turn["start"] for turn in turns), max(turn["end"] for turn in turns)
    return {
        "schema": "fbn-session-summary-1",
        "scope": {"type": "session"},
        "summary_id": summary_id,
        "revision": 1,
        "capture": {"state": "final", "source": "pi_session", "source_sha256": physical_fingerprint,
                    "abandoned_branches": branched},
        "session": {"started_at": _iso(start), "ended_at": _iso(end), "elapsed_minutes": (end - start) / 60,
                    "final_status": turns[-1]["status"], "interval_complete": True, "status_counts": dict(statuses)},
        "conversation": {"mode": "detailed", "messages": dialogue, "tool_events": tool_events,
                         "coverage": {"status": "partial"}},
        "configuration": {"harness": {"name": "pi"}, "segments": segments,
                          "configurations": [" · ".join(label) for label in labels]},
        "usage": {"turns": len(turns), "user_followups": max(0, human_messages - 1),
                  "tool_calls": sum(tools.values()), "tool_names": dict(tools),
                  "resources": resources, "resource_coverage": _resource_coverage(resources, partial_usage)},
    }
