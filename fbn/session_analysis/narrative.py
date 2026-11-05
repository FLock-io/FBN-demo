"""Grounded narrative contract for the combined evidence request."""
from fbn.session_analysis.analysis.contracts import EVIDENCE_SCHEMA, ContractError, array, obj, string, validate

NARRATIVE_VERSION = "fbn-session-narrative-1"
ITEM = obj({"text": string(), "source_refs": array(string())})
NARRATIVE_SCHEMA = obj({"schema": string([NARRATIVE_VERSION]), "objective": ITEM,
                        "requirements": array(ITEM), "work": array(ITEM),
                        "outputs": array(ITEM), "unresolved_items": array(ITEM)})
SUMMARY_EVIDENCE_SCHEMA = obj(dict(EVIDENCE_SCHEMA["properties"], narrative=NARRATIVE_SCHEMA))


def validate_narrative(value, normalized):
    validate(value, NARRATIVE_SCHEMA)
    entries = [value["objective"]] + [entry for key in ("requirements", "work", "outputs", "unresolved_items")
                                        for entry in value[key]]
    sources = normalized["sources"]
    for entry in entries:
        if not entry["text"].strip() or not entry["source_refs"]:
            raise ContractError("Narrative entries require text and supporting references")
        if len(entry["source_refs"]) != len(set(entry["source_refs"])) or any(ref not in sources for ref in entry["source_refs"]):
            raise ContractError("Narrative references must resolve to retained evidence")
    return value
