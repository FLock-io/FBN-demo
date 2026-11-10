"""Read-only source adapters. Conversation content never enters normalized state."""
import hashlib
import json
import math
import subprocess
from datetime import datetime, timezone
from pathlib import Path

VERSION = "fbn-local-5"
TOKEN_KEYS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens", "total_tokens")


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def opaque(salt, *parts):
    return hashlib.sha256((salt + "\0" + "\0".join(str(p) for p in parts)).encode()).hexdigest()[:24]


def stamp(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except (ValueError, TypeError, AttributeError):
        return None


def tokens(value):
    if not isinstance(value, dict):
        return None
    result = {k: v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None
              for k in TOKEN_KEYS for v in [value.get(k)]}
    if result["total_tokens"] is None and result["input_tokens"] is not None and result["output_tokens"] is not None:
        result["total_tokens"] = result["input_tokens"] + result["output_tokens"]
    return result if result["total_tokens"] is not None else None


def fresh_state(path, salt):
    return {"id": opaque(salt, "file", path), "raw_id": None, "project": "Unknown project",
            "runtime": "unknown", "provider": "unknown", "host": "unknown", "turns": {},
            "events": [], "usage": {}, "current_turn": None, "previous_tokens": None,
            "issues": [], "observed_start": None, "observed_end": None, "user_count": 0}


def issue(state, name, turn_id=None):
    if name not in state["issues"]:
        state["issues"].append(name)
    scoped = {"name": name, "turn_id": turn_id}
    if scoped not in state.setdefault("issue_scopes", []):
        state["issue_scopes"].append(scoped)


def ensure_turn(state, raw, offset, timestamp, salt, activate=True):
    key = opaque(salt, state["id"], "turn", raw or offset)
    if key not in state["turns"]:
        state["turns"][key] = {"id": key, "started_at": timestamp, "ended_at": None,
                               "status": "unknown", "model": "unknown", "effort": "unknown",
                               "provider": state["provider"], "tools": {}, "messages": 0}
    if activate:
        state["current_turn"] = key
    return state["turns"][key]


def parse_record(state, record, offset, salt):
    kind, payload = record.get("type"), record.get("payload", {})
    if not isinstance(payload, dict):
        return
    ts = record.get("timestamp")
    if stamp(ts) is not None:
        state["observed_start"] = min(state["observed_start"] or ts, ts)
        state["observed_end"] = max(state["observed_end"] or ts, ts)
    typ = payload.get("type")
    if kind == "session_meta":
        raw = payload.get("id") or payload.get("session_id")
        if raw:
            state["raw_id"] = raw
            state["id"] = opaque(salt, "session", raw)
        state["project"] = Path(payload.get("cwd") or "Unknown project").name or "Unknown project"
        state["runtime"] = str(payload.get("cli_version") or "unknown")
        state["provider"] = str(payload.get("model_provider") or "unknown")
        state["host"] = str(payload.get("originator") or "unknown")
        return
    # Child usage belongs to another source thread, even when a parent root ID is present.
    if kind == "token_usage_record":
        owner = payload.get("thread_id") or payload.get("session_id")
        if owner and state["raw_id"] and owner != state["raw_id"]:
            issue(state, "foreign_usage_excluded")
            return
    if kind == "event_msg" and typ == "task_started":
        turn = ensure_turn(state, payload.get("turn_id"), offset, ts, salt)
        turn["status"] = "active"
    elif kind == "turn_context":
        turn = ensure_turn(state, payload.get("turn_id"), offset, ts, salt)
        model = payload.get("model")
        if isinstance(model, str) and model:
            turn["model"] = model
        if payload.get("effort"):
            turn["effort"] = str(payload["effort"])
        turn["provider"] = state["provider"]
        sandbox = payload.get("sandbox_policy") or {}
        turn["permission"] = {"sandbox": sandbox.get("type", "unknown") if isinstance(sandbox, dict) else "unknown",
                              "approval_policy": payload.get("approval_policy", "unknown"),
                              "reviewer": payload.get("approvals_reviewer", "unknown")}
        return
    turn = state["turns"].get(state["current_turn"])
    explicit_turn = payload.get("turn_id")
    if explicit_turn and kind in {"response_item", "event_msg", "token_usage_record"}:
        # Late usage/completion records must not move the active-turn cursor backwards.
        turn = ensure_turn(state, explicit_turn, offset, ts, salt, activate=False)
    if turn is None and kind not in {"response_item", "event_msg", "token_usage_record"}:
        return
    if turn is None:
        turn = ensure_turn(state, None, offset, ts, salt)
    event_type, tool = None, None
    if kind == "response_item":
        if typ == "message" and payload.get("role") == "user":
            event_type = "user_message" if state["user_count"] == 0 else "user_followup"
            state["user_count"] += 1
            turn["messages"] += 1
        elif typ in {"function_call", "custom_tool_call"}:
            event_type = "tool_call"
            tool = str(payload.get("name") or "unknown")[:160]
            turn["tools"][tool] = turn["tools"].get(tool, 0) + 1
        elif typ == "message" and payload.get("role") == "assistant" and payload.get("phase") in {"final", "final_answer"}:
            event_type = "assistant_final"
    elif kind == "event_msg":
        if typ in {"task_complete", "turn_aborted"}:
            turn["ended_at"] = ts
            turn["status"] = "completed" if typ == "task_complete" else "interrupted"
            first_token = payload.get("time_to_first_token_ms")
            if isinstance(first_token, (int, float)) and not isinstance(first_token, bool) and math.isfinite(first_token) and first_token >= 0:
                turn["first_token_ms"] = first_token
            event_type = typ
        elif typ in {"task_started", "thread_settings_applied"}:
            event_type = typ
        elif typ == "token_count":
            info = payload.get("info") or {}
            current = tokens(info.get("total_token_usage"))
            previous = state["previous_tokens"]
            if current:
                reset = previous and current["total_tokens"] < previous["total_tokens"]
                if reset:
                    issue(state, "legacy_counter_reset", turn["id"])
                    delta = tokens(info.get("last_token_usage"))
                else:
                    delta = {k: (current[k] - previous[k] if previous and current[k] is not None and previous[k] is not None
                                  else current[k]) for k in TOKEN_KEYS}
                state["previous_tokens"] = current
                delta = tokens(delta)
                if delta and delta["total_tokens"] is not None:
                    state["usage"][opaque(salt, state["id"], "counter", offset)] = {
                        "source": "legacy", "timestamp": ts, "turn_id": turn["id"], "usage": delta,
                        "attribution": "explicit_turn" if explicit_turn else "sequence"}
    elif kind == "token_usage_record":
        owner = payload.get("thread_id") or payload.get("session_id")
        usage = tokens(payload.get("usage"))
        response_id = payload.get("response_id")
        if usage and response_id:
            key = opaque(salt, "request", owner or state["id"], response_id)
            existing = state["usage"].get(key)
            item = {"source": "native", "timestamp": ts, "turn_id": turn["id"], "usage": usage,
                    "attribution": "explicit_turn" if explicit_turn else "sequence"}
            if not explicit_turn:
                issue(state, "implicit_usage_turn", turn["id"])
            if existing and (existing.get("conflict") or existing["usage"] != usage or existing["turn_id"] != turn["id"]):
                item["conflict"] = True
                issue(state, "conflicting_native_usage", turn["id"])
            state["usage"][key] = item
        elif usage:
            issue(state, "unidentified_native_usage", turn["id"])
    if event_type:
        state["events"].append({"id": opaque(salt, state["id"], "event", offset), "turn_id": turn["id"],
                                "timestamp": ts, "type": event_type, "tool": tool})


def read_increment(path, saved, salt):
    """Advance only complete lines. A truncation/replacement safely rebuilds this file."""
    stat = path.stat()
    with path.open("rb") as stream:
        head = hashlib.sha256(stream.read(min(512, saved.get("head_len", 512) if saved else 512))).hexdigest()
        tail_changed = False
        if saved:
            stream.seek(max(0, saved["offset"]-512))
            tail_changed = hashlib.sha256(stream.read(min(512,saved["offset"]))).hexdigest() != saved.get("tail")
        reset = not saved or saved.get("parser") != VERSION or stat.st_size < saved["offset"] or head != saved["head"] or tail_changed
        if saved and (saved.get("inode") != stat.st_ino or stat.st_size == saved["size"] and stat.st_mtime != saved["mtime"]):
            reset = True
        state = fresh_state(str(path), salt) if reset else saved["state"]
        offset = 0 if reset else saved["offset"]
        if reset:
            head_len = min(512, stat.st_size)
            stream.seek(0)
            head = hashlib.sha256(stream.read(head_len)).hexdigest()
        else:
            head_len = saved["head_len"]
        stream.seek(offset)
        while True:
            line_offset = stream.tell()
            line = stream.readline()
            if not line or not line.endswith(b"\n"):
                break
            offset = stream.tell()
            try:
                record = json.loads(line)
                if isinstance(record, dict):
                    parse_record(state, record, line_offset, salt)
            except (json.JSONDecodeError, UnicodeDecodeError):
                issue(state, "malformed_line")
        stream.seek(max(0,offset-512))
        tail = hashlib.sha256(stream.read(min(512,offset))).hexdigest()
    return {"state": state, "offset": offset, "head": head, "head_len": head_len, "tail": tail, "parser": VERSION,
            "size": stat.st_size, "mtime": stat.st_mtime, "inode": stat.st_ino, "pending_line": offset < stat.st_size}


def run_bar(executable, mode, days, timeout=40):
    args = [str(executable), mode, "--provider", "codex", "--format", "json"]
    if mode == "cost":
        args += ["--days", str(days), "--group-by", "session", "--refresh"]
    try:
        result = subprocess.run(args, capture_output=True, timeout=timeout, text=True)
        data = json.loads(result.stdout)
        if not isinstance(data, list):
            raise ValueError("invalid envelope")
        row = next((r for r in data if isinstance(r, dict) and r.get("provider") == "codex"), {})
        if result.returncode or row.get("error"):
            return None, "provider_error"
        if not row:
            return None, "empty_response"
        return sanitize_bar(row, mode), None
    except subprocess.TimeoutExpired:
        return None, "timeout"
    except FileNotFoundError:
        return None, "helper_unavailable"
    except (OSError, ValueError, TypeError):
        return None, "invalid_response"


def sanitize_bar(row, mode):
    """Explicit allowlist: no account identities, paths, or error messages."""
    if mode == "usage":
        usage = row.get("usage") or {}
        result = {"updatedAt": row.get("updatedAt") or usage.get("updatedAt"), "windows": []}
        for name in ("primary", "secondary", "tertiary"):
            window = usage.get(name) or row.get(name)
            if isinstance(window, dict):
                result["windows"].append({"name": name, **{k: window[k] for k in
                    ("usedPercent", "windowMinutes", "resetsAt", "resetDescription") if k in window and k != "resetDescription"}})
        return result
    result = {k: row.get(k) for k in ("updatedAt", "historyDays", "historyCoverageIsEstablished", "currencyCode",
                                     "provenance", "reportingPeriod")}
    coverage_keys = ("priced", "estimated", "unmetered", "unpriced")
    result["coverage"] = {k: row.get("coverage", {}).get(k) for k in coverage_keys}
    result["totals"] = {k: row.get("totals", {}).get(k) for k in
                        ("totalTokens", "totalCost", "inputTokens", "cacheReadTokens", "outputTokens", "reasoningTokens")}
    result["daily"] = []
    for day in row.get("daily") or []:
        if not isinstance(day, dict):
            continue
        safe = {k: day.get(k) for k in ("date", "totalTokens", "totalCost", "inputTokens", "cacheReadTokens", "outputTokens", "reasoningTokens")}
        safe["models"] = [{k: m.get(k) for k in ("modelName", "totalTokens", "cost")} for m in day.get("modelBreakdowns", []) if isinstance(m, dict)]
        result["daily"].append(safe)
    return result
