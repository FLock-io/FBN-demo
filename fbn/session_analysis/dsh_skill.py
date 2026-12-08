"""Analyse the current DSH conversation via the standard shell and feedback tools."""
import argparse
from hmac import compare_digest
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from uuid import uuid4

from .analysis.storage import fingerprint
from .capture.dsh import DshExportError
from .capture.dsh_local import capture_current_session
from .config import ConfigurationError, resolve_profile
from .input import InputError, SessionInput, capture_session
from .output_policy import OutputPolicy, default_submission_directory
from .submission import validate_feedback
from .transports.opencode_go import OpenCodeGoExecutor
from .upload import after_save
from .workflow import QUESTIONS, run_session_analysis


class _Parser(argparse.ArgumentParser):
    def error(self, _message):
        raise InputError("invalid_dsh_skill_arguments", "failed")


def _arguments(argv):
    parser = _Parser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    inspect = actions.add_parser("inspect", help="Verify the invoking session and return the feedback questions.")
    run = actions.add_parser("run", help="Analyse the previously inspected prefix with explicit feedback.")
    run.add_argument("--cutoff", type=int, required=True)
    run.add_argument("--checkpoint", required=True)
    run.add_argument("--feedback-json", required=True, help="Three structured answers, or null for an explicit skip.")
    for action in (inspect, run):
        save = action.add_mutually_exclusive_group()
        save.add_argument("--output-directory", help="Absolute directory for the restricted report.")
        save.add_argument("--preview", action="store_true", help="Return the restricted preview without saving.")
    return parser.parse_args(argv)


def _feedback(raw):
    try:
        if len(raw) > 8192:
            raise ValueError()
        answer = json.loads(raw)
        if isinstance(answer, dict) and "source" in answer:
            raise ValueError()
        return validate_feedback(answer)
    except (ValueError, RecursionError):
        raise InputError("invalid_feedback", "failed") from None


def _policy(args, profile):
    directory = args.output_directory
    if directory is not None and ("\x00" in directory or not Path(directory).is_absolute()):
        raise InputError("invalid_save_destination", "failed")
    destination = Path(directory) / ("dsh-" + uuid4().hex + ".json") if directory is not None else None
    save = not args.preview and (destination is not None or profile.default_save_submission)
    return OutputPolicy(save_submission=save, submission_path=destination, session_name="dsh")


def _check_output_directory(policy):
    if not policy.save_submission:
        return
    directory = policy.submission_path.parent if policy.submission_path else default_submission_directory()
    try:
        # Test an actual create under the same sandbox. An access check can
        # succeed even when macOS denies the write. Leave absent folders alone.
        while not directory.exists():
            directory = directory.parent
        descriptor, filename = tempfile.mkstemp(prefix=".fbn-write-check-", dir=directory)
        try:
            os.close(descriptor)
        finally:
            os.unlink(filename)
    except PermissionError:
        raise InputError("output_permission_denied", "failed") from None
    except OSError:
        raise InputError("invalid_save_destination", "failed") from None


def _inspect_or_run(args):
    capture = capture_current_session()
    cutoff = capture["completed_before"]
    checkpoint = fingerprint(capture)
    source = SessionInput(mode="in-session", source_harness="dsh", dsh_snapshot=capture["snapshot"],
                          expected_session_id=capture["session_id"], dsh_completed_before=cutoff)
    if args.action == "inspect":
        capture_session(source)
        profile = resolve_profile(source_harness="dsh")
        _check_output_directory(_policy(args, profile))
        return {"status": "ready", "cutoff": cutoff, "checkpoint": checkpoint, "questions": QUESTIONS}

    if (args.cutoff != cutoff or re.fullmatch(r"[0-9a-f]{64}", args.checkpoint) is None
            or not compare_digest(args.checkpoint, checkpoint)):
        raise InputError("source_changed_after_inspect")
    feedback = _feedback(args.feedback_json)
    profile = resolve_profile(source_harness="dsh")
    policy = _policy(args, profile)
    _check_output_directory(policy)
    executor = OpenCodeGoExecutor(profile, use_desktop_credentials=True)
    result = run_session_analysis(source, profile, policy, executor=executor,
                                  feedback_prompt=lambda _preview, _questions: feedback)
    upload = after_save(result.as_dict(), interactive=True) if result.status == "complete" else None
    return {"status": result.status, "error_code": result.error_code, "stages": result.stages,
            "saved_submission": result.saved_submission, "submission": result.submission,
            "coverage": "completed_turns_before_invocation", "upload": upload}


def main(argv=None):
    try:
        result = _inspect_or_run(_arguments(argv))
    except (DshExportError, InputError) as error:
        result = {"status": error.status, "error_code": error.code}
    except ConfigurationError as error:
        result = {"status": "failed", "error_code": error.code}
    except (OSError, ValueError, RecursionError):
        result = {"status": "failed", "error_code": "dsh_skill_processing_failed"}
    print(json.dumps(result, allow_nan=False), flush=True)
    return 0 if result["status"] in {"ready", "complete"} else 1


if __name__ == "__main__":
    sys.exit(main())
