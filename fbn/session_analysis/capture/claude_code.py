"""Read one Claude Code session log in memory without modifying it.

Claude Code appends one JSON object per line to
``<config>/projects/<project>/<session-id>.jsonl``. Anthropic documents that
format as internal and free to change in any release, so nothing here depends on
a version number: a field that is missing or has an unexpected shape becomes
unknown, and only a log without recognisable dialogue stops the run.

Records form a tree through ``uuid``/``parentUuid``. Rewinding a conversation
leaves the abandoned prompt in the file, so the analysed work is the chain of
prompts leading to the last record. Tool results, reminders, editor context,
compaction summaries and subagent records are not dialogue.
"""
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import uuid

from .conversation import control_reply
from .sources import TOKEN_KEYS, opaque, stamp


class ClaudeSessionError(ValueError):
    """A public error code; never source content or a path."""
    def __init__(self, code="malformed_source_records", status="failed"):
        super().__init__(code)
        self.code = code
        self.status = status


EFFORTS = {"low", "medium", "high", "xhigh", "max"}
_SESSION_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")
# "tool_use" and "pause_turn" mean the agent is still working.
_OPEN = {"tool_use", "pause_turn"}
_CLOSING = {"end_turn": "completed", "stop_sequence": "completed", "max_tokens": "interrupted",
            "refusal": "interrupted", "model_context_window_exceeded": "interrupted"}
_TOOL_NAMES = {"Bash": "shell", "BashOutput": "shell", "KillShell": "shell", "PowerShell": "shell",
               "Read": "read_file", "NotebookRead": "read_file", "LS": "read_file", "Write": "write_file",
               "Edit": "apply_patch", "MultiEdit": "apply_patch", "NotebookEdit": "apply_patch",
               "Grep": "search", "Glob": "search", "WebSearch": "search", "WebFetch": "web"}
_BROWSER_TOOL = re.compile(r"mcp__(?:[A-Za-z0-9-]+[_-])*(?:browser|chrome|playwright|puppeteer)", re.I)
_SUBAGENT_TOOLS = {"Agent", "Task", "Workflow"}
# Blocks Claude Code adds around typed text. Only whole leading or trailing
# blocks are removed, so the same words inside a message stay untouched.
_INJECTED = ("ide_opened_file|ide_selection|ide_diagnostics|system-reminder|local-command-caveat|"
             "local-command-stdout|local-command-stderr|task-notification|bash-stdout|bash-stderr")
_LEADING = re.compile(r"\A<(%s)\b[^>]*>.*?</\1>" % _INJECTED, re.S)
_TRAILING = re.compile(r"<(%s)\b[^>]*>(?:(?!<\1\b).)*?</\1>\Z" % _INJECTED, re.S)
_COMMAND = re.compile(r"<command-name>\s*(/?[^<\s]+)\s*</command-name>")
_COMMAND_ARGS = re.compile(r"<command-args>(.*?)</command-args>", re.S)
_COMMAND_START = re.compile(r"\A\s*<(?:command-name|command-message|command-args)>")
# The plugin's skill is "fbn:session-analysis"; the uploadable bundle and earlier installs use the longer names.
# Without the "fbn:" prefix, "session-analysis" could be anyone's skill.
_FBN_SKILL = re.compile(r"\A/?(?:fbn:session-analysis|(?:[A-Za-z0-9._-]+:)?fbn-session-analysis(?:-chat)?)\Z")
_INTERRUPTED = "[Request interrupted by user"


def session_log(environ=None):
    """Locate the log of the session that is running this process, and no other.

    Claude Code gives its shell commands the session ID. The ID names the log
    exactly, so other sessions are never listed or opened.
    """
    environ = os.environ if environ is None else environ
    identity = environ.get("CLAUDE_CODE_SESSION_ID") or ""
    if not _SESSION_ID.fullmatch(identity):
        raise ClaudeSessionError("session_id_unavailable", "deferred")
    root = environ.get("CLAUDE_CONFIG_DIR")
    root = Path(root).expanduser() if root else Path.home() / ".claude"
    try:
        found = [path for path in root.glob("projects/*/" + identity + ".jsonl") if path.is_file()]
    except OSError:
        found = []
    if len(found) != 1:
        raise ClaudeSessionError("session_log_unavailable", "deferred")
    return found[0], identity


