"""Collect feedback through a native OpenCode form owned by the invoking session."""
from base64 import b64encode
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
import socket
import threading
import time
from urllib.parse import urlencode, urlsplit

from .input import InputError
from .workflow import FeedbackPending


FEEDBACK_CHOICES = {
    "will_use": {"Yes": True, "No": False, "Skip": None},
    "happy_with_work": {"Positive": "positive", "Neutral": "neutral", "Negative": "negative", "Skip": None},
    "worked_score": {**{str(score): score for score in range(1, 6)}, "Skip": None},
}
FORM_EVENTS = ("form.replied", "form.cancelled", "session.execution.interrupted")
MAX_RESPONSE = 64 * 1024


class _SessionForms:
    def __init__(self):
        self._connections = set()
        self._lock = threading.Lock()
        state = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
        service = json.loads((state / "opencode" / "service.json").read_bytes())
        endpoint = urlsplit(service["url"])
        self.host, self.port = endpoint.hostname, endpoint.port
        if (endpoint.scheme != "http" or self.host not in {"localhost", "127.0.0.1", "::1"}
                or not self.port or endpoint.username is not None or endpoint.path not in ("", "/")
                or endpoint.query or endpoint.fragment):
            raise ValueError("Unsupported local OpenCode service address")
        password = service["password"]
        if not isinstance(password, str) or not password:
            raise ValueError("Missing local OpenCode service credential")
        authorization = b64encode(("opencode:" + password).encode()).decode("ascii")
        self.headers = {"Authorization": "Basic " + authorization, "Content-Type": "application/json"}

    @contextmanager
    def response(self, method, path, body=None, timeout=10, accept="application/json"):
        connection = HTTPConnection(self.host, self.port, timeout=timeout)
        with self._lock:
            self._connections.add(connection)
        try:
            connection.request(method, path, body, {**self.headers, "Accept": accept})
            with connection.getresponse() as response:
                if response.status not in (200, 204):
                    raise ValueError("OpenCode rejected the form request")
                yield response
        finally:
            connection.close()
            with self._lock:
                self._connections.discard(connection)

    def close(self):
        """Wake a blocked local event reader on cancellation or host teardown."""
        with self._lock:
            connections = list(self._connections)
        for connection in connections:
            try:
                if connection.sock is not None:
                    connection.sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                connection.close()
            except OSError:
                pass

    def request(self, method, path, payload=None):
        body = json.dumps(payload).encode() if payload is not None else None
        with self.response(method, path, body) as response:
            if response.status == 204:
                return None
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise ValueError("OpenCode form response exceeded the size limit")
            return json.loads(raw)["data"]


def _form(questions):
    if [question["field"] for question in questions] != list(FEEDBACK_CHOICES):
        raise ValueError("Invalid OpenCode feedback questions")
    fields = []
    for question in questions:
        field = question["field"]
        choices = [{"value": label, "label": label} for label in FEEDBACK_CHOICES[field]]
        fields.append({"key": field, "type": "string", "title": question["question"], "options": choices,
                       "custom": False, **({"description": question["scale"]} if "scale" in question else {})})
    return {"title": "Feedback on the summarized work", "fields": fields,
            "metadata": {"kind": "mcp-elicitation", "server": "fbn",
                         "message": "Rate the original work in this conversation. You can skip any question."}}


def _answers(answer):
    if not isinstance(answer, dict) or set(answer) != set(FEEDBACK_CHOICES):
        raise ValueError("Invalid OpenCode feedback answer")
    result = {}
    for field, choices in FEEDBACK_CHOICES.items():
        selected = answer[field]
        if not isinstance(selected, str) or selected not in choices:
            raise ValueError("Invalid OpenCode feedback choice")
        result[field] = choices[selected]
    return result if any(value is not None for value in result.values()) else None


def _settled_state(client, form_path, events, session_id, form_id, deadline):
    while True:
        detail = client.request("GET", form_path)
        if detail["id"] != form_id or detail["sessionID"] != session_id:
            raise ValueError("OpenCode returned a different feedback form")
        if detail["state"]["status"] != "pending":
            return detail["state"]
        while time.monotonic() < deadline:
            line = events.readline(MAX_RESPONSE)
            if not line:
                raise FeedbackPending()
            if not line.startswith(b"data:"):
                continue
            event = json.loads(line[5:])
            data = event.get("data", {})
            if not isinstance(data, dict) or data.get("sessionID") != session_id:
                continue
            if event.get("type") == "session.execution.interrupted":
                raise FeedbackPending()
            if data.get("id") == form_id and event.get("type") in FORM_EVENTS[:2]:
                break
        else:
            raise FeedbackPending()


