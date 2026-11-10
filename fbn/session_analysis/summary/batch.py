"""Offline, incremental whole-session summaries. No app, model or network dependency."""
import argparse
import collections
import contextlib
import copy
import csv
import hashlib
import json
import os
import re
import secrets
import sqlite3
import sys
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from fbn.session_analysis.capture.conversation import CONTENT_POLICY, METHOD
from fbn.session_analysis.summary.state import atomic_write
from fbn.session_analysis.capture.sources import VERSION, stamp
from fbn.session_analysis.summary.task import (SCHEMA as TASK_SCHEMA, SKILL_VERSION, automatic_controls,
                                               build_summary, canonical, load_snapshot, safe_model,
                                               session_header, share_projection)

SCHEMA = "fbn-session-summary-1"
BATCH_VERSION = "2"
PIPELINE = "/".join((BATCH_VERSION, VERSION, SKILL_VERSION, METHOD, CONTENT_POLICY))
BOUNDARY = "explicit_session_selection"
SCOPE = {"type": "session", "may_contain_multiple_tasks": True,
         "task_segmentation": "not_performed", "task_count": None}


def thread_identity(link):
    """Validate a thread deeplink as data, without opening it or contacting Codex."""
    if not isinstance(link, str):
        raise ValueError("Expected a Codex thread deeplink.")
    link = link.strip()
    if any(character.isspace() for character in link):
        raise ValueError("Invalid Codex thread deeplink.")
    parts = urlsplit(link)
    match = re.fullmatch(r"/([A-Za-z0-9_-]{1,128})/?", parts.path)
    if parts.scheme != "codex" or parts.netloc.lower() != "threads" or not match:
        raise ValueError("Expected codex://threads/<thread-id>.")
    return match.group(1)


def read_link_list(path):
    """Read a JSON array or CSV deeplink column; malformed entries fail individually."""
    path = Path(path).expanduser().resolve()
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as stream:
            if path.suffix.lower() == ".json":
                links = json.load(stream)
                if not isinstance(links, list):
                    raise ValueError("JSON input must be an array of Codex thread deeplink strings.")
            elif path.suffix.lower() == ".csv":
                rows = [row for row in csv.reader(stream, strict=True) if any(cell.strip() for cell in row)]
                header = [cell.strip().lower() for cell in rows[0]] if rows else []
                columns = [i for i, name in enumerate(header) if name in {"deeplink", "url", "thread_link"}]
                if len(columns) > 1:
                    raise ValueError("CSV input must have one deeplink, url or thread_link column.")
                if columns:
                    column = columns[0]
                    links = [row[column] if len(row) == len(header) else None for row in rows[1:]]
                else:
                    links = [row[0] if len(row) == 1 else None for row in rows]
            else:
                raise ValueError("Thread-list input must be a .csv or .json file.")
    except (json.JSONDecodeError, csv.Error, UnicodeError):
        raise ValueError("Malformed CSV/JSON thread list; no input content was copied to the error.") from None
    entries = []
    for number, link in enumerate(links, 1):
        try:
            identity = thread_identity(link)
            entries.append({"input_index": number, "identity": identity, "deeplink": "codex://threads/" + identity})
        except ValueError:
            entries.append({"input_index": number, "status": "failed", "reason": "invalid_deeplink"})
    return path, entries


def file_digest(path):
    checksum = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(block)
    return checksum.hexdigest()