def _records(raw, *, growing):
    """Parse complete lines; a damaged line is counted, not fatal."""
    if not raw.endswith(b"\n") and not growing:
        raise ClaudeSessionError("incomplete_source_line", "deferred")
    records, unreadable = [], 0
    for line in raw.split(b"\n")[:-1]:
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except (ValueError, UnicodeError, RecursionError):
            value = None
        if isinstance(value, dict):
            records.append(value)
        else:
            unreadable += 1
    return records, unreadable


def _identity(records, expected):
    found = {record["sessionId"] for record in records
             if isinstance(record.get("sessionId"), str) and record["sessionId"]}
    if expected is not None:
        if found and expected not in found:
            raise ClaudeSessionError("claude_session_context_mismatch")
        return expected
    if len(found) > 1:
        raise ClaudeSessionError("ambiguous_source_identity")
    if not found:
        raise ClaudeSessionError("invalid_source_header")
    return found.pop()


def _clean(text):
    """Remove whole blocks that Claude Code placed before or after typed text."""
    for pattern in (_LEADING, _TRAILING):
        while True:
            stripped = text.strip()
            match = pattern.search(stripped)
            if match is None:
                break
            text = stripped[:match.start()] + stripped[match.end():]
    return text


def _typed(content):
    """Return (text, attachments, command) typed by the person, or None.

    ``command`` is the slash command name when the message ran one.
    """
    if isinstance(content, str):
        content = [{"type": "text", "text": content}]
    if not isinstance(content, list):
        return None
    texts, attachments, command = [], 0, None
    for block in content:
        if not isinstance(block, dict):
            continue
        kind = block.get("type")
        if kind == "tool_result":
            return None
        if kind in {"image", "document"}:
            attachments += 1
        elif kind == "text" and isinstance(block.get("text"), str):
            text = block["text"]
            name = _COMMAND.search(text) if _COMMAND_START.match(text) else None
            if name:
                command = name.group(1)
                arguments = _COMMAND_ARGS.search(text)
                text = ("/" + command.lstrip("/") + " " + (arguments.group(1).strip() if arguments else "")).strip()
            else:
                text = _clean(text)
            if text.strip():
                texts.append(text)
    if not texts and not attachments:
        return None
    return "\n".join(texts), attachments, command


def _human(record):
    """Return the typed message of a prompt record, or None for injected records."""
    if record.get("type") != "user" or any(record.get(key) for key in
                                           ("isMeta", "isCompactSummary", "isVisibleInTranscriptOnly")):
        return None
    origin = record.get("origin")
    if isinstance(origin, dict) and origin.get("kind") not in (None, "human"):
        return None
    message = record.get("message")
    return _typed(message.get("content")) if isinstance(message, dict) else None


def _queued(record):
    """A message typed while the agent was working is stored as an attachment."""
    attachment = record.get("attachment")
    if record.get("type") != "attachment" or not isinstance(attachment, dict) or attachment.get("isMeta"):
        return None
    origin = attachment.get("origin")
    if (attachment.get("type") != "queued_command" or attachment.get("commandMode") != "prompt"
            or not isinstance(origin, dict) or origin.get("kind") != "human"):
        return None
    return _typed(attachment.get("prompt"))


