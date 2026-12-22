"""Run current-session analysis directly from a locally installed OpenCode skill."""
import argparse
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import signal
import sys
import threading
import time
import uuid

from fbn.shared.portable import use_utf8_streams
from .config import ConfigurationError, resolve_profile
from .input import MAX_BYTES, InputError, SessionInput, capture_session
from .invocation import InvocationController, preflight_output
from .live_input import LiveSessionInput
from .opencode_forms import (
    _SessionForms as OpenCodeService, _cancel_connection, _deadline_connection,
    ask_choice, ask_feedback, watch_session_interrupt,
)
from .output_policy import OutputPolicy, OutputPolicyError
from .transports.opencode_go import OpenCodeGoExecutor
from .upload import after_save, resolve_interactively
from .workflow import FeedbackPending


SESSION_ENV = "OPENCODE_SESSION_ID"
SESSION_ID = re.compile(r"ses_[A-Za-z0-9_-]{1,128}")
ADAPTER_VERSION = "opencode-local-skill-1"
FEEDBACK_TIMEOUT = 600
UPLOAD_QUESTION_TIMEOUT = 300


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise InputError("invalid_arguments", "failed")


def export_current_session(session_id, timeout=30, cancel_event=None, client=None):
    """Read the active service without starting a competing CLI backend."""
    if not isinstance(session_id, str) or SESSION_ID.fullmatch(session_id) is None:
        raise InputError("opencode_session_context_required")
    if timeout <= 0:
        raise InputError("opencode_export_timeout")
    if cancel_event is not None and cancel_event.is_set():
        raise InputError("cancelled")
    expired = None
    try:
        service = client or OpenCodeService()
        with _cancel_connection(service, cancel_event), _deadline_connection(service, timeout) as expired, service.response(
                "GET", "/api/experimental/session/%s/export" % session_id, timeout=timeout) as response:
            raw = response.read(MAX_BYTES + 1)
        if expired.is_set():
            raise InputError("opencode_export_timeout")
        if len(raw) > MAX_BYTES:
            raise InputError("source_too_large")
        if not raw:
            raise InputError("opencode_export_failed")
    except InputError:
        raise
    except TimeoutError:
        raise InputError("opencode_export_timeout") from None
    except (OSError, HTTPException, ValueError, KeyError, TypeError):
        if expired is not None and expired.is_set():
            raise InputError("opencode_export_timeout") from None
        raise InputError("opencode_export_failed") from None
    return raw


def _session_id(environ=None):
    source = os.environ if environ is None else environ
    session_id = source.get(SESSION_ENV)
    if not isinstance(session_id, str) or SESSION_ID.fullmatch(session_id) is None:
        raise InputError("opencode_session_context_required")
    return session_id


