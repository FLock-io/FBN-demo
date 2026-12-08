"""Runtime-bound Codex tool, hook binding and grouped native feedback.

Only Codex's hook can populate source bindings. The model-facing tool exposes
save controls, never a transcript path or selectable source session.
"""
from copy import deepcopy
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sys
import threading
import time
import uuid

from .config import resolve_profile
from .input import InputError, capture_codex_prefix, stable_read
from .invocation import InvocationController
from .live_input import LiveSessionInput
from .mcp_peer import McpPeer
from .output_policy import OutputPolicy
from .upload import after_save, answer_value, resolve_interactively
from .workflow import FeedbackPending


ADAPTER_VERSION = "codex-native-1"
SERVER_NAME = "fbn"
SUMMARY_TOOL = "summarize_current_session"
BIND_TOOL = "bind_current_session"
CANONICAL_TOOL = "mcp__fbn__summarize_current_session"
MAX_MESSAGE_BYTES = 1024 * 1024
BINDING_TTL = 600
ID = re.compile(r"[A-Za-z0-9_.:-]{1,256}")
TOOLS = (
    {"name": SUMMARY_TOOL,
     "description": "Analyse this Codex conversation's completed work and collect feedback before saving.",
     "inputSchema": {"type": "object", "properties": {
         "output_directory": {"type": "string", "description": "Optional absolute report directory."},
         "no_save": {"type": "boolean", "description": "Preview without saving."}},
         "additionalProperties": False}},
    {"name": BIND_TOOL,
     "description": "Internal FBN PreToolUse hook. Normal model calls are rejected.",
     "inputSchema": {"type": "object", "properties": {
         key: {"type": "string"} for key in
         ("session_id", "turn_id", "tool_use_id", "transcript_path", "tool_name")},
         "required": ["session_id", "turn_id", "tool_use_id", "transcript_path", "tool_name"],
         "additionalProperties": False}},
)


def _identifier(value):
    if not isinstance(value, str) or ID.fullmatch(value) is None:
        raise InputError("codex_session_context_required")
    return value


def _metadata(params, *, hook=False):
    meta = params.get("_meta")
    if not isinstance(meta, dict):
        raise InputError("codex_session_context_required")
    thread_id = _identifier(meta.get("threadId"))
    if hook:
        # The Codex hook executor injects threadId but no model call identity.
        # Ordinary model MCP requests always carry callId; they cannot bind.
        if "callId" in meta or "x-codex-turn-metadata" in meta:
            raise InputError("codex_hook_context_required")
        return thread_id
    call_id = _identifier(meta.get("callId"))
    turn = meta.get("x-codex-turn-metadata")
    if isinstance(turn, str) and len(turn) <= 8192:
        try:
            turn = json.loads(turn)
        except ValueError:
            turn = None
    if not isinstance(turn, dict):
        raise InputError("codex_session_context_required")
    turn_id = _identifier(turn.get("turn_id"))
    recorded_session = turn.get("thread_id", turn.get("session_id"))
    if (recorded_session != thread_id or meta.get("sessionId", thread_id) != thread_id
            or turn.get("subagent_kind") not in (None, "none")
            or turn.get("parent_thread_id") is not None):
        raise InputError("codex_session_context_mismatch")
    return thread_id, turn_id, call_id


@dataclass(frozen=True)
class _Binding:
    session_id: str
    turn_id: str
    call_id: str
    transcript: Path
    created: float