@contextmanager
def watch_session_interrupt(session_id, cancel, *, client=None):
    """Subscribe before capture so interruptions cancel evaluation as well."""
    ready, stopped = threading.Event(), threading.Event()
    service = client
    startup_error = []

    def watch():
        nonlocal service
        try:
            service = service or _SessionForms()
            path = "/api/event?" + urlencode({"types": "session.execution.interrupted"})
            with service.response("GET", path, timeout=1800, accept="text/event-stream") as events:
                ready.set()
                while not stopped.is_set():
                    line = events.readline(MAX_RESPONSE + 1)
                    if not line or len(line) > MAX_RESPONSE:
                        if not stopped.is_set():
                            cancel()
                        return
                    if line.startswith(b"data:"):
                        event = json.loads(line[5:])
                        if (event.get("type") == "session.execution.interrupted"
                                and event.get("data", {}).get("sessionID") == session_id):
                            cancel()
                            return
        except (OSError, HTTPException, ValueError, TypeError, KeyError, AttributeError):
            if not ready.is_set():
                startup_error.append(True)
            elif not stopped.is_set():
                cancel()
        finally:
            ready.set()

    worker = threading.Thread(target=watch, name="fbn-opencode-interrupt", daemon=True)
    worker.start()
    try:
        if not ready.wait(10) or startup_error:
            raise InputError("opencode_interrupt_unavailable")
        yield
    finally:
        stopped.set()
        if service is not None:
            service.close()
        worker.join(timeout=1)


@contextmanager
def _cancel_connection(client, cancel_event):
    stopped = threading.Event()
    worker = None
    if cancel_event is not None:
        def wake():
            while not stopped.is_set():
                if cancel_event.wait(0.25):
                    try:
                        client.close()
                    except Exception:
                        pass
                    return
        worker = threading.Thread(target=wake, name="fbn-opencode-form-cancel", daemon=True)
        worker.start()
    try:
        yield
    finally:
        stopped.set()
        if worker is not None:
            worker.join(timeout=0.5)


@contextmanager
def _deadline_connection(client, seconds):
    """An absolute deadline also stops a stream that dribbles partial lines."""
    expired = threading.Event()

    def timeout():
        expired.set()
        try:
            client.close()
        except Exception:
            pass

    timer = threading.Timer(max(0, seconds), timeout)
    timer.daemon = True
    timer.start()
    try:
        yield expired
    finally:
        timer.cancel()
        # Finish a callback already racing cancellation before finally opens
        # the DELETE connection for the pending form.
        if threading.current_thread() is not timer:
            timer.join(timeout=1)


def ask_feedback(session_id, questions, deadline, *, cancel_event=None, client=None):
    """Wait for an answer or dismissal from the session that started the report."""
    try:
        form = _form(questions)
    except (ValueError, TypeError, KeyError):
        raise InputError("opencode_feedback_unavailable") from None
    answer = _ask_form(session_id, form, deadline, cancel_event=cancel_event, client=client)
    try:
        return _answers(answer)
    except ValueError:
        raise InputError("opencode_feedback_unavailable") from None


def ask_choice(session_id, question, deadline, *, cancel_event=None, client=None):
    """Ask one single-choice question (an upload decision); return its value.

    Dismissal, interruption or expiry raises FeedbackPending: never an answer.
    """
    labels = [answer["label"] for answer in question["answers"]]
    form = {"title": question["question"],
            "fields": [{"key": question["field"], "type": "string", "title": question["question"],
                        "description": question["detail"], "custom": False,
                        "options": [{"value": label, "label": label} for label in labels]}],
            "metadata": {"kind": "mcp-elicitation", "server": "fbn", "message": question["detail"]}}
    answer = _ask_form(session_id, form, deadline, cancel_event=cancel_event, client=client)
    if not isinstance(answer, dict) or set(answer) != {question["field"]} or answer[question["field"]] not in labels:
        raise InputError("opencode_feedback_unavailable")
    return next(item["value"] for item in question["answers"] if item["label"] == answer[question["field"]])


def _ask_form(session_id, form_body, deadline, *, cancel_event=None, client=None):
    """Open one native form for the session and return its raw answer object."""
    form_path = None
    expired = None
    try:
        client = client or _SessionForms()
        if cancel_event is not None and cancel_event.is_set():
            raise FeedbackPending()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise FeedbackPending()
        event_path = "/api/event?" + urlencode([("types", event) for event in FORM_EVENTS])
        with _cancel_connection(client, cancel_event), _deadline_connection(client, remaining) as expired, client.response(
                "GET", event_path, timeout=remaining, accept="text/event-stream") as events:
            path = f"/api/session/{session_id}/form"
            form = client.request("POST", path, form_body)
            form_id = form["id"]
            if form["sessionID"] != session_id or not isinstance(form_id, str) or not re.fullmatch(r"frm_[A-Za-z0-9_-]+", form_id):
                raise ValueError("OpenCode returned a different feedback form")
            form_path = f"{path}/{form_id}"
            state = _settled_state(client, form_path, events, session_id, form_id, deadline)
            form_path = None
            if state["status"] != "answered":
                raise FeedbackPending()
            return state["answer"]
    except TimeoutError:
        raise FeedbackPending() from None
    except (OSError, HTTPException, ValueError, TypeError, KeyError, AttributeError):
        if expired is not None and expired.is_set():
            raise FeedbackPending() from None
        raise InputError("opencode_feedback_unavailable") from None
    finally:
        if form_path is not None:
            try:
                client.request("DELETE", form_path)
            except (OSError, HTTPException, ValueError):
                pass
