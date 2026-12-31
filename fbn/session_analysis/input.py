"""Freeze explicitly selected session work entirely in process memory."""
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Optional
import ast
import json
import re
import shlex
import uuid

from fbn.session_analysis.summary.batch import session_summary
from fbn.session_analysis.capture.conversation import ConversationCapture, control_reply
from fbn.session_analysis.capture.sources import fresh_state, opaque, parse_record, stamp
from fbn.session_analysis.submission import recorded_model_id
from fbn.session_analysis.summary.task import automatic_controls, time_iso
from fbn.session_analysis.analysis.normalize import SECRET, VERSION
from fbn.session_analysis.analysis.storage import fingerprint
from fbn.shared.portable import file_signature

CAPTURE_VERSION = "session-memory-capture-1"
MAX_BYTES = 64 * 1024 * 1024


class InputError(ValueError):
    """A public code, never source content or a path."""
    def __init__(self, code, status="deferred"):
        super().__init__(code)
        self.code, self.status = code, status


@dataclass(frozen=True)
class SessionInput:
    session_file: Optional[Path] = None
    mode: str = "batch"
    cutoff_at: Optional[str] = None
    summary: Optional[dict] = None
    review: Optional[dict] = None
    resume_archive: Optional[Path] = None
    source_harness: str = "codex"
    opencode_export: Optional[bytes] = None
    expected_session_id: Optional[str] = None
    opencode_completed_before: Optional[int] = None
    dsh_snapshot: Optional[dict] = None
    dsh_completed_before: Optional[int] = None

    def requires_feedback(self, callback):
        """Keep legacy exported-input callers compatible at the input boundary.

        Preferred host adapters use explicit in-session LiveSessionInput. Saved
        batch inputs never prompt unless an older current-session caller has
        supplied both its runtime-bound export and a feedback callback.
        """
        return self.mode == "in-session" or (self.opencode_export is not None and callback is not None)


def stable_read(path):
    """Reject rewrites/appends during the bounded read; never create a copy on disk."""
    path = Path(path).expanduser().resolve()
    with path.open("rb") as stream:
        before = stream.fileno()
        import os
        original = os.fstat(before)
        if original.st_size > MAX_BYTES:
            raise InputError("source_too_large")
        raw = stream.read(MAX_BYTES + 1)
        after = os.fstat(before)
    current = path.stat()
    if not file_signature(original) == file_signature(after) == file_signature(current) or len(raw) != original.st_size:
        raise InputError("source_changed_during_read")
    return raw


def _invocation(text):
    return bool(re.match(r"^\$fbn-session-analysis\b|^(?:(?:can|could|would) you\s+)?(?:please\s+)?(?:use|invoke|run|call)\b[^\n!?]{0,800}(?:fbn.session.analysis|fbn_session_analysis\.py)", text.strip(), re.I))


def _local_codex_command(command):
    """Recognise only a standalone launcher run, not probes or shell snippets."""
    if isinstance(command, list):
        if not all(isinstance(item, str) for item in command):
            return False
        if (len(command) == 3 and Path(command[0]).name in {"sh", "bash", "zsh"}
                and command[1] in {"-c", "-lc"}):
            return _local_codex_command(command[2])
        words = list(command)
    elif isinstance(command, str):
        try:
            lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
            lexer.whitespace_split = True
            words = list(lexer)
        except ValueError:
            return False
    else:
        return False
    if not words:
        return False
    if re.fullmatch(r"python(?:3(?:\.\d+)?)?", Path(words[0]).name):
        words = words[1:]
        while words and words[0] in {"-B", "-u"}:
            words = words[1:]
    if not words or Path(words[0]).name != "fbn_codex_session.py":
        return False
    words = words[1:]
    while words:
        option, words = words[0], words[1:]
        if option == "--no-save-submission":
            continue
        if option in {"--output-directory", "--session-name"}:
            if not words or words[0].startswith("-") or words[0] in {";", "&&", "||", "|", "&", "<", ">", "(", ")"}:
                return False
            words = words[1:]
        elif not any(option.startswith(name + "=") and option != name + "="
                     for name in ("--output-directory", "--session-name")):
            return False
    return True