def _source_reader(binding, max_chars):
    """Locate the immutable boundary of this invocation in its own transcript."""
    try:
        raw = stable_read(binding.transcript)
    except OSError:
        raise InputError("codex_transcript_unavailable") from None
    if not raw.endswith(b"\n"):
        raise InputError("incomplete_source_line")
    boundary = []
    try:
        lines = raw.splitlines(keepends=True)
        rows = [json.loads(line) for line in lines]
        header = rows[0]
        payload = header["payload"]
        if (header.get("type") != "session_meta"
                or (payload.get("id") or payload.get("session_id")) != binding.session_id
                or payload.get("source") == "subagent"
                or isinstance(payload.get("source"), dict) and "subagent" in payload["source"]):
            raise InputError("codex_session_context_mismatch")
        for index, row in enumerate(rows[1:], 1):
            event = row.get("payload", {})
            if (row.get("type") == "event_msg" and event.get("type") == "task_started"
                    and event.get("turn_id") == binding.turn_id):
                boundary.append(index)
    except InputError:
        raise
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        raise InputError("malformed_source_records", "failed") from None
    if len(boundary) != 1:
        raise InputError("codex_invocation_boundary_unavailable")
    prefix = b"".join(lines[:boundary[0]])
    captured = capture_codex_prefix(prefix, source_path=str(binding.transcript),
                                   expected_session_id=binding.session_id, max_chars=max_chars)
    expected = str(uuid.uuid5(uuid.NAMESPACE_URL, "fbn-session-summary:" + binding.session_id))
    if captured["summary"]["summary_id"] != expected:
        raise InputError("codex_session_context_mismatch")
    return captured


def _feedback_schema(questions):
    choices = {
        "will_use": ("Yes", "No", "Skip"),
        "happy_with_work": ("Positive", "Neutral", "Negative", "Skip"),
        "worked_score": ("1", "2", "3", "4", "5", "Skip"),
    }
    return {"type": "object", "properties": {
        q["field"]: {"type": "string", "title": q["question"],
                     "enum": list(choices[q["field"]]),
                     **({"description": q["scale"]} if "scale" in q else {})}
        for q in questions}, "required": list(choices)}


def _feedback_answers(response):
    if not isinstance(response, dict) or response.get("action") != "accept":
        raise FeedbackPending()
    content = response.get("content")
    choices = {
        "will_use": {"Yes": True, "No": False, "Skip": None},
        "happy_with_work": {"Positive": "positive", "Neutral": "neutral", "Negative": "negative", "Skip": None},
        "worked_score": {**{str(n): n for n in range(1, 6)}, "Skip": None},
    }
    if not isinstance(content, dict) or set(content) != set(choices):
        raise InputError("codex_feedback_invalid", "failed")
    answers = {}
    for field, values in choices.items():
        value = content[field]
        if not isinstance(value, str) or value not in values:
            raise InputError("codex_feedback_invalid", "failed")
        answers[field] = values[value]
    return answers


def _choice_schema(question):
    return {"type": "object", "properties": {question["field"]: {
        "type": "string", "title": question["question"], "description": question["detail"],
        "enum": [answer["label"] for answer in question["answers"]]}}, "required": [question["field"]]}


def _choice_answer(question, response):
    """Only an accepted form with one listed option is an answer."""
    if not isinstance(response, dict) or response.get("action") != "accept":
        return None
    content = response.get("content")
    if not isinstance(content, dict) or set(content) != {question["field"]}:
        return None
    return answer_value(question, content[question["field"]])


