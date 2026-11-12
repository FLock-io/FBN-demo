"""Expose the FBN current-session summary as a local OpenCode tool over standard I/O."""
import json
import os
from pathlib import Path
import re
import selectors
import subprocess
import sys
import time
import uuid

from .config import ConfigurationError, resolve_profile
from .input import MAX_BYTES, InputError, SessionInput
from .opencode_forms import ask_feedback
from .output_policy import OutputPolicy
from .transports.opencode_go import OpenCodeGoExecutor
from .workflow import run_session_analysis


DESKTOP_CLI = "/Applications/OpenCode.app/Contents/Resources/opencode-cli"
SESSION_METADATA = "ai.opencode/sessionID"
SESSION_ID = re.compile(r"ses_[A-Za-z0-9_-]{1,128}")
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
TOOL = {
    "name": "summarize_current_session",
    "description": "Summarize completed turns in this OpenCode Desktop conversation and ask for feedback before saving.",
    "inputSchema": {
        "type": "object",
        "properties": {
            "output_directory": {"type": "string", "description": "Optional absolute directory for the restricted summary."},
            "no_save": {"type": "boolean", "description": "Return a restricted preview without saving."},
        },
        "additionalProperties": False,
    },
}


def export_current_session(session_id, timeout=30):
    """Read the exact session into a bounded buffer. Discard native diagnostics."""
    deadline = time.monotonic() + timeout
    environment = os.environ.copy()
    environment.pop("FBN_OPENCODE_GO_API_KEY", None)
    try:
        with subprocess.Popen([DESKTOP_CLI, "session", "export", session_id], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=environment) as process:
            try:
                raw = bytearray()
                with selectors.DefaultSelector() as selector:
                    selector.register(process.stdout, selectors.EVENT_READ)
                    while True:
                        remaining = deadline - time.monotonic()
                        if remaining <= 0 or not selector.select(remaining):
                            raise InputError("opencode_export_timeout")
                        chunk = os.read(process.stdout.fileno(), min(65536, MAX_BYTES + 1 - len(raw)))
                        if not chunk:
                            break
                        raw.extend(chunk)
                        if len(raw) > MAX_BYTES:
                            raise InputError("source_too_large")
                if process.wait(timeout=max(0, deadline - time.monotonic())) != 0 or not raw:
                    raise InputError("opencode_export_failed")
            finally:
                if process.poll() is None:
                    process.kill()
    except subprocess.TimeoutExpired:
        raise InputError("opencode_export_timeout") from None
    except OSError:
        raise InputError("opencode_export_failed") from None
    return bytes(raw)


def _session_id(params):
    metadata = params.get("_meta")
    session_id = metadata.get(SESSION_METADATA) if isinstance(metadata, dict) else None
    if not isinstance(session_id, str) or SESSION_ID.fullmatch(session_id) is None:
        raise InputError("opencode_session_context_required")
    return session_id


def summarize(params):
    completed_before = time.time_ns() // 1_000_000
    feedback_deadline = time.monotonic() + 1190  # Leave time to close the form before OpenCode's 20-minute tool timeout.
    session_id = _session_id(params)
    arguments = params.get("arguments", {})
    if not isinstance(arguments, dict) or set(arguments) - TOOL["inputSchema"]["properties"].keys():
        raise InputError("invalid_arguments", "failed")
    no_save = arguments.get("no_save", False)
    directory = None
    if "output_directory" in arguments:
        path = arguments["output_directory"]
        if not isinstance(path, str) or "\x00" in path or not Path(path).is_absolute():
            raise InputError("invalid_save_destination", "failed")
        directory = Path(path)
    if type(no_save) is not bool or (no_save and directory is not None):
        raise InputError("invalid_arguments", "failed")

    profile = resolve_profile(source_harness="opencode")
    source = SessionInput(source_harness="opencode", opencode_export=export_current_session(session_id),
                          expected_session_id=session_id, opencode_completed_before=completed_before)
    destination = directory / ("session-" + uuid.uuid4().hex + ".json") if directory is not None else None
    policy = OutputPolicy(save_submission=not no_save and (destination is not None or profile.default_save_submission),
                          submission_path=destination)
    executor = OpenCodeGoExecutor(profile, use_desktop_credentials=True)

    def feedback_prompt(_preview, questions):
        return ask_feedback(session_id, questions, feedback_deadline)

    result = run_session_analysis(source, profile, policy, executor=executor, feedback_prompt=feedback_prompt)
    return {"status": result.status, "error_code": result.error_code, "submission": result.submission,
            "saved_submission": result.saved_submission, "coverage": "completed_turns_before_invocation"}


def _tool_result(params):
    try:
        result = summarize(params)
    except InputError as error:
        result = {"status": error.status, "error_code": error.code}
    except ConfigurationError as error:
        result = {"status": "failed", "error_code": error.code}
    except Exception:
        result = {"status": "failed", "error_code": "session_processing_failed"}
    return {"content": [{"type": "text", "text": json.dumps(result, allow_nan=False)}],
            "isError": result["status"] != "complete"}


def _error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def dispatch(request):
    if not isinstance(request, dict) or request.get("jsonrpc") != "2.0" or not isinstance(request.get("method"), str):
        return _error(None, -32600, "Invalid Request")
    if "id" not in request:
        return None
    request_id, method = request["id"], request["method"]
    if type(request_id) not in (int, str):
        return _error(None, -32600, "Invalid Request")
    params = request.get("params", {})
    if not isinstance(params, dict):
        return _error(request_id, -32602, "Invalid params")
    if method == "initialize":
        version = params.get("protocolVersion")
        result = {"protocolVersion": version if version in PROTOCOLS else PROTOCOLS[0], "capabilities": {"tools": {}},
                  "serverInfo": {"name": "fbn-session-analysis", "version": "1.1.0"}}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [TOOL]}
    elif method == "tools/call":
        if params.get("name") != TOOL["name"]:
            return _error(request_id, -32602, "Unknown tool")
        result = _tool_result(params)
    else:
        return _error(request_id, -32601, "Method not found")
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def main():
    for line in sys.stdin:
        try:
            request = json.loads(line)
        except ValueError:
            response = _error(None, -32700, "Parse error")
        else:
            response = dispatch(request)
        if response is not None:
            print(json.dumps(response, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
