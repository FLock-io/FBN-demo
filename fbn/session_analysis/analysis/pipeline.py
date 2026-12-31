"""Resumable independent batch orchestration over immutable summary inputs."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import json

from fbn.session_analysis.analysis.contracts import ASSESSMENT_SCHEMA, EVIDENCE_SCHEMA, ContractError
from fbn.session_analysis.transports.codex import ModelError, PROMPTS
from fbn.session_analysis.analysis.normalize import normalize
from fbn.session_analysis.analysis.reduce import reduce_assessment, validate_extraction
from fbn.session_analysis.analysis.report import render
from fbn.session_analysis.analysis.storage import file_digest, fingerprint, now, private_dir, run_lock, write_json


def implementation_identity():
    directory = Path(__file__).resolve().parents[1]
    return fingerprint({str(p.relative_to(directory)): file_digest(p)
                        for p in sorted(directory.rglob("*"))
                        if p.is_file() and p.suffix in {".py", ".md", ".json", ".yaml"}})


def prepare_preview(input_dir, output_dir, model, expect_count=None, tool_limit=0, reasoning="medium", provider="codex"):
    """Create an exact local payload preview without starting a model or network operation."""
    input_dir, output_dir = Path(input_dir).resolve(), Path(output_dir).resolve()
    if input_dir == output_dir or input_dir in output_dir.parents or output_dir in input_dir.parents:
        raise ValueError("Preview output must be separate from baseline inputs")
    paths = sorted(input_dir.glob("session-*.json"))
    if expect_count is not None and len(paths) != expect_count:
        raise ValueError("Unexpected baseline count")
    overview = {"schema": "fbn-session-outgoing-preview-1", "network_requests_performed": 0,
                "destination": "OpenAI Responses API" if provider == "openai-responses" else "OpenAI through the existing authenticated Codex CLI",
                "model": model, "reasoning": reasoning, "provider": provider,
                "input_dir": str(input_dir), "sessions": [],
                "analysis_mode": "conversation_only" if tool_limit == 0 else "conversation_with_optional_tool_excerpts",
                "stages": ["evidence: complete retained dialogue" + (" and selected tool excerpts" if tool_limit else ""),
                           "assessment: the same dialogue plus extracted quotes and proposed events"],
                "excluded_fields": ["original raw files", "attachment contents", "original token/cost ledger", "configuration metadata"],
                "sensitive_content_notice": "Message text and selected tool output may include private project, personal, or financial information."}
    inventory = {"schema": "fbn-session-input-availability-1", "llm_analysis_performed": False,
                 "sessions": len(paths), "messages": 0, "user_messages": 0, "assistant_final_replies": 0,
                 "followup_messages": 0, "mixed_configurations": 0, "partial_resource_sessions": 0,
                 "sessions_with_cost": 0, "sessions_with_attachments": 0, "attachment_references": 0,
                 "recorded_tokens": 0, "stored_acceptance_unknown": 0, "stored_satisfaction_unknown": 0,
                 "source_missing_fields": ["human_active_time", "manual_repair_time", "task_cost", "artifact_adoption", "later_defects", "community_ratings"],
                 "analysis_pending_fields": ["work_category", "acceptance", "satisfaction", "iteration_intent", "scoped_success"],
                 "integration_gap": "Existing skill and demo do not import these independent analytics outputs."}
    with run_lock(output_dir):
        packet_dir = private_dir(output_dir / "outgoing-packets")
        for path in paths:
            normalized = normalize(path, tool_limit=tool_limit)
            identity = normalized["summary"]["summary_id"]
            data, messages = normalized["summary"], normalized["packet"]["messages"]
            inventory["messages"] += len(messages)
            user_count = sum(m["role"] == "user" for m in messages)
            inventory["user_messages"] += user_count
            inventory["followup_messages"] += max(0, user_count - 1)
            inventory["assistant_final_replies"] += sum(m["kind"] == "assistant_final" for m in messages)
            inventory["mixed_configurations"] += int(len(data.get("configuration", {}).get("configurations", [])) > 1)
            inventory["partial_resource_sessions"] += int(data.get("usage", {}).get("resource_coverage", {}).get("status") == "partial_lower_bound")
            inventory["sessions_with_cost"] += int(data.get("usage", {}).get("cost") is not None)
            attachments = sum(m["attachment_count"] for m in messages)
            inventory["sessions_with_attachments"] += int(attachments > 0)
            inventory["attachment_references"] += attachments
            inventory["recorded_tokens"] += data.get("usage", {}).get("resources", {}).get("total_tokens") or 0
            inventory["stored_acceptance_unknown"] += int(data.get("feedback", {}).get("acceptance", "unknown") == "unknown")
            inventory["stored_satisfaction_unknown"] += int(data.get("feedback", {}).get("satisfaction", "unknown") == "unknown")
            write_json(packet_dir / (identity + ".json"), normalized["packet"])
            overview["sessions"].append({"summary_id": identity, "source_sha256": normalized["file_sha256"],
                                        "revision": normalized["summary"]["revision"],
                                        "messages": len(normalized["packet"]["messages"]),
                                        "user_messages": sum(m["role"] == "user" for m in normalized["packet"]["messages"]),
                                        "message_characters": sum(len(m["text"]) for m in normalized["packet"]["messages"]),
                                        "tool_excerpt_characters": sum(len(t["text"]) for t in normalized["packet"]["tool_excerpts"]),
                                        "tool_coverage": normalized["packet"]["tool_coverage"],
                                        "packet_file": "outgoing-packets/" + identity + ".json"})
        overview["baseline_unchanged"] = all(file_digest(path) == entry["source_sha256"] for path, entry in zip(paths, overview["sessions"]))
        write_json(output_dir / "outgoing-preview.json", overview)
        inventory["baseline_unchanged"] = overview["baseline_unchanged"]
        write_json(output_dir / "baseline-availability.json", inventory)
    return overview


def stage(judge, name, payload, schema, directory, check, calls, attempts):
    feedback = None
    for attempt in range(attempts):
        request = payload if feedback is None else dict(payload, contract_repair=feedback)
        try:
            draft, call = judge.call(name, request, schema, directory / ("attempt-%s" % (attempt + 1)))
            calls.append(call)
            return check(draft)
        except (ContractError, ModelError) as error:
            feedback = str(error)
    raise ModelError("%s stage failed after %s bounded attempts: %s" % (name, attempts, feedback))


def analyze_one(normalized, judge, directory, implementation, attempts=2):
    identity = normalized["summary"]["summary_id"]
    result_path = directory / ("analysis-" + identity + ".json")
    signature = fingerprint({"file_sha256": normalized["file_sha256"], "revision": normalized["summary"]["revision"],
                             "implementation": implementation, "evaluator": judge.identity,
                             "packet_sha256": normalized["packet_sha256"]})
    if result_path.exists():
        previous = json.loads(result_path.read_text(encoding="utf-8"))
        if previous.get("cache_identity") == signature and file_digest(normalized["source_path"]) == normalized["file_sha256"]:
            # A companion run may use a new immutable library snapshot after
            # an old snapshot was removed.  Reuse the semantic result only
            # when the current source hash matches, but point the retained
            # record at the current source so later validation never relies on
            # deleted snapshot content.
            previous_source = previous.get("source")
            if isinstance(previous_source, dict) and previous_source.get("path") != normalized["source_path"]:
                previous["source"] = dict(previous_source, path=normalized["source_path"])
                write_json(result_path, previous)
            return previous, True
    calls = []
    call_root = directory / "calls" / identity
    extracted = stage(judge, "evidence", normalized["packet"], EVIDENCE_SCHEMA, call_root / "evidence",
                      lambda draft: validate_extraction(normalized, draft), calls, attempts)
    # Only semantic evidence is returned to the model. Paths, costs, tokens and setup labels stay out.
    evidence_keys = {"id", "source_ref", "quote", "occurrence", "speaker_context"}
    event_keys = {"id", "message_ref", "evidence_ids", "target_output_refs", "event_types", "intents", "target_scope", "supersedes"}
    payload = {"dialogue": normalized["packet"],
               "candidate_evidence": [{k: v for k, v in e.items() if k in evidence_keys} for e in extracted["evidence"]],
               "candidate_events": [{k: v for k, v in e.items() if k in event_keys} for e in extracted["events"]],
               "unresolved_user_refs": extracted["unresolved_user_refs"]}
    result = stage(judge, "assessment", payload, ASSESSMENT_SCHEMA, call_root / "assessment",
                   lambda draft: reduce_assessment(normalized, extracted, draft, calls), calls, attempts)
    if file_digest(normalized["source_path"]) != normalized["file_sha256"]:
        raise RuntimeError("Input changed during model analysis; publication deferred")
    result["provenance"]["implementation_sha256"] = implementation
    result["cache_identity"] = signature
    write_json(result_path, result)
    return result, False


def run_batch(input_dir, output_dir, judge, workers=2, attempts=2, expect_count=None, limit=None, tool_limit=0, progress=None):
    input_dir, output_dir = Path(input_dir).resolve(), Path(output_dir).resolve()
    if input_dir == output_dir or input_dir in output_dir.parents or output_dir in input_dir.parents:
        raise ValueError("Input and output directories must be separate and non-nested")
    paths = sorted(input_dir.glob("session-*.json"))
    if not paths:
        raise ValueError("No session-*.json baseline files found")
    if expect_count is not None and len(paths) != expect_count:
        raise ValueError("Expected %s input files, found %s" % (expect_count, len(paths)))
    if limit is not None:
        paths = paths[:limit]
    with run_lock(output_dir):
        private_dir(output_dir / "calls")
        manifest = {"schema": "fbn-session-analytics-run-1", "started_at": now(), "input_dir": str(input_dir),
                    "output_dir": str(output_dir), "selected_input_files": len(paths), "eligible_inputs": 0,
                    "analysis_mode": "conversation_only" if tool_limit == 0 else "conversation_with_optional_tool_excerpts",
                    "evaluator": judge.identity, "entries": [], "implementation_sha256": implementation_identity()}
        prepared, records = {}, []
        for path in paths:
            entry = {"input_file": path.name, "input_sha256": file_digest(path), "status": "pending"}
            manifest["entries"].append(entry)
            try:
                normalized = normalize(path, tool_limit=tool_limit)
                identity = normalized["summary"]["summary_id"]
                entry.update(summary_id=identity, revision=normalized["summary"]["revision"])
                if identity in prepared:
                    old, old_entry = prepared[identity]
                    if old["summary"]["revision"] == entry["revision"] and old["file_sha256"] != normalized["file_sha256"]:
                        old_entry.update(status="failed", error="Conflicting content at the same identity and revision")
                        raise ValueError("Conflicting content at the same identity and revision")
                    if old["summary"]["revision"] >= entry["revision"]:
                        entry.update(status="excluded", reason="duplicate_or_older_revision")
                        continue
                    old_entry.update(status="excluded", reason="older_revision")
                prepared[identity] = (normalized, entry)
            except (ValueError, KeyError, TypeError) as error:
                entry.update(status="failed", error=str(error))
        prepared = {identity: pair for identity, pair in prepared.items() if pair[1]["status"] == "pending"}
        manifest["eligible_inputs"] = len(prepared) + sum(e["status"] == "failed" for e in manifest["entries"])
        write_json(output_dir / "run-manifest.json", manifest)
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
            futures = {pool.submit(analyze_one, item, judge, output_dir, manifest["implementation_sha256"], attempts): entry
                       for item, entry in prepared.values()}
            for future in as_completed(futures):
                entry = futures[future]
                try:
                    record, reused = future.result()
                    records.append(record)
                    entry.update(status="complete", reused=reused, output_file="analysis-" + entry["summary_id"] + ".json")
                except RuntimeError as error:
                    entry.update(status="deferred" if "publication deferred" in str(error) else "failed", error=str(error))
                except Exception as error:
                    entry.update(status="failed", error="%s: %s" % (type(error).__name__, error))
                if progress:
                    progress(entry, len([e for e in manifest["entries"] if e["status"] not in {"pending", "excluded"}]), len(prepared))
                write_json(output_dir / "run-manifest.json", manifest)
        records.sort(key=lambda r: r["source"]["summary_id"])
        manifest["finished_at"] = now()
        manifest["baseline_unchanged"] = all(file_digest(input_dir / entry["input_file"]) == entry["input_sha256"] for entry in manifest["entries"])
        # Read immutable physical-call ledgers, counting evaluator resources separately.
        ledgers = [json.loads(p.read_text(encoding="utf-8")) for p in (output_dir / "calls").glob("**/call-*.json")]
        manifest["evaluator_usage"] = {"physical_calls": len(ledgers),
                                        "input_tokens": sum(c.get("usage", {}).get("input_tokens", 0) for c in ledgers),
                                        "output_tokens": sum(c.get("usage", {}).get("output_tokens", 0) for c in ledgers),
                                        "cost": None, "scope": "this analysis run only; not original work usage"}
        write_json(output_dir / "run-manifest.json", manifest)
        indicators = render(output_dir, records, manifest)
        return manifest, indicators


def load_records(directory):
    directory = Path(directory)
    manifest = json.loads((directory / "run-manifest.json").read_text(encoding="utf-8"))
    records = [json.loads((directory / e["output_file"]).read_text(encoding="utf-8")) for e in manifest["entries"] if e["status"] == "complete"]
    return records, manifest


def validate_saved(directory):
    records, manifest = load_records(directory)
    errors, quotes = [], 0
    for record in records:
        try:
            path = Path(record["source"]["path"])
            if file_digest(path) != record["source"]["file_sha256"]:
                raise ValueError("Source fingerprint changed")
            source = json.loads(path.read_text(encoding="utf-8"))
            for evidence in record["evidence"]:
                node = source
                for part in evidence["field_pointer"].split("/")[1:]:
                    part = part.replace("~1", "/").replace("~0", "~")
                    node = node[int(part)] if isinstance(node, list) else node[part]
                if node[evidence["start"]:evidence["end"]] != evidence["quote"]:
                    raise ValueError("Evidence does not resolve verbatim")
                quotes += 1
        except (ValueError, KeyError, TypeError, OSError) as error:
            errors.append({"summary_id": record["source"]["summary_id"], "error": str(error)})
    baseline_unchanged = True
    for entry in manifest["entries"]:
        try:
            unchanged = file_digest(Path(manifest["input_dir"]) / entry["input_file"]) == entry["input_sha256"]
        except OSError:
            unchanged = False
        baseline_unchanged = baseline_unchanged and unchanged
    return {"sessions": len(records), "verified_quotes": quotes, "errors": errors,
            "baseline_unchanged": baseline_unchanged}
