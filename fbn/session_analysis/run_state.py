"""Analytics run freshness persisted beside the unchanged summary library."""
from datetime import datetime, timezone
import json


class AnalyticsState:
    def __init__(self, library):
        self.library = library
        self.path = library.analytics_state_path

    def _read(self):
        """Read non-sensitive freshness metadata, never summary contents."""
        if self.path.is_symlink():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, UnicodeError, ValueError, TypeError):
            return {}


    def status(self, *, _listing=None, _documents=None):
        """Return current and last-successful analytics membership metadata.

        The persisted state contains only hashes, counts, timestamps, and a
        job identifier.  It never copies or exposes summary content.
        """
        with self.library.lock:
            documents = {} if _documents is None else _documents
            listing = self.library.list(_documents=documents) if _listing is None else _listing
            self.library._remember_default_review_sources(self.library.settings().get("default_folder"), listing)
            feedback = self.library.reviewed_feedback(_listing=listing, _documents=documents)
            current_digest = self.library.digest(_listing=listing, _feedback=feedback)
            state = self._read()
            last_digest = state.get("last_successful_digest")
            count = listing["session_summary_count"]
            last_attempt_digest = state.get("last_attempt_digest")
            last_attempt_status = state.get("last_attempt_status")
            stale = (bool(last_digest) and current_digest != last_digest) or (not last_digest and count > 0)
            # A failed/partial attempt may have rewritten the report even
            # when its source digest later returns to an older value.  Keep
            # the library stale until a fresh successful run explicitly
            # promotes that output.
            if last_attempt_status and last_attempt_status != "completed":
                stale = True
            return {
                "library_digest": current_digest,
                "last_successful_digest": last_digest if isinstance(last_digest, str) else None,
                "last_successful_at": state.get("last_successful_at"),
                "last_successful_job_id": state.get("last_successful_job_id"),
                "last_attempt_digest": last_attempt_digest if isinstance(last_attempt_digest, str) else None,
                "last_attempt_status": last_attempt_status if isinstance(last_attempt_status, str) else None,
                "last_attempt_at": state.get("last_attempt_at"),
                "last_attempt_job_id": state.get("last_attempt_job_id"),
                "session_summary_count": count,
                "reviewed_feedback_count": feedback["reviewed_count"],
                "reviewed_feedback_missing_count": count - feedback["reviewed_count"],
                "reviewed_feedback_stale_count": feedback["stale_or_mismatched_count"],
                "library_stale": stale,
            }


    def begin_analytics_attempt(self, digest, count, job_id=None):
        """Record that a library-backed run has started before it can publish."""
        if not isinstance(digest, str) or not digest:
            return False
        with self.library.lock:
            if self.library.digest() != digest:
                return False
            state = self._read()
            state.update({
                "last_attempt_digest": digest,
                "last_attempt_status": "running",
                "last_attempt_at": datetime.now(timezone.utc).isoformat(),
                "last_attempt_job_id": job_id if isinstance(job_id, str) else None,
                "last_attempt_session_summary_count": int(count) if isinstance(count, int) else None,
            })
            self.library._write(self.path, json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8"))
            return True


    def finish_analytics_attempt(self, digest, count, job_id, status):
        """Persist a run outcome and promote only a current successful run."""
        if status not in {"completed", "partial", "failed"}:
            raise ValueError("Unknown analytics attempt status.")
        if not isinstance(digest, str) or not digest:
            return False
        with self.library.lock:
            current = self.library.digest()
            state = self._read()
            now = datetime.now(timezone.utc).isoformat()
            state.update({
                "last_attempt_digest": digest,
                "last_attempt_status": status,
                "last_attempt_at": now,
                "last_attempt_job_id": job_id if isinstance(job_id, str) else None,
                "last_attempt_session_summary_count": int(count) if isinstance(count, int) else None,
            })
            promoted = status == "completed" and current == digest
            if promoted:
                state.update({
                    "last_successful_digest": digest,
                    "last_successful_at": now,
                    "last_successful_job_id": job_id if isinstance(job_id, str) else None,
                    "last_successful_session_summary_count": int(count) if isinstance(count, int) else None,
                })
            self.library._write(self.path, json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8"))
            return promoted


    def mark_analytics_success(self, digest, count, job_id=None):
        """Persist a successful run only when its frozen source is current."""
        return self.finish_analytics_attempt(digest, count, job_id, "completed")
