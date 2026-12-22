"""Freeze prior work from the session supplied by DSH's built-in shell."""
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import stat
import subprocess
from time import monotonic

from fbn.session_analysis.input import InputError, MAX_BYTES


_SESSION_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}")
_GENERATION = re.compile(r"session(?:\.v([1-9][0-9]{0,5}))?\.jsonl(?:\.zstd)?")
_READ_TIMEOUT = 15
_READ_ATTEMPTS = 3


def _runtime_identity():
    session_id = os.environ.get("DSH_SESSION_ID", "")
    home = os.environ.get("DSH_HOME", "")
    if (os.environ.get("DSH_SHELL") != "1" or not _SESSION_ID.fullmatch(session_id)
            or not Path(home).is_absolute()):
        raise InputError("dsh_session_context_required")
    return session_id, Path(home).resolve() / "sessions"


def _find_log(root, session_id):
    if root.is_symlink():
        raise InputError("dsh_session_log_unsafe", "failed")
    matches = []
    for project in root.iterdir():
        if project.is_symlink() or not project.is_dir():
            continue
        session = project / session_id
        if session.is_symlink():
            raise InputError("dsh_session_log_unsafe", "failed")
        if session.is_dir():
            matches.append(session)
    if not matches:
        raise InputError("dsh_session_log_unavailable")
    if len(matches) != 1:
        raise InputError("dsh_session_log_ambiguous", "failed")

    generations = []
    for artifact in matches[0].iterdir():
        match = _GENERATION.fullmatch(artifact.name)
        if match:
            generations.append((int(match[1] or 0), artifact))
    if not generations:
        raise InputError("dsh_session_log_unavailable")
    version = max(version for version, _ in generations)
    if version != 4:
        raise InputError("unsupported_dsh_log_version", "failed")
    latest = [artifact for generation, artifact in generations if generation == version]
    if len(latest) != 1:
        raise InputError("dsh_session_log_ambiguous", "failed")
    artifact = latest[0]
    if not stat.S_ISREG(artifact.lstat().st_mode):
        raise InputError("dsh_session_log_unsafe", "failed")
    return artifact


def _decode_zstandard(stream):
    executable = shutil.which("zstd") or next((
        path for path in ("/opt/homebrew/bin/zstd", "/usr/local/bin/zstd") if os.access(path, os.X_OK)
    ), None)
    if executable is None:
        raise InputError("dsh_zstd_unavailable")
    deadline = monotonic() + _READ_TIMEOUT
    with subprocess.Popen([executable, "-q", "-d", "-c", "--memory=64MB"], stdin=stream,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as child:
        try:
            decoded = bytearray()
            with selectors.DefaultSelector() as selector:
                selector.register(child.stdout, selectors.EVENT_READ)
                while True:
                    remaining = deadline - monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise InputError("dsh_session_log_timeout")
                    chunk = os.read(child.stdout.fileno(), min(65536, MAX_BYTES + 1 - len(decoded)))
                    if not chunk:
                        break
                    decoded.extend(chunk)
                    if len(decoded) > MAX_BYTES:
                        raise InputError("source_too_large")
            if child.wait(timeout=max(0, deadline - monotonic())) != 0:
                raise InputError("dsh_session_log_unreadable")
            return decoded
        except subprocess.TimeoutExpired:
            raise InputError("dsh_session_log_timeout") from None
        finally:
            if child.poll() is None:
                child.kill()


def _signature(details):
    return details.st_dev, details.st_ino, details.st_size, details.st_mtime_ns, details.st_ctime_ns


def _read_log(path):
    # O_NONBLOCK prevents hanging if a regular file is replaced by a FIFO.
    descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
                         | getattr(os, "O_BINARY", 0))
    with os.fdopen(descriptor, "rb") as stream:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise InputError("dsh_session_log_unsafe", "failed")
        if before.st_size > MAX_BYTES:
            raise InputError("source_too_large")
        try:
            if path.suffix == ".zstd":
                raw = _decode_zstandard(stream)
            else:
                raw = stream.read(MAX_BYTES + 1)
        finally:
            if _signature(before) != _signature(os.fstat(descriptor)) or _signature(before) != _signature(path.lstat()):
                raise InputError("source_changed_during_read") from None
    if len(raw) > MAX_BYTES:
        raise InputError("source_too_large")
    return raw


def _closed_prefix(raw, session_id):
    if not raw.endswith(b"\n"):
        raise InputError("incomplete_source_line")
    lines = iter(raw.splitlines())
    try:
        header = json.loads(next(lines))
        if not isinstance(header, dict) or header.get("type") != "session":
            raise ValueError()
        if type(header.get("version")) is not int or header["version"] != 4:
            raise InputError("unsupported_dsh_log_version", "failed")
        if header.get("id") != session_id:
            raise InputError("dsh_session_mismatch", "failed")
        if header.get("origin") == "subagent":
            raise InputError("dsh_session_context_required")
        events, active = [], None
        for seq, line in enumerate(lines):
            event = json.loads(line)
            if (not isinstance(event, dict) or type(event.get("seq")) is not int
                    or event["seq"] != seq or not isinstance(event.get("type"), str)):
                raise ValueError()
            if event["type"] in {"turn/start", "turn/end"}:
                data = event.get("data")
                if not isinstance(data, dict) or type(data.get("turn")) is not int:
                    raise ValueError()
                if event["type"] == "turn/start":
                    if active is not None:
                        raise ValueError()
                    active = (seq, data["turn"])
                else:
                    if active is None or active[1] != data["turn"]:
                        raise ValueError()
                    active = None
            events.append(event)
    except InputError:
        raise
    except (StopIteration, ValueError, RecursionError):
        raise InputError("malformed_source_records", "failed") from None
    if active is None:
        raise InputError("dsh_active_turn_unavailable")
    completed_before = active[0]
    return {"snapshot": {"session_id": session_id, "events": events[:completed_before]},
            "session_id": session_id, "completed_before": completed_before}


def capture_current_session():
    """Read the exact session and drop the active skill turn and its events."""
    try:
        session_id, root = _runtime_identity()
        for attempt in range(_READ_ATTEMPTS):
            try:
                path = _find_log(root, session_id)
                raw = _read_log(path)
                if _find_log(root, session_id) != path:
                    raise InputError("source_changed_during_read")
                return _closed_prefix(raw, session_id)
            except InputError as error:
                if error.code != "source_changed_during_read" or attempt == _READ_ATTEMPTS - 1:
                    raise
            except FileNotFoundError:
                if attempt == _READ_ATTEMPTS - 1:
                    raise InputError("dsh_session_log_unavailable") from None
    except (OSError, RuntimeError):
        raise InputError("dsh_session_log_unavailable") from None
