"""Coordinate local analytics jobs over frozen summary inputs."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import shutil
from pathlib import Path
import threading
from uuid import uuid4

from fbn.session_analysis.library import SessionLibrary
from .run_state import AnalyticsState
from .results import AnalyticsResults


ROOT = Path(__file__).resolve().parents[2]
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

    def __init__(self, root=ROOT, local_root=None, library=None):
        self.root = Path(root).resolve()
        self.local_root = Path(local_root or self.root / "data/local").resolve()
        self.library = library or SessionLibrary(
            root=self.root,
            library_root=(self.local_root / "task-summary-library") if local_root is not None else None,
        )
        self.default_input = self.library.path()
        self._jobs = {}
        self._lock = threading.RLock()
        self.state = AnalyticsState(self.library)
        self.results = AnalyticsResults(self)


    def clear(self):
        """Remove managed analytics only; never accept a caller-supplied path."""
        with self._lock, self.library.lock:
            if any(job["status"] in {"queued", "running"} for job in self._jobs.values()) or self.library.active_snapshots:
                raise ValueError("Analytics is running. Wait for it to finish before clearing data.")
            runs = self.local_root / "session-analytics"
            snapshots = self.library.library_root / ".analytics-snapshots"
            state = self.state.path
            # Check all boundaries before deleting anything. Recursive removal
            # unlinks nested symlinks without following their targets.
            for path in (runs, snapshots, state):
                if path.is_symlink() or path.parent.is_symlink():
                    raise ValueError("Analytics storage cannot be a symlink.")
            for path in (runs, snapshots):
                if path.exists():
                    shutil.rmtree(path)
            if state.exists():
                state.unlink()
            self._jobs.clear()
        self.invalidate_cache()
        return {"status": "completed", "title": "Analytics data cleared",
                "message": "Saved analytics runs, reports and run history were cleared. Session summaries and reviews were kept."}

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
        library_status, _listing = self.results._library_snapshot()
        return {
            "package": "fbn/session_analysis/analysis",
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
                            started = self.state.begin_analytics_attempt(library_digest, library_sessions, job_id)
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
                    self.state.finish_analytics_attempt(library_digest, library_sessions, job_id, "failed")
                except Exception:
                    pass
            with self._lock:
                self._jobs[job_id].update(status="failed", finished_at=_now(), error="Analytics could not be started")
            raise
        return dict(job)

    @staticmethod
    def _analytics_imports():
        from .analysis import cli, pipeline, report
        from .transports import codex as judge, openai as openai_judge
        return cli, pipeline, report, judge, openai_judge

    def latest(self):
        return self.results.latest()

    def invalidate_cache(self):
        self.results.invalidate_cache()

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
                    refreshed = self.state.finish_analytics_attempt(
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
                    self.state.finish_analytics_attempt(args["library_digest"], args.get("library_sessions"), job_id, "failed")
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
            library_status = self.state.status()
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


class SessionAnalysisService:
    """Combined jobs retain only restricted results; no job journal or snapshots."""

    def __init__(self, local_root, executor_factory=None):
        self.local_root = Path(local_root).resolve()
        self.executor_factory = executor_factory
        self._jobs = {}
        self._lock = threading.RLock()
        self._save_paths = {}

    def config(self):
        from .config import resolve_profile
        profile = resolve_profile()
        return {"harness": profile.harness, "transport": profile.transport,
                "model": profile.model, "reasoning_effort": profile.reasoning_effort,
                "save_submission": profile.default_save_submission, "save_private_archive": False,
                "default_submission_root": str(self.local_root),
                "mode": "batch", "supported_harnesses": ["codex"]}

    def _selected_path(self, value, required=False):
        if value is None and not required:
            return None
        if not isinstance(value, str) or not value.strip():
            raise ValueError("invalid_path")
        raw = Path(value).expanduser()
        path = raw.resolve()
        if raw.is_symlink() or self.local_root != path and self.local_root not in path.parents:
            raise ValueError("path_outside_workspace")
        if any(parent.is_symlink() for parent in raw.parents):
            raise ValueError("invalid_path")
        return path

    @staticmethod
    def _public_result(result):
        from dataclasses import asdict, is_dataclass
        data = asdict(result) if is_dataclass(result) else dict(result)
        return {key: value for key, value in data.items() if key in {
            "status", "stages", "submission", "saved_submission", "saved_private_archive",
            "error_code", "reused_stages"}}

    def start(self, payload):
        from .config import resolve_profile
        from .input import SessionInput
        from .output_policy import OutputPolicy
        from .workflow import run_session_analysis
        allowed = {"session_file", "harness", "save_submission", "submission_path",
                   "save_private_archive", "private_archive_path", "resume_archive", "session_name"}
        if not isinstance(payload, dict) or set(payload) - allowed:
            raise ValueError("invalid_request")
        for key in ("save_submission", "save_private_archive"):
            if key in payload and type(payload[key]) is not bool:
                raise ValueError("invalid_save_choice")
        source_path = self._selected_path(payload.get("session_file"), required=True)
        if not source_path.is_file():
            raise ValueError("source_unavailable")
        profile = resolve_profile(payload.get("harness", "codex"))
        submission_value = payload.get("submission_path")
        if isinstance(submission_value, str) and not submission_value.strip():
            submission_value = None
        submission_path = self._selected_path(submission_value)
        archive_path = self._selected_path(payload.get("private_archive_path"))
        resume_path = self._selected_path(payload.get("resume_archive"))
        policy = OutputPolicy(save_submission=payload.get("save_submission", profile.default_save_submission),
                              submission_path=submission_path,
                              save_private_archive=payload.get("save_private_archive", False),
                              private_archive_path=archive_path, submission_root=self.local_root,
                              session_name=payload.get("session_name"))
        policy.validate()
        source = SessionInput(session_file=source_path, mode="batch", resume_archive=resume_path)
        with self._lock:
            if len(self._jobs) >= 100 or any(job["status"] == "running" for job in self._jobs.values()):
                raise ValueError("job_capacity")
            job_id = str(uuid4())
            self._jobs[job_id] = {"job_id": job_id, "status": "running"}

        def run():
            try:
                executor = self.executor_factory(profile) if self.executor_factory else None
                result = self._public_result(run_session_analysis(source, profile, policy, executor=executor))
                with self._lock:
                    self._jobs[job_id] = dict(result, job_id=job_id)
                    record = result.get("submission")
                    if record and result.get("saved_submission"):
                        self._save_paths[record["record_id"]] = Path(result["saved_submission"])
            except Exception:
                with self._lock:
                    self._jobs[job_id] = {"job_id": job_id, "status": "failed", "error_code": "workflow_failed"}
        threading.Thread(target=run, daemon=True).start()
        return {"job_id": job_id, "status": "running"}

    def get(self, job_id):
        import copy
        with self._lock:
            if job_id not in self._jobs:
                raise ValueError("job_unavailable")
            return copy.deepcopy(self._jobs[job_id])

    def feedback(self, record, feedback, expected_revision=None):
        from .submission import attach_feedback, validate_submission
        from .output_policy import atomic_write_json
        validate_submission(record)
        if type(expected_revision) is not int or expected_revision != record["revision"]:
            raise ValueError("stale_feedback")
        with self._lock:
            for job in self._jobs.values():
                current = job.get("submission")
                if current and current["record_id"] == record["record_id"] and current != record:
                    raise ValueError("stale_feedback")
            revised = attach_feedback(record, feedback)
            path = self._save_paths.get(record["record_id"])
            if path is not None:
                from .input import stable_read
                try:
                    current_export = json.loads(stable_read(path))
                    validate_submission(current_export)
                except Exception:
                    raise ValueError("stale_export") from None
                if current_export != record:
                    raise ValueError("stale_export")
                atomic_write_json(path, revised, validator=validate_submission)
            for job in self._jobs.values():
                current = job.get("submission")
                if current and current["record_id"] == record["record_id"]:
                    job["submission"] = revised
            return revised
