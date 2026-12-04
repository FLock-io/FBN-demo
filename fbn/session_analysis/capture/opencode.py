"""Read a native OpenCode V2 export without accessing its session store."""
from collections import Counter
from datetime import datetime, timezone
from pathlib import PurePosixPath
import re
import shlex
import uuid

from .sources import TOKEN_KEYS, opaque


class OpenCodeExportError(ValueError):
    def __init__(self, code="invalid_opencode_export", status="failed"):
        super().__init__(code)
        self.code = code
        self.status = status


_OUTCOMES = {"succeeded": "completed", "failed": "interrupted", "interrupted": "interrupted"}
_STEPS = {"user", "assistant", "shell", "compaction", "synthetic"}
_TOOL_NAMES = {"bash": "shell", "read": "read_file", "write": "write_file", "edit": "apply_patch",
               "apply_patch": "apply_patch", "websearch": "search", "webfetch": "web"}
_FBN_TOOL = re.compile(r"^fbn(?:[._-][A-Za-z0-9_-]+)*[._]summarize_current_session$")
_FBN_SKILL_ID = "fbn-session-analysis-opencode"
_DIRECT_SKILL = re.compile(
    r"^(?:(?:please|can you|could you)\s+)?(?:(?:use|run|invoke|call)\s+(?:the\s+)?)?"
    r"[@$]?fbn[-_. ]session[-_. ]analysis(?:[-_. ]opencode)?(?:\s+skill)?(?:\s|[.!?]|$)", re.I)
_SUMMARY_REQUEST = re.compile(
    r"(?:(?:please|can you|could you)\s+)?(?:use\s+FBN\s+to\s+)?"
    r"(?:summari[sz]e|analy[sz]e)\s+(?:this|the current)\s+"
    r"(?:chat|conversation|session)(?:\s+(?:with|using)\s+FBN)?[.!?]?", re.I)
_SAVE_REQUEST = re.compile(
    r"(?:--(?:no-save-submission|preview|output-directory|session-name)(?:\s|$)"
    r"|no-save(?:\s|$)|preview(?:\s+only)?[.!?]?$|/)", re.I)


def _invokes_fbn_helper(command):
    """Identify executable helper commands, rather than echoed examples."""
    if not isinstance(command, str) or len(command) > 65536:
        return False
    # Preserve quoting when finding command boundaries. A quoted semicolon is
    # an argument to echo/printf, not permission to execute the following text.
    segments, current, quote, escaped, comment = [], [], None, False, False
    for char in command:
        if comment:
            if char == "\n":
                comment = False
                segments.append("".join(current))
                current = []
        elif escaped:
            current.append(char)
            escaped = False
        elif char == "\\" and quote != "'":
            current.append(char)
            escaped = True
        elif quote:
            current.append(char)
            if char == quote:
                quote = None
        elif char in "'\"":
            quote = char
            current.append(char)
        elif char == "#" and (not current or current[-1].isspace()):
            comment = True
        elif char in ";&|\n":
            segments.append("".join(current))
            current = []
        else:
            current.append(char)
    if quote or escaped:
        return False
    segments.append("".join(current))
    for raw_segment in segments:
        try:
            segment = shlex.split(raw_segment)
        except ValueError:
            return False
        while segment and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", segment[0], re.S):
            segment = segment[1:]
        if segment and segment[0] == "env":
            segment = segment[1:]
            while segment and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", segment[0], re.S):
                segment = segment[1:]
        if not segment:
            continue
        executable = PurePosixPath(segment[0].replace("\\", "/")).name
        if executable == "fbn_opencode_session.py":
            return True
        if not re.fullmatch(r"python(?:3(?:\.[0-9]+)?)?", executable):
            continue
        index = 1
        while index < len(segment) and re.fullmatch(r"-[BuIEsS]+", segment[index]):
            index += 1
        if segment[index:index + 2] == ["-m", "fbn.session_analysis.opencode_skill"]:
            return True
        if index < len(segment) and PurePosixPath(segment[index].replace("\\", "/")).name == "fbn_opencode_session.py":
            return True
    return False


def _requests_fbn_analysis(message):
    if message.get("type") != "user" or not isinstance(message.get("text"), str):
        return False
    text = message["text"].strip()
    if _SUMMARY_REQUEST.fullmatch(text):
        return True
    direct = _DIRECT_SKILL.match(text)
    if direct is None:
        return False
    remainder = text[direct.end():].strip()
    if not remainder or _SAVE_REQUEST.match(remainder):
        return True
    # Naming the skill while asking to debug or install it is still work.
    if remainder.lower().startswith("to "):
        remainder = remainder[3:].strip()
    return _SUMMARY_REQUEST.fullmatch(remainder) is not None


