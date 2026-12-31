"""Opt-in process-stream transport; legacy CLI and Pi exchange are unchanged."""
import json
import os
import sys
import threading
import uuid

from fbn.shared.portable import use_utf8_streams, wait_readable
from .input import InputError, MAX_BYTES
from .invocation import InvocationController, PROTOCOL_VERSION, ProtocolError


MAX_CONTROL_BYTES = 65536


def _parse_line(line, limit):
    if not line:
        return None
    if (len(line) > limit or isinstance(line, str) and len(line.encode("utf-8")) > limit
            or not line.endswith(b"\n" if isinstance(line, bytes) else "\n")):
        raise ProtocolError("runner_message_too_large_or_incomplete")
    try:
        value = json.loads(line)
        if type(value) is not dict:
            raise ValueError()
        return value
    except (UnicodeError, ValueError):
        raise ProtocolError() from None


def read_message(stream, limit=MAX_CONTROL_BYTES):
    return _parse_line(stream.readline(limit + 1), limit)


class _MessageReader:
    """Interruptible framing without a daemon holding stdin's buffered lock."""
    def __init__(self, stream):
        self.stream = stream
        self.buffer = bytearray()
        try:
            self.fd = stream.fileno()
        except (AttributeError, OSError, ValueError):
            self.fd = None

    def read(self, limit, stopped=None):
        if self.fd is None:
            if stopped is not None and stopped.is_set():
                return None
            return read_message(self.stream, limit)
        while True:
            newline = self.buffer.find(b"\n")
            if newline >= 0:
                line = bytes(self.buffer[:newline + 1])
                del self.buffer[:newline + 1]
                return _parse_line(line, limit)
            if len(self.buffer) > limit:
                raise ProtocolError("runner_message_too_large_or_incomplete")
            if stopped is not None and stopped.is_set():
                return None
            if not wait_readable(self.fd, 0.1):
                continue
            chunk = os.read(self.fd, min(65536, limit + 1 - len(self.buffer)))
            if not chunk:
                if self.buffer:
                    raise ProtocolError("runner_message_too_large_or_incomplete")
                return None
            self.buffer.extend(chunk)


def serve(factory, input_stream=None, output_stream=None, feedback_timeout=600):
    """Run one host-bound invocation without a payload file or background daemon.

    The factory validates a private bootstrap payload, and returns source,
    profile, policy, context_key and optionally executor. It receives the
    controller so a native source reader can request host revalidation.
    """
    use_utf8_streams()
    incoming = input_stream if input_stream is not None else sys.stdin.buffer
    outgoing = output_stream if output_stream is not None else sys.stdout
    output_lock = threading.Lock()
    reader = _MessageReader(incoming)
    stopped = threading.Event()
    listener = None

    def emit(message):
        encoded = json.dumps(message, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
        with output_lock:
            outgoing.write(encoded)
            outgoing.flush()

    controller = InvocationController("bootstrap:" + str(uuid.uuid4()), event_sink=emit,
                                      feedback_timeout=feedback_timeout)
    try:
        message = reader.read(MAX_BYTES)
        if (message is None or set(message) != {"protocol_version", "event", "payload"}
                or type(message["protocol_version"]) is not int or message["protocol_version"] != PROTOCOL_VERSION
                or message["event"] != "start" or type(message["payload"]) is not dict):
            raise ProtocolError("invalid_runner_start")
        invocation = factory(message["payload"], controller)
        if (type(invocation) is not dict or not {"source", "profile", "policy", "context_key"} <= set(invocation)
                or set(invocation) - {"source", "profile", "policy", "context_key", "executor", "attempts",
                                      "upload_handler"}
                or not isinstance(invocation["context_key"], str) or not invocation["context_key"]):
            raise ProtocolError("invalid_runner_factory")
        controller.context_key = invocation.pop("context_key")
        message = None

        def receive():
            try:
                while not controller._terminal:
                    # Verification may carry a bounded native snapshot; other
                    # control messages are restricted to the smaller limit.
                    reply = reader.read(MAX_BYTES, stopped)
                    if reply is None:
                        if not stopped.is_set():
                            controller.cancel("feedback_required")
                        return
                    if reply.get("event") != "verify" and len(json.dumps(reply).encode("utf-8")) > MAX_CONTROL_BYTES:
                        raise ProtocolError("runner_message_too_large_or_incomplete")
                    controller.receive(reply)
                    reply = None
            except InputError as error:
                controller.cancel(error.code, error.status)
            except Exception:
                controller.cancel("runner_input_failed", "failed")

        # Start reading only after 'started' has reached the host, which knows
        # the generated run id before it can submit a command.
        started = threading.Event()
        original_sink = controller.event_sink

        def sink(event):
            original_sink(event)
            if event["event"] == "started":
                started.set()

        controller.event_sink = sink

        def listen():
            started.wait()
            if not stopped.is_set():
                receive()

        listener = threading.Thread(target=listen, daemon=True, name="fbn-runner-input")
        listener.start()
        result = controller.run(**invocation)
        return 0 if result.status == "complete" else 1
    except Exception as error:
        code = error.code if isinstance(error, InputError) else "runner_failed"
        status = error.status if isinstance(error, InputError) else "failed"
        try:
            emit({"protocol_version": PROTOCOL_VERSION, "run_id": controller.run_id,
                  "event": status, "payload": {"status": status, "error_code": code}})
        except (OSError, ValueError):
            pass
        return 1
    finally:
        stopped.set()
        if listener is not None:
            started.set()
            listener.join(timeout=1)
