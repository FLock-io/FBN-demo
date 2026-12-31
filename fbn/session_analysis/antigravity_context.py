"""Bind a local Antigravity App shell to the parent chat and frozen invocation."""
from dataclasses import dataclass, field
from hashlib import sha256
from hmac import compare_digest
import json
import os
from pathlib import Path
import re
import shlex
import stat
import time
from uuid import UUID

from .analysis.storage import fingerprint
from .capture import antigravity as native
from .input import InputError, stable_read
from .live_input import LiveSessionInput
from .workflow import QUESTIONS

VERSION = "antigravity-app-1"
FEEDBACK_SECONDS = 1800
_SANDBOX_WARNING = (
    "There were sandbox errors that may or may not be related to the failure. "
    "If you think the failure is because of running in the sandbox, you can run the command "
    "again with `BypassSandbox` set to true to request explicit user permission."
)


def _label(value):
    if value is None:
        return "Skip"
    if type(value) is bool:
        return "Yes" if value else "No"
    return str(value).capitalize()


def questions():
    return [{"question": q["question"], "options": list(map(_label, q["answers"])),
             "is_multi_select": False} for q in QUESTIONS]


def _host():
    """Require the same parent identity in the shell, source and tool metadata."""
    try:
        chat = os.environ["ANTIGRAVITY_CONVERSATION_ID"]
        meta = json.loads(os.environ["ANTIGRAVITY_SOURCE_METADATA"])
        root = Path.home() / ".gemini" / "antigravity"
        tool, step = meta["tool"], meta["stepIndex"]
        if (str(UUID(chat)) != chat or meta["contentKind"] != "CONTENT_KIND_CONVERSATION"
                or chat != meta["conversationId"] or chat != meta["rootConversationId"]
                or chat != tool["conversationId"] or type(step) is not int or step <= 0
                or type(tool["stepIndex"]) is not int or tool["stepIndex"] != step
                or Path(os.environ["ANTIGRAVITY_APP_DATA_DIR"]) != root):
            raise ValueError()
        return root / "brain" / chat / ".system_generated/logs/transcript.jsonl", step
    except (KeyError, ValueError, TypeError, RecursionError):
        raise InputError("antigravity_parent_context_required") from None


def _read(path):
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or path.resolve() != path or info.st_nlink != 1:
            raise InputError("invalid_transcript_location")
        data = stable_read(path)
        if not os.path.samestat(info, path.lstat()):
            raise InputError("source_changed_during_read")
        return data, (info.st_dev, info.st_ino)
    except OSError:
        raise InputError("antigravity_transcript_unavailable") from None


def _call(row, name):
    calls = row.get("tool_calls", [])
    if (row["type"] == "PLANNER_RESPONSE" and row["status"] == "DONE"
            and len(calls) == 1 and calls[0]["name"] == name):
        args = calls[0].get("args")
        if isinstance(args, dict):
            return args
    return {}


def _command_words(row):
    command = _call(row, "run_command").get("CommandLine")
    if not isinstance(command, str):
        return []
    try:
        # Native tool arguments are individually JSON-encoded strings.
        if command.startswith('"'):
            command = json.loads(command)
        lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        return list(lexer)
    except (TypeError, ValueError, RecursionError):
        return []


def _action(row):
    words = _command_words(row)
    if (len(words) >= 3 and Path(words[0]).name in {"python3", "python"}
            and Path(words[1]).name == "fbn_antigravity_session.py"
            and words[2] in {"inspect", "run"}
            and not any(re.fullmatch("[;&|<>()]+", word) for word in words[3:])):
        return words[2]
    return None


