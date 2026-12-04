"""Bind a direct skill process to its runtime-provided Codex conversation.

This shell-context binding is distinct from the optional MCP call binding: it
uses the receiving shell's thread identity and an observed active native turn,
not a trusted hook or an independently injected tool-call identity.
"""
from dataclasses import dataclass, field
from hashlib import sha256
import json
import os
from pathlib import Path
import re

from .input import InputError, capture_codex_prefix, stable_read
from .summary.task import resolve_session


def _identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
        raise InputError("codex_session_context_required")
    return value


def _read(path, identity):
    try:
        raw = stable_read(path)
    except OSError:
        raise InputError("codex_transcript_unavailable") from None
    if not raw.endswith(b"\n"):
        raise InputError("incomplete_source_line")
    lines = raw.splitlines(keepends=True)
    try:
        rows = [json.loads(line) for line in lines]
        if not rows or any(not isinstance(row, dict) or not isinstance(row.get("payload"), dict) for row in rows):
            raise ValueError()
        header = rows[0]
        metadata = header["payload"]
        source = metadata.get("source")
        if (header.get("type") != "session_meta"
                or (metadata.get("id") or metadata.get("session_id")) != identity
                or source == "subagent" or isinstance(source, dict) and "subagent" in source):
            raise InputError("codex_session_context_mismatch")
        for row in rows[1:]:
            if row.get("type") == "session_meta":
                raise InputError("codex_session_context_mismatch")
    except InputError:
        raise
    except (ValueError, KeyError, TypeError, UnicodeError):
        raise InputError("malformed_source_records", "failed") from None
    return lines, rows


def _boundary(rows, turn):
    matches = [index for index, row in enumerate(rows)
               if row.get("type") == "event_msg" and row["payload"].get("type") == "task_started"
               and row["payload"].get("turn_id") == turn]
    if len(matches) != 1:
        raise InputError("codex_invocation_boundary_unavailable")
    return matches[0]


def _active_turn(rows):
    active, latest, cursor, context = set(), None, None, None
    for row in rows[1:]:
        payload = row["payload"]
        kind, event = row.get("type"), payload.get("type")
        if kind == "event_msg" and event == "task_started":
            turn = _identifier(payload.get("turn_id"))
            active.add(turn)
            latest = cursor = turn
        elif kind == "turn_context":
            context = _identifier(payload.get("turn_id"))
            cursor = context
        elif kind == "event_msg" and event in {"task_complete", "task_aborted", "turn_aborted"}:
            turn = payload.get("turn_id", cursor)
            if isinstance(turn, str):
                active.discard(turn)
    if latest is None or active != {latest} or context != latest:
        raise InputError("codex_invocation_boundary_unavailable")
    _boundary(rows, latest)
    return latest


@dataclass(frozen=True)
class CodexContext:
    """Private binding and exact immutable work prefix, without model execution."""

    path: Path = field(repr=False)
    session_id: str = field(repr=False)
    turn_id: str = field(repr=False)
    _prefix_hash: str = field(repr=False)
    _boundary_line: bytes = field(repr=False)

    def reader(self, max_chars=120000):
        lines, rows = _read(self.path, self.session_id)
        boundary = _boundary(rows, self.turn_id)
        prefix = b"".join(lines[:boundary])
        if lines[boundary] != self._boundary_line or sha256(prefix).hexdigest() != self._prefix_hash:
            raise InputError("codex_source_changed")
        return capture_codex_prefix(prefix, source_path=str(self.path),
                                    expected_session_id=self.session_id, max_chars=max_chars)


def resolve_codex_context(*, environ=None, codex_home=None):
    """Resolve shell-provided identity; overrides exist for Python fixture callers.

    No command-line source, session or turn override is part of this interface.
    Missing or ambiguous runtime identity never falls back to a recent file.
    """
    environment = os.environ if environ is None else environ
    identity = _identifier(environment.get("CODEX_THREAD_ID"))
    alternate = environment.get("CODEX_SESSION_ID")
    if alternate is not None and alternate != identity:
        raise InputError("codex_session_context_mismatch")
    home = codex_home if codex_home is not None else environment.get("CODEX_HOME")
    try:
        path, resolved_identity, _ = resolve_session(session_id=identity, codex_home=home, use_env=False)
    except (OSError, ValueError, UnicodeError):
        raise InputError("codex_transcript_unavailable") from None
    if resolved_identity != identity:
        raise InputError("codex_session_context_mismatch")
    lines, rows = _read(path, identity)
    turn = _active_turn(rows)
    boundary = _boundary(rows, turn)
    return CodexContext(path, identity, turn, sha256(b"".join(lines[:boundary])).hexdigest(), lines[boundary])
