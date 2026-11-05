"""Deterministic aggregation of source-matched human reviews, separate from model labels."""
from collections import defaultdict
from pathlib import Path
import json
import re
import statistics

from fbn.session_analysis.analysis.storage import write_json


SCHEMA = "fbn-reviewed-session-feedback-1"
FILENAME = "reviewed-feedback.json"
LIMITATIONS = [
    "These are user-entered session reviews, separate from automatic assessments.",
    "Groups use the models and reasoning settings recorded for the original work, not the evaluator.",
    "A mixed-configuration session counts once in every recorded combination; group counts overlap.",
    "Session feedback is not allocated causally to a particular model or work turn.",
    "Missing reviews stay unavailable; a missing answer is not a negative answer or a zero score.",
    "Work-score averages summarize the user's 1–5 ordinal ratings, not independently verified correctness.",
]


def _identity(value):
    if not isinstance(value, dict):
        return None
    identity, revision, digest = value.get("summary_id"), value.get("revision"), value.get("source_sha256")
    if (not isinstance(identity, str) or not identity or type(revision) is not int
            or not isinstance(digest, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", digest)):
        return None
    return identity, revision, digest.lower()


def _configurations(value):
    pairs = set()
    for item in value if isinstance(value, list) else []:
        if not isinstance(item, dict):
            continue
        pair = tuple(item.get(key).strip() if isinstance(item.get(key), str) and item[key].strip()
                     else "unknown" for key in ("model", "reasoning_effort"))
        pairs.add(pair)
    return sorted(pairs or {("unknown", "unknown")})


def _review(value):
    if not isinstance(value, dict) or value.get("source") != "user_review":
        return None
    use, happy, score = value.get("will_use"), value.get("happy_with_work"), value.get("worked_score")
    if ((use is not None and type(use) is not bool)
            or (happy is not None and (not isinstance(happy, str) or happy not in {"positive", "neutral", "negative"}))
            or (score is not None and (type(score) is not int or not 1 <= score <= 5))
            or all(answer is None for answer in (use, happy, score))):
        return None
    return {"will_use": use, "happy_with_work": happy, "worked_score": score,
            "reviewed_at": value.get("reviewed_at") if isinstance(value.get("reviewed_at"), str) else None}


def _statistics(items):
    reviewed = [item["review"] for item in items if item["review"] is not None]
    uses = [r["will_use"] for r in reviewed if r["will_use"] is not None]
    happy = [r["happy_with_work"] for r in reviewed if r["happy_with_work"] is not None]
    scores = [r["worked_score"] for r in reviewed if r["worked_score"] is not None]
    return {
        "session_summaries": len(items), "reviewed_session_summaries": len(reviewed),
        "review_coverage": {"numerator": len(reviewed), "denominator": len(items),
                            "fraction": len(reviewed) / len(items) if items else None},
        "will_use": {"yes": uses.count(True), "no": uses.count(False), "answered": len(uses),
                     "unavailable": len(items) - len(uses),
                     "yes_fraction": uses.count(True) / len(uses) if uses else None},
        "satisfaction": {**{label: happy.count(label) for label in ("positive", "neutral", "negative")},
                         "answered": len(happy), "unavailable": len(items) - len(happy)},
        "worked_score": {"answered": len(scores), "unavailable": len(items) - len(scores),
                         "distribution": {str(score): scores.count(score) for score in range(1, 6)},
                         "mean": statistics.mean(scores) if scores else None,
                         "median": statistics.median(scores) if scores else None},
    }


def build_reviewed_feedback(manifest, payload=None):
    """Join reviews only to exact selected summary versions recorded in the run."""
    payload = payload if isinstance(payload, dict) and payload.get("schema") == SCHEMA else {}
    entries = {e.get("input_file"): e for e in manifest.get("entries", [])
               if isinstance(e, dict) and e.get("status") != "excluded"}
    inputs, seen, rejected_inputs = [], set(), 0
    inventory = payload.get("inputs") if isinstance(payload.get("inputs"), list) else []
    for item in inventory:
        identity = _identity(item)
        entry = entries.get(item.get("input_file")) if isinstance(item, dict) else None
        if (identity is None or entry is None or entry.get("input_sha256", "").lower() != identity[2]
                or (entry.get("summary_id") is not None and entry["summary_id"] != identity[0])
                or (entry.get("revision") is not None and entry["revision"] != identity[1])):
            rejected_inputs += 1
            continue
        if identity in seen:
            continue
        seen.add(identity)
        inputs.append({"identity": identity, "input_file": item["input_file"],
                       "configurations": _configurations(item.get("configurations")), "review": None})
    # An absent inventory must not turn selected-but-unreviewed inputs into a zero denominator.
    covered_files = {item["input_file"] for item in inputs}
    for name, entry in entries.items():
        if name not in covered_files:
            inputs.append({"identity": None, "input_file": name,
                           "configurations": [("unknown", "unknown")], "review": None})
    indexed = {item["identity"]: item for item in inputs if item["identity"] is not None}
    rejected_reviews, duplicate_reviews = 0, 0
    reviews = payload.get("reviews") if isinstance(payload.get("reviews"), list) else []
    for raw in reviews:
        identity, review = _identity(raw), _review(raw)
        item = indexed.get(identity)
        if item is None or review is None or raw.get("input_file") != item["input_file"]:
            rejected_reviews += 1
            continue
        if item["review"] is not None:
            duplicate_reviews += 1
            # The source adapter normally supplies one review. If restored data repeats it,
            # retain only the newest dated review rather than inflating the denominator.
            if (review.get("reviewed_at") or "") <= (item["review"].get("reviewed_at") or ""):
                continue
        item["review"] = review
    groups = defaultdict(list)
    for item in inputs:
        for pair in item["configurations"]:
            groups[pair].append(item)
    return {
        "schema": "fbn-reviewed-feedback-summary-1", "unit": "selected_session_summary",
        "source_schema": SCHEMA, "status": "available" if any(item["review"] for item in inputs) else "unavailable",
        "overall": _statistics(inputs),
        "configurations": [{"model": pair[0], "reasoning_effort": pair[1], **_statistics(items)}
                           for pair, items in sorted(groups.items())],
        "mixed_configuration_summaries": sum(len(item["configurations"]) > 1 for item in inputs),
        "unknown_configuration_summaries": sum(any("unknown" in pair for pair in item["configurations"]) for item in inputs),
        "rejected_inventory_records": rejected_inputs, "rejected_review_records": rejected_reviews,
        "duplicate_review_records": duplicate_reviews,
        "source_stale_or_mismatched_count": payload.get("stale_or_mismatched_count", 0)
        if type(payload.get("stale_or_mismatched_count", 0)) is int and payload.get("stale_or_mismatched_count", 0) >= 0 else 0,
        "limitations": list(LIMITATIONS),
    }


def load_reviewed_feedback(directory, manifest, payload=None):
    """Preserve the job's review snapshot so report regeneration uses the same feedback."""
    directory = Path(directory)
    source = Path(manifest.get("input_dir") or directory) / FILENAME
    output = directory / FILENAME
    if isinstance(payload, dict) and payload.get("schema") == SCHEMA:
        write_json(output, dict(payload, analytics_run_started_at=manifest.get("started_at")))
        return build_reviewed_feedback(manifest, payload)
    payload = None
    for path in (output, source):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            candidate = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, ValueError):
            continue
        if not isinstance(candidate, dict) or candidate.get("schema") != SCHEMA:
            continue
        if path == output and candidate.get("analytics_run_started_at") != manifest.get("started_at"):
            continue
        payload = candidate
        if path != output:
            write_json(output, dict(candidate, analytics_run_started_at=manifest.get("started_at")))
        break
    return build_reviewed_feedback(manifest, payload)