def session_summary(snapshot, selected, summary_id, checksum, *, model_label=safe_model):
    """Reuse the task extractor, replacing its task claims with explicit session scope."""
    record = build_summary(snapshot, selected, summary_id, "whole_session", None, model_label=model_label)
    record["schema"] = SCHEMA
    record["scope"] = dict(SCOPE)
    interval = record.pop("task")
    for key in ("scope", "boundary_reviewed", "boundary_source"):
        interval.pop(key)
    interval.update(boundary_source=BOUNDARY, boundary_established=True,
                    status_counts=dict(collections.Counter(snapshot["state"]["turns"][k]["status"] for k in selected)))
    record["session"] = interval
    record["capture"].update(state="final", batch_version=BATCH_VERSION,
                              processing="local_extraction_and_rules", source_sha256=checksum,
                              source_bytes=snapshot["offset"], cutoff_at=None)
    record["capture"]["source_coverage"] = {
        "status": "partial", "extent": "full_available_file_eligible_history",
        "source_turns": len(snapshot["ordered"]), "eligible_turns": len(selected),
        "excluded_control_turns": len(snapshot["ordered"]) - len(selected),
        "limitations": ["Retained local records cannot establish complete original session history.",
                        "Rule-based control and message classification can miss or misclassify dialogue.",
                        "Session requests can describe different tasks; no task segmentation is performed."]}
    record["usage"]["scope"] = "eligible_parent_session_turns"
    record["usage"]["followup_count_scope"] = "subsequent_session_instructions_may_cross_tasks"
    record["conversation"]["coverage"]["status"] = "partial"
    messages = record["conversation"]["messages"]
    requests = [m for m in messages if m["role"] == "user" and m["text"].strip()]
    finals = [m for m in messages if m["kind"] == "assistant_final"]
    record["nature"]["description"] = {
        "source": "recorded_messages", "scope": "session_may_contain_multiple_tasks",
        "independent_ai_assessment": False,
        "initial_request": requests[0]["text"] if requests else None,
        "subsequent_requests": [m["text"] for m in requests[1:]],
        "recorded_outputs": [m["text"] for m in finals],
        "request_refs": [m["ref"] for m in requests], "output_refs": [m["ref"] for m in finals]}
    record["feedback"].update(acceptance="unknown", satisfaction="unknown")
    record["provenance"].update(boundary=BOUNDARY, account="recorded_extracts_only")
    canonical(record)
    return record


def session_share_projection(record):
    """Optional in-memory allowlist. Batch execution never writes or uploads an export."""
    if record.get("schema") != SCHEMA or record.get("scope") != SCOPE:
        raise ValueError("Unsupported session summary schema or scope.")
    task_record = copy.deepcopy(record)
    task_record["schema"] = TASK_SCHEMA
    task_record["task"] = dict(record["session"], boundary_reviewed=True,
                               boundary_source="whole_session", scope="one_task_one_chat")
    result = share_projection(task_record)
    result["schema"], result["scope"] = SCHEMA, dict(SCOPE)
    result["session"] = result.pop("task")
    for key in ("scope", "boundary_reviewed"):
        result["session"].pop(key)
    boundary = record["session"].get("boundary_source")
    boundary = boundary if boundary in {BOUNDARY, "explicit_sessions_directory"} else "unknown"
    result["session"].update(boundary_source=boundary, boundary_established=True)
    result["usage"].update(scope="eligible_parent_session_turns",
                            followup_count_scope="subsequent_session_instructions_may_cross_tasks")
    result["provenance"]["boundary"] = boundary
    result["feedback"].update(acceptance="unknown", satisfaction="unknown")
    return result


