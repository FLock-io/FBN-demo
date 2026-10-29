"""Fixed JSON contracts, also supplied to the model's structured output interface."""

CATEGORIES = ["coding", "research", "writing", "data", "operations", "other", "unknown"]
INTENTS = ["correction", "refinement", "clarification", "new_requirement", "exploration",
           "authorization", "status_request", "topic_change", "other", "unknown"]
EVENT_TYPES = ["acceptance", "partial_acceptance", "rejection", "iteration_request",
               "positive_experience", "negative_experience", "success_report", "failure_report", "withdrawal"]
LABELS = {"acceptance": ["accepted", "partially_accepted", "rejected", "unknown"],
          "satisfaction": ["positive", "mixed", "negative", "unknown"],
          "task_success": ["succeeded", "partially_succeeded", "failed", "unknown"]}
UNKNOWN_REASONS = ["no_feedback", "ambiguous_target", "conflicting_evidence", "latest_result_unreviewed",
                   "multiple_objectives_unresolved", "missing_attachment_content", "incomplete_analysis",
                   "no_process_appraisal", "no_success_evidence", "bounded_check_only", "scope_not_established",
                   "unverified_technical_success", "no_explicit_use_decision", "other"]


def string(values=None):
    value = {"type": "string"}
    if values is not None:
        value["enum"] = values
    return value


def array(item):
    return {"type": "array", "items": item}


def obj(properties):
    return {"type": "object", "properties": properties,
            "required": list(properties), "additionalProperties": False}


STRINGS = array(string())
EVIDENCE = obj({"id": string(), "source_ref": string(), "quote": string(),
                "occurrence": {"type": "integer", "minimum": 0},
                "speaker_context": string(["own_user_statement", "assistant_claim", "tool_output",
                                           "quoted_or_embedded", "unclear"])})
EVENT = obj({"id": string(), "message_ref": string(), "evidence_ids": STRINGS,
             "target_output_refs": STRINGS, "event_types": array(string(EVENT_TYPES)),
             "intents": array(string(INTENTS)),
             "target_scope": string(["current_session", "prior_or_external", "future_work", "unclear"]),
             "supersedes": STRINGS})
EVIDENCE_SCHEMA = obj({"evidence": array(EVIDENCE), "events": array(EVENT),
                       "inspected_user_refs": STRINGS, "unresolved_user_refs": STRINGS})


def claim_schema(labels):
    return obj({"label": string(labels),
                "basis": string(["explicit_user_statement", "contextual_inference", "recorded_check", "none"]),
                "evidence_ids": STRINGS, "target_output_refs": STRINGS,
                "scope": string(["whole_session", "specific_result", "prior_or_external", "unclear"]),
                "applies_to_latest_scope": {"type": ["boolean", "null"]},
                "confidence": string(["high", "medium", "low", "unknown"]),
                "unknown_reasons": array(string(UNKNOWN_REASONS)), "rationale": string()})


ASSESSMENT_SCHEMA = obj({
    "classification": obj({"objective": string(), "primary_category": string(CATEGORIES),
                           "secondary_categories": array(string(CATEGORIES)),
                           "task_type": string(), "difficulty": string(["routine", "complex", "unknown"]),
                           "multiple_objectives": {"type": ["boolean", "null"]},
                           "evidence_ids": STRINGS, "rationale": string()}),
    "assessment": obj({name: claim_schema(labels) for name, labels in LABELS.items()}),
    "additional_evidence": array(EVIDENCE), "event_updates": array(EVENT),
    "latest_substantive_output_refs": STRINGS,
    "inspected_message_refs": STRINGS,
})


class ContractError(ValueError):
    pass


def validate(value, schema, path="$"):
    """Validate the deliberately small schema vocabulary used by this package.

    This is not an arbitrary third-party JSON Schema implementation. Unsupported
    keywords fail rather than being silently ignored.
    """
    supported = {"type", "properties", "required", "additionalProperties", "items", "enum", "minimum"}
    if set(schema) - supported:
        raise ContractError("Unsupported schema keywords at " + path)
    types = schema.get("type")
    allowed = types if isinstance(types, list) else [types]
    checks = {"object": lambda x: isinstance(x, dict), "array": lambda x: isinstance(x, list),
              "string": lambda x: isinstance(x, str), "integer": lambda x: type(x) is int,
              "number": lambda x: type(x) in (int, float), "boolean": lambda x: type(x) is bool,
              "null": lambda x: x is None}
    if not any(t in checks and checks[t](value) for t in allowed):
        raise ContractError(path + ": unexpected type")
    if "enum" in schema and value not in schema["enum"]:
        raise ContractError(path + ": invalid enum")
    if "minimum" in schema and value < schema["minimum"]:
        raise ContractError(path + ": below minimum")
    if isinstance(value, dict):
        missing = set(schema.get("required", [])) - set(value)
        extra = set(value) - set(schema.get("properties", {}))
        if missing or extra and schema.get("additionalProperties") is False:
            raise ContractError(path + ": missing or unexpected fields")
        for key, item in value.items():
            if key in schema.get("properties", {}):
                validate(item, schema["properties"][key], path + "." + key)
    if isinstance(value, list):
        for index, item in enumerate(value):
            validate(item, schema["items"], path + "[%s]" % index)


def unknown_claim(reason, evidence_ids=None):
    return {"label": "unknown", "basis": "none", "evidence_ids": evidence_ids or [],
            "target_output_refs": [], "scope": "unclear", "applies_to_latest_scope": None,
            "confidence": "unknown", "unknown_reasons": [reason], "rationale": reason.replace("_", " ")}
