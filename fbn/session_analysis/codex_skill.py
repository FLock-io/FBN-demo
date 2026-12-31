"""Run current-chat analysis directly from a locally installed Codex skill."""
import argparse
import json
import os
from pathlib import Path
import signal
import sys
import threading
import uuid

from fbn.shared.portable import use_utf8_streams, wait_readable
from .codex_context import resolve_codex_context
from .config import ConfigurationError, resolve_profile
from .input import InputError
from .invocation import InvocationController, PROTOCOL_VERSION, preflight_output
from .live_input import LiveSessionInput
from .output_policy import OutputPolicy, OutputPolicyError
from .submission import validate_feedback
from .upload import after_save
from .workflow import FeedbackPending


ADAPTER_VERSION = "codex-local-skill-1"
MAX_FEEDBACK_BYTES = 65536
FEEDBACK_FIELDS = {"will_use", "happy_with_work", "worked_score"}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise InputError("invalid_arguments", "failed")


def _feedback_value(line):
    if not line:
        raise FeedbackPending()
    newline = b"\n" if isinstance(line, bytes) else "\n"
    if (not line.endswith(newline) or len(line) > MAX_FEEDBACK_BYTES
            or isinstance(line, str) and len(line.encode("utf-8")) > MAX_FEEDBACK_BYTES):
        raise InputError("invalid_feedback", "failed")
    try:
        value = json.loads(line)
        if value is not None and (type(value) is not dict or set(value) != FEEDBACK_FIELDS):
            raise ValueError()
        validate_feedback(value)
        return value
    except (ValueError, UnicodeError, TypeError):
        raise InputError("invalid_feedback", "failed") from None


def _read_feedback(stream, cancelled):
    """Read one explicit answer without leaving a buffered stdin lock behind."""
    try:
        descriptor = stream.fileno()
    except (AttributeError, OSError, ValueError):
        if cancelled.is_set():
            raise FeedbackPending()
        return _feedback_value(stream.readline(MAX_FEEDBACK_BYTES + 1))
    pending = bytearray()
    while not cancelled.is_set():
        if not wait_readable(descriptor, 0.1):
            continue
        chunk = os.read(descriptor, min(4096, MAX_FEEDBACK_BYTES + 1 - len(pending)))
        if not chunk:
            return _feedback_value(bytes(pending))
        pending.extend(chunk)
        end = pending.find(b"\n")
        if end >= 0:
            return _feedback_value(bytes(pending[:end + 1]))
        if len(pending) > MAX_FEEDBACK_BYTES:
            raise InputError("invalid_feedback", "failed")
    raise FeedbackPending()


def _run(controller, source, profile, policy):
    previous = {}

    def interrupted(signum, frame):
        # Cancellation is checked by the worker and workflow checkpoints.
        # Do not unwind an atomic publication after its file is already saved.
        controller.cancel()

    try:
        if threading.current_thread() is threading.main_thread():
            for signum in (signal.SIGINT, signal.SIGTERM):
                previous[signum] = signal.signal(signum, interrupted)
        return controller.run(source, profile, policy)
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def main(argv=None, *, input_stream=None, output_stream=None):
    use_utf8_streams()
    incoming = input_stream if input_stream is not None else sys.stdin
    outgoing = output_stream if output_stream is not None else sys.stdout
    output_lock = threading.Lock()
    controller = None

    def emit(value):
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
        with output_lock:
            outgoing.write(encoded)
            outgoing.flush()

    def failed(status, code):
        emit({"protocol_version": PROTOCOL_VERSION,
              "event": status, "payload": {"status": status, "error_code": code}})

    try:
        parser = _Parser(description=__doc__)
        parser.add_argument("--inspect", action="store_true", help="Check current-chat binding without evaluation or writes.")
        parser.add_argument("--no-save-submission", action="store_true", help="Return a restricted preview without saving.")
        parser.add_argument("--output-directory", type=Path, help="Absolute directory for the restricted report.")
        parser.add_argument("--session-name", help="Optional descriptive local filename label.")
        args = parser.parse_args(argv)
        directory = args.output_directory
        if (directory is not None and (not directory.is_absolute() or "\x00" in str(directory))
                or args.no_save_submission and directory is not None):
            raise InputError("invalid_save_destination", "failed")
        context = resolve_codex_context()
        profile = resolve_profile(source_harness="codex")
        source = LiveSessionInput(source_harness="codex", session_file=context.path,
                                  reader=context.reader, adapter_identity=ADAPTER_VERSION)
        if args.inspect:
            captured = source.capture_normalized()
            turns = captured["summary"].get("usage", {}).get("turns")
            emit({"status": "ready", "work_turns": turns if type(turns) is int else None,
                  "evaluator_requests_performed": 0})
            return 0
        destination = directory / ("session-" + uuid.uuid4().hex + ".json") if directory is not None else None
        policy = OutputPolicy(save_submission=not args.no_save_submission
                              and (destination is not None or profile.default_save_submission),
                              submission_path=destination, session_name=args.session_name or "codex-session")
        preflight_output(policy)

        def feedback(request):
            return _read_feedback(incoming, controller.cancel_event)

        controller = InvocationController("codex-local:" + context.session_id,
                                          event_sink=emit, feedback_handler=feedback,
                                          upload_handler=lambda result: after_save(result, interactive=True))
        result = _run(controller, source, profile, policy)
        return 0 if result.status == "complete" else 130 if result.error_code == "cancelled" else 1
    except KeyboardInterrupt:
        if controller is not None:
            controller.cancel()
        failed("deferred", "cancelled")
        return 130
    except InputError as error:
        failed(error.status, error.code)
        return 1
    except ConfigurationError as error:
        failed("failed", error.code)
        return 1
    except OutputPolicyError:
        failed("failed", "invalid_save_destination")
        return 1
    except Exception:
        failed("failed", "invocation_failed")
        return 1
    finally:
        if controller is not None:
            controller.cancel()


if __name__ == "__main__":
    raise SystemExit(main())