class BatchStore:
    """A separate journal; never reads or consumes the single-task checkpoint."""
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(str(self.root), 0o700)
        self.path = self.root / ".fbn-batch-state.sqlite3"
        if self.path.is_symlink():
            raise ValueError("The batch checkpoint cannot be a symbolic link.")
        fd = os.open(str(self.path), os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
        os.close(fd)
        os.chmod(str(self.path), 0o600)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS batch_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions (
                    identity TEXT PRIMARY KEY, checksum TEXT NOT NULL, pipeline TEXT NOT NULL,
                    source TEXT NOT NULL, status TEXT NOT NULL, record TEXT NOT NULL
                );
            """)
            db.execute("INSERT OR IGNORE INTO batch_meta VALUES ('salt', ?)", (secrets.token_hex(24),))
            self.salt = db.execute("SELECT value FROM batch_meta WHERE key='salt'").fetchone()[0]

    @contextlib.contextmanager
    def connect(self):
        db = sqlite3.connect(str(self.path), timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def get(self, identity):
        with self.connect() as db:
            row = db.execute("SELECT * FROM sessions WHERE identity=?", (identity,)).fetchone()
        return dict(row) if row else None

    def output_path(self, record):
        return self.root / ("session-" + record["summary_id"] + ".json")

    def materialize(self, identity, repair=False):
        # Read and publish under the same write lock so an older revision cannot win.
        with self.connect() as db:
            row = db.execute("SELECT * FROM sessions WHERE identity=?", (identity,)).fetchone()
            record = json.loads(row["record"])
            path = self.output_path(record)
            intact = (path.is_file() and not path.is_symlink()
                      and file_digest(path) == hashlib.sha256(canonical(record).encode("utf-8")).hexdigest()
                      and path.stat().st_mode & 0o777 == 0o600)
            if row["status"] == "pending" or repair and not intact:
                atomic_write(path, record)
                db.execute("UPDATE sessions SET status='saved' WHERE identity=?", (identity,))
            return path, intact

    def recover(self, selected=None):
        with self.connect() as db:
            identities = [row[0] for row in db.execute("SELECT identity FROM sessions WHERE status='pending'")
                          if selected is None or row[0] in selected]
        failures = []
        for identity in identities:
            try:
                self.materialize(identity)
            except (OSError, sqlite3.Error) as error:
                failures.append({"source": self.get(identity)["source"], "status": "failed",
                                 "reason": "pending_publication_failed", "error_type": type(error).__name__})
        return len(identities) - len(failures), failures

    def publish(self, identity, checksum, source, record, previous):
        with self.connect() as db:
            current = db.execute("SELECT * FROM sessions WHERE identity=?", (identity,)).fetchone()
            if (dict(current) if current else None) != previous:
                raise ValueError("The batch checkpoint changed concurrently; rerun to use its current revision.")
            db.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?,?,?,?)",
                       (identity, checksum, PIPELINE, str(source), "pending", canonical(record)))
        return self.materialize(identity)[0]


class BatchSummaryService:
    def __init__(self, sessions_dir=None, output_dir=None, *, input_file=None, codex_home=None):
        self.sessions = Path(sessions_dir).expanduser().resolve() if sessions_dir is not None else None
        if input_file is None and self.sessions is None:
            raise ValueError("Provide a CSV/JSON thread list with --input, or select --sessions-dir for directory mode.")
        if output_dir is None:
            raise ValueError("Choose a private --output-dir.")
        self.input_file, self.entries = read_link_list(input_file) if input_file is not None else (None, None)
        self.home = Path(codex_home or os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser().resolve()
        self.roots = [root.resolve() for root in ([self.sessions] if self.sessions else [self.home/"sessions", self.home/"archived_sessions"])]
        self.output = Path(output_dir).expanduser().resolve()
        if self.sessions is not None and not self.sessions.is_dir():
            raise ValueError("--sessions-dir must select an existing directory.")
        if any(self.output == root or root in self.output.parents or self.output in root.parents for root in self.roots):
            raise ValueError("Choose separate source and private output directories; neither may contain the other.")
        # Never reserve a checkpoint or summary inside the host's own Codex data.
        homes = {self.home, Path(os.environ.get("CODEX_HOME") or Path.home()/".codex").expanduser().resolve()}
        if any(self.output == home or home in self.output.parents for home in homes):
            raise ValueError("Choose a private output directory outside Codex's own data directory.")
        self.store = BatchStore(self.output)

    def discover(self):
        groups, results = collections.defaultdict(list), []
        wanted = {entry["identity"] for entry in self.entries if "identity" in entry} if self.entries is not None else None
        if wanted == set():
            return groups, results
        def traversal_error(error):
            results.append({"source": str(error.filename), "status": "failed", "reason": "directory_unreadable"})
        directories = (item for root in self.roots if root.is_dir()
                       for item in os.walk(str(root), followlinks=False, onerror=traversal_error))
        for directory, folders, files in directories:
            for folder in list(folders):
                path = Path(directory)/folder
                if path.is_symlink():
                    folders.remove(folder)
                    if wanted is None:
                        results.append({"source": str(path), "status": "skipped", "reason": "symbolic_link_directory"})
            folders.sort()
            for name in sorted(files):
                if not name.lower().endswith(".jsonl"):
                    continue
                path = Path(directory)/name
                if path.is_symlink() or not path.is_file():
                    if wanted is None:
                        results.append({"source": str(path), "status": "skipped", "reason": "not_regular_source"})
                    continue
                identity = None
                try:
                    identity = session_header(path)
                    if wanted is not None and identity not in wanted:
                        continue
                    groups[identity].append((path, file_digest(path)))
                except (ValueError, OSError) as error:
                    if wanted is None or identity in wanted:
                        failure = {"source": str(path), "status": "failed", "reason": "invalid_or_unreadable_source",
                                   "error_type": type(error).__name__}
                        if identity is not None:
                            failure["deeplink"] = "codex://threads/" + identity
                        # Preserve the directory-mode header failure code for existing callers.
                        if wanted is None:
                            failure["reason"] = "invalid_or_unreadable_header"
                        results.append(failure)
        return groups, results

    def process(self, identity, path, checksum):
        result = {"source": str(path)}
        previous = self.store.get(identity)
        if previous and previous["status"] == "pending":
            return dict(result, status="failed", reason="pending_publication_unresolved")
        if previous and previous["checksum"] == checksum and previous["pipeline"] == PIPELINE:
            if file_digest(path) != checksum:
                return dict(result, status="skipped", reason="source_changed_during_read")
            output, intact = self.store.materialize(identity, repair=True)
            record = json.loads(previous["record"])
            return dict(result, status="unchanged" if intact else "restored", summary_path=str(output),
                        summary_id=record["summary_id"], revision=record["revision"])
        snapshot = load_snapshot(path, self.store.salt)
        if snapshot["identity"] != identity or file_digest(path) != checksum:
            return dict(result, status="skipped", reason="source_changed_during_read")
        if snapshot["pending_line"]:
            return dict(result, status="skipped", reason="incomplete_source_line")
        if "malformed_line" in snapshot["state"]["issues"]:
            return dict(result, status="failed", reason="malformed_source_records")
        turns = snapshot["state"]["turns"]
        if any(t["status"] == "active" for t in turns.values()):
            return dict(result, status="skipped", reason="active_session")
        if any(t["status"] not in {"completed", "interrupted"} or stamp(t.get("started_at")) is None
               or stamp(t.get("ended_at")) is None for t in turns.values()):
            return dict(result, status="skipped", reason="incomplete_turn_history")
        starts = {raw for _, raw in snapshot["conversation"].starts}
        if any(snapshot["raw_turns"].get(k) not in starts for k in turns):
            return dict(result, status="skipped", reason="incomplete_turn_history")
        controls = automatic_controls(snapshot)
        selected = [k for k in snapshot["ordered"] if snapshot["raw_turns"].get(k) not in controls]
        if not selected:
            return dict(result, status="skipped", reason="no_eligible_work")
        if any(k not in snapshot["raw_turns"] for k in selected):
            return dict(result, status="skipped", reason="missing_stable_turn_identity")
        if all(turns[k]["model"] == "codex-auto-review" for k in selected):
            return dict(result, status="skipped", reason="automated_review_only")
        summary_id = str(uuid.uuid5(uuid.NAMESPACE_URL, "fbn-session-summary:" + identity))
        record = session_summary(snapshot, selected, summary_id, checksum)
        old = json.loads(previous["record"]) if previous else None
        record["created_at"] = old["created_at"] if old else record["created_at"]
        record["revision"] = old["revision"] + 1 if old else 1
        output = self.store.publish(identity, checksum, path, record, previous)
        return dict(result, status="updated" if previous else "created", summary_path=str(output),
                    summary_id=summary_id, revision=record["revision"])

    def run(self):
        selected = {entry["identity"] for entry in self.entries if "identity" in entry} if self.entries is not None else None
        recovered, failures = self.store.recover(selected)
        groups, results = self.discover()
        results = failures + results
        requests = [(identity, sources, {}) for identity, sources in groups.items()]
        if self.entries is not None:
            requests, seen = [], set()
            for entry in self.entries:
                if "identity" not in entry:
                    results.append(dict(entry))
                    continue
                identity = entry["identity"]
                detail = {key: entry[key] for key in ("input_index", "deeplink")}
                if identity in seen:
                    results.append(dict(detail, status="skipped", reason="duplicate_deeplink"))
                elif identity not in groups:
                    results.append(dict(detail, status="failed", reason="session_not_found"))
                else:
                    requests.append((identity, groups[identity], detail))
                seen.add(identity)
        for identity, sources, detail in requests:
            if len({checksum for _, checksum in sources}) != 1:
                results.extend(dict(detail, source=str(path), status="failed", reason="conflicting_copies_of_session")
                               for path, _ in sources)
                continue
            path, checksum = sources[0]
            try:
                result = self.process(identity, path, checksum)
            except Exception as error:
                # A bad source or failed publication must not abort other sessions or echo content.
                result = {"source": str(path), "status": "failed", "reason": "session_processing_failed",
                          "error_type": type(error).__name__}
            results.append(dict(result, **detail))
            results.extend(dict(detail, source=str(duplicate), status="skipped", reason="duplicate_session_source",
                                canonical_source=str(path)) for duplicate, _ in sources[1:])
        if self.entries is not None:
            results.sort(key=lambda result: result.get("input_index", 0))
        counts = {status: sum(r["status"] == status for r in results)
                  for status in ("created", "updated", "unchanged", "restored", "skipped", "failed")}
        return {"scope": dict(SCOPE), "processing": "local_extraction_and_rules", "uploaded": False,
                "selection": {"mode": "deeplink_list" if self.entries is not None else "directory",
                              "input_file": str(self.input_file) if self.input_file else None,
                              "search_dirs": [str(root) for root in self.roots]},
                "output_dir": str(self.output), "checkpoint": str(self.store.path), "recovered": recovered,
                "counts": counts, "results": results}


def process_batch(sessions_dir=None, output_dir=None, *, input_file=None, codex_home=None):
    """Process selected deeplinks (CSV/JSON) or an explicit directory, returning a private report."""
    return BatchSummaryService(sessions_dir, output_dir, input_file=input_file, codex_home=codex_home).run()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Offline whole-session summaries (sessions may contain multiple tasks).")
    parser.add_argument("input_file", type=Path, nargs="?", help="CSV/JSON list of codex://threads/<thread-id> links (preferred input).")
    parser.add_argument("--input", type=Path, dest="input_option", help="CSV/JSON thread list; equivalent to the positional input file.")
    parser.add_argument("--sessions-dir", type=Path, help="Limit link lookup to this directory; without a list, process all its sessions.")
    parser.add_argument("--codex-home", type=Path, help="Local Codex data directory (default: CODEX_HOME or ~/.codex); searches sessions and archived_sessions.")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.input_file is not None and args.input_option is not None:
        parser.error("Provide the input file once, either positionally or with --input.")
    try:
        result = process_batch(args.sessions_dir, args.output_dir, input_file=args.input_option or args.input_file,
                               codex_home=args.codex_home)
        print(canonical(result), end="")
        return 1 if result["counts"]["failed"] else 0
    except (ValueError, OSError, sqlite3.Error) as error:
        message = str(error) if isinstance(error, ValueError) else "Batch file/checkpoint access failed (%s)." % type(error).__name__
        print(canonical({"error": message, "uploaded": False}), end="", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