_JS_CALL_TOKEN = re.compile(
    r'(?P<space>\s+)|(?P<comment>//[^\n]*|/\*.*?\*/)|'
    r'(?P<string>"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')|'
    r'(?P<template>`(?:\\.|[^`\\])*`)|(?P<word>[A-Za-z_$][A-Za-z0-9_$]*)|'
    r'(?P<number>-?\d+(?:\.\d+)?)|(?P<other>.)', re.S)


def _nested_local_codex_control(source):
    """Inspect literal exec calls without evaluating JavaScript or string data.

    Only a complete ``await tools.exec_command({...})`` statement, optionally
    wrapped in ``text(...)``, is recognised. Complex wrappers remain work.
    """
    if not isinstance(source, str):
        return False
    tokens = [(match.lastgroup, match.group()) for match in _JS_CALL_TOKEN.finditer(source)
              if match.lastgroup not in {"space", "comment"}]
    values = [value for _, value in tokens]
    prefix = ["await", "tools", ".", "exec_command", "(", "{"]
    suffix = ["}", ")"]
    if values[:2] == ["text", "("]:
        prefix = ["text", "("] + prefix
        suffix += [")"]
    if values[:len(prefix)] != prefix:
        return False
    cursor, arguments = len(prefix), {}
    try:
        while cursor + 3 < len(tokens):
            key_kind, key = tokens[cursor]
            if key_kind == "string":
                key = ast.literal_eval(key)
            value_kind, value = tokens[cursor + 2]
            if (key_kind not in {"string", "word"} or key in arguments or values[cursor + 1] != ":"
                    or value_kind not in {"string", "number"} and value not in {"true", "false", "null"}):
                return False
            arguments[key] = (json.loads(value) if value.startswith('"') else ast.literal_eval(value)) if value_kind == "string" else value
            cursor += 3
            if values[cursor:] in (suffix, suffix + [";"], [","] + suffix, [","] + suffix + [";"]):
                return _local_codex_command(arguments.get("cmd"))
            if values[cursor] != ",":
                return False
            cursor += 1
    except (SyntaxError, ValueError):
        return False
    return False


def _native_codex_control(tool):
    """Recognise executed FBN calls and literal local launcher operations."""
    detail = tool.get("detail", {})
    if detail.get("type") == "McpToolCall":
        return detail.get("server") == "fbn" and detail.get("tool") == "summarize_current_session"
    if detail.get("type") == "CommandExecution":
        return _local_codex_command(detail.get("command"))
    if detail.get("type") not in {"function_call", "custom_tool_call"}:
        return False
    name = detail.get("name")
    if name == "mcp__fbn__summarize_current_session":
        return True
    if name in {"exec_command", "functions.exec_command"}:
        arguments = detail.get("arguments", detail.get("input"))
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                return False
        return isinstance(arguments, dict) and _local_codex_command(arguments.get("cmd"))
    if name in {"functions.exec", "exec"} and detail.get("namespace", "functions") == "functions":
        source = detail.get("input", detail.get("arguments"))
        return _nested_local_codex_control(source)
    return False