def _is_fbn_control_part(part, *, local_requested):
    if not isinstance(part, dict) or part.get("type") != "tool":
        return False
    name = part.get("name")
    if not isinstance(name, str):
        return False
    if _FBN_TOOL.fullmatch(name):
        return True
    if not local_requested:
        return False
    state = part.get("state")
    tool_input = state.get("input") if isinstance(state, dict) else None
    if not isinstance(tool_input, dict):
        return False
    if name == "skill":
        return tool_input.get("id") == _FBN_SKILL_ID or tool_input.get("name") == _FBN_SKILL_ID
    if name in {"shell", "bash"}:
        return _invokes_fbn_helper(tool_input.get("command"))
    return False


def _object(value):
    if not isinstance(value, dict):
        raise OpenCodeExportError()
    return value


def _timestamp(record):
    value = _object(record.get("time")).get("created")
    # V2 timestamps are UTC epoch milliseconds. Keep the valid range representable.
    if type(value) is not int or not 0 <= value < 253402300800000:
        raise OpenCodeExportError()
    return value


def _iso(milliseconds):
    return datetime.fromtimestamp(milliseconds / 1000, timezone.utc).isoformat(timespec="milliseconds")


def _identifier(value, prefix):
    if not isinstance(value, str) or not value.startswith(prefix) or len(value) <= len(prefix):
        raise OpenCodeExportError()
    return value


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _sum_recorded(values):
    recorded = [value for value in values if value is not None]
    return sum(recorded) if recorded else None


def _usage(message):
    tokens = message.get("tokens")
    tokens = tokens if isinstance(tokens, dict) else {}
    cache = tokens.get("cache")
    cache = cache if isinstance(cache, dict) else {}
    raw_input, raw_output, reasoning = (_count(tokens.get(key)) for key in ("input", "output", "reasoning"))
    cache_read, cache_write = (_count(cache.get(key)) for key in ("read", "write"))
    inputs = _sum_recorded((raw_input, cache_read, cache_write))
    outputs = _sum_recorded((raw_output, reasoning))
    resources = dict(zip(TOKEN_KEYS, (inputs, cache_read, outputs, reasoning, _sum_recorded((inputs, outputs)))))
    partial = None in (raw_input, raw_output, reasoning, cache_read, cache_write)
    return resources, partial


def _totals(resources):
    return {key: _sum_recorded(row[key] for row in resources) for key in TOKEN_KEYS}


def _resource_coverage(resources, partial):
    if all(value is None for value in resources.values()):
        return {"status": "unavailable"}
    return {"status": "partial_lower_bound" if partial else "recorded_turns"}


def _configuration(message):
    model = message.get("model")
    model = model if isinstance(model, dict) else {}
    fields = {"model": model.get("id"), "provider": model.get("providerID"),
              "variant": model.get("variant")}
    return {"effort": "unknown", "permission": {},
            **{key: value for key, value in fields.items() if isinstance(value, str) and value}}


def _turns(messages, completed_before=None):
    if not isinstance(messages, list):
        raise OpenCodeExportError()
    turns, pending, ids = [], [], set()
    for value in messages:
        message = _object(value)
        identity = _identifier(message.get("id"), "msg_")
        kind = message.get("type")
        if identity in ids or not isinstance(kind, str):
            raise OpenCodeExportError()
        ids.add(identity)
        if kind == "idle":
            end = _timestamp(message)
            if completed_before is not None and end >= completed_before:
                break
            outcome = message.get("outcome")
            if not isinstance(outcome, str) or outcome not in _OUTCOMES:
                raise OpenCodeExportError()
            if pending:
                # A native FBN tool is an explicit control call. Local skills
                # also need invocation intent: loading or testing the helper
                # during installation/debugging remains original work.
                local_requested = any(_requests_fbn_analysis(row) for row in pending)
                fbn_control = any(
                    row.get("type") == "assistant" and isinstance(row.get("content"), list)
                    and any(_is_fbn_control_part(part, local_requested=local_requested) for part in row["content"])
                    for row in pending)
                if not fbn_control:
                    turns.append((pending, end, _OUTCOMES[outcome]))
                pending = []
        elif kind in _STEPS:
            pending.append(message)
    if pending and completed_before is None:
        raise OpenCodeExportError("unfinished_work", "deferred")
    if not turns:
        raise OpenCodeExportError("no_eligible_work", "deferred")
    return turns


def _message_parts(message):
    if message["type"] == "user":
        text = message.get("text")
        files = message.get("files", [])
        if not isinstance(text, str) or not isinstance(files, list):
            raise OpenCodeExportError()
        return text, len(files), []
    parts = message.get("content")
    if not isinstance(parts, list):
        raise OpenCodeExportError()
    texts, tools = [], []
    for value in parts:
        part = _object(value)
        if part.get("type") == "text":
            if not isinstance(part.get("text"), str):
                raise OpenCodeExportError()
            texts.append(part["text"])
        elif part.get("type") == "tool":
            name = part.get("name")
            if not isinstance(name, str):
                raise OpenCodeExportError()
            tools.append(_TOOL_NAMES.get(name, "other"))
    return "\n".join(texts), 0, tools


