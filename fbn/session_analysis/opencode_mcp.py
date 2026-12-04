"""Expose the FBN current-session summary as a local OpenCode tool over standard I/O."""
import json
from http.client import HTTPException
from pathlib import Path
import re
import time
import threading
import uuid

from .config import ConfigurationError, resolve_profile
from .input import MAX_BYTES, InputError, SessionInput, capture_session
from .invocation import InvocationController, preflight_output
from .live_input import LiveSessionInput
from .opencode_forms import (
    _SessionForms as OpenCodeService, _cancel_connection, _deadline_connection,
    ask_feedback, watch_session_interrupt,
)
from .output_policy import OutputPolicy
from .transports.opencode_go import OpenCodeGoExecutor


SESSION_METADATA = "ai.opencode/sessionID"
SESSION_ID = re.compile(r"ses_[A-Za-z0-9_-]{1,128}")
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
ADAPTER_VERSION = "opencode-current-session-2"
FEEDBACK_TIMEOUT = 600
# Register the local tool with this explicit host execution limit. The model
# stages and user-wait budget are separate; neither relies on a Desktop default.
EXECUTION_TIMEOUT_MS = 1_800_000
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


def export_current_session(session_id, timeout=30, cancel_event=None, client=None):
    """Read the active service, without starting a competing CLI backend."""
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


def _session_id(params):
    metadata = params.get("_meta")
    session_id = metadata.get(SESSION_METADATA) if isinstance(metadata, dict) else None
    if not isinstance(session_id, str) or SESSION_ID.fullmatch(session_id) is None:
        raise InputError("opencode_session_context_required")
    return session_id


def summarize(params, *, own_controller=None):
    completed_before = time.time_ns() // 1_000_000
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
    destination = directory / ("session-" + uuid.uuid4().hex + ".json") if directory is not None else None
    policy = OutputPolicy(save_submission=not no_save and (destination is not None or profile.default_save_submission),
                          submission_path=destination)
    preflight_output(policy)
    try:
        service = OpenCodeService()
    except (OSError, ValueError, KeyError, TypeError):
        raise InputError("opencode_service_unavailable") from None

    def feedback(request):
        # Human waiting starts when the grouped form opens, independently of
        # time spent evaluating. Automatic outcomes are not shown beforehand.
        return ask_feedback(session_id, request["payload"]["questions"],
                            time.monotonic() + controller.feedback_timeout,
                            cancel_event=controller.cancel_event, client=service)

    controller = InvocationController("opencode:" + session_id, feedback_handler=feedback,
                                      feedback_timeout=FEEDBACK_TIMEOUT)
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
    # The same authenticated service supplies source, interruption and questions.
    # Explicit session-owned forms avoid unbound legacy MCP elicitation.
    with watch_session_interrupt(session_id, controller.cancel, client=service):
        result = controller.run(source, profile, policy, executor=executor)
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


class OpenCodeSessionTool:
    """Connect exact runtime calls and cancellation to the common controller."""
    def __init__(self):
        self._lock = threading.Lock()
        self._controllers = {}
        self._cancelled = set()
        self._closed = False

    def call(self, params, request_id):
        with self._lock:
            if self._closed:
                raise InputError("cancelled")
        if params.get("name") != TOOL["name"]:
            raise InputError("unknown_tool", "failed")

        def own(controller):
            with self._lock:
                if request_id in self._controllers:
                    raise InputError("invocation_already_running")
                self._controllers[request_id] = controller
                if self._closed or request_id in self._cancelled:
                    self._cancelled.discard(request_id)
                    controller.cancel()

        try:
            return summarize(params, own_controller=own)
        finally:
            with self._lock:
                self._controllers.pop(request_id, None)
                self._cancelled.discard(request_id)

    def cancel(self, request_id):
        with self._lock:
            controller = self._controllers.get(request_id)
            if controller is None and not self._closed and len(self._cancelled) < 100:
                self._cancelled.add(request_id)
        if controller is not None:
            controller.cancel()

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            controllers = list(self._controllers.values())
            self._cancelled.clear()
        for controller in controllers:
            controller.cancel()


def main():
    from .mcp_peer import McpPeer
    tool = None
    peer = McpPeer(lambda params, request_id: tool.call(params, request_id), [TOOL],
                   {"name": "fbn-session-analysis", "version": "2.0.0"},
                   cancel_handler=lambda request_id: tool.cancel(request_id),
                   close_handler=lambda: tool.close(), feedback_unavailable_code="opencode_feedback_unavailable")
    tool = OpenCodeSessionTool()
    return peer.serve()


if __name__ == "__main__":
    raise SystemExit(main())