def _snapshot(raw, path, cutoff):
    lines = raw.splitlines(keepends=True)
    if not lines or not lines[0].endswith(b"\n"):
        raise InputError("incomplete_source_line")
    try:
        header = json.loads(lines[0])
        identity = header["payload"].get("id") or header["payload"].get("session_id")
        if header.get("type") != "session_meta" or not isinstance(identity, str) or not identity:
            raise ValueError()
    except (ValueError, KeyError, TypeError, UnicodeError):
        raise InputError("invalid_source_header", "failed") from None
    salt = CAPTURE_VERSION
    state, capture, raw_turns, offsets = fresh_state(path, salt), ConversationCapture(), {}, {}
    offset, pending = 0, False
    for line in lines:
        start, offset = offset, offset + len(line)
        if not line.endswith(b"\n"):
            pending = True
            break
        try:
            record = json.loads(line)
        except (ValueError, UnicodeError):
            raise InputError("malformed_source_records", "failed") from None
        if not isinstance(record, dict) or not isinstance(record.get("payload"), dict):
            raise InputError("malformed_source_records", "failed")
        p = record["payload"]
        if record.get("type") == "session_meta" and (p.get("id") or p.get("session_id")) != identity:
            raise InputError("ambiguous_source_identity", "failed")
        if cutoff is not None and record.get("type") != "session_meta":
            timestamp = stamp(record.get("timestamp"))
            if timestamp is None:
                raise InputError("cutoff_time_unavailable")
            if timestamp >= cutoff:
                continue
        raw_turn = p.get("turn_id")
        owner = p.get("thread_id") or p.get("session_id")
        if raw_turn and (record.get("type") != "token_usage_record" or not owner or owner == identity):
            key = opaque(salt, opaque(salt, "session", identity), "turn", raw_turn)
            raw_turns[key] = raw_turn
            offsets.setdefault(key, start)
        parse_record(state, record, start, salt)
        capture.add(record, start)
    capture.finish()
    native_controls = {tool["turn_id"] for tool in capture.tools if _native_codex_control(tool)}
    capture.control_turns.update(native_controls)
    controlling = False
    for message in capture.messages:
        if message["role"] != "user" or message["origin"] in {"injected_context", "unknown"}:
            continue
        if message["turn_id"] in native_controls or _invocation(message["text"]):
            controlling = True
            capture.control_turns.add(message["turn_id"])
        elif controlling and control_reply(message["text"], message["origin"]):
            capture.control_turns.add(message["turn_id"])
        else:
            controlling = False
    ordered = sorted(state["turns"], key=lambda key: (stamp(state["turns"][key].get("started_at")) or 0, offsets.get(key, 0)))
    return {"state": state, "ordered": ordered, "raw_turns": raw_turns, "identity": identity,
            "path": path, "offset": len(raw), "pending_line": pending, "captured_at": time_iso(), "conversation": capture}


