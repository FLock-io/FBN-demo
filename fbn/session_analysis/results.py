"""Read and cache saved analytics without starting analysis or changing summaries."""
from copy import deepcopy
import json
from pathlib import Path
import re
import threading


class AnalyticsResults:
    def __init__(self, service):
        self.service = service
        self.library = service.library
        self.local_root = service.local_root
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
            status = self.service.state.status(_listing=listing, _documents=documents)
            after = self._library_signature()
            if before == after:
                self._library_cache = (after, status, listing)
            else:
                self._library_cache = None
            return status, listing


    def _latest_signature(self):
        state = self.service._latest_pointer()
        directory = self.service._default_output_dir()
        if state.exists() or state.is_symlink():
            pointer = self._read_result_json(state.parent, state.name)
            directory = self.service._path(pointer.get("output_dir"), "output_dir", must_exist=True)
        with self.service._lock:
            jobs = tuple(sorted((key, job.get("status"), job.get("output_dir"))
                                for key, job in self.service._jobs.items() if job.get("operation") == "run"))
        return (self._library_signature(), self._stat_signature(state),
                self._directory_signature(directory), jobs)


    def _read_result_json(self, directory, filename):
        if not isinstance(filename, str) or Path(filename).name != filename:
            raise ValueError("Invalid analytics artifact name")
        candidate = directory / filename
        if candidate.is_symlink() or not candidate.is_file() or candidate.stat().st_size > 16 * 1024 * 1024:
            raise ValueError("Analytics artifact is unavailable")
        resolved = candidate.resolve()
        if not self.service._under(resolved, directory) or not self.service._under(resolved, self.local_root):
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
            "complexity": classification.get("difficulty") or "unknown",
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
            state = self.service._latest_pointer()
            if state.exists() or state.is_symlink():
                pointer = self._read_result_json(state.parent, state.name)
                directory = self.service._path(pointer.get("output_dir"), "output_dir", must_exist=True)
            else:
                directory = self.service._default_output_dir()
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
            with self.service._lock:
                active = any(job.get("operation") == "run" and job.get("status") in {"queued", "running"}
                             and job.get("output_dir") == str(directory) for job in self.service._jobs.values())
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
            _cli, _pipeline, report, _judge, _openai = self.service._analytics_imports()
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
            with self.service._lock:
                if any(job.get("operation") == "run" and job.get("status") in {"queued", "running"}
                       and job.get("output_dir") == str(directory) for job in self.service._jobs.values()):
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
