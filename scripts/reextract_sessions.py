#!/usr/bin/env python3
"""Privately re-extract saved sessions without copying prior versions.

## Glossary

- Snapshot: a saved session summary; its original input file remains unchanged.
- Re-extraction: updating saved message interpretation, not captured usage.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fbn.session_analysis.capture.conversation import METHOD, compact_conversation
from fbn.session_analysis.summary.reextract import reextract_session
from fbn.session_analysis.summary.state import atomic_write


def run(input_dir, output_dir):
    source, output = Path(input_dir).resolve(), Path(output_dir).resolve()
    if source == output or source in output.parents or output in source.parents:
        raise ValueError("Choose separate input/output directories; neither may contain the other.")
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(output, 0o700)
    results = []
    for path in sorted(source.glob("session-*.json")):
        if path.is_symlink():
            raise ValueError("Input summary symlinks are unsupported.")
        raw = path.read_bytes()
        record = json.loads(raw)
        target = output/path.name
        if target.exists():
            existing = json.loads(target.read_text())
            prior = existing.get("capture", {}).get("reextraction", {})
            if (prior.get("input_file_sha256") == hashlib.sha256(raw).hexdigest() and prior.get("method") == METHOD):
                cleaned = compact_conversation(existing["conversation"])
                status = "unchanged"
                if cleaned != existing["conversation"]:
                    existing["conversation"] = cleaned
                    atomic_write(target, existing)
                    status = "compacted"
                results.append({"summary_id": record["summary_id"], "status": status})
                continue
            raise ValueError("Output already contains a different revision; choose a new output directory.")
        updated = reextract_session(record)
        updated["capture"]["reextraction"]["input_file_sha256"] = hashlib.sha256(raw).hexdigest()
        atomic_write(target, updated)
        before, after = record["conversation"]["coverage"], updated["conversation"]["coverage"]
        results.append({"summary_id": record["summary_id"], "status": "updated", "prior_revision": record["revision"],
            "revision": updated["revision"], "user_records_before": before["user_instructions"],
            "user_records_after": after["user_instructions"],
            "initial_request_changed": record["nature"]["description"]["initial_request"] != updated["nature"]["description"]["initial_request"],
            "usage_resources_unchanged": record["usage"]["resources"] == updated["usage"]["resources"]})
    return {"method": METHOD, "source": "saved_summary_messages", "uploaded": False, "results": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.input_dir, args.output_dir)
    atomic_write(args.output_dir/"reextraction-report.json", report)
    print(json.dumps({"method": METHOD, "counts": {state: sum(r["status"] == state for r in report["results"])
        for state in ("updated", "compacted", "unchanged")}, "uploaded": False}))


if __name__ == "__main__":
    main()
