"""Explicit, offline task-summary workflow; usable in the self-contained skill bundle."""
import argparse
import copy
import json
import os
import sqlite3
import sys
import uuid
from pathlib import Path

from fbn.session_analysis.summary.state import SkillStore, atomic_write
from fbn.session_analysis.summary.task import SKILL_VERSION, apply_feedback, automatic_controls, build_summary, canonical, digest, discover, inspect_snapshot, load_snapshot, resolve_session, share_projection, task_pulse, time_iso, turn_key


class SummaryService:
    def __init__(self, output_dir, codex_home=None):
        self.home = Path(codex_home or os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser().resolve()
        self.store = SkillStore(output_dir, self.home)

    def source(self, row):
        private = row["private"]
        if not private.get("source_file"):
            return None
        path = Path(private["source_file"])
        path, identity, _ = resolve_session(session_file=path if path.exists() else None,
                                            session_id=private["session_id"], codex_home=self.home, use_env=False)
        return load_snapshot(path, self.store.salt)

    @staticmethod
    def control(snapshot, reference):
        if reference in (None, "none") or snapshot is None:
            return []
        key = turn_key(snapshot, reference)
        raw = snapshot["raw_turns"].get(key)
        if not raw:
            raise ValueError("The control turn has no stable identity.")
        return [raw]

    def envelope(self, row, snapshot=None, unchanged=False):
        record = row["record"]
        result = {"status": row["status"], "summary_id": row["id"], "unchanged": unchanged,
                  "pulse": task_pulse(record), "summary": record}
        if row["status"] == "saved":
            result["summary_path"] = str(self.store.root/(row["id"]+".json"))
        else:
            result["needs_boundary_confirmation"] = not record["task"]["boundary_reviewed"]
        if snapshot:
            raw_to_ref = {snapshot["raw_turns"].get(k): "t%d" % (i+1) for i, k in enumerate(snapshot["ordered"])}
            result["work_turns"] = [raw_to_ref.get(raw, "unavailable") for raw in row["private"]["work_turns"]]
        return result

    def prepare(self, session_file=None, session_id=None, from_turn=None, through_turn=None,
                invocation_turn=None, draft_id=None, boundary_source=None):
        self.store.recover()
        old = self.store.get(draft_id) if draft_id else None
        if old:
            if old["status"] != "draft":
                raise ValueError("Use amend for a saved summary; only draft boundaries can be changed.")
            snapshot = self.source(old)
            if snapshot is None:
                return self.envelope(old)
        else:
            path, _, _ = resolve_session(session_file, session_id, self.home)
            snapshot = load_snapshot(path, self.store.salt)
        state, ordered = snapshot["state"], snapshot["ordered"]
        session = state["id"]
        rows = self.store.for_session(session)
        if not old:
            open_drafts = [r for r in rows if r["status"] == "draft"]
            if open_drafts:
                if from_turn or through_turn:
                    raise ValueError("A draft already exists. Use --draft-id to adjust it, or discard it before a new task.")
                old = open_drafts[-1]
                controls = self.control(snapshot, invocation_turn or "current")
                self.store.mark_controls(old, controls)
                return self.envelope(old, snapshot, unchanged=True)
        controls = self.store.controls(session) | automatic_controls(snapshot)
        invocation = turn_key(snapshot, invocation_turn) if invocation_turn not in (None, "none") else None
        if invocation_turn is None and through_turn is None and not old:
            invocation = turn_key(snapshot, "current")
        if old:
            original = old["private"]
            maximum = ordered.index(turn_key(snapshot, original["eligible_through"]))
            end_index = ordered.index(turn_key(snapshot, through_turn)) if through_turn else ordered.index(turn_key(snapshot, original["work_turns"][-1]))
            if end_index > maximum:
                raise ValueError("A draft cannot expand past its original invocation cutoff.")
            cutoff_at = original["cutoff_at"]
        else:
            if through_turn:
                end_index = ordered.index(turn_key(snapshot, through_turn))
            elif invocation:
                end_index = ordered.index(invocation)-1
            else:
                raise ValueError("Provide an invocation turn, or an explicit offline --through-turn.")
            if invocation and end_index >= ordered.index(invocation):
                raise ValueError("The skill invocation cannot belong to measured work.")
            cutoff_at = state["turns"][invocation]["started_at"] if invocation else (state["turns"][ordered[end_index]].get("ended_at") if end_index >= 0 else None)
        if from_turn:
            start_index = ordered.index(turn_key(snapshot, from_turn))
            source = boundary_source or "user_adjusted"
        elif old:
            start_index = ordered.index(turn_key(snapshot, old["private"]["work_turns"][0]))
            source = old["private"]["boundary_source"]
        else:
            consumed = {raw for row in rows if row["status"] == "saved" for raw in row["private"]["work_turns"]}
            previous = [i for i, k in enumerate(ordered[:end_index+1]) if snapshot["raw_turns"].get(k) in consumed | controls]
            start_index = max(previous)+1 if previous else 0
            source = "since_last_run" if previous else "whole_session"
        selected = [k for k in ordered[start_index:end_index+1] if snapshot["raw_turns"].get(k) not in controls] if start_index <= end_index else []
        control_turns = self.control(snapshot, invocation_turn) if invocation_turn not in (None, "none") else self.control(snapshot, "current") if invocation else []
        if not selected:
            saved = [r for r in rows if r["status"] == "saved"]
            if saved:
                row = saved[-1]
                self.store.mark_controls(row, control_turns)
                return self.envelope(row, snapshot, unchanged=True)
            raise ValueError("There is no new work before this invocation. No empty task was created.")
        raw_work = [snapshot["raw_turns"].get(k) for k in selected]
        if any(raw is None for raw in raw_work):
            raise ValueError("Some selected turns lack stable IDs. Adjust the range using inspect; exact capture is unavailable for anonymous turns.")
        if {state["turns"][k]["model"] for k in selected} == {"codex-auto-review"}:
            raise ValueError("An automated approval review is not a user task.")
        for row in rows:
            if row["status"] == "saved" and set(raw_work).intersection(row["private"]["work_turns"]):
                if raw_work == row["private"]["work_turns"]:
                    self.store.mark_controls(row, control_turns)
                    return self.envelope(row, snapshot, unchanged=True)
                raise ValueError("The range overlaps an already saved task. Amend that summary instead of duplicating work.")
        summary_id = old["id"] if old else str(uuid.uuid4())
        record = build_summary(snapshot, selected, summary_id, source, cutoff_at)
        if old:
            record["created_at"] = old["record"]["created_at"]
        private = {"session_id": snapshot["identity"], "source_file": snapshot["path"], "work_turns": raw_work,
                   "eligible_through": snapshot["raw_turns"][ordered[maximum if old else end_index]],
                   "cutoff_at": cutoff_at, "boundary_source": source}
        self.store.put_draft(summary_id, session, private, record, control_turns)
        return self.envelope(self.store.get(summary_id), snapshot)

    def refresh_record(self, row):
        snapshot = self.source(row)
        if snapshot is None:
            return copy.deepcopy(row["record"]), None
        keys = [turn_key(snapshot, raw) for raw in row["private"]["work_turns"]]
        record = build_summary(snapshot, keys, row["id"], row["private"]["boundary_source"], row["private"]["cutoff_at"])
        previous = row["record"]
        record["created_at"] = previous["created_at"]
        record["revision"] = previous["revision"]
        record["task"]["boundary_reviewed"] = previous["task"]["boundary_reviewed"]
        record["feedback"] = copy.deepcopy(previous["feedback"])
        for key in ("category", "difficulty"):
            record["nature"][key] = copy.deepcopy(previous["nature"][key])
        if previous["nature"].get("description", {}).get("source") == "agent_summary":
            record["nature"]["description"] = copy.deepcopy(previous["nature"]["description"])
        prior = {(r.get("message_key") or (r["turn"], r["timestamp"])): r for r in previous["nature"]["followups"]}
        for followup in record["nature"]["followups"]:
            before = prior.get(followup.get("message_key")) or prior.get((followup["turn"], followup["timestamp"]))
            if before:
                followup.update({k: before[k] for k in ("suggested_label", "confidence", "label_source", "reviewed_label", "reviewed_source") if before.get(k) is not None})
        return apply_feedback(record), snapshot

    def save(self, summary_id, confirm_boundary=False, feedback=None, intents=None, suggestions=None,
             allow_suggestions=False, control_turn="current", amend=False, narrative=None):
        self.store.recover()
        row = self.store.get(summary_id)
        if row["status"] == "saved" and not amend:
            if any(v is not None for v in (feedback, intents, suggestions, narrative)):
                raise ValueError("Use amend to change a saved summary.")
            snapshot = self.source(row) if control_turn not in (None, "none") else None
            self.store.mark_controls(row, self.control(snapshot, control_turn))
            return self.envelope(row, snapshot, unchanged=True)
        if row["status"] not in {"draft", "saved"}:
            raise ValueError("This summary is not available for saving.")
        if not row["record"]["task"]["boundary_reviewed"] and not confirm_boundary:
            raise ValueError("Review the proposed range and pass --confirm-boundary before saving.")
        record, snapshot = self.refresh_record(row)
        record = apply_feedback(record, feedback, intents, suggestions, allow_suggestions)
        if narrative is not None:
            fields = {"objective", "requirements", "work_summary", "outputs", "unresolved"}
            if not isinstance(narrative, dict) or set(narrative)-fields:
                raise ValueError("Narrative supports objective, requirements, work_summary, outputs and unresolved only.")
            for key, value in narrative.items():
                if key in {"objective", "work_summary"}:
                    valid = isinstance(value, str)
                else:
                    valid = isinstance(value, list) and all(isinstance(v, str) for v in value)
                if not valid:
                    raise ValueError("Narrative text/list fields have invalid types.")
            record["nature"].setdefault("description", {}).update(copy.deepcopy(narrative), source="agent_summary")
        record["task"]["boundary_reviewed"] = True
        record["capture"]["state"] = "final"
        record["revision"] = row["record"]["revision"]+1
        self.store.publish(row, record, self.control(snapshot, control_turn))
        return self.envelope(self.store.get(summary_id), snapshot)

    def mark_control(self, summary_id, reference):
        row = self.store.get(summary_id)
        snapshot = self.source(row)
        self.store.mark_controls(row, self.control(snapshot, reference))
        return {"summary_id": summary_id, "control_recorded": True}

    def share(self, summary_id, expected_digest=None, confirm_export=False, preview=False, control_turn="current"):
        self.store.recover()
        row = self.store.get(summary_id)
        payload = share_projection(row["record"])
        checksum = digest(payload)
        if not preview and (not confirm_export or checksum != expected_digest):
            raise ValueError("Preview the exact share JSON, then pass --confirm-export and its --expected-sha256. A changed revision needs a new preview.")
        snapshot = self.source(row) if control_turn not in (None, "none") else None
        self.store.mark_controls(row, self.control(snapshot, control_turn))
        if preview:
            return {"summary_id": summary_id, "sha256": checksum, "payload": payload, "uploaded": False}
        path = self.store.root/"exports"/(summary_id+"-r%d.share.json" % row["record"]["revision"])
        atomic_write(path, payload)
        self.store.log_export(row, checksum, path)
        return {"summary_id": summary_id, "export_path": str(path), "sha256": checksum, "uploaded": False}

    def manual(self):
        # A degraded record can collect feedback, but must never invent telemetry.
        from fbn.session_analysis.capture.sources import fresh_state
        summary_id = str(uuid.uuid4())
        state = fresh_state("manual", self.store.salt)
        state["turns"]["unavailable"] = {"model": "unknown", "effort": "unknown", "status": "unknown", "tools": {}, "messages": 0}
        snapshot = {"state": state, "captured_at": time_iso(), "pending_line": False}
        record = build_summary(snapshot, ["unavailable"], summary_id, "user_adjusted", None)
        record["capture"]["source"] = "user_reported_only"
        record["task"]["scope"] = "one_task_manual_scope"
        for key in ("turns", "user_followups", "tool_calls"):
            record["usage"][key] = None
        record["usage"]["resource_coverage"].update(known_turns=0, selected_turns=0, status="unavailable", source_counts={})
        record["configuration"].update(segments=[], configurations=[], permission=[], config="Unknown configuration")
        record["provenance"].update(configuration="unavailable", usage="unavailable")
        private = {"source_file": None, "work_turns": [], "session_id": None}
        self.store.put_draft(summary_id, "manual-"+summary_id, private, record)
        return self.envelope(self.store.get(summary_id))


def read_json(path):
    if path is None:
        return None
    try:
        return json.loads(Path(path).expanduser().read_text(encoding="utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise ValueError("Input JSON is malformed; no source content was copied to the error.") from None


def main(argv=None, default_output=None):
    parser = argparse.ArgumentParser(description="One-task Codex fingerprint. Local files only; no upload or extra model session.")
    parser.add_argument("--version", action="version", version=SKILL_VERSION)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("discover", "inspect", "prepare", "save", "amend", "show", "preview-share", "export", "mark-control", "discard", "recover", "manual"):
        item = sub.add_parser(name)
        item.add_argument("--codex-home", type=Path)
        if name in {"discover", "inspect", "prepare"}:
            item.add_argument("--session-file", type=Path)
            item.add_argument("--session-id")
        if name == "discover":
            item.add_argument("--limit", type=int, default=10)
        if name not in {"discover", "inspect"}:
            item.add_argument("--output-dir", type=Path, default=os.environ.get("FBN_SUMMARY_OUTPUT_DIR") or default_output)
        if name in {"prepare", "save", "amend", "show", "preview-share", "export", "mark-control", "discard"}:
            item.add_argument("--summary-id", "--draft-id", dest="summary_id", required=name != "prepare")
        if name == "prepare":
            item.add_argument("--from-turn")
            item.add_argument("--through-turn")
            item.add_argument("--invocation-turn")
            item.add_argument("--boundary-source", choices=("task_start_message", "user_adjusted", "whole_session", "since_last_run"))
        if name in {"save", "amend"}:
            item.add_argument("--confirm-boundary", action="store_true")
            item.add_argument("--feedback", type=Path)
            item.add_argument("--intents", type=Path)
            item.add_argument("--suggestions", type=Path)
            item.add_argument("--narrative", type=Path, help="Local task account written by the active agent; never included in redacted sharing.")
            item.add_argument("--allow-context-suggestions", action="store_true")
        if name in {"save", "amend", "preview-share", "export", "mark-control"}:
            item.add_argument("--control-turn", default="current", help="Current skill dialogue turn; use none only for offline operation.")
        if name == "export":
            item.add_argument("--confirm-export", action="store_true")
            item.add_argument("--expected-sha256")
    args = parser.parse_args(argv)
    try:
        if args.command == "discover":
            if not 1 <= args.limit <= 100:
                raise ValueError("Discovery limit must be between one and 100.")
            result = discover(args.codex_home, args.limit)
        elif args.command == "inspect":
            path, _, _ = resolve_session(args.session_file, args.session_id, args.codex_home)
            result = inspect_snapshot(load_snapshot(path, "inspection-only"))
        else:
            if args.output_dir is None:
                raise ValueError("Choose a private writable --output-dir or set FBN_SUMMARY_OUTPUT_DIR.")
            service = SummaryService(args.output_dir, args.codex_home)
            if args.command == "prepare":
                result = service.prepare(args.session_file, args.session_id, args.from_turn, args.through_turn,
                                         args.invocation_turn, args.summary_id, args.boundary_source)
            elif args.command in {"save", "amend"}:
                result = service.save(args.summary_id, args.confirm_boundary, read_json(args.feedback), read_json(args.intents),
                                      read_json(args.suggestions), args.allow_context_suggestions, args.control_turn, args.command == "amend", read_json(args.narrative))
            elif args.command == "show":
                result = service.envelope(service.store.get(args.summary_id))
            elif args.command in {"preview-share", "export"}:
                result = service.share(args.summary_id, getattr(args, "expected_sha256", None), getattr(args, "confirm_export", False),
                                       args.command == "preview-share", args.control_turn)
            elif args.command == "mark-control":
                result = service.mark_control(args.summary_id, args.control_turn)
            elif args.command == "discard":
                service.store.discard(args.summary_id)
                result = {"summary_id": args.summary_id, "status": "discarded"}
            elif args.command == "manual":
                result = service.manual()
            else:
                result = {"recovered": service.store.recover()}
        print(canonical(result), end="")
        return 0
    except (ValueError, OSError, sqlite3.Error) as error:
        message = str(error) if isinstance(error, ValueError) else "Local file access failed (%s). Check the selected source/output permissions." % type(error).__name__
        print(canonical({"error": message, "uploaded": False}), end="", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
