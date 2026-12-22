"""Bounded bidirectional MCP streams shared by native harness adapters."""
from copy import deepcopy
import json
import sys
import threading
import time
import uuid

from fbn.shared.portable import use_utf8_streams
from .input import InputError
from .workflow import FeedbackPending


MAX_MESSAGE_BYTES = 1024 * 1024


class McpPeer:
    """Keep stdin on the main thread while tools await native client forms."""

    def __init__(self, tool_handler, tools, server_info, cancel_handler=None,
                 close_handler=None, input_stream=None, output_stream=None,
                 feedback_unavailable_code="feedback_unavailable"):
        self.tool_handler = tool_handler
        self.tools = deepcopy(tools)
        self.server_info = deepcopy(server_info)
        self.cancel_handler = cancel_handler
        self.close_handler = close_handler
        use_utf8_streams()
        self.input = input_stream or sys.stdin
        self.output = output_stream or sys.stdout
        self.feedback_unavailable_code = feedback_unavailable_code
        self.client_elicitation = False
        self._write_lock = threading.Lock()
        self._pending = {}
        self._pending_lock = threading.Lock()
        self._workers = set()
        self._active_request_ids = set()
        self._worker_lock = threading.Lock()
        self._closed = threading.Event()
        self._close_lock = threading.Lock()
        self._cleanup_done = False

    def send(self, message):
        line = json.dumps(message, ensure_ascii=False, allow_nan=False)
        with self._write_lock:
            if self._closed.is_set():
                return False
            try:
                self.output.write(line + "\n")
                self.output.flush()
            except (BrokenPipeError, OSError):
                self._closed.set()
                return False
        return True

    def request(self, method, params, parent_id, cancelled, timeout=600):
        if not self.client_elicitation:
            raise InputError(self.feedback_unavailable_code)
        request_id = "fbn-feedback-" + uuid.uuid4().hex
        event, holder = threading.Event(), {}
        with self._pending_lock:
            self._pending[request_id] = (event, holder, parent_id, cancelled)
        self.send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        try:
            while not event.wait(0.1):
                if cancelled.is_set() or self._closed.is_set() or time.monotonic() >= deadline:
                    self.send({"jsonrpc": "2.0", "method": "notifications/cancelled",
                               "params": {"requestId": request_id, "reason": "FBN run ended"}})
                    raise FeedbackPending()
            if "error" in holder:
                raise FeedbackPending()
            return holder.get("result")
        finally:
            with self._pending_lock:
                self._pending.pop(request_id, None)

    def _cancel(self, request_id):
        if self.cancel_handler is not None:
            self.cancel_handler(request_id)
        with self._pending_lock:
            pending = list(self._pending.items())
        for identifier, (event, holder, owner, cancelled) in pending:
            if request_id in (identifier, owner):
                cancelled.set()
                holder["error"] = {"code": -32800}
                event.set()

    def _call(self, request):
        request_id = request["id"]
        try:
            value = self.tool_handler(request.get("params", {}), request_id)
            error = value.get("status") in {"failed", "deferred"}
        except InputError as exc:
            value, error = {"status": exc.status, "error_code": exc.code}, True
        except FeedbackPending:
            value, error = {"status": "deferred", "error_code": "feedback_required"}, True
        except Exception:
            value, error = {"status": "failed", "error_code": "native_adapter_failed"}, True
        self.send({"jsonrpc": "2.0", "id": request_id, "result": {
            "content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False, allow_nan=False)}],
            "isError": error}})

    def _worker(self, request):
        try:
            self._call(request)
        finally:
            with self._worker_lock:
                self._workers.discard(threading.current_thread())
                self._active_request_ids.discard(request["id"])

    def close(self):
        with self._close_lock:
            if self._cleanup_done:
                return
            self._cleanup_done = True
        self._closed.set()
        with self._worker_lock:
            active_requests = list(self._active_request_ids)
        if self.close_handler is not None:
            try:
                self.close_handler()
            except Exception:
                pass
        # Cover a worker still preparing its controller when close_handler ran.
        # The adapter records this cancellation and applies it on registration.
        if self.cancel_handler is not None:
            for request_id in active_requests:
                try:
                    self.cancel_handler(request_id)
                except Exception:
                    pass
        with self._pending_lock:
            pending = list(self._pending.values())
        for event, holder, _, cancelled in pending:
            cancelled.set()
            holder["error"] = {"code": -32800}
            event.set()
        # Workers never read stdin; cancellation wakes their form waits. No
        # post-close stdout writes can race interpreter buffered-IO shutdown.
        deadline = time.monotonic() + 5
        with self._worker_lock:
            workers = list(self._workers)
        for worker in workers:
            worker.join(max(0, deadline - time.monotonic()))

    def serve(self):
        try:
            while not self._closed.is_set():
                try:
                    line = self.input.readline(MAX_MESSAGE_BYTES + 1)
                except (OSError, UnicodeError):
                    return 1
                if not line:
                    return 0
                if len(line.encode("utf-8")) > MAX_MESSAGE_BYTES or not line.endswith("\n"):
                    return 1
                try:
                    request = json.loads(line)
                    if not isinstance(request, dict):
                        return 1
                except ValueError:
                    return 1
                method, request_id = request.get("method"), request.get("id")
                if request_id is not None and type(request_id) not in (str, int):
                    return 1
                if "params" in request and not isinstance(request["params"], dict):
                    return 1
                if method is None:
                    with self._pending_lock:
                        pending = self._pending.get(request_id)
                    if pending:
                        event, holder, _, _ = pending
                        holder.update(request)
                        event.set()
                    continue
                if method == "notifications/cancelled":
                    self._cancel(request.get("params", {}).get("requestId"))
                elif method == "initialize":
                    capabilities = request.get("params", {}).get("capabilities", {})
                    if not isinstance(capabilities, dict):
                        return 1
                    self.client_elicitation = "elicitation" in capabilities
                    self.send({"jsonrpc": "2.0", "id": request_id, "result": {
                        "protocolVersion": request.get("params", {}).get("protocolVersion", "2025-11-25"),
                        "capabilities": {"tools": {}}, "serverInfo": self.server_info}})
                elif method == "tools/list":
                    self.send({"jsonrpc": "2.0", "id": request_id, "result": {"tools": self.tools}})
                elif method == "tools/call" and request_id is not None:
                    with self._worker_lock:
                        if request_id in self._active_request_ids:
                            # Reusing an active id makes cancellation ownership
                            # ambiguous. Close without dispatching another chat.
                            return 1
                        if len(self._workers) >= 32:
                            self.send({"jsonrpc": "2.0", "id": request_id,
                                       "error": {"code": -32000, "message": "FBN tool capacity reached"}})
                            continue
                        worker = threading.Thread(target=self._worker, args=(request,), daemon=True)
                        self._active_request_ids.add(request_id)
                        self._workers.add(worker)
                    worker.start()
                elif method == "ping":
                    self.send({"jsonrpc": "2.0", "id": request_id, "result": {}})
                elif request_id is not None:
                    self.send({"jsonrpc": "2.0", "id": request_id,
                               "error": {"code": -32601, "message": "Unsupported method"}})
            return 0
        finally:
            self.close()
