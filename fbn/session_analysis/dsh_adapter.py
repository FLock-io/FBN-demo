"""Native DSH command bridge into the common invocation controller.

The bootstrap and verification snapshots arrive through private process input.
Only the shared runner emits public status and restricted result messages.
"""
from copy import deepcopy
import json
from pathlib import Path
import re
from uuid import uuid4

from .analysis.storage import fingerprint
from .capture.dsh import DshExportError, read_snapshot
from .config import resolve_profile
from .input import InputError, MAX_BYTES, normalize_memory
from .live_input import LiveSessionInput
from .invocation import preflight_output
from .output_policy import OutputPolicy
from .transports.opencode_go import OpenCodeGoExecutor
from .upload import after_save


ADAPTER_VERSION = "dsh-native-1"
_IDENTITY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}")
_ADAPTER = re.compile(r"dsh-native-1:[0-9a-f]{64}")


def _fields(value, expected, code):
    if type(value) is not dict or set(value) != set(expected):
        raise InputError(code, "failed")


def _source(value, expected=None):
    _fields(value, ("session_id", "snapshot", "completed_before", "adapter_identity"),
            "invalid_dsh_native_source")
    identity, boundary = value["session_id"], value["completed_before"]
    if (not isinstance(identity, str) or not _IDENTITY.fullmatch(identity)
            or type(boundary) is not int or boundary < 0
            or not isinstance(value["adapter_identity"], str)
            or not _ADAPTER.fullmatch(value["adapter_identity"])):
        raise InputError("invalid_dsh_native_source", "failed")
    _fields(value["snapshot"], ("session_id", "events"), "invalid_dsh_native_snapshot")
    if (value["snapshot"]["session_id"] != identity
            or type(value["snapshot"]["events"]) is not list
            or len(value["snapshot"]["events"]) != boundary):
        raise InputError("dsh_session_mismatch", "failed")
    if expected is not None and any(value[key] != expected[key]
                                    for key in ("session_id", "completed_before", "adapter_identity")):
        raise InputError("dsh_native_binding_changed")
    try:
        raw = json.dumps(value["snapshot"], ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, TypeError, RecursionError):
        raise InputError("invalid_dsh_native_snapshot", "failed") from None
    if len(raw) > MAX_BYTES:
        raise InputError("source_too_large")
    return deepcopy(value)


def factory(payload, controller):
    """Bind the host-owned source once and reobserve it before publication."""
    _fields(payload, ("source", "options"), "invalid_dsh_native_request")
    original = _source(payload["source"])
    options = payload["options"]
    if type(options) is not dict or set(options) - {"no_save", "output_directory"}:
        raise InputError("invalid_arguments", "failed")
    no_save, directory = options.get("no_save", False), options.get("output_directory")
    if (type(no_save) is not bool or (no_save and directory is not None)
            or directory is not None and (not isinstance(directory, str) or "\x00" in directory
                                          or not Path(directory).is_absolute())):
        raise InputError("invalid_save_destination", "failed")
    profile = resolve_profile(source_harness="dsh")
    destination = Path(directory) / ("dsh-" + uuid4().hex + ".json") if directory else None
    policy = OutputPolicy(save_submission=not no_save and (destination is not None or profile.default_save_submission),
                          submission_path=destination, session_name="dsh")
    preflight_output(policy)
    captured = False

    def reader(max_chars):
        nonlocal captured
        current = original if not captured else _source(controller.request_source(timeout=30), original)
        captured = True
        physical = fingerprint(current["snapshot"])
        try:
            summary = read_snapshot(current["snapshot"], physical,
                                    expected_session_id=original["session_id"],
                                    completed_before=original["completed_before"], exclude_fbn_controls=True)
        except DshExportError as error:
            raise InputError(error.code, error.status) from None
        return normalize_memory(summary, physical, "memory", max_chars)

    source = LiveSessionInput(source_harness="dsh", reader=reader,
                              adapter_identity=fingerprint({"adapter": original["adapter_identity"],
                                                            "bridge": ADAPTER_VERSION}))
    # The native command asks any upload question itself, after this runner ends.
    return {"source": source, "profile": profile, "policy": policy,
            "executor": OpenCodeGoExecutor(profile, use_desktop_credentials=True),
            "context_key": "dsh:" + original["session_id"],
            "upload_handler": lambda result: after_save(result, interactive=True)}


def main():
    from .runner_protocol import serve
    return serve(factory)


if __name__ == "__main__":
    raise SystemExit(main())