def _sandbox_retry(first, receipt, retry):
    """Allow one host-recorded retry only if Python could not open the launcher."""
    if (receipt["type"] != "GENERIC" or receipt["source"] != "MODEL"
            or receipt["status"] != "DONE" or receipt.get("tool_calls")
            or type(receipt.get("exit_code")) is not int or receipt["exit_code"] != 2
            or receipt["step_index"] != first["step_index"] + 1
            or retry["step_index"] != receipt["step_index"] + 1
            or any(row.get("truncated_fields") for row in (first, receipt, retry))):
        return False
    before = _call(first, "run_command").copy()
    after = _call(retry, "run_command").copy()
    initial = before.pop("BypassSandbox", False)
    bypass = after.pop("BypassSandbox", None)
    # Ignore display and wait preferences, but require identical execution arguments.
    for args in (before, after):
        args.pop("toolSummary", None)
        args.pop("WaitMsBeforeAsync", None)
    words = _command_words(first)
    if ((initial is not False and initial != "false") or (bypass is not True and bypass != "true")
            or before != after or not Path(words[1]).is_absolute()):
        return False
    # A generic sandbox warning also accompanies some commands that actually ran.
    # Require the complete host envelope and the interpreter's sole diagnostic.
    lines = receipt.get("content", "").splitlines()
    if (len(lines) != 8 or not lines[0].startswith("Created At: ") or not lines[1].startswith("Completed At: ")
            or lines[2:7] != ["Command exited with code 2.", "", _SANDBOX_WARNING, "", "Command output:"]):
        return False
    interpreter, _, diagnostic = lines[7].partition(": ")
    return ((interpreter == words[0] or (words[0] in {"python", "python3"}
                                        and interpreter.startswith("/") and interpreter.endswith("/" + words[0])))
            and diagnostic == f"can't open file '{words[1]}': [Errno 1] Operation not permitted")


def _submitted(rows):
    """Decode only a complete questionnaire and its adjacent host-owned result."""
    calls = [i for i, row in enumerate(rows)
             if any(t["name"] == "ask_question" for t in row.get("tool_calls", []))]
    if len(calls) != 1 or calls[0] + 1 >= len(rows):
        raise InputError("feedback_required")
    index = calls[0]
    prompt, result = rows[index:index + 2]
    try:
        group = _call(prompt, "ask_question")["questions"]
        if isinstance(group, str):
            group = json.loads(group)
        if (group != questions() or any(q["is_multi_select"] is not False for q in group)
                or result["type"] != "GENERIC" or result["source"] != "MODEL"
                or result["status"] != "DONE" or result["step_index"] != prompt["step_index"] + 1
                or "content" in result.get("truncated_fields", [])):
            raise ValueError()
        lines = result["content"].strip().splitlines()
        # App 2.39 omits Duration for short interactions.
        if len(lines) == 6 and lines[2].startswith("Duration: "):
            del lines[2]
        if len(lines) != 5 or not all(line.startswith(prefix) for line, prefix in
                zip(lines, ("Created At: ", "Completed At: ", "A1: ", "A2: ", "A3: "))):
            raise ValueError()
        # Only the exact three labels are valid. A navigation skip, a blank or
        # an arbitrary free-text answer cannot be inferred to mean Skip.
        answers = {q["field"]: q["answers"][opts["options"].index(line[4:])]
                   for q, opts, line in zip(QUESTIONS, group, lines[2:])}
        return answers if any(v is not None for v in answers.values()) else None
    except (KeyError, TypeError, ValueError, RecursionError):
        raise InputError("feedback_required") from None


def _restore_replies(path, rows, lines):
    """Recover only clipped visible assistant text from the same App conversation."""
    clipped = [i for i, row in enumerate(rows) if row["type"] == "PLANNER_RESPONSE"
               and "content" in row.get("truncated_fields", [])]
    if not clipped:
        return b"".join(lines), None
    try:
        data, file_id = _read(path.with_name("transcript_full.jsonl"))
        full = [row for row, _ in native.records(data)][:len(rows)]
    except (InputError, native.AntigravitySessionError):
        raise InputError("incomplete_source_content") from None
    keys = ("step_index", "created_at", "type", "source", "status", "model")
    if len(full) != len(rows) or any(a.get(k) != b.get(k) for a, b in zip(rows, full) for k in keys):
        raise InputError("incomplete_source_content")
    for i in clipped:
        short, long = rows[i], full[i]
        parts = re.split(rb"\n<truncated ([1-9][0-9]*) bytes>\n", short.get("content", "").encode())
        body = long.get("content", "").encode()
        if (len(parts) != 3 or not parts[0] or not parts[2] or "content" in long.get("truncated_fields", [])
                or not body.startswith(parts[0]) or not body.endswith(parts[2])
                or str(len(body) - len(parts[0]) - len(parts[2])).encode() != parts[1]):
            raise InputError("incomplete_source_content")
        # Keep the compact record's tool metadata and never copy hidden reasoning.
        restored = dict(short, content=long["content"],
                        truncated_fields=[k for k in short["truncated_fields"] if k != "content"])
        lines[i] = (json.dumps(restored, ensure_ascii=False) + "\n").encode()
    return b"".join(lines), file_id


