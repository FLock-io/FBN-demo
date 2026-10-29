"""Local control surface for the independent session-analytics package.

The analytics package is intentionally separate from the companion database.  This
module only validates a local input/output boundary, starts one of the package's
documented pipeline commands, and exposes bounded job status to the browser.
"""

from __future__ import annotations

from datetime import datetime, timezone
from copy import deepcopy
import importlib
import json
import re
from pathlib import Path
import threading
from uuid import uuid4

from .session_library import SessionLibrary


ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = ROOT / "session-analytics"
DEFAULT_INPUT = ROOT / "data/local/batch-summary-baseline-20261025"
DEFAULT_OUTPUT = ROOT / "data/local/session-analytics/ui-run"
SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
OPERATIONS = ("prepare", "run", "report", "validate")
ARTIFACTS = {
    "report.html", "report.md", "indicators.json", "configuration-activity.json",
    "configuration-activity.csv", "dashboard-sessions.json", "gap-report.json",
    "run-manifest.json", "outgoing-preview.json", "baseline-availability.json",
    "reviewed-feedback-summary.json", "reviewed-feedback.csv",
}


def _now():
    return datetime.now(timezone.utc).isoformat()


class SessionAnalyticsService:
    """Run the documented local analytics operations in bounded background jobs."""

    def __init__(self, root=ROOT, local_root=None, package_root=PACKAGE_ROOT, library=None):
        self.root = Path(root).resolve()
        self.local_root = Path(local_root or self.root / "data/local").resolve()
        self.package_root = Path(package_root).resolve()
        self.library = library or SessionLibrary(
            root=self.root,
            library_root=(self.local_root / "task-summary-library") if local_root is not None else None,
        )
        self.default_input = self.library.path()
        self._jobs = {}
        self._lock = threading.RLock()
        self._snapshot_lock = threading.RLock()
        self._library_cache = None
        self._latest_cache = None

    def invalidate_cache(self):
        """Release private cached projections immediately after an explicit clear."""
        with self._snapshot_lock:
            self._library_cache = None
            self._latest_cache = None

    @staticmethod
    def _stat_signature(path):
        """Notice replacements and same-size edits without rereading large JSON files."""
        path = Path(path)
        try:
            state = path.lstat()
            return (str(path), state.st_dev, state.st_ino, state.st_mode,
                    state.st_size, state.st_mtime_ns, state.st_ctime_ns)
        except OSError:
            return (str(path), None)

    def _directory_signature(self, directory):
        directory = Path(directory)
        children = [] if directory.is_symlink() else sorted(directory.glob("*.json"))
        return (self._stat_signature(directory), tuple(self._stat_signature(path) for path in children))

    def _library_signature(self):
        """Track managed data and every original source/review used for freshness."""
        watched = set()
        registry = self.library._review_sources()
        for candidates in registry.values():
            for candidate in candidates if isinstance(candidates, list) else []:
                if not isinstance(candidate, dict):
                    continue
                folder, name = candidate.get("folder"), candidate.get("filename")
                if isinstance(folder, str) and isinstance(name, str) and Path(name).name == name:
                    base = Path(folder)
                    watched.update((base, base / name, base / "batch-review-result.json"))
        default = self.library.settings().get("default_folder")
        if default:
            base = Path(default)
            watched.update((base, base / "batch-review-result.json"))
            for name in self.library._read_index().values():
                if isinstance(name, str) and Path(name).name == name:
                    watched.add(base / name)
        return (self._directory_signature(self.library.library_root),
                self._directory_signature(self.library.sessions_root),
                tuple(self._stat_signature(path) for path in sorted(watched)))

    def _library_snapshot(self):
        # Config and results load concurrently. Share one coherent read, while
        # file metadata invalidates it for edits from this or another server.
        with self._snapshot_lock, self.library.lock:
            before = self._library_signature()
            if self._library_cache is not None and self._library_cache[0] == before:
                return self._library_cache[1:]
            documents = {}
            listing = self.library.list(_documents=documents)
            status = self.library.analytics_status(_listing=listing, _documents=documents)
            after = self._library_signature()
            if before == after:
                self._library_cache = (after, status, listing)
            else:
                self._library_cache = None
            return status, listing

    def _latest_signature(self):
        state = self._latest_pointer()
        directory = self._default_output_dir()
        if state.exists() or state.is_symlink():
            pointer = self._read_result_json(state.parent, state.name)
            directory = self._path(pointer.get("output_dir"), "output_dir", must_exist=True)
        with self._lock:
            jobs = tuple(sorted((key, job.get("status"), job.get("output_dir"))
                                for key, job in self._jobs.items() if job.get("operation") == "run"))
        return (self._library_signature(), self._stat_signature(state),
                self._directory_signature(directory), jobs)

    def _default_output_dir(self):
        return DEFAULT_OUTPUT if self._under(DEFAULT_OUTPUT, self.local_root) else self.local_root / "session-analytics/ui-run"

    def _latest_pointer(self):
        return self.local_root / "session-analytics/.latest-run.json"

    def _remember_latest(self, job):
        path = self._latest_pointer()
        if path.is_symlink() or path.parent.is_symlink():
            raise ValueError("Latest analytics state cannot be a symlink")
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.library._write(path, json.dumps({"output_dir": job["output_dir"],
                                              "created_at": job["created_at"],
                                              "job_id": job["job_id"]}).encode("utf-8"))

    def _read_result_json(self, directory, filename):
        if not isinstance(filename, str) or Path(filename).name != filename:
            raise ValueError("Invalid analytics artifact name")
        candidate = directory / filename
        if candidate.is_symlink() or not candidate.is_file() or candidate.stat().st_size > 16 * 1024 * 1024:
            raise ValueError("Analytics artifact is unavailable")
        resolved = candidate.resolve()
        if not self._under(resolved, directory) or not self._under(resolved, self.local_root):
            raise ValueError("Analytics artifact is outside the local workspace")
        value = json.loads(candidate.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("Analytics artifact must be an object")
        return value

    @staticmethod
    def _review_identity(value):
        if not isinstance(value, dict):
            return None
        identity, revision = value.get("summary_id"), value.get("revision")
        digest = value.get("source_sha256", value.get("file_sha256"))
        if (not isinstance(identity, str) or not identity or type(revision) is not int
                or not isinstance(digest, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", digest)):
            return None
        return identity, revision, digest.lower()

    @staticmethod
    def _fields(value, names):
        return {key: value.get(key) for key in names} if isinstance(value, dict) else {}

    def _session_view(self, record, reviews, inventory):
        source = record["source"]
        identity = self._review_identity(source)
        configurations = {(item.get("model") or "unknown", item.get("reasoning_effort") or "unknown")
                          for item in inventory.get(identity, {}).get("configurations", []) if isinstance(item, dict)}
        if not configurations:
            configurations = {(item.get("configuration", {}).get("model") or "unknown",
                               item.get("configuration", {}).get("effort") or "unknown")
                              for item in record.get("configuration", {}).get("segments", []) if isinstance(item, dict)}
        classification, interval = record.get("classification", {}), record.get("session_interval", {})
        return {
            "id": source["summary_id"], "revision": source["revision"],
            "objective": classification.get("objective"), "category": classification.get("primary_category"),
            "taskType": classification.get("task_type"), "explanation": classification.get("rationale"),
            "multipleObjectives": record.get("scope", {}).get("multiple_objectives", False),
            "configurations": [{"model": model, "reasoning": effort} for model, effort in sorted(configurations or {("unknown", "unknown")})],
            "started": interval.get("started_at"), "ended": interval.get("ended_at"),
            "turns": record.get("work_turn_activity", {}).get("recorded_turns"),
            "assessment": {name: self._fields(record.get("assessment", {}).get(name),
                ("label", "basis", "rationale", "unknown_reasons", "evidence_ids", "scope"))
                for name in ("acceptance", "satisfaction", "task_success")},
            "signals": self._fields(record.get("signals"), ("correction_message_lower_bound", "negative_experience_detected",
                "substantive_followup_messages", "success_report_events", "failure_report_events")),
            "review": reviews.get(identity),
            "evidence": [self._fields(item, ("id", "quote", "role", "timestamp", "verbatim_validated"))
                         for item in record.get("evidence", [])],
            "events": [self._fields(item, ("id", "evidence_ids", "timestamp", "event_types", "intents"))
                       for item in record.get("events", [])],
        }

    def latest(self):
        """Reuse validated results while all source and output dependencies are unchanged."""
        with self._snapshot_lock:
            for _attempt in range(2):
                try:
                    before = self._latest_signature()
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    before = None
                if before is not None and self._latest_cache is not None and self._latest_cache[0] == before:
                    return deepcopy(self._latest_cache[1])
                result = self._read_latest()
                try:
                    after = self._latest_signature()
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    after = None
                if before is not None and before == after:
                    self._latest_cache = (after, deepcopy(result))
                    return result
                self._latest_cache = None
                if before is None or after is None:
                    return result
            # Do not publish a projection whose dependencies kept changing.
            result.update(available=False, status="interrupted", stale=True,
                          message="The analysis changed while loading. Refresh the results.",
                          indicators=None, activity=None, feedback=None, sessions=[])
            return result

    def _read_latest(self):
        """Read a coherent saved run without requiring an in-memory job or model call."""
        library, listing = self._library_snapshot()
        result = {"schema": "fbn-latest-session-analytics-1", "available": False, "status": "missing",
                  "stale": library["library_stale"], "message": "No saved session analysis is available yet.",
                  "run": None, "indicators": None, "activity": None, "feedback": None, "sessions": []}
        if self.library.settings().get("start_blank"):
            return result
        pointer = {}
        try:
            state = self._latest_pointer()
            if state.exists() or state.is_symlink():
                pointer = self._read_result_json(state.parent, state.name)
                directory = self._path(pointer.get("output_dir"), "output_dir", must_exist=True)
            else:
                directory = self._default_output_dir()
            if directory.is_symlink() or not directory.is_dir():
                return result
            manifest_path = directory / "run-manifest.json"
            if not manifest_path.exists() and not manifest_path.is_symlink():
                return result
            manifest = self._read_result_json(directory, "run-manifest.json")
            entries = manifest.get("entries")
            if manifest.get("schema") != "fbn-session-analytics-run-1" or not isinstance(entries, list) or not all(isinstance(item, dict) for item in entries):
                raise ValueError("Invalid run manifest")
            counts = {name: sum(item.get("status") == name for item in entries)
                      for name in ("complete", "failed", "deferred", "pending", "excluded")}
            evaluator = self._fields(manifest.get("evaluator"), ("model", "reasoning", "transport"))
            result["run"] = {"started_at": manifest.get("started_at"), "finished_at": manifest.get("finished_at"),
                             "selected": manifest.get("selected_input_files", len(entries)),
                             "completed": counts["complete"], "failed": counts["failed"], "deferred": counts["deferred"],
                             "evaluator": evaluator}
            with self._lock:
                active = any(job.get("operation") == "run" and job.get("status") in {"queued", "running"}
                             and job.get("output_dir") == str(directory) for job in self._jobs.values())
            newer_attempt = (isinstance(pointer.get("created_at"), str)
                             and pointer["created_at"] > (manifest.get("started_at") or ""))
            if active or newer_attempt or not manifest.get("finished_at") or counts["pending"]:
                result.update(status="running" if active else "interrupted", stale=True,
                              message="Session analysis is running." if active else "The last analysis did not finish. Run analytics to refresh these results.")
                return result
            if len(entries) != manifest.get("selected_input_files") or sum(counts.values()) != len(entries):
                raise ValueError("Run manifest counts do not agree")
            records, identities = [], set()
            for entry in entries:
                if entry.get("status") != "complete":
                    continue
                name = entry.get("output_file")
                if name != "analysis-%s.json" % entry.get("summary_id"):
                    raise ValueError("Invalid analysis record name")
                record = self._read_result_json(directory, name)
                source = record.get("source", {})
                identity = self._review_identity(source)
                if (identity is None or identity in identities or identity !=
                        (entry.get("summary_id"), entry.get("revision"), str(entry.get("input_sha256", "")).lower())):
                    raise ValueError("Analysis record does not match its manifest")
                identities.add(identity)
                records.append(record)
            captured = {}
            if (directory / "reviewed-feedback.json").exists():
                captured = self._read_result_json(directory, "reviewed-feedback.json")
                if captured.get("schema") != "fbn-reviewed-session-feedback-1" or captured.get("analytics_run_started_at") != manifest.get("started_at"):
                    captured = {}
            by_name = {entry.get("input_file"): entry for entry in entries}
            inventory = {}
            for item in captured.get("inputs", []):
                identity = self._review_identity(item)
                entry = by_name.get(item.get("input_file")) if isinstance(item, dict) else None
                if (identity in identities and entry is not None and identity ==
                        (entry.get("summary_id"), entry.get("revision"), str(entry.get("input_sha256", "")).lower())):
                    inventory[identity] = item
            reviews = {}
            for item in captured.get("reviews", []):
                identity = self._review_identity(item)
                use, happy, score = item.get("will_use"), item.get("happy_with_work"), item.get("worked_score")
                if (identity not in inventory or item.get("input_file") != inventory[identity].get("input_file")
                        or item.get("source") != "user_review" or (use is not None and type(use) is not bool)
                        or (happy is not None and happy not in ("positive", "neutral", "negative"))
                        or (score is not None and (type(score) is not int or not 1 <= score <= 5))
                        or all(answer is None for answer in (use, happy, score))):
                    continue
                view = self._fields(item, ("will_use", "happy_with_work", "worked_score", "reviewed_at"))
                if not isinstance(view.get("reviewed_at"), str):
                    view["reviewed_at"] = None
                if identity not in reviews or (view.get("reviewed_at") or "") > (reviews[identity].get("reviewed_at") or ""):
                    reviews[identity] = view
            _cli, _pipeline, report, _judge, _openai = self._analytics_imports()
            feedback = report.build_reviewed_feedback(manifest, captured)
            indicators = report.build_indicators(records, manifest, as_of=manifest["finished_at"], reviewed_feedback=feedback)
            difficulty = {"routine": 0, "complex": 0, "unknown": 0}
            for record in records:
                value = record.get("classification", {}).get("difficulty")
                difficulty[value if isinstance(value, str) and value in difficulty else "unknown"] += 1
            indicators["difficulty_mix"] = difficulty
            saved_hashes = {entry.get("input_sha256") for entry in entries if entry.get("status") != "excluded"}
            current_hashes = {item["sha256"] for item in listing["session_summary_files"]}
            # A newly started run can replace files while this read is in
            # progress. Never present a projection assembled across generations.
            latest_state = (self._read_result_json(state.parent, state.name)
                            if state.exists() or state.is_symlink() else {})
            if self._read_result_json(directory, "run-manifest.json") != manifest or latest_state != pointer:
                result.update(status="interrupted", stale=True,
                              message="The analysis changed while loading. Refresh the results.")
                return result
            with self._lock:
                if any(job.get("operation") == "run" and job.get("status") in {"queued", "running"}
                       and job.get("output_dir") == str(directory) for job in self._jobs.values()):
                    result.update(status="running", stale=True, message="Session analysis is running.")
                    return result
            result.update(available=True, status="partial" if counts["failed"] or counts["deferred"] else "completed",
                          stale=result["stale"] or saved_hashes != current_hashes,
                          message="Saved session analysis is available.",
                          indicators=self._fields(indicators, ("sessions", "input_files", "failures", "deferred", "processing_coverage",
                              "category_mix", "difficulty_mix", "iteration_requested", "sessions_with_observed_corrections",
                              "sessions_with_scoped_acceptance_signals", "negative_experience_detected")),
                          activity=indicators["configuration_activity"], feedback=feedback,
                          sessions=sorted((self._session_view(record, reviews, inventory) for record in records),
                                          key=lambda item: item["started"] or "", reverse=True))
            return result
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            result.update(status="invalid", stale=True, message="The saved analysis could not be read. Run analytics to rebuild the results.")
            return result

    def _under(self, path, parent):
        try:
            path.relative_to(parent)
            return True
        except ValueError:
            return False

    def _path(self, value, label, *, must_exist=False):
        if value is None or not isinstance(value, str) or not value.strip():
            raise ValueError("%s is required" % label)
        raw_path = Path(value).expanduser()
        if raw_path.is_symlink():
            raise ValueError("%s cannot be a symlink" % label)
        path = raw_path.resolve()
        if not self._under(path, self.local_root):
            raise ValueError("%s must be inside the local analytics workspace" % label)
        if must_exist and not path.is_dir():
            raise ValueError("%s must be an existing directory" % label)
        return path

    def _session_summary_count(self, input_dir):
        """Count finalized session-summary JSON files by schema, not filename."""
        if input_dir == self.library.path().resolve():
            return self.library.list()["session_summary_count"]
        count = 0
        for candidate in sorted(input_dir.glob("*.json")):
            if candidate.is_symlink() or not candidate.is_file():
                continue
            try:
                document = json.loads(candidate.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, ValueError, TypeError):
                continue
            if isinstance(document, dict) and document.get("schema") == "fbn-session-summary-1":
                count += 1
        return count

    def config(self):
        input_dir = self.default_input
        output_dir = DEFAULT_OUTPUT
        if not self._under(input_dir, self.local_root):
            input_dir = self.local_root
        if not self._under(output_dir, self.local_root):
            output_dir = self.local_root / "session-analytics/ui-run"
        library_status, _listing = self._library_snapshot()
        return {
            "package": str(self.package_root.relative_to(self.root)) if self._under(self.package_root, self.root) else "session-analytics",
            "operations": list(OPERATIONS),
            "default_input_dir": str(input_dir),
            "default_output_dir": str(output_dir),
            # Flat aliases keep the browser form independent of the service's
            # internal config shape.
            "input_dir": str(input_dir),
            "output_dir": str(output_dir),
            "library_input_dir": str(self.library.path()),
            "analytics_output_dir": str(output_dir),
            "library_count": library_status["session_summary_count"],
            "session_summary_count": library_status["session_summary_count"],
            "library_digest": library_status["library_digest"],
            "last_successful_digest": library_status["last_successful_digest"],
            "last_successful_at": library_status["last_successful_at"],
            "library_stale": library_status["library_stale"],
            "reviewed_feedback_count": library_status["reviewed_feedback_count"],
            "reviewed_feedback_missing_count": library_status["reviewed_feedback_missing_count"],
            "reviewed_feedback_stale_count": library_status["reviewed_feedback_stale_count"],
            "model": "gpt-6-luna",
            "reasoning": "medium",
            "provider": "codex",
            "tool_excerpts": 0,
            "providers": ["codex", "openai-responses"],
            "reasoning_options": ["low", "medium", "high"],
            "network": {
                "prepare": False,
                "report": False,
                "validate": False,
                "run": True,
            },
            "privacy": "Inputs remain local; run sends retained dialogue and selected tool excerpts to the explicitly selected evaluator.",
        }

    def _validate_request(self, operation, payload):
        if operation not in OPERATIONS:
            raise ValueError("Unknown analytics operation")
        payload = payload if isinstance(payload, dict) else {}
        if operation in {"prepare", "run"}:
            input_dir = self._path(payload.get("input_dir") or str(self.default_input), "input_dir", must_exist=True)
            output_dir = self._path(payload.get("output_dir"), "output_dir")
            if input_dir == output_dir or self._under(input_dir, output_dir) or self._under(output_dir, input_dir):
                raise ValueError("Input and output directories must be separate")
            if self._session_summary_count(input_dir) == 0:
                raise ValueError("input_dir has no finalized session summary files")
        else:
            output_dir = self._path(payload.get("output_dir"), "output_dir", must_exist=True)
            input_dir = None
        model = payload.get("model", "gpt-6-luna")
        if not isinstance(model, str) or not SAFE_NAME.fullmatch(model):
            raise ValueError("model must be a simple model identifier")
        reasoning = payload.get("reasoning", "medium")
        if reasoning not in {"low", "medium", "high"}:
            raise ValueError("Unknown reasoning setting")
        provider = payload.get("provider", "codex")
        if provider not in {"codex", "openai-responses"}:
            raise ValueError("Unknown analytics provider")
        def positive_int(name, default, maximum):
            value = payload.get(name, default)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > maximum:
                raise ValueError("%s must be between 1 and %s" % (name, maximum))
            return value
        normalized = {
            "input_dir": input_dir,
            "output_dir": output_dir,
            "model": model,
            "reasoning": reasoning,
            "provider": provider,
            "workers": positive_int("workers", 2, 8),
            "attempts": positive_int("attempts", 2, 5),
            "timeout": positive_int("timeout", 240, 1800),
            "tool_excerpts": payload.get("tool_excerpts", 0),
            "expect_count": payload.get("expect_count"),
            "limit": payload.get("limit"),
            "as_of": payload.get("as_of"),
            "timezone": payload.get("timezone", "Asia/Shanghai"),
        }
        if isinstance(normalized["tool_excerpts"], bool) or not isinstance(normalized["tool_excerpts"], int) or not 0 <= normalized["tool_excerpts"] <= 100:
            raise ValueError("tool_excerpts must be between 0 and 100")
        for name, maximum in (("expect_count", 100000), ("limit", 100000)):
            value = normalized[name]
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum):
                raise ValueError("%s must be a positive integer" % name)
        if (operation == "run" and input_dir is not None
                and input_dir == self.library.path().resolve()
                and normalized["limit"] is not None):
            raise ValueError("Analytics runs over every stored session summary file; limit is not supported for the library.")
        return normalized

    def start(self, operation, payload):
        normalized = self._validate_request(operation, payload)
        with self._lock:
            active = [job for job in self._jobs.values() if job["status"] in {"queued", "running"}]
            if active:
                raise ValueError("Another analytics operation is already running")
            job_id = uuid4().hex
            library_path = self.library.path().resolve()
            source_dir = normalized["input_dir"]
            snapshot_dir = None
            library_digest = None
            library_sessions = None
            if source_dir is not None and source_dir.resolve() == library_path:
                with self.library.lock:
                    library_digest = self.library.digest()
                    library_sessions = self.library.list()["session_summary_count"]
                    if operation in {"prepare", "run"}:
                        snapshot_dir = self.library.library_root / ".analytics-snapshots" / job_id
                        normalized["input_dir"] = self.library.snapshot(snapshot_dir)
                    if operation == "run":
                        try:
                            started = self.library.begin_analytics_attempt(library_digest, library_sessions, job_id)
                        except Exception:
                            self.library.release_snapshot(snapshot_dir)
                            raise
                        if not started:
                            self.library.release_snapshot(snapshot_dir)
                            raise ValueError("The stored summary library changed. Refresh it and try again.")
            normalized["snapshot_dir"] = snapshot_dir
            normalized["library_digest"] = library_digest
            normalized["library_sessions"] = library_sessions
            job = {"job_id": job_id, "operation": operation, "status": "queued", "created_at": _now(),
                   "started_at": None, "finished_at": None, "progress": None,
                   "result": None, "error": None,
                   "input_dir": str(source_dir) if source_dir else None,
                   "snapshot_dir": str(snapshot_dir) if snapshot_dir else None,
                   "library_digest": library_digest,
                   "library_sessions": library_sessions,
                   "output_dir": str(normalized["output_dir"])}
            self._jobs[job_id] = job
        thread = threading.Thread(target=self._run, args=(job_id, operation, normalized), daemon=True)
        try:
            if operation == "run":
                self._remember_latest(job)
            thread.start()
        except Exception:
            self.library.release_snapshot(snapshot_dir)
            if operation == "run" and library_digest:
                try:
                    self.library.finish_analytics_attempt(library_digest, library_sessions, job_id, "failed")
                except Exception:
                    pass
            with self._lock:
                self._jobs[job_id].update(status="failed", finished_at=_now(), error="Analytics could not be started")
            raise
        return dict(job)

    def _analytics_imports(self):
        import sys
        if str(self.package_root) not in sys.path:
            sys.path.insert(0, str(self.package_root))
        cli = importlib.import_module("fbn_session_analytics.cli")
        pipeline = importlib.import_module("fbn_session_analytics.pipeline")
        report = importlib.import_module("fbn_session_analytics.report")
        judge = importlib.import_module("fbn_session_analytics.judge")
        openai_judge = importlib.import_module("fbn_session_analytics.openai_judge")
        return cli, pipeline, report, judge, openai_judge

    def _run(self, job_id, operation, args):
        with self._lock:
            self._jobs[job_id].update(status="running", started_at=_now())
        try:
            _cli, pipeline, report_module, judge_module, openai_module = self._analytics_imports()
            output = args["output_dir"]
            if operation == "prepare":
                result = pipeline.prepare_preview(args["input_dir"], output, args["model"], args["expect_count"], args["tool_excerpts"], args["reasoning"], args["provider"])
                summary = {"sessions": len(result["sessions"]), "session_summary_files": len(result["sessions"]), "baseline_unchanged": result["baseline_unchanged"], "preview": str(output / "outgoing-preview.json"), "network_requests_performed": 0}
            elif operation == "run":
                judge = (openai_module.OpenAIResponsesJudge(args["model"], args["reasoning"], args["timeout"], "OPENAI_API_KEY")
                         if args["provider"] == "openai-responses" else judge_module.CodexJudge(args["model"], args["reasoning"], args["timeout"]))
                def progress(entry, done, total):
                    with self._lock:
                        self._jobs[job_id]["progress"] = {"completed": done, "total": total, "status": entry.get("status"), "summary_id": entry.get("summary_id"), "reused": entry.get("reused", False)}
                manifest, indicators = pipeline.run_batch(args["input_dir"], output, judge, args["workers"], args["attempts"], args["expect_count"], args["limit"], args["tool_excerpts"], progress)
                summary = {"sessions": indicators["sessions"], "session_summary_files": indicators["sessions"], "failed": indicators["failures"], "deferred": indicators["deferred"], "baseline_unchanged": manifest["baseline_unchanged"], "report": str(output / "report.html")}
            elif operation == "report":
                records, manifest = pipeline.load_records(output)
                indicators = report_module.render(output, records, manifest, as_of=args["as_of"], timezone=args["timezone"],
                                                   reviewed_feedback=self.library.reviewed_feedback())
                summary = {"sessions": indicators["sessions"], "session_summary_files": indicators["sessions"], "activity_as_of": indicators["configuration_activity"]["as_of"], "report": str(output / "report.html")}
            else:
                summary = pipeline.validate_saved(output)
            partial = bool(summary.get("failed") or summary.get("deferred") or summary.get("errors") or summary.get("baseline_unchanged") is False)
            if operation == "run" and args.get("library_digest"):
                try:
                    refreshed = self.library.finish_analytics_attempt(
                        args["library_digest"], args.get("library_sessions"), job_id,
                        "partial" if partial else "completed")
                    summary["library_refreshed"] = refreshed
                except Exception as state_error:
                    # The pipeline result remains inspectable, but freshness
                    # must not be presented as current if its state marker
                    # could not be persisted.
                    summary["library_state_error"] = str(state_error)
                    partial = True
            self.library.release_snapshot(args.get("snapshot_dir"))
            with self._lock:
                self._jobs[job_id].update(status="partial" if partial else "completed", finished_at=_now(), result=summary)
        except Exception as error:
            if operation == "run" and args.get("library_digest"):
                try:
                    self.library.finish_analytics_attempt(args["library_digest"], args.get("library_sessions"), job_id, "failed")
                except Exception:
                    pass
            self.library.release_snapshot(args.get("snapshot_dir"))
            with self._lock:
                self._jobs[job_id].update(status="failed", finished_at=_now(), error=str(error))
        finally:
            self.library.release_snapshot(args.get("snapshot_dir"))

    def get(self, job_id):
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise ValueError("Analytics job not found")
            result = dict(job)
        progress = result.get("progress") or {}
        summary = result.get("result") or {}
        result["title"] = {
            "queued": "Analytics queued", "running": "Analytics running",
            "completed": "Analytics complete", "partial": "Analytics completed with gaps", "failed": "Analytics failed",
        }.get(result["status"], "Analytics result")
        result["message"] = result.get("error") or (
            "The selected operation completed." if result["status"] == "completed"
            else "The operation finished, but some sessions or source checks need attention." if result["status"] == "partial"
            else "Working through the selected summaries." if result["status"] in {"queued", "running"}
            else "No additional status message.")
        result["details"] = summary if result["status"] in {"completed", "partial"} else progress
        if result.get("library_digest"):
            library_status = self.library.analytics_status()
            result["library_changed"] = library_status["library_digest"] != result["library_digest"]
            result["library_stale"] = library_status["library_stale"]
            result["session_summary_count"] = library_status["session_summary_count"]
            result["last_attempt_status"] = library_status["last_attempt_status"]
            if result["library_changed"] and result["status"] in {"completed", "partial"}:
                result["message"] += " The stored summary library changed; refresh analytics to include its current contents."
        if progress.get("completed") is not None:
            result["completed"] = progress.get("completed")
            result["total"] = progress.get("total")
        if result["status"] in {"completed", "partial"}:
            if (result["operation"] in {"run", "report"}) and (self._under(Path(result["output_dir"]).resolve(), self.local_root)):
                result["report_url"] = "/api/task-analytics/artifacts/%s/report.html" % job_id
                result["report_md_url"] = "/api/task-analytics/artifacts/%s/report.md" % job_id
            if result["operation"] == "prepare":
                result["output_url"] = "/api/task-analytics/artifacts/%s/outgoing-preview.json" % job_id
            result["output"] = summary
        return result

    def artifact(self, job_id, name):
        if name not in ARTIFACTS:
            raise ValueError("Artifact is not available")
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise ValueError("Analytics job not found")
            if job["status"] not in {"completed", "partial"}:
                raise ValueError("Analytics job is not complete")
            path = Path(job["output_dir"]).resolve() / name
        if not path.is_file() or not self._under(path.resolve(), self.local_root):
            raise ValueError("Artifact not found")
        return path