def normalize_memory(data, physical_fingerprint, source_path="memory", max_chars=120000):
    """The existing reducer packet contract, without the legacy file-writing path."""
    if not isinstance(data, dict) or data.get("schema") != "fbn-session-summary-1" or data.get("scope", {}).get("type") != "session":
        raise InputError("session_scope_required", "failed")
    if not isinstance(data.get("summary_id"), str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", data["summary_id"]):
        raise InputError("invalid_summary_identity", "failed")
    if type(data.get("revision")) is not int or data["revision"] < 0:
        raise InputError("invalid_summary_revision", "failed")
    if data.get("capture", {}).get("state") != "final" or data["capture"].get("source_pending_line"):
        raise InputError("incomplete_source")
    interval = data.get("session", {})
    if interval.get("interval_complete") is False or interval.get("final_status") in {"active", "unknown"}:
        raise InputError("unfinished_work")
    conversation = data.get("conversation", {})
    if conversation.get("mode") != "detailed" or not isinstance(conversation.get("messages"), list):
        raise InputError("detailed_messages_required", "failed")
    sources, messages, excluded, stable_keys = {}, [], 0, set()
    for index, message in enumerate(conversation["messages"]):
        if not isinstance(message, dict):
            raise InputError("invalid_message", "failed")
        if message.get("origin") in {"injected_context", "unknown"}:
            excluded += 1
            continue
        ref, key, text = message.get("ref"), message.get("message_key"), message.get("text")
        if message.get("role") not in {"user", "assistant"} or not isinstance(text, str) or not isinstance(ref, str) or not ref or ref in sources or not isinstance(key, str) or not key or key in stable_keys:
            raise InputError("invalid_message", "failed")
        if SECRET.search(text):
            raise InputError("credential_shaped_content", "failed")
        stable_keys.add(key)
        sources[ref] = {"text": text, "base_offset": 0, "field_pointer": "/conversation/messages/%s/text" % index,
                        "message_key": key, "message_ref": ref, "role": message["role"], "timestamp": message.get("timestamp"),
                        "turn": message.get("turn"), "source_kind": "message"}
        messages.append({"ref": ref, "role": message["role"], "kind": message.get("kind"), "text": text,
                         "attachment_count": len(message.get("attachments", []))})
    if not any(message["role"] == "user" and message["text"].strip() for message in messages):
        raise InputError("no_eligible_work")
    if sum(len(message["text"]) for message in messages) > max_chars:
        raise InputError("evidence_too_large")
    total_events = len(conversation.get("tool_events", []))
    packet = {"scope": "retained_session_snapshot", "messages": messages, "tool_excerpts": [],
              "source_coverage": conversation.get("coverage", {}).get("status", "unknown"),
              "attachment_content_available": False,
              "tool_coverage": {"total_events": total_events, "selected_events": 0, "omitted_events": total_events}}
    return {"source_path": source_path, "file_sha256": physical_fingerprint, "summary": data,
            "sources": sources, "packet": packet, "packet_sha256": fingerprint(packet), "excluded_messages": excluded,
            "normalization_version": VERSION,
            "data_origin": "fictional" if data.get("capture", {}).get("source") == "fictional_fixture" else "captured"}


def eligible_fingerprint(summary):
    """Physical bookkeeping and capture dates cannot invalidate unchanged work."""
    usage = deepcopy(summary.get("usage", {}))
    usage.pop("session_issues", None)
    conversation = deepcopy(summary.get("conversation", {}))
    for row in conversation.get("messages", []) + conversation.get("tool_events", []):
        row.pop("source_records", None)
    conversation.pop("coverage", None)
    return fingerprint({"rule": CAPTURE_VERSION, "identity": summary.get("summary_id"),
                        "conversation": conversation, "session": summary.get("session"),
                        "configuration": summary.get("configuration"), "usage": usage})


def _rollout_data(raw, path, physical, cutoff=None, cutoff_at=None, expected_session_id=None):
    """Shared Codex record capture for legacy time filters and exact prefixes."""
    snapshot = _snapshot(raw, path, cutoff)
    if expected_session_id is not None and snapshot["identity"] != expected_session_id:
        raise InputError("codex_session_context_mismatch")
    controls = automatic_controls(snapshot)
    selected = [key for key in snapshot["ordered"] if snapshot["raw_turns"].get(key) not in controls]
    if snapshot["pending_line"]:
        raise InputError("incomplete_source_line")
    if not selected:
        raise InputError("no_eligible_work")
    turns = snapshot["state"]["turns"]
    starts = {raw_turn for _, raw_turn in snapshot["conversation"].starts}
    if any(turns[key]["status"] not in {"completed", "interrupted"} or stamp(turns[key].get("started_at")) is None
           or stamp(turns[key].get("ended_at")) is None or snapshot["raw_turns"].get(key) not in starts for key in selected):
        raise InputError("unfinished_work")
    identity = str(uuid.uuid5(uuid.NAMESPACE_URL, "fbn-session-summary:" + snapshot["identity"]))
    data = session_summary(snapshot, selected, identity, physical, model_label=recorded_model_id)
    data["revision"] = 1
    data["capture"]["cutoff_at"] = cutoff_at
    return data


def capture_codex_prefix(raw, *, source_path="memory", expected_session_id, max_chars=120000):
    """Normalize an exact host-bound prefix without applying wall-clock filters."""
    if not isinstance(raw, bytes) or not isinstance(expected_session_id, str) or not expected_session_id:
        raise InputError("codex_session_context_required")
    if len(raw) > MAX_BYTES:
        raise InputError("source_too_large")
    physical = sha256(raw).hexdigest()
    data = _rollout_data(raw, source_path, physical, expected_session_id=expected_session_id)
    normalized = normalize_memory(data, physical, source_path, max_chars)
    normalized["eligible_fingerprint"] = eligible_fingerprint(data)
    normalized["source_kind"] = "rollout"
    return normalized


def capture_session(source, max_chars=120000):
    from .live_input import LiveSessionInput
    if isinstance(source, LiveSessionInput):
        return source.capture_normalized(max_chars)
    if not isinstance(source, SessionInput) or source.mode not in {"batch", "in-session"}:
        raise InputError("invalid_invocation_mode", "failed")
    if source.source_harness not in ("codex", "opencode", "pi", "dsh", "claude-code", "antigravity"):
        raise InputError("unsupported_source_harness", "failed")
    if source.source_harness == "dsh":
        return _capture_dsh(source, max_chars)
    if source.dsh_snapshot is not None or source.dsh_completed_before is not None:
        raise InputError("ambiguous_source", "failed")
    if source.source_harness in {"opencode", "antigravity"} and (source.mode != "batch" or source.cutoff_at is not None):
        raise InputError(source.source_harness + "_export_requires_batch", "failed")
    if source.opencode_export is not None:
        if source.source_harness != "opencode" or source.session_file is not None or source.summary is not None:
            raise InputError("ambiguous_source", "failed")
        if not isinstance(source.opencode_export, bytes):
            raise InputError("invalid_opencode_export", "failed")
        if source.expected_session_id is None or source.opencode_completed_before is None:
            raise InputError("opencode_session_context_required", "failed")
        if len(source.opencode_export) > MAX_BYTES:
            raise InputError("source_too_large")
    elif source.expected_session_id is not None or source.opencode_completed_before is not None:
        raise InputError("opencode_session_context_requires_export", "failed")
    cutoff = stamp(source.cutoff_at) if source.cutoff_at is not None else None
    if source.mode == "in-session" and cutoff is None:
        raise InputError("explicit_cutoff_required", "failed")
    if source.cutoff_at is not None and cutoff is None:
        raise InputError("invalid_cutoff", "failed")
    source_kind = "summary"
    if source.summary is not None:
        if source.session_file is not None or source.source_harness != "codex":
            raise InputError("ambiguous_source", "failed")
        data = deepcopy(source.summary)
        physical = fingerprint(data)
        path = "memory"
        if cutoff is not None:
            end = stamp(data.get("session", {}).get("ended_at"))
            if end is None or end >= cutoff or any(stamp(row.get("timestamp")) is None or stamp(row["timestamp"]) >= cutoff
                                                    for row in data.get("conversation", {}).get("messages", [])):
                raise InputError("cutoff_requires_source_rollout")
    else:
        if source.opencode_export is not None:
            path, raw = "memory", source.opencode_export
        elif source.session_file is None:
            raise InputError("explicit_source_required", "failed")
        else:
            path = str(Path(source.session_file).expanduser().resolve())
            raw = stable_read(path)
        physical = sha256(raw).hexdigest()
        try:
            # Each JSON Lines source has its own reader below.
            data = json.loads(raw) if source.source_harness not in {"pi", "claude-code", "antigravity"} else None
        except (ValueError, UnicodeError):
            data = None
        if source.source_harness == "pi":
            from .capture.pi import PiSessionError, read_session
            try:
                data = read_session(raw, physical, cutoff=cutoff, is_invocation=_invocation)
            except PiSessionError as error:
                raise InputError(error.code, error.status) from None
            data["capture"]["cutoff_at"] = source.cutoff_at
            source_kind = "pi"
        elif source.source_harness == "antigravity":
            from .capture.antigravity import AntigravitySessionError, read_session
            try:
                data = read_session(raw, physical, source_key=path)
            except AntigravitySessionError as error:
                raise InputError(error.code, error.status) from None
            source_kind = "antigravity"
        elif source.source_harness == "claude-code":
            data = _claude_code_data(raw, physical, cutoff=cutoff)
            data["capture"]["cutoff_at"] = source.cutoff_at
            source_kind = "claude-code"
        elif source.source_harness == "opencode":
            from .capture.opencode import OpenCodeExportError, read_export
            try:
                data = read_export(data, physical, expected_session_id=source.expected_session_id,
                                   completed_before=source.opencode_completed_before)
            except OpenCodeExportError as error:
                raise InputError(error.code, error.status) from None
            source_kind = "opencode"
        elif not isinstance(data, dict) or data.get("schema") != "fbn-session-summary-1":
            source_kind = "rollout"
            data = _rollout_data(raw, path, physical, cutoff, source.cutoff_at)
        elif cutoff is not None:
            end = stamp(data.get("session", {}).get("ended_at"))
            if end is None or end >= cutoff or any(stamp(row.get("timestamp")) is None or stamp(row["timestamp"]) >= cutoff
                                                    for row in data.get("conversation", {}).get("messages", [])):
                raise InputError("cutoff_requires_source_rollout")
    normalized = normalize_memory(data, physical, path, max_chars)
    normalized["eligible_fingerprint"] = eligible_fingerprint(data)
    normalized["source_kind"] = source_kind
    return normalized


def _claude_code_data(raw, physical, **options):
    from .capture.claude_code import ClaudeSessionError, read_session
    try:
        return read_session(raw, physical, is_invocation=_invocation, **options)
    except ClaudeSessionError as error:
        raise InputError(error.code, error.status) from None


def capture_claude_code_session(*, frozen_before=None, environ=None):
    """Normalize the running Claude Code session up to the prompt being answered.

    Claude Code keeps appending while this reads, so unlike ``stable_read`` a
    longer file is expected: records before the frozen prompt do not change.
    Claude assesses its own conversation, so no model request limits its size.
    """
    from .capture.claude_code import ClaudeSessionError, session_log
    try:
        path, identity = session_log(environ)
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
    except ClaudeSessionError as error:
        raise InputError(error.code, error.status) from None
    except OSError:
        raise InputError("session_log_unavailable") from None
    if len(raw) > MAX_BYTES:
        raise InputError("source_too_large")
    data = _claude_code_data(raw, sha256(raw).hexdigest(), expected_session_id=identity,
                             before_current=frozen_before is None, frozen_before=frozen_before)
    normalized = normalize_memory(data, data["capture"]["source_sha256"], max_chars=MAX_BYTES)
    normalized["eligible_fingerprint"] = eligible_fingerprint(data)
    normalized["source_kind"] = "claude-code"
    return normalized


def _capture_dsh(source, max_chars):
    from .capture.dsh import DshExportError, read_export, read_snapshot

    if (source.cutoff_at is not None or source.summary is not None or source.opencode_export is not None
            or source.opencode_completed_before is not None):
        raise InputError("ambiguous_source", "failed")
    try:
        if source.mode == "in-session":
            if source.session_file is not None or not isinstance(source.dsh_snapshot, dict):
                raise InputError("dsh_session_context_required", "failed")
            if (not isinstance(source.expected_session_id, str) or not source.expected_session_id
                    or type(source.dsh_completed_before) is not int):
                raise InputError("dsh_session_context_required", "failed")
            path = "memory"
            try:
                raw = json.dumps(source.dsh_snapshot, ensure_ascii=False, allow_nan=False).encode("utf-8")
            except (TypeError, ValueError, RecursionError):
                raise InputError("invalid_dsh_snapshot", "failed") from None
            if len(raw) > MAX_BYTES:
                raise InputError("source_too_large")
            physical = sha256(raw).hexdigest()
            data = read_snapshot(source.dsh_snapshot, physical,
                                 expected_session_id=source.expected_session_id,
                                 completed_before=source.dsh_completed_before)
        else:
            if (source.dsh_snapshot is not None or source.dsh_completed_before is not None
                    or source.expected_session_id is not None):
                raise InputError("dsh_snapshot_requires_in_session", "failed")
            if source.session_file is None:
                raise InputError("explicit_source_required", "failed")
            path = str(Path(source.session_file).expanduser().resolve())
            raw = stable_read(path)
            physical = sha256(raw).hexdigest()
            data = read_export(raw, physical)
    except DshExportError as error:
        raise InputError(error.code, error.status) from None
    normalized = normalize_memory(data, physical, path, max_chars)
    normalized["eligible_fingerprint"] = eligible_fingerprint(data)
    normalized["source_kind"] = "dsh"
    return normalized


def matched_review(source, normalized):
    review = source.review
    if not isinstance(review, dict) or review.get("source") != "user_review":
        return None
    summary = normalized["summary"]
    if (review.get("summary_id") != summary["summary_id"] or review.get("revision") != summary["revision"]
            or review.get("source_sha256") != normalized["file_sha256"]):
        return None
    from fbn.session_analysis.submission import validate_feedback
    try:
        return validate_feedback({key: review.get(key) for key in ("will_use", "happy_with_work", "worked_score")})
    except ValueError:
        return None
