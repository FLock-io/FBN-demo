"""Persistent local collection, reviewed task boundaries, and descriptive metrics."""
import fcntl
import json
import secrets
import sqlite3
import statistics
import threading
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .sources import VERSION, TOKEN_KEYS, now_iso, opaque, read_increment, run_bar, stamp

TIMEZONE = ZoneInfo("Asia/Macau")
CATEGORIES = ("unknown", "coding", "research", "writing", "data", "operations", "other")
OUTCOMES = ("unknown", "accepted", "partly_done", "unsuccessful")
INTENTS = ("unknown", "correction", "clarification", "new_requirement", "exploration")


def window(days=7, start=None, end=None):
    today = datetime.now(TIMEZONE).date()
    end_date = datetime.strptime(end, "%Y-%m-%d").date() if end else today
    start_date = datetime.strptime(start, "%Y-%m-%d").date() if start else end_date - timedelta(days=days - 1)
    if start_date > end_date or (end_date - start_date).days > 365:
        raise ValueError("Choose an ordered date window of at most 366 days.")
    begin = datetime.combine(start_date, datetime.min.time(), TIMEZONE)
    finish = datetime.combine(end_date + timedelta(days=1), datetime.min.time(), TIMEZONE)
    return {"start": start_date.isoformat(), "end": end_date.isoformat(), "timezone": str(TIMEZONE),
            "from_ts": begin.timestamp(), "to_ts": finish.timestamp(), "current_day_incomplete": end_date >= today}


def in_window(ts, w):
    t = stamp(ts)
    return t is not None and w["from_ts"] <= t < w["to_ts"]


def add_usage(rows):
    result = {}
    for key in TOKEN_KEYS:
        values = [r.get(key) for r in rows]
        result[key] = sum(v for v in values if isinstance(v, int)) if values and all(v is not None for v in values) else None
    return result


