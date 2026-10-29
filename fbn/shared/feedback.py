"""Shared, side-effect-free validation for companion and task-summary feedback."""
from datetime import datetime, timezone


def now_iso():
    return datetime.now(timezone.utc).isoformat()

CATEGORIES = ("unknown", "coding", "research", "writing", "data", "operations", "other")
OUTCOMES = ("unknown", "accepted", "partly_done", "unsuccessful")
INTENTS = ("unknown", "correction", "clarification", "new_requirement", "exploration")
CHOICES = {
    "category": CATEGORIES,
    "difficulty": ("unknown", "routine", "complex"),
    "outcome": OUTCOMES,
    "reuse": ("unknown", "yes", "maybe", "no"),
    "switch_reason": ("unknown", "failure", "quota", "price", "experiment", "other"),
}


def validate_feedback(value, strict=False, recorded_at=None):
    if not isinstance(value, dict):
        raise ValueError("Feedback must be an object.")
    if strict and set(value) - (set(CHOICES) | {"corrections", "experience_score", "excluded"}):
        raise ValueError("Feedback contains unsupported fields.")
    clean = {}
    for key, choices in CHOICES.items():
        clean[key] = value.get(key, "unknown")
        if clean[key] not in choices:
            raise ValueError("Invalid " + key + ".")
    correction = value.get("corrections")
    if correction is not None and (not isinstance(correction, int) or isinstance(correction, bool) or not 0 <= correction <= 10000):
        raise ValueError("Corrections must be blank or a nonnegative whole number up to 10000.")
    score = value.get("experience_score")
    if score is not None and (not isinstance(score, int) or isinstance(score, bool) or not 1 <= score <= 10):
        raise ValueError("Experience must be blank or a whole number from 1 to 10.")
    excluded = value.get("excluded", False)
    if not isinstance(excluded, bool):
        raise ValueError("Excluded must be true or false.")
    clean.update(corrections=correction, experience_score=score, excluded=excluded,
                 reviewed_at=recorded_at or now_iso(), source="user_feedback")
    return clean
