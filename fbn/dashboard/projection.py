"""Allowlisted projection from locally enriched tasks to model dashboard views."""
from urllib.parse import urlencode

from fbn.dashboard.captured_tasks import redacted_export
from fbn.session_analysis.capture.sources import stamp


def dashboard_data(data):
    exported = redacted_export(data)
    safe_tasks = {t["id"]: t for t in exported["tasks"]}
    sessions = {s["id"]: s for s in data["sessions"]}
    rows = []
    for task in data["tasks"]:
        if task["feedback"].get("excluded"):
            continue
        row = dict(safe_tasks[task["id"]])
        row["feedback"] = dict(row["feedback"], experience_score=task["feedback"].get("experience_score"),
                               switch_reason=task["feedback"].get("switch_reason", "unknown"))
        turns = []
        for member in task["members"]:
            session = sessions.get(member["session_id"])
            if session:
                turns.extend(t for t in session["turns"] if t["id"] in member["turn_ids"])
        starts = [stamp(t.get("started_at")) for t in turns]
        ends = [stamp(t.get("ended_at")) for t in turns]
        complete_members = all(m["session_id"] in sessions for m in task["members"])
        row["elapsed_minutes"] = (max(ends)-min(starts))/60 if complete_members and starts and all(x is not None for x in starts+ends) else None
        row["elapsed_minutes"] = max(0, row["elapsed_minutes"]) if row["elapsed_minutes"] is not None else None
        row["timestamp"] = min((t["started_at"] for t in turns if t.get("started_at")), default=None)
        row["reviewed_at"] = task["feedback"].get("reviewed_at")
        row["config"] = row["configurations"][0] if len(row["configurations"]) == 1 else "Mixed configurations"
        member = next((m for m in task["members"] if m["session_id"] in sessions), task["members"][0])
        row["enrich_url"] = "/?" + urlencode({"mode": data["mode"], "session": member["session_id"], "task": task["id"], "view": "companion"})
        if row["timestamp"]:
            row["enrich_url"] += "&" + urlencode({"start": data["window"]["start"], "end": data["window"]["end"]})
        row["events"] = [{"id": e["id"], "type": e["type"], "timestamp": e.get("timestamp"),
                          "intent": e.get("intent", "unknown")} for e in sorted(task["events"], key=lambda e: e.get("timestamp") or "")]
        rows.append(row)
    cost_source = data["status"]["sources"].get("codexbar_cost", {})
    cost = cost_source.get("data") or {}
    return {"schema": "fbn-observatory-1", "mode": data["mode"], "scope": "one local participant",
            "window": exported["window"], "metrics": data["metrics"], "tasks": rows,
            "sources": exported["sources"], "refreshed_at": data["status"].get("last_refresh"),
            "aggregate_cost": {"amount": cost.get("totals", {}).get("totalCost"),
                               "currency": "USD", "scope": "all projects / CodexBar rolling period",
                               "period": cost.get("reportingPeriod"), "status": cost_source.get("status", "unavailable")},
            "notes": ["Personal tasks are not community-wide evidence.", "Unknown outcomes remain in denominators.",
                      "Mixed configurations are not attributed to one model.", "Individual task cost is unavailable."]}