class Engine:
    def __init__(self, local, codex_home=None, helper=None, days=7):
        self.local = Path(local)
        self.local.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.db_path = self.local / "fbn.sqlite3"
        self.codex_home = Path(codex_home or Path.home() / ".codex")
        self.helper = helper or "/Applications/CodexBar.app/Contents/Helpers/CodexBarCLI"
        self.days = days
        self.lock = threading.RLock()
        self.refresh_lock = threading.Lock()
        self.refreshing = False
        with self.connect() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, saved TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS sources (name TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS feedback (id TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS boundaries (session TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS links (member TEXT PRIMARY KEY, group_id TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS labels (event TEXT PRIMARY KEY, intent TEXT NOT NULL);
            """)
            db.execute("INSERT OR IGNORE INTO metadata VALUES ('salt',?)", (secrets.token_hex(24),))
            self.salt = db.execute("SELECT value FROM metadata WHERE key='salt'").fetchone()[0]

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.db_path, timeout=15)
        try:
            db.execute("PRAGMA journal_mode=WAL")
            with db:
                yield db
        finally:
            db.close()

    def source_result(self, name, data=None, error=None, extra=None):
        with self.lock, self.connect() as db:
            row = db.execute("SELECT value FROM sources WHERE name=?", (name,)).fetchone()
            previous = json.loads(row[0]) if row else {}
            status = {"name": name, "checked_at": now_iso(), "last_good_at": previous.get("last_good_at"),
                      "status": "stale" if error and previous.get("data") is not None else "unavailable" if error else "healthy",
                      "error": error, "data": previous.get("data") if error else data, **(extra or {})}
            if not error:
                status["last_good_at"] = now_iso()
            db.execute("INSERT OR REPLACE INTO sources VALUES (?,?)", (name, json.dumps(status)))

    def collect_logs(self, w):
        discovered, saved_count, failed, pending = 0, 0, 0, 0
        paths = []
        for folder in ("sessions", "archived_sessions"):
            root = self.codex_home / folder
            if not root.is_dir():
                continue
            for path in root.rglob("*.jsonl"):
                try:
                    if path.stat().st_mtime >= w["from_ts"] or any(w["start"] <= part[:10] <= w["end"] for part in [path.name.removeprefix("rollout-")]):
                        paths.append(path)
                except OSError:
                    failed += 1
        if not (self.codex_home / "sessions").is_dir() and not (self.codex_home / "archived_sessions").is_dir():
            self.source_result("codex_logs", error="source_folder_unavailable")
            return
        with self.lock, self.connect() as db:
            for path in paths:
                discovered += 1
                old = db.execute("SELECT saved FROM files WHERE path=?", (str(path),)).fetchone()
                saved = json.loads(old[0]) if old else None
                try:
                    result = read_increment(path, saved, self.salt)
                    pending += result["pending_line"]
                    db.execute("INSERT OR REPLACE INTO files VALUES (?,?)", (str(path), json.dumps(result)))
                    saved_count += 1
                except OSError:
                    failed += 1
        self.source_result("codex_logs", {"files": saved_count, "discovered": discovered, "failed_files": failed,
                           "pending_lines": pending, "parser": VERSION}, error="partial_read_failure" if failed and not saved_count else None,
                           extra={"partial": bool(failed), "period": {"start": w["start"], "end": w["end"]}})

    def refresh(self, start=None, end=None):
        if not self.refresh_lock.acquire(blocking=False):
            return False
        self.refreshing = True
        try:
            with (self.local / "import.lock").open("a") as lock_file:
                try:
                    fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return False
                w = window(self.days, start, end)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    jobs = {mode: pool.submit(run_bar, self.helper, mode, self.days) for mode in ("cost", "usage")}
                    try:
                        self.collect_logs(w)
                    except Exception:
                        self.source_result("codex_logs", error="reader_error")
                    for mode, job in jobs.items():
                        try:
                            data, error = job.result()
                        except Exception:
                            data, error = None, "adapter_error"
                        self.source_result("codexbar_" + mode, data, error)
                with self.connect() as db:
                    db.execute("INSERT OR REPLACE INTO metadata VALUES ('last_refresh',?)", (now_iso(),))
                    db.execute("INSERT OR REPLACE INTO metadata VALUES ('window',?)", (json.dumps({"start": w["start"], "end": w["end"]}),))
            return True
        finally:
            self.refreshing = False
            self.refresh_lock.release()

    def status(self):
        with self.lock, self.connect() as db:
            sources = {name: json.loads(value) for name, value in db.execute("SELECT name,value FROM sources")}
            updated = db.execute("SELECT value FROM metadata WHERE key='last_refresh'").fetchone()
        for name in ("codex_logs", "codexbar_cost", "codexbar_usage"):
            sources.setdefault(name, {"name": name, "status": "unavailable", "error": "not_collected", "data": None})
        return {"refreshing": self.refreshing, "last_refresh": updated[0] if updated else None, "sources": sources}

    def raw_states(self, mode):
        if mode == "synthetic":
            return json.loads((Path(__file__).resolve().parents[1] / "data/fixtures/demo.json").read_text())
        with self.lock, self.connect() as db:
            files = [json.loads(row[0]) for row in db.execute("SELECT saved FROM files")]
        # An archived/live copy is one session. Use the most complete normalized copy.
        states = {}
        for f in files:
            s = f["state"]
            if s["id"] not in states or f["offset"] > states[s["id"]]["offset"]:
                states[s["id"]] = f
        return [f["state"] for f in states.values()]

    def dataset(self, mode="actual", start=None, end=None, project=None):
        if mode not in {"actual", "synthetic"}:
            raise ValueError("Unknown data mode.")
        w = window(self.days, start, end)
        if mode == "synthetic":
            # Fictional fixture dates are relative to today when rendered.
            raw = self.raw_states(mode)
            anchor = stamp(raw[0]["observed_start"])
            today_noon = datetime.now(TIMEZONE).replace(hour=12, minute=0, second=0, microsecond=0).timestamp()
            shift = today_noon - anchor
            for s in raw:
                for obj in [s, *s["turns"].values(), *s["events"], *s["usage"].values()]:
                    for k in ("timestamp", "started_at", "ended_at", "observed_start", "observed_end"):
                        if obj.get(k):
                            obj[k] = datetime.fromtimestamp(stamp(obj[k]) + shift, timezone.utc).isoformat()
        else:
            raw = self.raw_states(mode)
        with self.lock, self.connect() as db:
            feedback = {key: json.loads(value) for key, value in db.execute("SELECT id,value FROM feedback")}
            boundaries = {key: json.loads(value) for key, value in db.execute("SELECT session,value FROM boundaries")}
            links = dict(db.execute("SELECT member,group_id FROM links"))
            labels = dict(db.execute("SELECT event,intent FROM labels"))
        sessions, segments = [], []
        all_projects = sorted({s["project"] for s in raw if any(in_window(t.get("started_at"), w) for t in s["turns"].values()) or any(in_window(e["timestamp"], w) for e in s["events"])})
        for state in raw:
            activity_turns = {e["turn_id"] for e in state["events"] if in_window(e["timestamp"], w)}
            activity_turns.update(u["turn_id"] for u in state["usage"].values() if in_window(u["timestamp"], w))
            turns = [dict(t) for t in state["turns"].values() if in_window(t.get("started_at"), w) or t["id"] in activity_turns]
            turns.sort(key=lambda t: t.get("started_at") or "")
            if not turns:
                continue
            selected_turns = {t["id"] for t in turns}
            usage_by_turn = defaultdict(list)
            for u in state["usage"].values():
                if in_window(u["timestamp"], w):
                    usage_by_turn[u["turn_id"]].append(u)
            events = [{**e, "intent": labels.get(e["id"], "unknown")} for e in state["events"]
                      if e["turn_id"] in selected_turns and in_window(e["timestamp"], w)]
            for index, turn in enumerate(turns):
                usage = usage_by_turn[turn["id"]]
                native = [u for u in usage if u["source"] == "native"]
                chosen = [u for u in native if not u.get("conflict")] if native else [u for u in usage if u["source"] == "legacy"]
                turn["resources"] = add_usage([u["usage"] for u in chosen])
                turn["resource_source"] = "native_request" if native else "legacy_counter" if chosen else "unavailable"
                turn["resource_records"] = len(chosen)
                turn["coverage_note"] = ""
                legacy_total = sum(u["usage"].get("total_tokens") or 0 for u in usage if u["source"] == "legacy")
                native_total = sum(u["usage"].get("total_tokens") or 0 for u in chosen) if native else None
                if native and native_total < legacy_total:
                    turn["coverage_note"] = "Native request records cover fewer tokens than legacy counters; shown as a lower bound."
                turn["number"] = index + 1
                turn["configuration"] = f'{turn["model"]} · {turn["effort"]}'
            session_usage = add_usage([t["resources"] for t in turns if t["resources"]["total_tokens"] is not None])
            session = {"id": state["id"], "project": state["project"], "runtime": state["runtime"], "provider": state["provider"],
                       "host": state["host"], "started_at": turns[0]["started_at"], "ended_at": turns[-1].get("ended_at"),
                       "status": turns[-1]["status"], "turns": turns, "events": events, "resources": session_usage,
                       "configurations": sorted({t["configuration"] for t in turns}), "issues": state.get("issues", []),
                       "resource_coverage": f'{sum(t["resources"]["total_tokens"] is not None for t in turns)}/{len(turns)} turns',
                       "cost": None, "cost_note": "CodexBar does not expose individual session costs in this installed JSON payload.",
                       "mode": mode}
            known_models = {t["model"] for t in turns if t["model"] != "unknown"}
            session["kind"] = "automated_review" if known_models == {"codex-auto-review"} else "conversation"
            session["activity_at"] = min((e["timestamp"] for e in events), default=session["started_at"])
            sessions.append(session)
            splits = set(boundaries.get(session["id"], []))
            anchors = {}
            anchor = None
            for full_turn in sorted(state["turns"].values(), key=lambda t: t.get("started_at") or ""):
                if anchor is None or full_turn["id"] in splits:
                    anchor = full_turn["id"]
                anchors[full_turn["id"]] = anchor
            # IDs are anchored to source turn identities, so append/restart leaves feedback attached.
            current = None
            for turn in turns:
                starter = anchors[turn["id"]]
                if current is None or starter != current["starter"]:
                    member_id = opaque(self.salt, "member", session["id"], starter)
                    current = {"member_id": member_id, "id": links.get(member_id, member_id), "session_id": session["id"],
                               "project": session["project"], "turn_ids": [], "turns": [], "starter": starter, "boundary": "reviewed" if splits else "provisional"}
                    segments.append(current)
                current["turn_ids"].append(turn["id"])
                current["turns"].append(turn)
            session["segments"] = [{k: m[k] for k in ("id", "member_id", "turn_ids", "boundary")} for m in segments if m["session_id"] == session["id"]]
        tasks_by_id = {}
        for segment in segments:
            key = segment["id"]
            if key not in tasks_by_id:
                is_review = {t["model"] for t in segment["turns"] if t["model"] != "unknown"} == {"codex-auto-review"}
                fb = {"category": "unknown", "difficulty": "unknown", "outcome": "unknown", "corrections": None,
                      "reuse": "unknown", "switch_reason": "unknown", "experience_score": None, "excluded": is_review, **feedback.get(key, {})}
                tasks_by_id[key] = {"id": key, "feedback": fb, "members": [], "configurations": set(), "resources_list": [], "events": []}
            task = tasks_by_id[key]
            task["members"].append({k: segment[k] for k in ("member_id", "session_id", "project", "turn_ids", "boundary")})
            task["configurations"].update(t["configuration"] for t in segment["turns"])
            task["resources_list"].extend(t["resources"] for t in segment["turns"] if t["resources"]["total_tokens"] is not None)
            task["events"].extend(e for s in sessions if s["id"] == segment["session_id"] for e in s["events"] if e["turn_id"] in segment["turn_ids"])
        tasks = []
        for task in tasks_by_id.values():
            task["configurations"] = sorted(task["configurations"])
            task["resources"] = add_usage(task.pop("resources_list"))
            task["reviewed_corrections"] = sum(e["intent"] == "correction" for e in task["events"])
            task["unreviewed_followups"] = sum(e["type"] == "user_followup" and e["intent"] == "unknown" for e in task["events"])
            task["linked"] = len(task["members"]) > 1
            tasks.append(task)
        if project:
            sessions = [s for s in sessions if s["project"] == project]
            tasks = [t for t in tasks if any(m["project"] == project for m in t["members"])]
        sessions.sort(key=lambda s: s["activity_at"], reverse=True)
        source_status = self.status() if mode == "actual" else {"refreshing": False, "last_refresh": None, "sources": {}}
        local_tokens = sum(s["resources"]["total_tokens"] or 0 for s in sessions)
        bar = source_status["sources"].get("codexbar_cost", {}).get("data") or {}
        bar_tokens = bar.get("totals", {}).get("totalTokens")
        default_window = window(self.days)
        comparable = mode == "actual" and not project and w["start"] == default_window["start"] and w["end"] == default_window["end"]
        comparison = {"local_tokens": local_tokens, "codexbar_tokens": bar_tokens,
                      "status": "matched" if comparable and bar_tokens == local_tokens else "different_snapshots_or_coverage" if comparable and bar_tokens is not None else "not_comparable",
                      "note": "Independent snapshots can differ while sessions are active. The CodexBar bucket timezone is not reported in this payload. No totals are added together."}
        return {"mode": mode, "window": w, "projects": all_projects, "sessions": sessions, "tasks": tasks,
                "status": source_status, "metrics": metrics(tasks), "parser": VERSION, "reconciliation": comparison}

    def save_feedback(self, task_id, value, mode="actual"):
        if not isinstance(value, dict):
            raise ValueError("Feedback must be an object.")
        data = self.dataset(mode)
        if task_id not in {t["id"] for t in data["tasks"]}:
            # Previously imported/date-filtered task keys remain usable only if a boundary/link generates them.
            data = self.dataset(mode, start=(datetime.now(TIMEZONE).date()-timedelta(days=365)).isoformat())
            if task_id not in {t["id"] for t in data["tasks"]}:
                raise ValueError("Unknown task.")
        allowed = {"category": CATEGORIES, "difficulty": ("unknown", "routine", "complex"), "outcome": OUTCOMES,
                   "reuse": ("unknown", "yes", "maybe", "no"), "switch_reason": ("unknown", "failure", "quota", "price", "experiment", "other")}
        clean = {}
        for key, choices in allowed.items():
            clean[key] = value.get(key, "unknown")
            if clean[key] not in choices:
                raise ValueError(f"Invalid {key}.")
        correction = value.get("corrections")
        if correction is not None and (not isinstance(correction, int) or isinstance(correction, bool) or not 0 <= correction <= 10000):
            raise ValueError("Corrections must be blank or a nonnegative whole number.")
        clean.update(corrections=correction, excluded=value.get("excluded", False), reviewed_at=now_iso(), source="user_feedback")
        score = value.get("experience_score")
        if score is not None and (not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 10):
            raise ValueError("Experience must be blank or a whole number from 1 to 10.")
        clean["experience_score"] = score
        if not isinstance(clean["excluded"], bool):
            raise ValueError("Excluded must be true or false.")
        with self.lock, self.connect() as db:
            db.execute("INSERT OR REPLACE INTO feedback VALUES (?,?)", (task_id, json.dumps(clean)))
        return clean

    def split(self, session_id, turn_id, mode="actual", remove=False):
        data = self.dataset(mode, start=(datetime.now(TIMEZONE).date()-timedelta(days=365)).isoformat())
        session = next((s for s in data["sessions"] if s["id"] == session_id), None)
        if not session or turn_id not in {t["id"] for t in session["turns"][1:]}:
            raise ValueError("Choose a turn after the first turn.")
        with self.lock, self.connect() as db:
            row = db.execute("SELECT value FROM boundaries WHERE session=?", (session_id,)).fetchone()
            ids = set(json.loads(row[0]) if row else [])
            ids.discard(turn_id) if remove else ids.add(turn_id)
            db.execute("INSERT OR REPLACE INTO boundaries VALUES (?,?)", (session_id, json.dumps(sorted(ids))))

    def link(self, member_id, target_id, mode="actual"):
        data = self.dataset(mode, start=(datetime.now(TIMEZONE).date()-timedelta(days=365)).isoformat())
        members = {m["member_id"]: t["id"] for t in data["tasks"] for m in t["members"]}
        if member_id not in members or target_id and target_id not in {t["id"] for t in data["tasks"]}:
            raise ValueError("Choose an existing task.")
        with self.lock, self.connect() as db:
            if target_id:
                db.execute("INSERT OR REPLACE INTO links VALUES (?,?)", (member_id, target_id))
            else:
                db.execute("DELETE FROM links WHERE member=?", (member_id,))

    def label(self, event_id, intent, mode="actual"):
        if intent not in INTENTS:
            raise ValueError("Unknown interaction label.")
        data = self.dataset(mode, start=(datetime.now(TIMEZONE).date()-timedelta(days=365)).isoformat())
        if event_id not in {e["id"] for s in data["sessions"] for e in s["events"] if e["type"] == "user_followup"}:
            raise ValueError("Choose a user follow-up.")
        with self.lock, self.connect() as db:
            db.execute("INSERT OR REPLACE INTO labels VALUES (?,?)", (event_id, intent))


def metrics(tasks, threshold=1):
    included = [t for t in tasks if not t["feedback"].get("excluded")]
    n = len(included)
    known = sum(t["feedback"]["outcome"] != "unknown" for t in included)
    accepted = sum(t["feedback"]["outcome"] == "accepted" for t in included)
    low = sum(t["feedback"]["outcome"] == "accepted" and t["feedback"]["corrections"] is not None and t["feedback"]["corrections"] <= threshold for t in included)
    corrections = [t["feedback"]["corrections"] for t in included if t["feedback"]["corrections"] is not None]
    reuse = {answer: sum(t["feedback"]["reuse"] == answer for t in included) for answer in ("yes", "maybe", "no", "unknown")}
    reuse_answered = reuse["yes"] + reuse["maybe"] + reuse["no"]
    return {"tasks": n, "known_outcomes": known, "accepted": accepted, "low_repair_accepted": low,
            "outcome_coverage": known/n if n else None, "confirmed_share": low/n if n else None,
            "unknown_outcomes": n-known, "threshold": threshold, "excluded": len(tasks)-n,
            "token_total": sum(t["resources"]["total_tokens"] or 0 for t in included),
            "token_tasks_known": sum(t["resources"]["total_tokens"] is not None for t in included),
            "median_corrections": statistics.median(corrections) if corrections else None, "correction_count_coverage": len(corrections),
            "reuse_counts": reuse, "reuse_answered": reuse_answered, "reuse_yes_share": reuse["yes"]/reuse_answered if reuse_answered else None,
            "estimated_cost_per_accepted_task": None, "task_cost_note": "Individual task costs are unavailable; aggregate CodexBar cost is not allocated across tasks."}


def redacted_export(data):
    """A fresh object, built from allowed fields. Never serialize private source state."""
    model_prefixes = ("gpt-", "claude-", "gemini-", "deepseek-", "mimo-", "qwen", "unknown")
    def configs(task):
        return [c if c.startswith(model_prefixes) and "@" not in c and "/" not in c else "other reported configuration" for c in task["configurations"]]
    return {"schema": "fbn-summary-1", "mode": data["mode"], "exported_at": now_iso(),
            "window": {k: data["window"][k] for k in ("start", "end", "timezone", "current_day_incomplete")},
            "metrics": data["metrics"], "tasks": [{"id": t["id"], "configurations": configs(t), "resources": t["resources"],
                "feedback": {k: t["feedback"].get(k) for k in ("category", "difficulty", "outcome", "corrections", "reuse", "excluded", "experience_score")},
                "linked_segments": len(t["members"]), "reviewed_corrections": t["reviewed_corrections"],
                "unreviewed_followups": t["unreviewed_followups"]} for t in data["tasks"]],
            "sources": [{"name": name, "status": s["status"], "last_good_at": s.get("last_good_at")}
                        for name,s in data["status"]["sources"].items()]}
