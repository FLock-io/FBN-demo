"""Read saved analytics and dashboard inputs from local restricted submissions."""
from datetime import date, datetime
import json
from pathlib import Path
import re

from fbn.session_analysis.library import MAX_FILE_BYTES, SUPPORTED_SCHEMAS
from fbn.session_analysis.output_policy import SHANGHAI
from fbn.session_analysis.submission import validate_submission


FOLDER = "task-summary-2026-11-05"
SNAPSHOT_FOLDER_LABEL = "Selected summaries"
BATCH_FILENAME = re.compile(r"batch-session-(\d+)-[0-9a-f]{12}\.json")
NON_SUMMARY_FILES = {".dashboard-windows.json", "batch-status.json", "batch-review-result.json"}
WINDOWS = (7, 14, 30)


def _date_windows(records):
    work_dates = {}
    for record in records:
        work_date = record["timing"].get("work_date")
        if work_date is not None:
            work_dates[record["record_id"]] = date.fromisoformat(work_date)
    if not work_dates:
        return None

    as_of = datetime.now(SHANGHAI).date()
    windows = {
        str(days): sorted(identity for identity, work_date in work_dates.items()
                          if 0 <= (as_of - work_date).days < days)
        for days in WINDOWS
    }
    return {"as_of": as_of.isoformat(), "dated_record_ids": sorted(work_dates), "windows": windows}


def dashboard_submissions(local_root, *, summary_folder=None):
    directory = Path(summary_folder) if summary_folder else local_root / FOLDER
    available = directory.is_absolute() and not directory.is_symlink() and directory.is_dir()
    result = {"schema": "fbn-dashboard-submissions-1", "available": available,
              "folder": directory.name or str(directory), "sessions": [], "invalid_count": 0}
    if not available:
        return result

    by_identity = {}
    directory = directory.resolve()
    for path in sorted(directory.rglob("*.json")):
        if path.name in NON_SUMMARY_FILES:
            continue
        try:
            if path.is_symlink() or path.resolve(strict=True) != path or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
                raise ValueError("invalid_submission_file")
            document = json.loads(path.read_bytes())
            if isinstance(document, dict) and document.get("schema") in SUPPORTED_SCHEMAS:
                continue
            record = validate_submission(document)
        except (OSError, ValueError, RecursionError, OverflowError):
            result["invalid_count"] += 1
            continue
        batch = BATCH_FILENAME.fullmatch(path.name)
        by_identity.setdefault(record["record_id"], []).append((batch.group(1) if batch else None, record))

    for identity, versions in by_identity.items():
        revision = max(record["revision"] for _, record in versions)
        latest = [record for _, record in versions if record["revision"] == revision]
        if any(record != latest[0] for record in latest):
            result["invalid_count"] += len(latest)
            continue
        ordinal = next((ordinal for ordinal, _ in versions if ordinal is not None), None)
        label = "Batch session " + ordinal if ordinal else "Session " + identity.replace("-", "")[:12]
        result["sessions"].append({"label": label, "record": latest[0]})
    date_windows = _date_windows([item["record"] for item in result["sessions"]])
    if date_windows is not None:
        result["date_windows"] = date_windows
    return result