def _entries(records, cutoff):
    """Attach every main-thread record to the prompt that started its work."""
    entries, owners, previous = [], {}, None
    for index, record in enumerate(records):
        if record.get("isSidechain") is True or record.get("type") not in {"user", "assistant", "system", "attachment"}:
            continue
        moment = stamp(record.get("timestamp"))
        if cutoff is not None:
            if moment is None:
                raise ClaudeSessionError("cutoff_time_unavailable", "deferred")
            if moment >= cutoff:
                continue
        key = record.get("uuid")
        key = key if isinstance(key, str) and key and key not in owners else "line-%s" % index
        parent = record.get("parentUuid", "")
        if parent is None and record["type"] == "system":
            # Compaction restarts the chain and names the earlier record separately.
            parent = record.get("logicalParentUuid") or ""
        if parent is not None and (not isinstance(parent, str) or parent not in owners):
            # An unreadable link falls back to file order instead of losing earlier work.
            parent = previous
        typed = _human(record)
        interrupted = typed is not None and typed[0].startswith(_INTERRUPTED)
        prompt = typed is not None and not interrupted
        owners[key] = key if prompt else owners.get(parent)
        entries.append({"id": key, "parent": parent, "owner": owners[key], "at": moment, "record": record,
                        "typed": typed if prompt else _queued(record), "interrupted": interrupted, "prompt": prompt})
        previous = key
    return entries, owners


def _active(entries, owners):
    """Keep work owned by the prompts that lead to the last record."""
    if not entries:
        return [], False
    prompts = {entry["id"]: entry for entry in entries if entry["prompt"]}
    active, owner = set(), entries[-1]["owner"]
    # A parent always precedes its child, so this chain cannot loop.
    while owner is not None:
        active.add(owner)
        owner = owners.get(prompts[owner]["parent"])
    return ([entry for entry in entries if entry["owner"] in active],
            any(key not in active for key in prompts))


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _sum(values):
    recorded = [value for value in values if value is not None]
    return sum(recorded) if recorded else None


