"""Deterministic instruction extraction; offsets refer to the original joined text.

Glossary: context is host-supplied material; mixed records also contain a request.
Unknown means a structural boundary could not be established safely.
"""
import hashlib
import json
import re

CONTEXT_TAGS = {
    "recommended_plugins", "INSTRUCTIONS", "environment_context", "skills_instructions",
    "skill", "in-app-browser-context", "external_codex_apps_open_page",
}
CONTEXT_KINDS = {
    "agents_md.instructions", "environments.environment_context",
    "additional_content.codex_apps_open_page", "additional_content.in_app_browser_context",
    "skills.instructions", "skills.skill", "plugins.recommended_plugins",
}
TAG = re.compile(r"<(/?)(" + "|".join(sorted(CONTEXT_TAGS)) + r")\b[^>]*>")
REQUEST = re.compile(r"^## My request:\s*", re.M)


def source_kinds(data):
    """Read only the host's structured kind field, never arbitrary text hints."""
    metadata = data.get("internal_chat_message_metadata_passthrough", {})
    kinds = metadata.get("content_item_kinds", []) if isinstance(metadata, dict) else []
    return kinds if isinstance(kinds, list) and all(isinstance(k, str) for k in kinds) else []


def extract_user_content(text, data=None):
    """Separate known structural context from instructions without word filtering.

    The source itself stays untouched. Decisions keep original character ranges and
    a digest, so excluded bodies need not be copied into another private record.
    """
    data = data or {}
    kinds = source_kinds(data)
    segments = []
    origin = "user_message"
    transformed = None

    def mark(start, end, kind, rule):
        if end > start:
            segments.append({"start": start, "end": end, "kind": kind, "rule": rule})

    # Align source kinds with content parts only when the host supplies a 1:1 map.
    parts = data.get("content")
    aligned = isinstance(parts, list) and len(parts) == len(kinds) and bool(kinds)
    if aligned:
        position = 0
        for part, kind in zip(parts, kinds):
            value = part.get("text") if isinstance(part, dict) else None
            if not isinstance(value, str):
                continue
            if kind in CONTEXT_KINDS:
                mark(position, position + len(value), "injected_context", "source_kind:" + kind)
            elif not kind.startswith("user.") and kind != "goal.internal_context":
                mark(position, position + len(value), "unknown", "unrecognized_source_kind")
            position += len(value) + 1  # plain_content joins text parts with newlines.
    elif kinds and all(kind in CONTEXT_KINDS for kind in kinds):
        mark(0, len(text), "injected_context", "source_context_record")
    elif kinds and not any(kind.startswith("user.") or kind == "goal.internal_context" for kind in kinds):
        mark(0, len(text), "unknown", "unrecognized_source_kinds")
    elif kinds and any(kind in CONTEXT_KINDS for kind in kinds) and not aligned:
        # Structural extraction below can resolve an unaligned mixed record.
        origin = "mixed_message"

    # Fenced and blockquoted examples are user content, not host envelopes.
    protected = [(m.start(), m.end()) for m in re.finditer(r"(?m)^\s*```[^\n]*\n[\s\S]*?(?:^\s*```[^\n]*(?:\n|$)|\Z)", text)]
    marker = next((m for m in REQUEST.finditer(text) if not any(a <= m.start() < b for a, b in protected)), None)
    if marker:
        mark(0, marker.end(), "injected_context", "explicit_request_boundary")

    def covered(start):
        return any(s["start"] <= start < s["end"] for s in segments) or any(a <= start < b for a, b in protected)

    matches = list(TAG.finditer(text))
    for index, match in enumerate(matches):
        if match.group(1) or covered(match.start()):
            continue
        # An envelope begins at a line boundary (or after another envelope).
        line_prefix = text[text.rfind("\n", 0, match.start()) + 1:match.start()]
        if line_prefix.strip() and not all(
                c.isspace() or any(s["start"] <= i < s["end"] for s in segments)
                for i, c in enumerate(text[:match.start()])):
            continue
        depth, end = 1, None
        for closing in matches[index + 1:]:
            if closing.group(2) != match.group(2):
                continue
            depth += -1 if closing.group(1) else 1
            if depth == 0:
                end = closing.end()
                break
        if end is None:
            boundary = marker.start() if marker and marker.start() > match.start() else len(text)
            mark(match.start(), boundary, "unknown", "unclosed_context:" + match.group(2))
        else:
            mark(match.start(), end, "injected_context", "context_envelope:" + match.group(2))

    # AGENTS' heading labels the envelope; it is not a request in its own right.
    for heading in re.finditer(r"(?m)^[ \t]*# AGENTS\.md instructions[^\n]*(?:\n|$)", text):
        if any(a <= heading.start() < b for a, b in protected):
            continue
        mark(heading.start(), heading.end(), "injected_context", "agents_heading")
        if not re.match(r"\s*<INSTRUCTIONS\b", text[heading.end():]) and not marker:
            mark(heading.end(), len(text), "unknown", "unbounded_agents_context")

    goal = re.search(r'<codex_internal_context\s+source=[\"\']goal[\"\']\s*>(.*?)</codex_internal_context>', text, re.S)
    if goal and not covered(goal.start()):
        objective = re.search(r"<objective>\s*(.*?)\s*</objective>", goal.group(1), re.S)
        if objective:
            start = goal.start(1) + objective.start(1)
            end = goal.start(1) + objective.end(1)
            mark(goal.start(), start, "injected_context", "goal_wrapper")
            mark(end, goal.end(), "injected_context", "goal_wrapper")
            origin = "user_provided_goal"
        else:
            mark(goal.start(), goal.end(), "unknown", "goal_without_objective")

    internal = re.search(r"(?m)^\s*<codex_internal_context\b", text)
    if internal and not goal and not covered(internal.start()):
        end = marker.start() if marker and marker.start() > internal.start() else len(text)
        mark(internal.start(), end, "unknown", "unrecognized_internal_context")

    reply = re.fullmatch(r"\s*<send_user_message_question_reply>\s*(.*?)\s*</send_user_message_question_reply>\s*", text, re.S)
    if reply and not covered(reply.start()):
        try:
            answers = json.loads(reply.group(1))
            if not isinstance(answers, list) or not all(isinstance(r, dict) and isinstance(r.get("answer"), str) for r in answers):
                raise ValueError("Unsupported reply shape")
            transformed = "\n".join("Question: %s\nAnswer: %s" % (r.get("question", ""), r["answer"]) for r in answers)
            origin = "question_answer"
        except (ValueError, TypeError):
            mark(0, len(text), "unknown", "malformed_question_reply")

    for image in re.finditer(r"<image\b[^>]*>\s*</image>", text):
        if not covered(image.start()):
            mark(image.start(), image.end(), "injected_context", "empty_image_marker")

    if (origin == "mixed_message" and not aligned and kinds and not segments):
        mark(0, len(text), "unknown", "unaligned_mixed_source_kinds")

    # Partition the original text into non-overlapping, traceable decisions.
    boundaries = sorted({0, len(text)} | {s[k] for s in segments for k in ("start", "end")})
    decisions, kept = [], []
    for start, end in zip(boundaries, boundaries[1:]):
        active = [s for s in segments if s["start"] <= start and s["end"] >= end]
        decision = dict(active[0], start=start, end=end) if active else {
            "start": start, "end": end, "kind": "user_instruction", "rule": "source_user_content" if kinds else "unmarked_user_content"}
        decisions.append(decision)
        if decision["kind"] == "user_instruction":
            kept.append(text[start:end])
    result = transformed if transformed is not None else "".join(kept).strip()
    unknown = any(d["kind"] == "unknown" for d in decisions)
    context = any(d["kind"] == "injected_context" for d in decisions)
    if result:
        classification = "mixed" if context or unknown else "user_instruction"
    else:
        classification = "unknown" if unknown else "injected_context"
        origin = classification
    if classification == "mixed" and origin == "user_message":
        origin = "mixed_message"
    return {"text": result, "origin": origin, "classification": classification,
            "source_kinds": kinds, "source_text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "segments": decisions, "transformation": "question_answer" if transformed is not None else None}
