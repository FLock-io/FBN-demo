"""Inspect then evaluate the current Antigravity App conversation."""
import argparse
import json
import os
from pathlib import Path
import re
import signal
import sys
import tempfile
import time
from uuid import uuid4

from .antigravity_context import bind, questions, FEEDBACK_SECONDS
from .capture.antigravity import AntigravitySessionError
from .config import ConfigurationError, resolve_profile
from .input import InputError, capture_session
from .invocation import InvocationController, preflight_output
from .output_policy import OutputPolicy, default_submission_directory
from .upload import after_save


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise InputError("invalid_antigravity_arguments", "failed")


def _arguments(argv):
    parser = _Parser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("inspect", "run"):
        command = actions.add_parser(name, allow_abbrev=False)
        if name == "run":
            command.add_argument("--checkpoint", required=True)
        options = command.add_mutually_exclusive_group()
        options.add_argument("--no-save-submission", action="store_true")
        options.add_argument("--output-directory", type=Path)
    return parser.parse_args(argv)


def _claim(invocation):
    """An empty, expiring nonce prevents concurrent replays across shells."""
    directory = Path(tempfile.gettempdir()) / ("fbn-antigravity-" + str(os.getuid()))
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.lstat()
    if directory.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise InputError("invocation_guard_unavailable")
    for marker in directory.glob("*.used"):
        if not re.fullmatch(r"[0-9a-f]{64}\.used", marker.name):
            continue
        try:
            if time.time() - marker.lstat().st_mtime > FEEDBACK_SECONDS + 60:
                marker.unlink()
        except FileNotFoundError:
            pass
    try:
        (directory / (invocation + ".used")).touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        raise InputError("stale_or_duplicate_invocation") from None


def _execute(args):
    profile = resolve_profile(source_harness="antigravity")
    directory = args.output_directory
    if directory is not None and not directory.is_absolute():
        raise InputError("invalid_save_destination", "failed")
    save = not args.no_save_submission and (directory is not None or profile.default_save_submission)
    destination = (directory or default_submission_directory()).resolve() if save else None
    if destination is not None and (destination.exists() and not destination.is_dir()
                                    or Path.home() / ".gemini" / "antigravity" / "brain" in
                                    (destination, *destination.parents)):
        raise InputError("invalid_save_destination", "failed")
    target = destination / ("antigravity-" + uuid4().hex[:12] + ".json") if save else None
    policy = OutputPolicy(save_submission=save, submission_path=target, session_name="antigravity")
    selection = bind(args.action, destination, getattr(args, "checkpoint", None))
    source = selection.live_input()
    preflight_output(policy)
    if args.action == "inspect":
        captured = capture_session(source)
        return {"status": "ready", "work_turns": captured["summary"]["usage"]["turns"],
                "checkpoint": selection.reference, "questions": questions()}
    controller = InvocationController(selection.invocation, feedback_handler=lambda _: selection.answers,
                                     upload_handler=lambda result: after_save(result, interactive=True))
    previous = {}
    try:
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            previous[sig] = signal.signal(sig, lambda *_: controller.cancel())
        _claim(selection.invocation)
        return controller.run(source, profile, policy).as_dict()
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def main(argv=None):
    try:
        result = _execute(_arguments(argv))
    except (InputError, AntigravitySessionError) as error:
        result = {"status": error.status, "error_code": error.code}
    except ConfigurationError as error:
        result = {"status": "failed", "error_code": error.code}
    except (OSError, RuntimeError, ValueError):
        result = {"status": "failed", "error_code": "antigravity_processing_failed"}
    print(json.dumps(result, allow_nan=False), flush=True)
    return 0 if result["status"] in {"ready", "complete"} else 1


if __name__ == "__main__":
    sys.exit(main())