class CodexSessionTool:
    """One MCP connection contains only live bindings and active requests."""

    def __init__(self, send, request_client):
        self.send = send
        self.request_client = request_client
        self._bindings = {}
        self._controllers = {}
        self._cancelled = set()
        self._lock = threading.RLock()

    def bind(self, params):
        thread_id = _metadata(params, hook=True)
        args = params.get("arguments")
        fields = {"session_id", "turn_id", "tool_use_id", "transcript_path", "tool_name"}
        if not isinstance(args, dict) or set(args) != fields:
            raise InputError("codex_hook_context_required")
        if args["session_id"] != thread_id or args["tool_name"] != CANONICAL_TOOL:
            raise InputError("codex_session_context_mismatch")
        turn_id, call_id = _identifier(args["turn_id"]), _identifier(args["tool_use_id"])
        path = args["transcript_path"]
        if not isinstance(path, str) or "\x00" in path or not Path(path).is_absolute():
            raise InputError("codex_transcript_unavailable")
        binding = _Binding(thread_id, turn_id, call_id, Path(path), time.monotonic())
        with self._lock:
            self._bindings = {k: v for k, v in self._bindings.items() if time.monotonic() - v.created <= BINDING_TTL}
            if len(self._bindings) >= 100:
                raise InputError("codex_binding_capacity")
            key = (thread_id, turn_id, call_id)
            if key in self._bindings and self._bindings[key].transcript != binding.transcript:
                raise InputError("codex_session_context_mismatch")
            self._bindings[key] = binding
        # Hook output contains no transcript paths or source identities.
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse"}}

    def summarize(self, params, request_id):
        key = _metadata(params)
        args = params.get("arguments", {})
        if not isinstance(args, dict) or set(args) - {"output_directory", "no_save"}:
            raise InputError("invalid_arguments", "failed")
        no_save = args.get("no_save", False)
        directory = args.get("output_directory")
        if (type(no_save) is not bool or (no_save and directory is not None)
                or directory is not None and (not isinstance(directory, str)
                or "\x00" in directory or not Path(directory).is_absolute())):
            raise InputError("invalid_save_destination", "failed")
        with self._lock:
            binding = self._bindings.pop(key, None)
        if binding is None or time.monotonic() - binding.created > BINDING_TTL:
            raise InputError("codex_session_context_required")
        profile = resolve_profile(source_harness="codex")
        source = LiveSessionInput(source_harness="codex", session_file=binding.transcript,
                                  reader=lambda limit: _source_reader(binding, limit),
                                  adapter_identity=ADAPTER_VERSION + ":" + hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
        destination = Path(directory) / ("session-" + uuid.uuid4().hex + ".json") if directory else None
        policy = OutputPolicy(save_submission=not no_save and (destination is not None or profile.default_save_submission),
                              submission_path=destination, session_name="codex-session")
        from .invocation import preflight_output
        preflight_output(policy)

        def feedback(request):
            result = self.request_client("elicitation/create", {
                "mode": "form", "message": "Rate the original work in this conversation. You can skip any question.",
                "requestedSchema": _feedback_schema(request["payload"]["questions"])},
                request_id, controller.cancel_event)
            return _feedback_answers(result)

        def choose(question):
            return _choice_answer(question, self.request_client("elicitation/create", {
                "mode": "form", "message": question["detail"], "requestedSchema": _choice_schema(question)},
                request_id, controller.cancel_event))

        controller = InvocationController(
            "codex:" + binding.session_id, feedback_handler=feedback,
            upload_handler=lambda result: resolve_interactively(after_save(result, interactive=True), choose))
        with self._lock:
            if request_id in self._controllers:
                raise InputError("invocation_already_running")
            self._controllers[request_id] = controller
            if request_id in self._cancelled:
                self._cancelled.discard(request_id)
                controller.cancel()
        try:
            result = controller.run(source, profile, policy)
            return result.as_dict()
        finally:
            with self._lock:
                self._controllers.pop(request_id, None)

    def cancel(self, request_id):
        with self._lock:
            controller = self._controllers.get(request_id)
            if controller is None and len(self._cancelled) < 100:
                self._cancelled.add(request_id)
        if controller is not None:
            controller.cancel()

    def close(self):
        with self._lock:
            controllers = list(self._controllers.values())
            self._bindings.clear()
            self._cancelled.clear()
        for controller in controllers:
            controller.cancel()


def _tool_result(value, error=False):
    return {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False, allow_nan=False)}],
            "isError": error}


class StdioServer(McpPeer):
    def __init__(self, input_stream=None, output_stream=None):
        self.tool = CodexSessionTool(self.send, self.request)
        super().__init__(self._handle_tool, TOOLS,
                         {"name": "fbn-codex-session-analysis", "version": "1.0.0"},
                         cancel_handler=self.tool.cancel, close_handler=self.tool.close,
                         input_stream=input_stream, output_stream=output_stream,
                         feedback_unavailable_code="codex_feedback_unavailable")

    def _handle_tool(self, params, request_id):
        name = params.get("name")
        if name == BIND_TOOL:
            return self.tool.bind(params)
        if name == SUMMARY_TOOL:
            return self.tool.summarize(params, request_id)
        raise InputError("unknown_tool", "failed")


if __name__ == "__main__":
    raise SystemExit(StdioServer().serve())
