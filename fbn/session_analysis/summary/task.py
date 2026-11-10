"""One-task projections from local metadata. No network, database, or model calls."""
import collections
import copy
import hashlib
import json
import math
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fbn.session_analysis.capture.conversation import ConversationCapture, describe
from fbn.shared.feedback import CHOICES, INTENTS, validate_feedback
from fbn.session_analysis.capture.sources import VERSION, TOKEN_KEYS, fresh_state, issue, opaque, parse_record, stamp

SKILL_VERSION = "0.2.0"
SCHEMA = "fbn-task-summary-1"
ZONE = timezone(timedelta(hours=8), "Asia/Shanghai")
UNAVAILABLE = ["task_cost", "active_time", "manual_repair_time", "regenerations", "hidden_retries",
               "complete_attempt_graph", "enabled_tool_bundle", "historical_instruction_versions",
               "artifact_adoption", "check_results", "acceptance_time", "later_defects", "model_attestation"]
MODEL = re.compile(r"(?:gpt-[0-9]+(?:\.[0-9]+)?(?:-(?:sol|astra|luna|terra|codex|mini|nano|pro|chat|latest|preview|thinking|instant|light|fast|[0-9]{2,8}))*|o[1-9][0-9]*(?:-(?:mini|pro|preview|[0-9]{2,8}))*|"
                   r"claude-(?:[0-9]+|sonnet|opus|haiku)(?:[0-9.-]|sonnet|opus|haiku|latest)*|"
                   r"gemini-[0-9]+(?:\.[0-9]+)*(?:-(?:pro|flash|lite|preview|latest|[0-9]{2,8}))*|"
                   r"deepseek-(?:v[0-9]+|r[0-9]+)(?:-(?:flash|pro|chat|reasoner|preview|latest|[0-9]{2,8}))*|"
                   r"mimo-v[0-9]+(?:\.[0-9]+)*(?:-(?:flash|pro|preview|latest))*|"
                   r"qwen[0-9]+(?:\.[0-9]+)*(?:-(?:coder|instruct|thinking|[0-9]+b|a[0-9]+b|[0-9]{2,8}))*)\Z")
RUNTIME = re.compile(r"[0-9]+(?:\.[0-9]+){1,3}(?:-(?:alpha|beta|rc|dev)(?:\.[0-9]+)*)?\Z")
TOOL = re.compile(r"[A-Za-z_][A-Za-z0-9_.:-]{0,159}\Z")
PROVIDERS = {"openai", "anthropic", "google", "azure", "bedrock", "deepseek", "mimo", "openrouter",
             "ollama", "lmstudio", "qwen", "unknown"}
EFFORTS = {"none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra", "unknown"}
PERMISSIONS = {
    "sandbox": {"read-only", "workspace-write", "danger-full-access", "external-sandbox", "unknown"},
    "approval_policy": {"on-request", "never", "untrusted", "on-failure", "unknown"},
    "reviewer": {"user", "auto_review", "unknown"},
}


_NOW = object()


def time_iso(value=_NOW):
    if value is _NOW:
        return datetime.now(ZONE).isoformat()
    ts = stamp(value)
    return datetime.fromtimestamp(ts, ZONE).isoformat() if ts is not None else None


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def safe_model(value):
    return value if isinstance(value, str) and len(value) <= 100 and MODEL.fullmatch(value) else "unknown"


def safe_runtime(value):
    return value if isinstance(value, str) and len(value) <= 60 and RUNTIME.fullmatch(value) else "unknown"


def safe_permission(value):
    value = value if isinstance(value, dict) else {}
    return {k: value.get(k) if isinstance(value.get(k), str) and value.get(k) in choices else "unknown"
            for k, choices in PERMISSIONS.items()}