def read_export(document, physical_fingerprint, *, expected_session_id=None, completed_before=None):
    """Read a closed export or the completed prefix of a runtime-bound export."""
    payload = _object(document)
    if "data" in payload and "info" not in payload:
        payload = _object(payload["data"])
    info = _object(payload.get("info"))
    identity = _identifier(info.get("id"), "ses_")
    if expected_session_id is not None and identity != expected_session_id:
        raise OpenCodeExportError("opencode_session_mismatch")
    if completed_before is not None:
        if expected_session_id is None:
            raise OpenCodeExportError("opencode_session_context_required")
        if type(completed_before) is not int or not 0 < completed_before < 253402300800000:
            raise OpenCodeExportError("invalid_cutoff")
    turns = _turns(payload.get("messages"), completed_before)
    summary_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "fbn-session-summary:opencode:" + identity))
    dialogue, tool_events, segments, requests = [], [], [], []
    statuses, tools = Counter(), Counter()
    human_messages = 0
    partial_usage = False
    starts, ends = [], []
    for number, (steps, end, status) in enumerate(turns, 1):
        start = min(_timestamp(step) for step in steps)
        if any(_timestamp(step) > end for step in steps):
            raise OpenCodeExportError()
        starts.append(start)
        ends.append(end)
        statuses[status] += 1
        turn_requests = []
        for message in steps:
            kind = message["type"]
            if kind in {"compaction", "shell"}:
                partial_usage = True
            if kind == "shell":
                tool_events.append({"turn": number, "name": "shell"})
                tools["shell"] += 1
            if kind not in {"user", "assistant"}:
                continue
            body, attachments, names = _message_parts(message)
            for name in names:
                tool_events.append({"turn": number, "name": name})
                tools[name] += 1
            if body.strip() or (kind == "user" and attachments):
                role_kind = ("followup" if human_messages else "task_request") if kind == "user" else (
                    "assistant_update" if message.get("finish") == "tool-calls" else "assistant_final")
                dialogue.append({"ref": "m" + str(len(dialogue) + 1), "turn": number,
                                 "message_key": opaque(summary_id, message["id"]),
                                 "timestamp": _iso(_timestamp(message)), "role": kind,
                                 "kind": role_kind, "origin": "human" if kind == "user" else "assistant",
                                 "text": body, "attachments": [{} for _ in range(attachments)]})
                human_messages += kind == "user"
            if kind == "assistant":
                turn_requests.append((_configuration(message), _usage(message)))
        if not turn_requests:
            turn_requests.append((_configuration({}), _usage({})))
        for request_index, (config, (usage, request_partial)) in enumerate(turn_requests):
            requests.append(usage)
            partial_usage |= request_partial
            if not segments or segments[-1]["configuration"] != config:
                segments.append({"configuration": config, "turns": 0, "status_counts": Counter(),
                                 "_usage": [], "_partial_usage": False})
            segment = segments[-1]
            segment["_usage"].append(usage)
            segment["_partial_usage"] |= request_partial
            # An idle marker defines one work turn, even if several models ran during it.
            if request_index == 0:
                segment["turns"] += 1
                segment["status_counts"][status] += 1

    for segment in segments:
        segment["resources"] = _totals(segment.pop("_usage"))
        segment["resource_coverage"] = _resource_coverage(segment["resources"], segment.pop("_partial_usage"))
    resources = _totals(requests)
    labels = list(dict.fromkeys((s["configuration"].get("model", "unknown"), s["configuration"]["effort"])
                                for s in segments))
    capture = {"state": "final", "source": "opencode_export", "source_sha256": physical_fingerprint}
    if completed_before is not None:
        capture["cutoff_at"] = _iso(completed_before)
    return {
        "schema": "fbn-session-summary-1",
        "scope": {"type": "session"},
        "summary_id": summary_id,
        "revision": 1,
        "capture": capture,
        "session": {"started_at": _iso(min(starts)), "ended_at": _iso(max(ends)),
                    "elapsed_minutes": (max(ends) - min(starts)) / 60000,
                    "final_status": turns[-1][2], "interval_complete": True, "status_counts": dict(statuses)},
        "conversation": {"mode": "detailed", "messages": dialogue, "tool_events": tool_events,
                         "coverage": {"status": "partial"}},
        "configuration": {"harness": {"name": "opencode"}, "segments": segments,
                          "configurations": [" · ".join(label) for label in labels]},
        "usage": {"turns": len(turns), "user_followups": max(0, human_messages - 1),
                  "tool_calls": sum(tools.values()), "tool_names": dict(tools),
                  "resources": resources, "resource_coverage": _resource_coverage(resources, partial_usage)},
    }
