"""Collect feedback through a native OpenCode form owned by the invoking session."""
from base64 import b64encode
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import re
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
        try:
            connection.request(method, path, body, {**self.headers, "Accept": accept})
            with connection.getresponse() as response:
                if response.status not in (200, 204):
                    raise ValueError("OpenCode rejected the form request")
                yield response
        finally:
            connection.close()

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
    if not isinstance(answer, dict) or answer.keys() - FEEDBACK_CHOICES.keys():
        raise ValueError("Invalid OpenCode feedback answer")
    result = {}
    for field, choices in FEEDBACK_CHOICES.items():
        selected = answer.get(field, "Skip")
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


def ask_feedback(session_id, questions, deadline):
    """Wait for an answer or dismissal from the session that started the report."""
    form_path = None
    try:
        client = _SessionForms()
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise FeedbackPending()
        event_path = "/api/event?" + urlencode([("types", event) for event in FORM_EVENTS])
        with client.response("GET", event_path, timeout=remaining, accept="text/event-stream") as events:
            path = f"/api/session/{session_id}/form"
            form = client.request("POST", path, _form(questions))
            form_id = form["id"]
            if form["sessionID"] != session_id or not isinstance(form_id, str) or not re.fullmatch(r"frm_[A-Za-z0-9_-]+", form_id):
                raise ValueError("OpenCode returned a different feedback form")
            form_path = f"{path}/{form_id}"
            state = _settled_state(client, form_path, events, session_id, form_id, deadline)
            form_path = None
            if state["status"] != "answered":
                raise FeedbackPending()
            return _answers(state["answer"])
    except TimeoutError:
        raise FeedbackPending() from None
    except (OSError, HTTPException, ValueError, TypeError, KeyError, AttributeError):
        raise InputError("opencode_feedback_unavailable") from None
    finally:
        if form_path is not None:
            try:
                client.request("DELETE", form_path)
            except (OSError, HTTPException, ValueError):
                pass