def safe_harness(state):
    origin = str(state.get("host", "")).lower().replace(" ", "_")
    host = {"codex_desktop": "desktop", "codex_work_desktop": "desktop", "codex_cli_rs": "cli",
            "codex_cli": "cli", "cli": "cli", "vscode": "ide", "codex_vscode": "ide"}.get(origin, "unknown")
    provider = state.get("provider")
    return {"name": "codex", "host": host, "runtime": safe_runtime(state.get("runtime")),
            "provider": provider if provider in PROVIDERS else "unknown"}


def session_header(path):
    """Read only a source header, without returning instruction/message bodies."""
    with Path(path).open("rb") as stream:
        # A valid rollout starts with metadata. Never scan arbitrary bodies to guess identity.
        line = stream.readline()
        if not line.endswith(b"\n"):
            raise ValueError("The rollout header is incomplete.")
        try:
            record = json.loads(line)
        except (ValueError, UnicodeDecodeError):
            raise ValueError("The rollout header is malformed.") from None
    payload = record.get("payload") if isinstance(record, dict) else None
    if not isinstance(record, dict) or record.get("type") != "session_meta" or not isinstance(payload, dict):
        raise ValueError("A Codex session_meta header is required.")
    identity = payload.get("id") or payload.get("session_id")
    if not isinstance(identity, str) or not identity:
        raise ValueError("The rollout header has no session identity.")
    return identity