def _usage(value):
    """Claude reports uncached input, cache reads, cache writes and output separately."""
    value = value if isinstance(value, dict) else {}
    fresh, written, cached, output = (_count(value.get(key)) for key in (
        "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
    details = value.get("output_tokens_details")
    reasoning = _count(details.get("thinking_tokens")) if isinstance(details, dict) else None
    if reasoning is not None and (output is None or reasoning > output):
        reasoning = None
    inputs = _sum((fresh, written, cached))
    resources = dict(zip(TOKEN_KEYS, (inputs, cached, output, reasoning, _sum((inputs, output)))))
    return resources, None in (fresh, written, cached, output)


def _totals(rows):
    return {key: _sum(row[key] for row in rows) for key in TOKEN_KEYS}


def _resource_coverage(resources, partial):
    if all(resources[key] is None for key in TOKEN_KEYS if key != "reasoning_output_tokens"):
        return {"status": "unavailable"}
    return {"status": "partial_lower_bound" if partial else "recorded_turns"}


def _tool_name(name):
    if not isinstance(name, str):
        return "other"
    return "browser" if _BROWSER_TOOL.match(name) else _TOOL_NAMES.get(name, "other")


def _configuration(message, record):
    model, effort = message.get("model"), record.get("effort")
    configuration = {"effort": effort if isinstance(effort, str) and effort in EFFORTS else "unknown", "permission": {}}
    if isinstance(model, str) and model:
        configuration["model"] = model
        if model.startswith("claude-"):
            configuration["provider"] = "anthropic"
    return configuration


def _add_reply(turn, entry, requests):
    """One model request spans several records that repeat its settings and usage."""
    record, message = entry["record"], entry["record"].get("message")
    message = message if isinstance(message, dict) else {}
    if record.get("isApiErrorMessage") is True or message.get("model") == "<synthetic>":
        # Claude Code wrote this notice itself; no model answered.
        turn["status"] = "interrupted"
        return
    key = next((value for value in (record.get("requestId"), message.get("id")) if isinstance(value, str) and value),
               entry["id"])
    request = requests.get(key)
    if request is None:
        request = requests[key] = {"id": entry["id"], "at": entry["at"], "texts": [], "role": "assistant"}
        turn["steps"].append(request)
        turn["requests"].append(request)
    request["configuration"], request["usage"] = _configuration(message, record), _usage(message.get("usage"))
    content = message.get("content")
    for block in content if isinstance(content, list) else []:
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str) and block["text"].strip():
            request["texts"].append(block["text"])
        elif block.get("type") == "tool_use":
            name, value = block.get("name"), block.get("input")
            if not turn["tools"] and name == "Skill" and isinstance(value, dict):
                skill = value.get("skill")
                turn["fbn"] |= isinstance(skill, str) and bool(_FBN_SKILL.match(skill))
            turn["tools"].append(_tool_name(name))
            turn["subagents"] |= isinstance(name, str) and name in _SUBAGENT_TOOLS
    reason = message.get("stop_reason")
    request["open"] = isinstance(reason, str) and reason in _OPEN
    turn["status"] = None if request["open"] else _CLOSING.get(reason if isinstance(reason, str) else None, "unknown")


def _turns(entries):
    """Group records into work turns: a typed prompt through the agent's closing reply."""
    turns, by_prompt, requests = [], {}, {}
    for entry in entries:
        if entry["prompt"]:
            if turns and turns[-1]["status"] is None:
                # A later prompt exists, so this turn ended without a closing reply.
                turns[-1]["status"] = "interrupted"
            turns.append({"id": entry["id"], "steps": [], "requests": [], "tools": [], "status": None, "fbn": False,
                          "subagents": False, "command": entry["typed"][2], "times": []})
            by_prompt[entry["id"]] = turns[-1]
        turn = by_prompt[entry["owner"]]
        if entry["interrupted"]:
            turn["status"] = "interrupted"
        elif entry["typed"] is not None:
            text, attachments, _ = entry["typed"]
            turn["steps"].append({"id": entry["id"], "at": entry["at"], "role": "user", "text": text,
                                  "attachments": attachments})
        elif entry["record"]["type"] == "assistant":
            _add_reply(turn, entry, requests)
        elif entry["record"]["type"] != "user":
            # Reminders and notices can be recorded long after the work ended.
            continue
        turn["times"].append(entry["at"])
    return turns


def _eligible(turns, is_invocation):
    """Exclude FBN's own turns, the replies that controlled it, and local commands."""
    eligible, controlling = [], False
    for turn in turns:
        text = next((step["text"] for step in turn["steps"] if step["role"] == "user"), "")
        invocation = (turn["fbn"] or bool(turn["command"] and _FBN_SKILL.match(turn["command"]))
                      or bool(is_invocation and text and is_invocation(text)))
        if invocation or (controlling and text and control_reply(text, "human")):
            controlling = True
            continue
        if turn["command"] and not turn["requests"]:
            # /model, /compact and similar commands never reached the model.
            continue
        controlling = False
        eligible.append(turn)
    return eligible


def _iso(seconds):
    return None if seconds is None else datetime.fromtimestamp(seconds, timezone.utc).isoformat(timespec="milliseconds")


def read_session(raw, physical_fingerprint, *, cutoff=None, is_invocation=None, expected_session_id=None,
                 before_current=False, frozen_before=None):
    """Return an in-memory whole-session summary of the active conversation.

    ``cutoff`` is a POSIX timestamp for a saved log. A running session instead
    sets ``before_current`` to stop before the prompt being answered now, or
    passes the ``frozen_before`` value of an earlier read to stop at that same
    prompt again. An unfinished final turn is excluded in all three cases.
    """
    live = before_current or frozen_before is not None
    records, unreadable = _records(raw, growing=live or cutoff is not None)
    identity = _identity(records, expected_session_id)
    summary_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "fbn-session-summary:claude-code:" + identity))
    entries, branched = _active(*_entries(records, cutoff))
    turns = _turns(entries)
    boundary = None
    if live:
        keys = [opaque(summary_id, "prompt", turn["id"]) for turn in turns]
        if not turns or (frozen_before is not None and frozen_before not in keys):
            raise ClaudeSessionError("frozen_point_unavailable", "deferred")
        position = len(turns) - 1 if frozen_before is None else keys.index(frozen_before)
        boundary, turns = keys[position], turns[:position]
    if not any(turn["requests"] for turn in turns):
        raise ClaudeSessionError("no_eligible_work", "deferred")
    if turns and turns[-1]["status"] is None:
        if cutoff is None:
            raise ClaudeSessionError("unfinished_work", "deferred")
        turns.pop()
    turns = _eligible(turns, is_invocation)
    if not any(turn["requests"] for turn in turns):
        raise ClaudeSessionError("no_eligible_work", "deferred")

    dialogue, tool_events, segments, usages = [], [], [], []
    statuses, tools = Counter(), Counter()
    human_messages, partial_usage = 0, False
    for number, turn in enumerate(turns, 1):
        statuses[turn["status"]] += 1
        for step in turn["steps"]:
            if step["role"] == "user":
                body, attachments = step["text"], step["attachments"]
                kind = "followup" if human_messages else "task_request"
                human_messages += 1
            else:
                body, attachments = "\n".join(step["texts"]), 0
                kind = "assistant_update" if step["open"] else "assistant_final"
                if not body:
                    continue
            dialogue.append({"ref": "m" + str(len(dialogue) + 1), "turn": number,
                             "message_key": opaque(summary_id, step["id"]), "timestamp": _iso(step["at"]),
                             "role": step["role"], "kind": kind,
                             "origin": "human" if step["role"] == "user" else "assistant",
                             "text": body, "attachments": [{} for _ in range(attachments)]})
        for name in turn["tools"]:
            tool_events.append({"turn": number, "name": name})
            tools[name] += 1
        requests = turn["requests"] or [{"configuration": {"effort": "unknown", "permission": {}}, "usage": _usage({})}]
        for index, request in enumerate(requests):
            configuration, (usage, request_partial) = request["configuration"], request["usage"]
            # Subagents keep separate logs, so their tokens are missing here.
            request_partial = request_partial or turn["subagents"]
            usages.append(usage)
            partial_usage |= request_partial
            if not segments or segments[-1]["configuration"] != configuration:
                segments.append({"configuration": configuration, "turns": 0, "status_counts": Counter(),
                                 "_usage": [], "_partial_usage": False})
            segment = segments[-1]
            segment["_usage"].append(usage)
            segment["_partial_usage"] |= request_partial
            # One prompt defines a work turn, even if several models answered during it.
            if index == 0:
                segment["turns"] += 1
                segment["status_counts"][turn["status"]] += 1

    for segment in segments:
        segment["resources"] = _totals(segment.pop("_usage"))
        segment["resource_coverage"] = _resource_coverage(segment["resources"], segment.pop("_partial_usage"))
        segment["status_counts"] = dict(segment["status_counts"])
    resources = _totals(usages)
    labels = list(dict.fromkeys((segment["configuration"].get("model", "unknown"), segment["configuration"]["effort"])
                                for segment in segments))
    times = [moment for turn in turns for moment in turn["times"]]
    # One unreadable time makes the measured span unreliable, so it stays unknown.
    start, end = (min(times), max(times)) if times and None not in times else (None, None)
    version = next((record["version"] for record in reversed(records) if isinstance(record.get("version"), str)), None)
    final = turns[-1]["status"]
    return {
        "schema": "fbn-session-summary-1",
        "scope": {"type": "session"},
        "summary_id": summary_id,
        "revision": 1,
        "capture": {"state": "final", "source": "claude_code_session", "source_sha256": physical_fingerprint,
                    "abandoned_branches": branched, "unreadable_records": unreadable, "frozen_before": boundary},
        "session": {"started_at": _iso(start), "ended_at": _iso(end),
                    "elapsed_minutes": None if start is None else (end - start) / 60,
                    "final_status": None if final == "unknown" else final,
                    "interval_complete": None if unreadable else True, "status_counts": dict(statuses)},
        "conversation": {"mode": "detailed", "messages": dialogue, "tool_events": tool_events,
                         "coverage": {"status": "partial"}},
        "configuration": {"harness": {"name": "claude-code", "version": version}, "segments": segments,
                          "configurations": [" · ".join(label) for label in labels]},
        "usage": {"turns": len(turns), "user_followups": max(0, human_messages - 1),
                  "tool_calls": sum(tools.values()), "tool_names": dict(tools),
                  "resources": resources, "resource_coverage": _resource_coverage(resources, partial_usage)},
    }
