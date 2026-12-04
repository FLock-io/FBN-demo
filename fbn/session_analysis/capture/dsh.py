"""Capture the root conversation from a DeepSeek Harness V4 session log."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
import re
import uuid
from zipfile import BadZipFile, ZipFile
from zlib import error as CompressionError

from .sources import TOKEN_KEYS, opaque


class DshExportError(ValueError):
    def __init__(self, code="invalid_dsh_export", status="failed"):
        super().__init__(code)
        self.code = code
        self.status = status


_MAX_LOG_BYTES = 64 * 1024 * 1024
_MAX_TIME = 253402300800000
_MAX_COUNT = 10 ** 15
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_ROOT_LOG = re.compile(r"session(?:\.v[0-9]+)?\.jsonl")
_ROOT_V4 = "session.v4.jsonl"
_INTERRUPTED = {"aborted", "blocked", "error", "interrupted", "forked", "max-tokens"}
_TOOL_NAMES = {
    "bash": "shell", "shell": "shell", "read": "read_file", "write": "write_file", "edit": "apply_patch",
    "terminal_open": "shell", "terminal_send": "shell", "terminal_read": "shell",
    "terminal_signal": "shell", "terminal_close": "shell", "terminal_list": "shell",
    "str_replace_editor": "apply_patch", "apply_patch": "apply_patch", "read_image": "view_image",
    "glob": "search", "grep": "search", "web_search": "search", "web_fetch": "web",
    "browser": "browser",
}
_ATTEMPT_EVENTS = {"assistant/message", "assistant/attempt"}
_NESTED_TOOL_EVENTS = {"tool/ptc-dispatch-start", "tool/ptc-dispatch"}
_TOOL_EVENTS = _NESTED_TOOL_EVENTS | {"tool/call"}


def _object(value):
    if not isinstance(value, dict):
        raise DshExportError()
    return value


def _string(value):
    if not isinstance(value, str) or not value:
        raise DshExportError()
    return value


def _timestamp(value):
    if type(value) is not int or not 0 <= value < _MAX_TIME:
        raise DshExportError()
    return value


def _iso(milliseconds):
    return (_EPOCH + timedelta(milliseconds=milliseconds)).isoformat(timespec="milliseconds")


def _count(value):
    return value if type(value) is int and 0 <= value <= _MAX_COUNT else None


def _sum_recorded(values):
    recorded = [value for value in values if value is not None]
    return sum(recorded) if recorded else None


def _resource_block(usage, partial):
    totals = {key: _sum_recorded(row[key] for row in usage) for key in TOKEN_KEYS}
    coverage = "unavailable" if all(value is None for value in totals.values()) else (
        "partial_lower_bound" if partial else "recorded_turns")
    return totals, {"status": coverage}


def _usage(data):
    usage = data.get("usage")
    if usage is None:
        # The last usage chunk is the final sample for one attempt. Earlier
        # snapshots of the same attempt must never be added again.
        for record in reversed(data.get("stream", [])):
            if record.get("type") == "chunk":
                chunk = _object(record.get("chunk"))
                if chunk.get("type") == "usage":
                    usage = chunk.get("usage")
                    break
    usage = usage if isinstance(usage, dict) else {}
    uncached, cached, written, output, reasoning, exact = (
        _count(usage.get(key)) for key in
        ("inputTokens", "cacheReadTokens", "cacheWriteTokens", "outputTokens", "reasoningTokens", "totalTokens"))
    # DSH inputTokens is the uncached bucket. Output already includes reasoning.
    known_input = _sum_recorded((uncached, cached, written))
    lower_bound = _sum_recorded((known_input, output))
    complete_buckets = None not in (uncached, cached, written, output)
    if exact is not None and (lower_bound is not None and exact < lower_bound
                              or complete_buckets and exact != lower_bound):
        exact = None
    if exact is not None and output is not None:
        known_input = exact - output
    if reasoning is not None and output is not None and reasoning > output:
        reasoning = None
    values = dict(zip(TOKEN_KEYS, (known_input, cached, output, reasoning,
                                   exact if exact is not None else lower_bound)))
    return values, (exact is None and not complete_buckets) or any(value is None for value in values.values())


def _configuration(header, source=None):
    if source is None:
        source = header
    same_route = all(header.get(key) == source.get(key) for key in ("model", "provider"))
    effort = header.get("reasoningEffort")
    if effort == "off":
        effort = "none"
    return {"effort": effort if same_route and isinstance(effort, str) and effort else "unknown", "permission": {},
            **{key: source[key] for key in ("model", "provider") if isinstance(source.get(key), str) and source[key]}}


def _first_token_time(stream):
    """First actual token delta, following the DSH Trajectory timing definition."""
    for record in stream:
        kind = record.get("type")
        if kind == "chunk":
            chunk = _object(record.get("chunk"))
            if ((chunk.get("type") in ("text-delta", "reasoning-delta") and chunk.get("text"))
                or (chunk.get("type") == "tool-call-delta" and (chunk.get("argumentsDelta") or "name" in chunk))):
                return _timestamp(record.get("time"))
        elif kind in ("text-chunks", "reasoning-chunks", "tool-call-chunks"):
            fragments = record.get("args" if kind == "tool-call-chunks" else "texts")
            gaps = record.get("dt")
            if not isinstance(fragments, list) or not isinstance(gaps, list) or len(gaps) != len(fragments) - 1:
                raise DshExportError()
            time = _timestamp(record.get("time0"))
            for index, fragment in enumerate(fragments):
                if index:
                    if type(gaps[index - 1]) is not int:
                        raise DshExportError()
                    time = _timestamp(time + gaps[index - 1])
                if fragment or (kind == "tool-call-chunks" and "name" in record):
                    return time
    return None


def _read_rows(raw):
    if not isinstance(raw, bytes):
        raise DshExportError()
    if len(raw) > _MAX_LOG_BYTES:
        raise DshExportError("source_too_large", "deferred")
    try:
        with ZipFile(BytesIO(raw)) as archive:
            roots = [file for file in archive.infolist() if _ROOT_LOG.fullmatch(file.filename)]
            if len(roots) != 1:
                raise DshExportError()
            root = roots[0]
            if root.filename != _ROOT_V4:
                raise DshExportError("unsupported_dsh_export_version")
            if root.file_size > _MAX_LOG_BYTES:
                raise DshExportError("source_too_large", "deferred")
            with archive.open(root) as stream:
                header_line = stream.readline(_MAX_LOG_BYTES + 1)
                remaining = _MAX_LOG_BYTES - len(header_line)
                if remaining < 0:
                    raise DshExportError("source_too_large", "deferred")
                if not header_line.endswith(b"\n"):
                    raise DshExportError()
                header = _object(json.loads(header_line))
                if header.get("type") != "session":
                    raise DshExportError()
                if type(header.get("version")) is not int or header["version"] != 4:
                    raise DshExportError("unsupported_dsh_export_version")
                _timestamp(header.get("createdAt"))
                events = []
                while True:
                    line = stream.readline(remaining + 1)
                    if not line:
                        break
                    remaining -= len(line)
                    if remaining < 0:
                        raise DshExportError("source_too_large", "deferred")
                    if not line.endswith(b"\n"):
                        raise DshExportError("incomplete_source_line", "deferred")
                    events.append(_object(json.loads(line)))
                return _string(header.get("id")), events
    except DshExportError:
        raise
    except (BadZipFile, OSError, RuntimeError, ValueError, EOFError, NotImplementedError, CompressionError, RecursionError):
        raise DshExportError() from None


def _turns(events, completed_before, exclude_fbn_controls=False):
    if not isinstance(events, list):
        raise DshExportError()
    if completed_before is not None:
        if type(completed_before) is not int or not 0 <= completed_before <= len(events):
            raise DshExportError("invalid_cutoff")
        events = events[:completed_before]
    turns, pending = [], None
    for seq, candidate in enumerate(events):
        event = _object(candidate)
        if type(event.get("seq")) is not int or event["seq"] != seq:
            raise DshExportError("invalid_dsh_event_sequence")
        name = _string(event.get("type"))
        when = _timestamp(event.get("time"))
        if name == "turn/start":
            number = _count(_object(event.get("data")).get("turn"))
            if number is None or pending is not None:
                raise DshExportError()
            pending = (number, when, [])
        elif name == "turn/end":
            data = _object(event.get("data"))
            if pending is None or _count(data.get("turn")) != pending[0] or when < pending[1]:
                raise DshExportError()
            reason = _string(_object(data.get("reason")).get("kind"))
            # Extensions may define their own terminal reason; an unrecognized
            # reason cannot be treated as a successful completion.
            if reason != "completed" and reason not in _INTERRUPTED:
                raise DshExportError("unsupported_dsh_turn_end")
            if exclude_fbn_controls:
                from .dsh_native import is_fbn_control_turn
                retain = not is_fbn_control_turn(pending[2])
            else:
                retain = True
            if retain:
                turns.append((pending[0], pending[1], when,
                              "completed" if reason == "completed" else "interrupted", pending[2]))
            pending = None
        elif pending is not None:
            pending[2].append(event)
        elif name in _ATTEMPT_EVENTS or name in _TOOL_EVENTS or name == "user/message":
            raise DshExportError()
    if pending is not None and completed_before is None:
        raise DshExportError("unfinished_work", "deferred")
    if not turns:
        raise DshExportError("no_eligible_work", "deferred")
    return turns


def _text_content(message):
    content = message.get("content")
    if not isinstance(content, list):
        raise DshExportError()
    text, attachments, calls = [], 0, False
    for value in content:
        block = _object(value)
        kind = block.get("type")
        if kind == "text":
            if not isinstance(block.get("text"), str):
                raise DshExportError()
            text.append(block["text"])
        elif kind in ("file", "image"):
            attachments += 1
        elif kind == "tool-call":
            calls = True
    return "\n".join(text), attachments, calls


def _dialogue_item(event, number, summary_id, dialogue, message, human_messages):
    body, attachments, calls = _text_content(message)
    if not body.strip() and not attachments:
        return False
    human = event["type"] == "user/message"
    role = "user" if human else "assistant"
    kind = ("followup" if human_messages else "task_request") if human else (
        "assistant_update" if calls else "assistant_final")
    dialogue.append({"ref": "m" + str(len(dialogue) + 1), "turn": number,
                     "message_key": opaque(summary_id, str(event["seq"])),
                     "timestamp": _iso(event["time"]), "role": role,
                     "kind": kind, "origin": "human" if human else "assistant",
                     "text": body, "attachments": [{} for _ in range(attachments)]})
    return human


def _capture(identity, events, physical_fingerprint, completed_before, exclude_fbn_controls=False):
    turns = _turns(events, completed_before, exclude_fbn_controls)
    summary_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "fbn-session-summary:dsh:" + identity))
    statuses, tools = Counter(), Counter()
    dialogue, tool_events, segments, all_usage = [], [], [], []
    human_messages = 0
    first_token = None
    header = {}
    for number, (raw_number, start, end, status, rows) in enumerate(turns, 1):
        statuses[status] += 1
        attempts, step_starts, settled_steps, subcalls = [], {}, set(), set()
        for event in rows:
            name = event["type"]
            if name not in _ATTEMPT_EVENTS and name not in _TOOL_EVENTS and name not in (
                    "user/message", "request/header", "step/start", "llm/retry-started"):
                continue
            data = _object(event.get("data"))
            if "turn" in data and _count(data["turn"]) != raw_number:
                raise DshExportError()
            if name == "request/header":
                header = _object(_object(data.get("header")).get("config"))
            elif name == "step/start":
                step = _count(data.get("step"))
                if step is None or step in step_starts:
                    raise DshExportError()
                step_starts[step] = (event["time"], _configuration(header))
            elif name == "llm/retry-started":
                step = _count(data.get("step"))
                if step not in step_starts:
                    raise DshExportError()
                # The previous attempt may have failed before settling a
                # stream. Only add a missing request if no settlement exists.
                if step not in settled_steps:
                    attempts.append((_configuration(header), *_usage({})))
                settled_steps.discard(step)
            elif name in _TOOL_EVENTS:
                if name in _NESTED_TOOL_EVENTS:
                    subcall = _string(data.get("subCallId"))
                    if subcall in subcalls:
                        continue
                    subcalls.add(subcall)
                tool_name = _TOOL_NAMES.get(_string(data.get("name")), "other")
                tools[tool_name] += 1
                tool_events.append({"turn": number, "name": tool_name})
            elif name == "user/message":
                if event.get("surfaceOp") == "append" and _object(data.get("source")).get("kind") == "user":
                    human_messages += _dialogue_item(event, number, summary_id, dialogue, data, human_messages)
            else:
                step = _count(data.get("step"))
                if step is None:
                    raise DshExportError()
                settled_steps.add(step)
                source = None
                if name == "assistant/message":
                    message = _object(data.get("message"))
                    source = _object(message.get("source"))
                    if event.get("surfaceOp") == "append":
                        _dialogue_item(event, number, summary_id, dialogue, message, human_messages)
                stream = data.get("stream", [])
                if not isinstance(stream, list) or any(not isinstance(record, dict) for record in stream):
                    raise DshExportError()
                attempts.append((_configuration(header, source), *_usage(data)))
                if number == 1 and first_token is None and step in step_starts:
                    token_time = _first_token_time(stream)
                    step_start = step_starts[step][0]
                    if token_time is not None and step_start <= token_time <= event["time"]:
                        first_token = token_time - step_start
        # A step can fail before opening a model stream. Record missing usage
        # for such steps without replacing known totals from other requests.
        attempts.extend((config, *_usage({})) for step, (_, config) in step_starts.items()
                        if step not in settled_steps)
        if not attempts:
            attempts.append((_configuration(header), *_usage({})))
        for index, (config, usage, partial) in enumerate(attempts):
            all_usage.append(usage)
            if not segments or segments[-1]["configuration"] != config:
                segments.append({"configuration": config, "turns": 0, "status_counts": Counter(),
                                 "_usage": [], "_partial": False})
            segment = segments[-1]
            segment["_usage"].append(usage)
            segment["_partial"] |= partial
            if index == 0:
                segment["turns"] += 1
                segment["status_counts"][status] += 1

    partial = any(segment["_partial"] for segment in segments)
    for segment in segments:
        segment["resources"], segment["resource_coverage"] = _resource_block(
            segment.pop("_usage"), segment.pop("_partial"))
    resources, coverage = _resource_block(all_usage, partial)
    start, end = min(turn[1] for turn in turns), max(turn[2] for turn in turns)
    return {
        "schema": "fbn-session-summary-1",
        "scope": {"type": "session"},
        "summary_id": summary_id,
        "revision": 1,
        "capture": {"state": "final", "source": "dsh_export", "source_sha256": physical_fingerprint},
        "session": {"started_at": _iso(start), "ended_at": _iso(end), "elapsed_minutes": (end - start) / 60000,
                    "final_status": turns[-1][3], "interval_complete": True, "status_counts": dict(statuses)},
        "conversation": {"mode": "detailed", "messages": dialogue, "tool_events": tool_events,
                         "coverage": {"status": "partial"}},
        "configuration": {"harness": {"name": "dsh"}, "segments": segments},
        "usage": {"turns": len(turns), "user_followups": max(0, human_messages - 1),
                  "tool_calls": sum(tools.values()), "tool_names": dict(tools),
                  "resources": resources, "resource_coverage": coverage, "first_token_ms": first_token},
    }


def read_export(raw, physical_fingerprint):
    """Read just the bounded V4 root log from a DSH ZIP without extraction."""
    identity, events = _read_rows(raw)
    return _capture(identity, events, physical_fingerprint, None)


def read_snapshot(document, physical_fingerprint, *, expected_session_id, completed_before, exclude_fbn_controls=False):
    """Read the immutable pre-invocation prefix supplied by the native DSH command."""
    data = _object(document)
    identity = _string(data.get("session_id"))
    if not isinstance(expected_session_id, str) or not expected_session_id or completed_before is None:
        raise DshExportError("dsh_session_context_required")
    if identity != expected_session_id:
        raise DshExportError("dsh_session_mismatch")
    return _capture(identity, data.get("events"), physical_fingerprint, completed_before, exclude_fbn_controls)