def resolve_session(session_file=None, session_id=None, codex_home=None, use_env=True):
    home = Path(codex_home or os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser().resolve()
    if session_file:
        path = Path(session_file).expanduser().resolve()
        identity = session_header(path)
        if session_id and session_id != identity:
            raise ValueError("Explicit file and session identity disagree.")
        return path, identity, home
    identity = session_id or (os.environ.get("CODEX_THREAD_ID") if use_env else None)
    if not identity:
        raise ValueError("Current session identity is unavailable. Use discover, then an explicit --session-file or --session-id.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", identity):
        raise ValueError("Unsupported session identity. Select an explicit rollout file instead.")
    candidates = []
    for kind in ("sessions", "archived_sessions"):
        for path in (home/kind).glob("**/*" + identity + "*.jsonl"):
            if session_header(path) == identity:
                candidates.append(path.resolve())
    candidates = sorted(set(candidates))
    if len(candidates) != 1:
        raise ValueError("Exact session resolution found %d candidates; select --session-file. No newest-folder fallback is used." % len(candidates))
    return candidates[0], identity, home


def discover(codex_home=None, limit=10):
    home = Path(codex_home or os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser()
    files = []
    for kind in ("sessions", "archived_sessions"):
        files.extend((home/kind).glob("**/*.jsonl"))
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    rows = []
    for path in files:
        try:
            rows.append({"session_id": session_header(path), "session_file": str(path.resolve())})
        except (OSError, ValueError):
            continue
        if len(rows) == limit:
            break
    return {"scope": "private local session choices; not an export", "candidates": rows}


def load_snapshot(path, salt):
    path = Path(path)
    identity = session_header(path)
    state = fresh_state(str(path), salt)
    raw_turns = {}
    offsets = {}
    size = path.stat().st_size
    offset = 0
    pending = False
    conversation = ConversationCapture()
    with path.open("rb") as stream:
        while stream.tell() < size:
            start = stream.tell()
            line = stream.readline(size-start)
            if not line.endswith(b"\n"):
                pending = True
                break
            offset = stream.tell()
            try:
                record = json.loads(line)
            except (ValueError, UnicodeDecodeError):
                issue(state, "malformed_line")
                continue
            if not isinstance(record, dict):
                issue(state, "malformed_line")
                continue
            payload = record.get("payload")
            if not isinstance(payload, dict):
                continue
            if record.get("type") == "session_meta" and (payload.get("id") or payload.get("session_id")) != identity:
                raise ValueError("Multiple session identities in one rollout are unsupported; select an unambiguous source.")
            raw = payload.get("turn_id")
            own = payload.get("thread_id") or payload.get("session_id")
            if raw and (record.get("type") != "token_usage_record" or not own or own == identity):
                key = opaque(salt, opaque(salt, "session", identity), "turn", raw)
                raw_turns[key] = raw
                offsets.setdefault(key, start)
            parse_record(state, record, start, salt)
            conversation.add(record, start)
    ordered = sorted(state["turns"], key=lambda key: (stamp(state["turns"][key].get("started_at")) or 0, offsets.get(key, 0)))
    return {"state": state, "ordered": ordered, "raw_turns": raw_turns, "identity": identity,
            "path": str(path.resolve()), "offset": offset, "pending_line": pending, "captured_at": time_iso(),
            "conversation": conversation.finish()}


def automatic_controls(snapshot):
    capture = snapshot.get("conversation")
    return set(capture.control_turns) if capture else set()


def turn_key(snapshot, reference):
    if reference == "current":
        key = snapshot["state"]["current_turn"]
        if key and snapshot["state"]["turns"][key]["status"] == "active":
            return key
        raise ValueError("No active invocation turn was found. Supply --invocation-turn or an explicit offline --through-turn.")
    if isinstance(reference, str) and re.fullmatch(r"t[1-9][0-9]*", reference):
        index = int(reference[1:])-1
        if index < len(snapshot["ordered"]):
            return snapshot["ordered"][index]
    for key, raw in snapshot["raw_turns"].items():
        if reference == raw:
            return key
    raise ValueError("Unknown turn reference. Use inspect to select t1, t2, etc.")


def inspect_snapshot(snapshot):
    state = snapshot["state"]
    rows = []
    for number, key in enumerate(snapshot["ordered"], 1):
        turn = state["turns"][key]
        rows.append({"ref": "t%d" % number, "started_at": time_iso(turn.get("started_at")),
                     "ended_at": time_iso(turn.get("ended_at")), "status": turn["status"],
                     "model": safe_model(turn["model"]), "effort": turn["effort"] if turn["effort"] in EFFORTS else "unknown",
                     "logged_user_records": turn["messages"]})
    return {"scope": "private local selection; no message text", "harness": safe_harness(state),
            "turns": rows, "pending_line": snapshot["pending_line"]}


def resource_rows(snapshot, selected):
    state = snapshot["state"]
    rows = []
    for key in selected:
        usage = [u for u in state["usage"].values() if u["turn_id"] == key]
        native = [u for u in usage if u["source"] == "native"]
        chosen = [u for u in native if not u.get("conflict")] if native else usage
        values = {}
        for field in TOKEN_KEYS:
            known = [u["usage"].get(field) for u in chosen if u["usage"].get(field) is not None]
            values[field] = sum(known) if known else None
        legacy_total = sum(u["usage"]["total_tokens"] for u in usage if u["source"] == "legacy")
        partial = any(u.get("conflict") for u in native) or bool(native and legacy_total > (values["total_tokens"] or 0))
        rows.append({"turn_id": key, "resources": values,
                     "source": "native_request" if native else "legacy_counter" if chosen else "unavailable",
                     "partial": partial, "sequence_attribution": any(u.get("attribution") == "sequence" for u in chosen),
                     "field_complete": {f: bool(chosen) and all(u["usage"].get(f) is not None for u in chosen) for f in TOKEN_KEYS}})
    return rows


def resource_total(rows):
    values = {}
    for field in TOKEN_KEYS:
        known = [r["resources"][field] for r in rows if r["resources"][field] is not None]
        values[field] = sum(known) if known else None
    return values


def apply_feedback(record, feedback=None, intents=None, suggestions=None, allow_suggestions=False):
    result = copy.deepcopy(record)
    if feedback is not None:
        if not isinstance(feedback, dict):
            raise ValueError("Feedback must be an object.")
        old = {k: result["feedback"].get(k) for k in ("outcome", "corrections", "experience_score", "reuse", "switch_reason", "excluded")}
        old.update({k: result["nature"][k]["reviewed_label"] for k in ("category", "difficulty")})
        clean = validate_feedback(dict(old, **feedback), strict=True, recorded_at=time_iso())
        for key in ("category", "difficulty"):
            if key in feedback:
                result["nature"][key].update(reviewed_label=clean[key], reviewed_source="user_feedback")
        for key in ("outcome", "corrections", "experience_score", "reuse", "switch_reason", "excluded"):
            result["feedback"][key] = clean[key]
        result["feedback"].update(recorded_at=clean["reviewed_at"], source="user_feedback")
    followups = {r["ref"]: r for r in result["nature"]["followups"]}
    if intents is not None:
        if not isinstance(intents, dict) or set(intents)-set(followups):
            raise ValueError("Intent labels must map existing follow-up refs (f1, f2, etc.) to canonical intents.")
        for ref, label in intents.items():
            if label not in INTENTS:
                raise ValueError("Unknown interaction intent.")
            followups[ref].update(reviewed_label=label, reviewed_source="user_feedback")
    if suggestions is not None:
        if not allow_suggestions:
            raise ValueError("Pass --allow-context-suggestions when supplying active-agent suggestions.")
        if not isinstance(suggestions, dict) or set(suggestions)-{"category", "difficulty", "followups"}:
            raise ValueError("Unsupported suggestion fields.")
        targets = [(result["nature"][key], value, CHOICES[key]) for key, value in suggestions.items() if key in ("category", "difficulty")]
        proposed = suggestions.get("followups", {})
        if not isinstance(proposed, dict) or set(proposed)-set(followups):
            raise ValueError("Suggestions must refer to existing follow-ups.")
        targets.extend((followups[key], value, INTENTS) for key, value in proposed.items())
        for target, value, choices in targets:
            if not isinstance(value, dict) or set(value)-{"label", "confidence"} or value.get("label") not in choices:
                raise ValueError("A suggestion needs a canonical label and optional numeric confidence.")
            confidence = value.get("confidence")
            if confidence is not None and (isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not math.isfinite(confidence) or not 0 <= confidence <= 1):
                raise ValueError("Suggestion confidence must be null or a number between zero and one.")
            target.update(suggested_label=value["label"], confidence=confidence, label_source="agent_suggestion")
    result["nature"]["interaction_lens"] = {intent: sum(r["reviewed_label"] == intent for r in followups.values()) for intent in INTENTS}
    if "suggested_interaction_lens" in result["nature"]:
        result["nature"]["suggested_interaction_lens"] = {intent: sum(r["suggested_label"] == intent for r in followups.values()) for intent in INTENTS}
    return result


def build_summary(snapshot, selected, summary_id, boundary_source, cutoff_at, *, model_label=safe_model):
    controls = automatic_controls(snapshot)
    selected = [key for key in selected if snapshot.get("raw_turns", {}).get(key) not in controls]
    if not selected:
        raise ValueError("A task must contain at least one work turn.")
    state = snapshot["state"]
    turns = [state["turns"][key] for key in selected]
    resources = resource_rows(snapshot, selected)
    events = [e for e in state["events"] if e["turn_id"] in set(selected)]
    user_events = [e for e in events if e["type"] in {"user_message", "user_followup"}]
    tools = collections.Counter()
    for turn in turns:
        for name, count in turn["tools"].items():
            tools[name if TOOL.fullmatch(name) else "other_observed_tool"] += count
    start = min((stamp(t.get("started_at")) for t in turns if stamp(t.get("started_at")) is not None), default=None)
    terminal = all(t.get("status") in {"completed", "interrupted"} and stamp(t.get("ended_at")) is not None for t in turns)
    end = max((stamp(t.get("ended_at")) for t in turns if stamp(t.get("ended_at")) is not None), default=None) if terminal else None
    terminal_after_cutoff = end is not None and stamp(cutoff_at) is not None and end > stamp(cutoff_at)
    if terminal_after_cutoff:
        terminal, end = False, None
    complete_starts = all(stamp(t.get("started_at")) is not None for t in turns)
    elapsed = max(0, (end-start)/60) if terminal and complete_starts and end is not None and start is not None else None
    permissions = []
    segments = []
    for turn, resource in zip(turns, resources):
        permission = safe_permission(turn.get("permission"))
        if permission not in permissions:
            permissions.append(permission)
        config = {"model": model_label(turn.get("model")), "effort": turn.get("effort") if turn.get("effort") in EFFORTS else "unknown",
                  "permission": permission}
        if not segments or segments[-1]["configuration"] != config:
            segments.append({"index": len(segments)+1, "configuration": config, "turns": 0,
                             "status_counts": {}, "resources": {}, "_rows": []})
        segment = segments[-1]
        segment["turns"] += 1
        segment["status_counts"][turn["status"]] = segment["status_counts"].get(turn["status"], 0)+1
        segment["_rows"].append(resource)
    for segment in segments:
        segment["resources"] = resource_total(segment.pop("_rows"))
    configs = list(dict.fromkeys(s["configuration"]["model"]+" · "+s["configuration"]["effort"] for s in segments))
    followups = [{"ref": "f%d" % (i+1), "turn": selected.index(e["turn_id"])+1,
                  "timestamp": time_iso(e.get("timestamp")), "suggested_label": None, "confidence": None,
                  "label_source": None, "reviewed_label": "unknown", "reviewed_source": None} for i, e in enumerate(user_events[1:])]
    capture = snapshot.get("conversation")
    conversation = capture.project([snapshot["raw_turns"].get(k) for k in selected], cutoff_at) if capture else None
    if conversation is not None:
        users = [m for m in conversation["messages"] if m["role"] == "user"]
        followups = [{"ref": "f%d" % (i+1), "message_ref": m["ref"], "message_key": m["message_key"],
                      "turn": m["turn"], "timestamp": time_iso(m["timestamp"]),
                      "suggested_label": m["classification"]["label"], "confidence": None,
                      "label_source": "rule_based_poc", "reviewed_label": "unknown", "reviewed_source": None}
                     for i, m in enumerate(users[1:])]
    scoped = state.get("issue_scopes", [])
    task_issues = sorted({r["name"] for r in scoped if r["turn_id"] in selected})
    session_issues = sorted({r["name"] for r in scoped if r["turn_id"] is None})
    if any(r["partial"] for r in resources):
        task_issues.append("partial_resource_records")
    if terminal_after_cutoff:
        task_issues.append("terminal_after_invocation")
    if any(r["sequence_attribution"] for r in resources):
        task_issues.append("usage_attribution_uses_sequence")
    known = sum(r["resources"]["total_tokens"] is not None for r in resources)
    partial = known != len(turns) or any(r["partial"] for r in resources)
    record = {
        "schema": SCHEMA, "summary_id": summary_id, "revision": 0, "created_at": time_iso(),
        "capture": {"state": "draft", "source": "local_rollout", "parser_version": VERSION, "skill_version": SKILL_VERSION,
                    "captured_at": snapshot["captured_at"], "cutoff_at": time_iso(cutoff_at), "source_pending_line": snapshot["pending_line"]},
        "task": {"boundary_source": boundary_source, "boundary_reviewed": False, "scope": "one_task_one_chat",
                 "started_at": datetime.fromtimestamp(start, ZONE).isoformat() if start is not None else None,
                 "ended_at": datetime.fromtimestamp(end, ZONE).isoformat() if end is not None else None,
                 "elapsed_minutes": elapsed, "final_status": turns[-1]["status"], "interval_complete": terminal and complete_starts},
        "configuration": {"harness": safe_harness(state), "configurations": configs,
                          "config": configs[0] if len(configs) == 1 else "Mixed configurations",
                          "permission": permissions, "segments": segments, "manifest_coverage": "partial_reported_configuration"},
        "usage": {"turns": len(turns), "user_followups": len(followups), "followup_count_scope": "logged_user_role_records",
                  "human_message_coverage": "unknown_injected_context_not_distinguishable", "tool_calls": sum(tools.values()), "tool_names": dict(tools),
                  "resources": resource_total(resources), "resource_coverage": {"known_turns": known, "selected_turns": len(turns),
                      "status": "partial_lower_bound" if partial and known else "unavailable" if not known else "recorded_turns",
                      "source_counts": dict(collections.Counter(r["source"] for r in resources)),
                      "field_known_turns": {f: sum(r["field_complete"][f] for r in resources) for f in TOKEN_KEYS}},
                  "first_token_ms": turns[0].get("first_token_ms"), "issues": sorted(set(task_issues)), "session_issues": session_issues,
                  "scope": "selected_parent_chat_turns", "descendant_and_reviewer_coverage": "unknown", "cost": None},
        "nature": {key: {"suggested_label": None, "confidence": None, "label_source": None,
                         "reviewed_label": "unknown", "reviewed_source": None} for key in ("category", "difficulty")},
        "feedback": {"outcome": "unknown", "corrections": None, "experience_score": None, "reuse": "unknown", "switch_reason": "unknown",
                     "excluded": False, "recorded_at": None, "source": None},
        "provenance": {"configuration": "observed_log", "usage": "derived_from_observed_log", "human_message_count": "unverified",
                       "boundary": boundary_source, "feedback": "explicit_answers_only"},
        "not_available": list(UNAVAILABLE),
    }
    record["nature"].update(followups=followups, interaction_lens={intent: len(followups) if intent == "unknown" else 0 for intent in INTENTS})
    if conversation is not None:
        conversation["coverage"]["source_pending_line"] = snapshot["pending_line"]
        if snapshot["pending_line"]:
            conversation["coverage"]["status"] = "partial"
        record["capture"]["content_mode"] = "detailed"
        record["conversation"] = conversation
        record["nature"]["description"] = describe(conversation)
        record["nature"]["suggested_interaction_lens"] = {intent: sum(f["suggested_label"] == intent for f in followups) for intent in INTENTS}
        record["usage"].update(followup_count_scope="classified_substantive_user_instructions", human_message_coverage="rule_based_partial")
        record["provenance"]["human_message_count"] = "rule_based_poc"
    validate_record(record)
    return record


def validate_record(record):
    if record.get("schema") not in {SCHEMA, "fbn-task-summary-0"}:
        raise ValueError("Unsupported summary schema.")
    if not re.fullmatch(r"[0-9a-f-]{36}", record.get("summary_id", "")):
        raise ValueError("Invalid summary identity.")
    for group in ("task", "configuration", "usage", "nature", "feedback", "capture", "provenance"):
        if not isinstance(record.get(group), dict):
            raise ValueError("Missing summary group: " + group)
    canonical(record)  # Reject non-finite numeric values before any file is written.


def share_projection(record):
    """Fresh allowlist; never forward the private draft/checkpoint or arbitrary fields."""
    validate_record(record)
    if record["capture"]["state"] != "final" or not record["task"]["boundary_reviewed"]:
        raise ValueError("Confirm task boundaries and save the summary before exporting.")
    if record["feedback"].get("excluded"):
        raise ValueError("This task is excluded. Review that choice before exporting.")
    def number(value, integer=False):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
            return None
        return value if not integer or isinstance(value, int) else None
    def choice(value, choices, fallback="unknown"):
        return value if isinstance(value, str) and value in choices else fallback
    def token_projection(value):
        value = value if isinstance(value, dict) else {}
        return {k: number(value.get(k), True) for k in TOKEN_KEYS}
    def label_projection(value, choices):
        value = value if isinstance(value, dict) else {}
        confidence = number(value.get("confidence"))
        return {"suggested_label": choice(value.get("suggested_label"), choices, None),
                "confidence": confidence if confidence is not None and confidence <= 1 else None,
                "label_source": choice(value.get("label_source"), {"agent_suggestion", "rule_based_poc"}, None),
                "reviewed_label": choice(value.get("reviewed_label"), choices),
                "reviewed_source": "user_feedback" if value.get("reviewed_source") == "user_feedback" else None}
    task, capture, usage, config = (record[k] for k in ("task", "capture", "usage", "configuration"))
    boundary = choice(task.get("boundary_source"), {"since_last_run", "task_start_message", "whole_session", "user_adjusted"})
    result = {"schema": SCHEMA, "summary_id": record["summary_id"], "revision": number(record.get("revision"), True),
              "created_at": time_iso(record.get("created_at"))}
    result["task"] = {"boundary_source": boundary, "boundary_reviewed": True,
                      "scope": choice(task.get("scope"), {"one_task_one_chat", "one_task_manual_scope"}),
                      "started_at": time_iso(task.get("started_at")), "ended_at": time_iso(task.get("ended_at")),
                      "elapsed_minutes": number(task.get("elapsed_minutes")),
                      "final_status": choice(task.get("final_status"), {"completed", "interrupted", "active", "unknown"}),
                      "interval_complete": task.get("interval_complete") is True}
    result["capture"] = {"state": "final", "source": choice(capture.get("source"), {"local_rollout", "user_reported_only"}),
                         "parser_version": capture.get("parser_version") if re.fullmatch(r"fbn-local-[0-9]+", str(capture.get("parser_version"))) else "unknown",
                         "skill_version": capture.get("skill_version") if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", str(capture.get("skill_version"))) else "unknown",
                         "captured_at": time_iso(capture.get("captured_at")), "cutoff_at": time_iso(capture.get("cutoff_at")),
                         "source_pending_line": capture.get("source_pending_line") is True}
    harness = config.get("harness", {})
    safe_host = choice(harness.get("host"), {"desktop", "cli", "ide", "unknown"})
    safe_segments = []
    for index, segment in enumerate(config.get("segments", []), 1):
        c = segment.get("configuration", {})
        safe_segments.append({"index": index, "configuration": {"model": safe_model(c.get("model")),
            "effort": choice(c.get("effort"), EFFORTS), "permission": safe_permission(c.get("permission"))},
            "turns": number(segment.get("turns"), True),
            "status_counts": {k: number(v, True) for k, v in segment.get("status_counts", {}).items() if k in {"active", "completed", "interrupted", "unknown"}},
            "resources": token_projection(segment.get("resources"))})
    configurations = list(dict.fromkeys(s["configuration"]["model"]+" · "+s["configuration"]["effort"] for s in safe_segments))
    result["configuration"] = {"harness": {"name": "codex", "host": safe_host, "runtime": safe_runtime(harness.get("runtime")),
        "provider": choice(harness.get("provider"), PROVIDERS)}, "configurations": configurations,
        "config": configurations[0] if len(configurations) == 1 else "Mixed configurations" if configurations else "Unknown configuration",
        "permission": [safe_permission(v) for v in config.get("permission", [])], "segments": safe_segments,
        "manifest_coverage": "partial_reported_configuration"}
    coverage = usage.get("resource_coverage", {})
    allowed_issues = {"malformed_line", "legacy_counter_reset", "foreign_usage_excluded", "conflicting_native_usage",
                      "unidentified_native_usage", "implicit_usage_turn", "partial_resource_records", "usage_attribution_uses_sequence", "terminal_after_invocation"}
    result["usage"] = {"turns": number(usage.get("turns"), True), "user_followups": number(usage.get("user_followups"), True),
        "tool_calls": number(usage.get("tool_calls"), True),
        "followup_count_scope": choice(usage.get("followup_count_scope"), {"logged_user_role_records", "classified_substantive_user_instructions"}),
        "human_message_coverage": choice(usage.get("human_message_coverage"), {"unknown_injected_context_not_distinguishable", "rule_based_partial"}),
        "resources": token_projection(usage.get("resources")),
        "resource_coverage": {"known_turns": number(coverage.get("known_turns"), True), "selected_turns": number(coverage.get("selected_turns"), True),
            "status": choice(coverage.get("status"), {"partial_lower_bound", "unavailable", "recorded_turns"}),
            "source_counts": {k: number(v, True) for k, v in coverage.get("source_counts", {}).items() if k in {"native_request", "legacy_counter", "unavailable"}},
            "field_known_turns": {k: number(coverage.get("field_known_turns", {}).get(k), True) for k in TOKEN_KEYS}},
        "first_token_ms": number(usage.get("first_token_ms")),
        "issues": [v for v in usage.get("issues", []) if v in allowed_issues],
        "session_issues": [v for v in usage.get("session_issues", []) if v in allowed_issues],
        "scope": "selected_parent_chat_turns", "descendant_and_reviewer_coverage": "unknown", "cost": None}
    nature = record["nature"]
    result["nature"] = {k: label_projection(nature.get(k), CHOICES[k]) for k in ("category", "difficulty")}
    followups = []
    for i, value in enumerate(nature.get("followups", []), 1):
        followups.append(dict(label_projection(value, INTENTS), ref="f%d" % i, turn=number(value.get("turn"), True), timestamp=time_iso(value.get("timestamp"))))
    result["nature"].update(followups=followups, interaction_lens={intent: sum(f["reviewed_label"] == intent for f in followups) for intent in INTENTS})
    feedback = record["feedback"]
    clean = validate_feedback({k: feedback.get(k) for k in ("outcome", "corrections", "experience_score", "reuse", "switch_reason", "excluded")}, strict=True)
    result["feedback"] = {k: clean[k] for k in ("outcome", "corrections", "experience_score", "reuse", "switch_reason", "excluded")}
    result["feedback"].update(recorded_at=time_iso(feedback.get("recorded_at")), source="user_feedback" if feedback.get("source") == "user_feedback" else None)
    result["provenance"] = {"configuration": "unavailable" if capture.get("source") == "user_reported_only" else "observed_log",
        "usage": "unavailable" if capture.get("source") == "user_reported_only" else "derived_from_observed_log",
        "human_message_count": choice(record["provenance"].get("human_message_count"), {"unverified", "rule_based_poc"}),
        "boundary": boundary, "feedback": "explicit_answers_only"}
    result["not_available"] = list(UNAVAILABLE)
    canonical(result)
    return result


def task_pulse(record):
    usage, task, feedback = record["usage"], record["task"], record["feedback"]
    coverage = usage["resource_coverage"]
    total = usage["resources"]["total_tokens"]
    return ("FBN task summary (local; not uploaded)\n"
            "Task: %s → %s · %s min elapsed (not active time) · %s\n"
            "Configuration: %s | Codex %s %s\n"
            "Usage: %s turns · %s follow-ups (see capture scope; classification can be wrong) · %s top-level tool calls · %s tokens (%s/%s turns recorded; %s)\n"
            "Nature: %s · %s | reviewed follow-ups: %s\n"
            "Feedback: %s · corrections %s · experience %s · would reuse %s\n"
            "Unavailable: task cost, active/repair time, retries, complete tool/skill manifest, served-model proof"
            % (task["started_at"] or "unknown", task["ended_at"] or "unknown", task["elapsed_minutes"] if task["elapsed_minutes"] is not None else "unknown", task["boundary_source"],
               record["configuration"]["config"], record["configuration"]["harness"]["host"], record["configuration"]["harness"]["runtime"],
               usage["turns"] if usage["turns"] is not None else "unknown", usage["user_followups"] if usage["user_followups"] is not None else "unknown", usage["tool_calls"] if usage["tool_calls"] is not None else "unknown", total if total is not None else "unknown", coverage["known_turns"], coverage["selected_turns"], coverage["status"],
               record["nature"]["category"]["reviewed_label"], record["nature"]["difficulty"]["reviewed_label"], record["nature"]["interaction_lens"],
               feedback["outcome"], feedback["corrections"] if feedback["corrections"] is not None else "unknown",
               str(feedback["experience_score"])+"/10" if feedback["experience_score"] is not None else "unknown", feedback["reuse"]))
