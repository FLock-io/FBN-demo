"""Run the shared FBN workflow for a snapshot from the DSH desktop plugin."""
import json
from pathlib import Path
import sys
from uuid import uuid4

from .config import ConfigurationError, resolve_profile
from .input import MAX_BYTES, InputError, SessionInput
from .output_policy import OutputPolicy
from .transports.opencode_go import OpenCodeGoExecutor
from .workflow import FeedbackPending, run_session_analysis


def _read_line(stream, limit):
    line = stream.readline(limit + 1)
    if not line:
        raise EOFError()
    if len(line) > limit or not line.endswith(b"\n"):
        raise ValueError("invalid protocol line")
    return json.loads(line)


def run(stream, emit):
    try:
        request = _read_line(stream, MAX_BYTES + 8192)
        required = {"snapshot", "session_id", "completed_before"}
        if not isinstance(request, dict) or not required <= request.keys() or request.keys() - (
            required | {"output_directory", "no_save"}
        ):
            raise InputError("invalid_dsh_request", "failed")
        no_save = request.get("no_save", False)
        directory = request.get("output_directory")
        if type(no_save) is not bool or (directory is not None and (
            not isinstance(directory, str) or "\x00" in directory or not Path(directory).is_absolute() or no_save
        )):
            raise InputError("invalid_save_destination", "failed")
        destination = Path(directory) / ("dsh-" + uuid4().hex + ".json") if directory is not None else None
        profile = resolve_profile(source_harness="dsh")
        source = SessionInput(mode="in-session", source_harness="dsh", dsh_snapshot=request["snapshot"],
                              expected_session_id=request["session_id"],
                              dsh_completed_before=request["completed_before"])
        policy = OutputPolicy(save_submission=not no_save and (destination is not None or profile.default_save_submission),
                              submission_path=destination, session_name="dsh")

        def feedback_prompt(_preview, questions):
            emit({"event": "feedback", "questions": questions})
            try:
                feedback = _read_line(stream, 8192)
            except EOFError:
                raise FeedbackPending() from None
            except ValueError:
                raise InputError("invalid_feedback", "failed") from None
            return feedback

        executor = OpenCodeGoExecutor(profile, use_desktop_credentials=True)
        result = run_session_analysis(source, profile, policy, executor=executor, feedback_prompt=feedback_prompt)
        emit({"event": "result", "status": result.status, "error_code": result.error_code,
              "saved_submission": result.saved_submission, "submission": result.submission,
              "coverage": "completed_turns_before_invocation"})
        return 0 if result.status == "complete" else 1
    except (EOFError, ValueError, RecursionError) as error:
        code = error.code if isinstance(error, (InputError, ConfigurationError)) else "invalid_dsh_request"
        status = error.status if isinstance(error, InputError) else "failed"
        emit({"event": "result", "status": status, "error_code": code})
        return 1


def main():
    def emit(record):
        print(json.dumps(record, allow_nan=False), flush=True)

    return run(sys.stdin.buffer, emit)


if __name__ == "__main__":
    sys.exit(main())