@dataclass(frozen=True)
class Selection:
    path: Path = field(repr=False)
    destination: object = field(repr=False)
    step: int
    file_id: tuple
    prefix: bytes = field(repr=False)
    observed: bytes = field(repr=False)
    reference: str
    invocation: str
    answers: object = field(repr=False)
    full_id: object = None

    def live_input(self):
        def read(_max_chars):
            if _host() != (self.path, self.step):
                raise InputError("antigravity_context_changed")
            if self.destination is not None and self.destination.resolve() != self.destination:
                raise InputError("save_destination_changed")
            raw, file_id = _read(self.path)
            if file_id != self.file_id or not raw.startswith(self.observed):
                raise InputError("source_changed_after_inspect")
            if self.full_id is not None:
                count = len(self.prefix.splitlines())
                lines = [line for line in self.observed.splitlines(keepends=True) if line.strip()][:count]
                rows = [row for row, _ in native.records(b"".join(lines))]
                if _restore_replies(self.path, rows, lines) != (self.prefix, self.full_id):
                    raise InputError("source_changed_after_inspect")
            # Appended work never expands the selected prefix. An explicit host
            # cancellation of the running tool still prevents publication.
            digest = sha256(self.prefix).hexdigest()
            try:
                appended = raw[len(self.observed):]
                if appended:
                    row, _ = native.records(appended)[0]
                    if row["step_index"] == self.step and row["status"] in {"ERROR", "CANCELED"}:
                        raise InputError("cancelled")
                summary = native.read_session(self.prefix, digest, source_key=str(self.path))
            except native.AntigravitySessionError as error:
                raise InputError(error.code, error.status) from None
            return {"summary": summary, "file_sha256": digest, "source_kind": "antigravity"}
        return LiveSessionInput(source_harness="antigravity", reader=read, adapter_identity=VERSION)


def bind(action, destination, checkpoint=None):
    path, step = _host()
    raw, file_id = _read(path)
    events = native.records(raw)
    rows = [row for row, _ in events]
    # In 2.39.0 stepIndex identifies the pending tool result, not a line
    # number. The preceding event must be the standalone launcher call.
    if rows[-1]["step_index"] != step - 1 or _action(rows[-1]) != action:
        raise InputError("antigravity_command_boundary_unavailable")
    boundary = next((i for i in reversed(range(len(rows))) if rows[i]["type"] == "USER_INPUT"), None)
    if boundary is None or rows[boundary]["status"] != "DONE" or not native.is_fbn_invocation(
            native.user_text(rows[boundary])):
        raise InputError("antigravity_invocation_required")
    if not boundary:
        raise InputError("no_eligible_work")
    lines = [line for line in raw.splitlines(keepends=True) if line.strip()]
    inspect = [i for i in range(boundary + 1, len(rows)) if _action(rows[i]) == "inspect"]
    if (len(inspect) == 2 and inspect[1] == inspect[0] + 2
            and _sandbox_retry(rows[inspect[0]], rows[inspect[0] + 1], rows[inspect[1]])):
        # Keep the denied attempt in the checkpoint. Only the retry can return it.
        inspect = inspect[1:]
    if len(inspect) != 1 or any(_action(row) == "run" for row in rows[boundary + 1:-1]):
        raise InputError("stale_or_duplicate_invocation")
    start = inspect[0]
    prefix, full_id = _restore_replies(path, rows[:boundary], lines[:boundary])
    invocation = fingerprint([VERSION, str(path), rows[boundary]["step_index"], rows[boundary]["created_at"]])
    reference = fingerprint([invocation, file_id, sha256(b"".join(lines[:start + 1])).hexdigest(), str(destination)])
    if full_id is not None:
        reference = fingerprint([reference, full_id, sha256(prefix).hexdigest()])
    answers = None
    if action == "run":
        if not isinstance(checkpoint, str) or not re.fullmatch("[0-9a-f]{64}", checkpoint) or not compare_digest(
                reference, checkpoint):
            raise InputError("source_changed_after_inspect")
        if not 0 <= time.time() - events[start][1] <= FEEDBACK_SECONDS:
            raise InputError("feedback_expired")
        receipt = rows[start + 1]
        if (receipt["type"] != "GENERIC" or receipt["status"] != "DONE"
                or receipt["step_index"] != rows[start]["step_index"] + 1
                or reference not in receipt.get("content", "")):
            raise InputError("inspection_required")
        answers = _submitted(rows[start + 2:-1])
    return Selection(path, destination, step, file_id, prefix, raw, reference, invocation, answers, full_id)