def _run_with_signals(controller, source, profile, policy, *, executor):
    previous = {}

    def interrupted(_signum, _frame):
        controller.cancel()

    try:
        if threading.current_thread() is threading.main_thread():
            for signum in (signal.SIGINT, signal.SIGTERM):
                previous[signum] = signal.signal(signum, interrupted)
        return controller.run(source, profile, policy, executor=executor)
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def summarize(*, no_save=False, output_directory=None, session_name=None,
              environ=None, event_sink=None, own_controller=None):
    completed_before = time.time_ns() // 1_000_000
    session_id = _session_id(environ)
    if type(no_save) is not bool:
        raise InputError("invalid_arguments", "failed")
    directory = None
    if output_directory is not None:
        path = str(output_directory)
        if not path or "\x00" in path or not Path(path).is_absolute():
            raise InputError("invalid_save_destination", "failed")
        directory = Path(path)
    if no_save and directory is not None:
        raise InputError("invalid_arguments", "failed")

    profile = resolve_profile(source_harness="opencode")
    destination = directory / ("session-" + uuid.uuid4().hex + ".json") if directory is not None else None
    policy = OutputPolicy(
        save_submission=not no_save and (destination is not None or profile.default_save_submission),
        submission_path=destination,
        session_name=session_name or "opencode-session",
    )
    preflight_output(policy)
    try:
        service = OpenCodeService()
    except (OSError, ValueError, KeyError, TypeError):
        raise InputError("opencode_service_unavailable") from None

    feedback_started = threading.Event()
    feedback_done = threading.Event()

    def feedback(request):
        # Human waiting starts when the grouped form opens, independently of
        # time spent evaluating. Automatic outcomes are not shown beforehand.
        feedback_started.set()
        try:
            return ask_feedback(session_id, request["payload"]["questions"],
                                time.monotonic() + controller.feedback_timeout,
                                cancel_event=controller.cancel_event, client=service)
        finally:
            feedback_done.set()

    def choose(question):
        # The upload question uses the same native, session-owned form as feedback.
        try:
            return ask_choice(session_id, question, time.monotonic() + UPLOAD_QUESTION_TIMEOUT, client=service)
        except FeedbackPending:
            return None

    controller = InvocationController(
        "opencode:" + session_id, event_sink=event_sink, feedback_handler=feedback,
        feedback_timeout=FEEDBACK_TIMEOUT,
        upload_handler=lambda result: resolve_interactively(after_save(result, interactive=True), choose))
    if own_controller is not None:
        own_controller(controller)

    def read(max_chars):
        # Query the same native session and the same frozen cutoff again before
        # publication. Later appended turns are outside the selected prefix.
        raw = export_current_session(session_id, cancel_event=controller.cancel_event, client=service)
        return capture_session(SessionInput(source_harness="opencode", opencode_export=raw,
                               expected_session_id=session_id, opencode_completed_before=completed_before), max_chars)

    source = LiveSessionInput(source_harness="opencode", reader=read,
                              adapter_identity=ADAPTER_VERSION)
    executor = OpenCodeGoExecutor(profile, use_desktop_credentials=True)
    # The same authenticated service supplies source, interruption and native forms.
    try:
        with watch_session_interrupt(session_id, controller.cancel, client=service):
            result = _run_with_signals(controller, source, profile, policy, executor=executor)
    finally:
        controller.cancel()
        if feedback_started.is_set():
            # Let the daemon feedback thread finish its DELETE cleanup before process exit.
            feedback_done.wait(timeout=3)
    return {"status": result.status, "error_code": result.error_code, "submission": result.submission,
            "saved_submission": result.saved_submission, "coverage": "completed_turns_before_invocation",
            "upload": result.upload}


def inspect_current_session(*, environ=None):
    """Verify host session binding and frozen completed turns without evaluating or saving."""
    completed_before = time.time_ns() // 1_000_000
    session_id = _session_id(environ)
    try:
        service = OpenCodeService()
    except (OSError, ValueError, KeyError, TypeError):
        raise InputError("opencode_service_unavailable") from None
    raw = export_current_session(session_id, client=service)
    captured = capture_session(SessionInput(
        source_harness="opencode", opencode_export=raw,
        expected_session_id=session_id, opencode_completed_before=completed_before))
    turns = captured["summary"].get("usage", {}).get("turns")
    return {"status": "ready", "work_turns": turns if type(turns) is int else None,
            "evaluator_requests_performed": 0}


def main(argv=None, *, environ=None, output_stream=None):
    use_utf8_streams()
    outgoing = output_stream if output_stream is not None else sys.stdout

    def emit(payload):
        outgoing.write(json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n")
        outgoing.flush()

    try:
        parser = _Parser(description=__doc__)
        parser.add_argument("--inspect", action="store_true",
                            help="Check current-session binding without evaluation or writes.")
        parser.add_argument("--no-save-submission", action="store_true",
                            help="Return a restricted preview without saving.")
        parser.add_argument("--output-directory", type=Path,
                            help="Absolute directory for the restricted report.")
        parser.add_argument("--session-name",
                            help="Optional descriptive local filename label.")
        args = parser.parse_args(argv)
        if args.inspect:
            emit(inspect_current_session(environ=environ))
            return 0
        result = summarize(
            no_save=args.no_save_submission,
            output_directory=args.output_directory,
            session_name=args.session_name,
            environ=environ,
        )
        emit(result)
        if result["status"] == "complete":
            return 0
        return 130 if result.get("error_code") == "cancelled" else 1
    except KeyboardInterrupt:
        emit({"status": "deferred", "error_code": "cancelled"})
        return 130
    except InputError as error:
        emit({"status": error.status, "error_code": error.code})
        return 1
    except ConfigurationError as error:
        emit({"status": "failed", "error_code": error.code})
        return 1
    except OutputPolicyError:
        emit({"status": "failed", "error_code": "invalid_save_destination"})
        return 1
    except Exception:
        emit({"status": "failed", "error_code": "session_processing_failed"})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
