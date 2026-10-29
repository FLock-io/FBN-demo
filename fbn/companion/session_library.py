"""Small, local-only library for uploaded task and session summaries.

The library copies selected JSON summaries into the companion's ignored
``data/local`` workspace. It never changes the user's source folder. Session
summaries retain their ``session-*.json`` names so the independent analytics
package can consume the library directory directly.
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import threading
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[2]
LIBRARY_ROOT = ROOT / "data/local/task-summary-library"
SESSIONS_ROOT = LIBRARY_ROOT / "sessions"
SUPPORTED_SCHEMAS = (
    "fbn-session-summary-1",
    "fbn-task-summary-1",
    "fbn-task-summary-0",
)
ANALYTICS_SCHEMA = "fbn-session-summary-1"
ANALYTICS_STATE_FILENAME = ".analytics-state.json"
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_FILES_PER_UPLOAD = 500
MAX_TOTAL_UPLOAD_BYTES = 256 * 1024 * 1024
SAFE_FILENAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,191}\.json$")


class SessionLibrary:
    """Persist uploaded summaries under one private, repository-local folder."""

    MAX_FILE_BYTES = MAX_FILE_BYTES
    MAX_FILES_PER_UPLOAD = MAX_FILES_PER_UPLOAD
    MAX_TOTAL_UPLOAD_BYTES = MAX_TOTAL_UPLOAD_BYTES
    SUPPORTED_SCHEMAS = SUPPORTED_SCHEMAS

    def __init__(self, root=ROOT, library_root=None):
        self.root = Path(root).resolve()
        self.library_root = Path(library_root or self.root / "data/local/task-summary-library").resolve()
        self.sessions_root = self.library_root / "sessions"
        self.index_path = self.library_root / "index.json"
        self.analytics_state_path = self.library_root / ANALYTICS_STATE_FILENAME
        self.settings_path = self.library_root / "settings.json"
        self.availability_path = self.library_root / ".analytics-availability.json"
        self.review_sources_path = self.library_root / ".review-sources.json"
        self.user_reviews_path = self.library_root / ".user-reviews.json"
        self.lock = threading.RLock()
        self.active_snapshots = set()
        self._ensure_dirs()

    def _ensure_dirs(self):
        self.library_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.sessions_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            os.chmod(self.library_root, 0o700)
            os.chmod(self.sessions_root, 0o700)
        except OSError:
            pass

    @staticmethod
    def _digest(content):
        return hashlib.sha256(content).hexdigest()

    @staticmethod
    def _safe_name(name):
        if not isinstance(name, str) or not name or len(name) > 512 or Path(name).is_absolute():
            raise ValueError("Summary filename is invalid.")
        if any(part in {"..", "."} for part in Path(name).parts):
            raise ValueError("Summary filename cannot contain parent traversal.")
        basename = Path(name).name
        if not basename.lower().endswith(".json") or any(ord(char) < 32 for char in basename):
            raise ValueError("Summary filename must be a JSON file.")
        return basename

    def _record_name(self, name, schema, digest):
        prefix = "session" if schema == ANALYTICS_SCHEMA else "task"
        stem = "%s-%s.json" % (prefix, digest[:24])
        target = self.sessions_root / stem
        if target.is_symlink():
            raise ValueError("The summary library contains an unsafe symlink.")
        if target.exists() and self._digest(target.read_bytes()) != digest:
            stem = "%s-%s.json" % (prefix, digest)
        return stem

    def _parse(self, name, content):
        name = self._safe_name(name)
        if not isinstance(content, str):
            raise ValueError("Summary content must be text JSON.")
        encoded = content.encode("utf-8")
        if len(encoded) > MAX_FILE_BYTES:
            raise ValueError("Summary exceeds the 64 MB limit.")
        try:
            document = json.loads(content)
        except (TypeError, ValueError) as error:
            raise ValueError("Summary is not valid JSON.") from error
        if not isinstance(document, dict) or document.get("schema") not in SUPPORTED_SCHEMAS:
            raise ValueError("Unsupported FBN summary schema.")
        return name, document, encoded, self._digest(encoded)

    def _write(self, path, content):
        temporary = path.with_name(".%s.%s.tmp" % (path.name, uuid4().hex))
        try:
            with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def _metadata(self, path, document=None):
        raw = path.read_bytes()
        if document is None:
            document = json.loads(raw.decode("utf-8"))
        schema = document.get("schema")
        return {
            "id": path.name,
            "filename": path.name,
            "summary_id": document.get("summary_id"),
            "revision": document.get("revision"),
            "schema": schema,
            "analytics_supported": self._analytics_eligible(document),
            "size": len(raw),
            "sha256": self._digest(raw),
            "uploaded_at": datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
        }

    def _read_index(self):
        if self.index_path.is_symlink():
            return {}
        try:
            data = json.loads(self.index_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, UnicodeError, ValueError, TypeError):
            return {}

    def _read_analytics_state(self):
        """Read non-sensitive freshness metadata, never summary contents."""
        if self.analytics_state_path.is_symlink():
            return {}
        try:
            data = json.loads(self.analytics_state_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, UnicodeError, ValueError, TypeError):
            return {}

    def _disabled_analytics_hashes(self):
        if self.availability_path.is_symlink():
            raise ValueError("The summary library contains an unsafe symlink.")
        try:
            data = json.loads(self.availability_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return set()
        except (OSError, UnicodeError, ValueError) as error:
            raise ValueError("Analytics availability settings could not be read.") from error
        hashes = data.get("disabled_sha256") if isinstance(data, dict) else None
        if not isinstance(hashes, list) or any(not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value) for value in hashes):
            raise ValueError("Analytics availability settings have an unsupported format.")
        return set(hashes)

    def _review_sources(self):
        if self.review_sources_path.is_symlink():
            raise ValueError("The summary library contains an unsafe symlink.")
        try:
            data = json.loads(self.review_sources_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, UnicodeError, ValueError) as error:
            raise ValueError("Saved review source locations could not be read.") from error
        if not isinstance(data, dict) or any(
            not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or not isinstance(entries, list)
            or any(not isinstance(entry, dict) or not isinstance(entry.get("folder"), str)
                   or not isinstance(entry.get("filename"), str) for entry in entries)
            for digest, entries in data.items()
        ):
            raise ValueError("Saved review source locations have an unsupported format.")
        return data

    def _user_reviews(self):
        if self.user_reviews_path.is_symlink():
            raise ValueError("The summary library contains an unsafe symlink.")
        try:
            data = json.loads(self.user_reviews_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, UnicodeError, ValueError) as error:
            raise ValueError("Saved user reviews could not be read.") from error
        if not isinstance(data, dict):
            raise ValueError("Saved user reviews have an unsupported format.")
        return data

    def _register_review_sources(self, files):
        """Remember server-registered folders, never paths supplied in upload JSON."""
        sources = self._review_sources()
        for item in files:
            folder = item.get("_review_source_folder")
            if not isinstance(folder, str):
                continue
            name, _, raw, digest = self._parse(item.get("name"), item.get("content"))
            path = Path(folder)
            if not path.is_absolute() or path.is_symlink():
                raise ValueError("The review source folder is invalid.")
            path = path.resolve()
            source = path / name
            if source.is_symlink() or not source.is_file() or self._digest(source.read_bytes()) != digest:
                raise ValueError("The review source changed. Reload its folder.")
            entry = {"folder": str(path), "filename": name}
            existing = sources.setdefault(digest, [])
            if entry not in existing:
                existing.append(entry)
        self._write(self.review_sources_path, json.dumps(sources, ensure_ascii=False, indent=2).encode("utf-8"))

    def _remember_default_review_sources(self, folder, listing=None):
        """Migrate legacy selections only from an explicitly configured exact source."""
        if not folder or not isinstance(folder, str):
            return
        base = Path(folder)
        if base.is_symlink() or not base.is_dir():
            return
        base = base.resolve()
        registry = self._review_sources()
        files = []
        for record in (self.list() if listing is None else listing)["session_summary_files"]:
            name = record.get("original_name")
            if not isinstance(name, str) or Path(name).name != name:
                continue
            entry = {"folder": str(base), "filename": name}
            if entry in registry.get(record["sha256"], []):
                continue
            source = base / name
            if source.is_symlink() or not source.is_file():
                continue
            try:
                raw = source.read_bytes()
                if self._digest(raw) != record["sha256"]:
                    continue
                files.append({"name": name, "content": raw.decode("utf-8"), "_review_source_folder": str(base)})
            except (OSError, UnicodeError):
                continue
        if files:
            self._register_review_sources(files)

    @staticmethod
    def _feedback_configurations(document):
        configuration = document.get("configuration") or {}
        pairs = set()
        segments = configuration.get("segments", []) if isinstance(configuration, dict) else []
        for segment in segments if isinstance(segments, list) else []:
            value = (segment.get("configuration") or {}) if isinstance(segment, dict) else {}
            if isinstance(value, dict):
                pairs.add((str(value.get("model") or "unknown"), str(value.get("effort") or value.get("reasoning_effort") or "unknown")))
        if not pairs and isinstance(configuration, dict):
            labels = configuration.get("configurations", [])
            for label in labels if isinstance(labels, list) else []:
                if isinstance(label, str):
                    model, separator, effort = label.partition(" · ")
                    pairs.add((model.strip() or "unknown", effort.strip() if separator else "unknown"))
            if not pairs and configuration.get("model"):
                pairs.add((str(configuration["model"]), str(configuration.get("effort") or configuration.get("reasoning_effort") or "unknown")))
        return [{"model": model, "reasoning_effort": effort} for model, effort in sorted(pairs or {("unknown", "unknown")})]

    @staticmethod
    def _review_timestamp(value):
        if not isinstance(value, str):
            raise ValueError("A review timestamp is required.")
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            raise ValueError("A review timestamp must include its timezone.")
        return parsed

    @classmethod
    def _validated_review(cls, review, identity):
        if not isinstance(review, dict) or any(review.get(key) != identity.get(key) for key in ("summary_id", "revision", "source_sha256")):
            raise ValueError("The review does not match the selected summary identity and content.")
        if (type(review.get("will_use")) is not bool
                or review.get("happy_with_work") not in {"positive", "neutral", "negative"}
                or type(review.get("worked_score")) is not int or not 1 <= review["worked_score"] <= 5):
            raise ValueError("Answer all three review questions with a worked score from 1 to 5.")
        cls._review_timestamp(review.get("reviewed_at"))
        return {**identity, **{key: review[key] for key in ("will_use", "happy_with_work", "worked_score", "reviewed_at")}, "source": "user_review"}

    def record_user_review(self, review):
        """Persist explicit browser feedback only for an available exact source copy."""
        if not isinstance(review, dict):
            raise ValueError("Review must be an object.")
        with self.lock:
            record = next((item for item in self.list()["session_summary_files"] if item["sha256"] == review.get("source_sha256")), None)
            if record is None:
                raise ValueError("Make this exact session summary available for analytics before saving its review.")
            identity = {"input_file": record["id"], "summary_id": record["summary_id"],
                        "revision": record["revision"], "source_sha256": record["sha256"]}
            saved = self._validated_review(review, identity)
            values = self._user_reviews()
            previous = values.get(record["sha256"])
            if not isinstance(previous, dict) or self._review_timestamp(saved["reviewed_at"]) >= self._review_timestamp(previous.get("reviewed_at")):
                values[record["sha256"]] = saved
                self._write(self.user_reviews_path, json.dumps(values, ensure_ascii=False, indent=2).encode("utf-8"))
            feedback = self.reviewed_feedback()
            return {"saved": True, "reviewed_feedback_count": feedback["reviewed_count"],
                    "reviewed_feedback_missing_count": feedback["summary_count"] - feedback["reviewed_count"]}

    def reviewed_feedback(self, *, _listing=None, _documents=None):
        """Join explicit reviews to exact selected source bytes, separately from model labels."""
        with self.lock:
            listing = self.list() if _listing is None else _listing
            registry = self._review_sources()
            persisted_reviews = self._user_reviews()
            default = self.settings().get("default_folder")
            inputs, reviews = [], []
            stale, unavailable = 0, 0
            sidecars = {}
            for record in listing["session_summary_files"]:
                document = (_documents or {}).get(record["id"])
                if document is None:
                    document = json.loads((self.sessions_root / record["id"]).read_text(encoding="utf-8"))
                identity = {"input_file": record["id"], "summary_id": record["summary_id"],
                            "revision": record["revision"], "source_sha256": record["sha256"]}
                inputs.append({**identity, "configurations": self._feedback_configurations(document)})
                candidates = list(registry.get(record["sha256"], []))
                # Backfill existing selections using only the explicitly saved
                # default folder and original filename, never a broad disk search.
                if default and record.get("original_name"):
                    candidates.append({"folder": default, "filename": record["original_name"]})
                candidates.append({"folder": str(self.sessions_root), "filename": record["id"]})
                valid, mismatched = [], False
                persisted = persisted_reviews.get(record["sha256"])
                if persisted is not None:
                    try:
                        valid.append(self._validated_review(persisted, identity))
                    except (ValueError, TypeError):
                        mismatched = True
                for candidate in candidates:
                    if not isinstance(candidate, dict):
                        continue
                    folder, name = candidate.get("folder"), candidate.get("filename")
                    if not isinstance(folder, str) or not isinstance(name, str) or Path(name).name != name:
                        continue
                    base = Path(folder)
                    source = base / name
                    sidecar = base / "batch-review-result.json"
                    if base.is_symlink() or source.is_symlink() or sidecar.is_symlink():
                        continue
                    if not source.is_file() or not sidecar.is_file():
                        continue
                    try:
                        if sidecar.stat().st_size > 8 * 1024 * 1024:
                            continue
                        if sidecar not in sidecars:
                            saved = json.loads(sidecar.read_text(encoding="utf-8"))
                            sidecars[sidecar] = saved.get("reviews", {}) if isinstance(saved, dict) and saved.get("schema") == "fbn-batch-review-1" else {}
                        saved_reviews = sidecars[sidecar]
                        review = saved_reviews.get(name) if isinstance(saved_reviews, dict) else None
                        if not isinstance(review, dict):
                            continue
                        if self._digest(source.read_bytes()) != record["sha256"]:
                            mismatched = True
                            continue
                        try:
                            valid.append(self._validated_review(review, identity))
                        except (ValueError, TypeError):
                            mismatched = True
                    except (OSError, UnicodeError, ValueError, TypeError):
                        continue
                if valid:
                    reviews.append(max(valid, key=lambda entry: self._review_timestamp(entry["reviewed_at"])))
                elif mismatched:
                    stale += 1
                else:
                    unavailable += 1
            return {"schema": "fbn-reviewed-session-feedback-1", "inputs": inputs, "reviews": reviews,
                    "summary_count": len(inputs), "reviewed_count": len(reviews),
                    "stale_or_mismatched_count": stale, "unavailable_count": unavailable}

    def list(self, *, _documents=None):
        with self.lock:
            records = []
            disabled = self._disabled_analytics_hashes()
            index = self._read_index()
            for path in sorted(self.sessions_root.glob("*.json")):
                if path.is_symlink() or not path.is_file():
                    continue
                try:
                    document = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(document, dict) and document.get("schema") in SUPPORTED_SCHEMAS:
                        if _documents is not None:
                            _documents[path.name] = document
                        metadata = self._metadata(path, document)
                        metadata["analytics_available"] = metadata["analytics_supported"] and metadata["sha256"] not in disabled
                        original_name = index.get(path.name)
                        if isinstance(original_name, str):
                            metadata["original_name"] = original_name
                            metadata["name"] = original_name
                        records.append(metadata)
                except (OSError, UnicodeError, ValueError, TypeError):
                    continue
            session_records = [record for record in records if record["analytics_available"]]
            return {
                "folder": str(self.sessions_root),
                "sessions": records,
                "count": len(records),
                # ``count`` remains the total saved-summary count for the
                # review page.  These explicit names keep analytics UI copy
                # from implying that a summary file is a distinct session.
                "summary_count": len(records),
                "session_summary_files": session_records,
                "session_summary_count": len(session_records),
                "analytics_count": len(session_records),
            }

    @staticmethod
    def _analytics_eligible(document):
        if not isinstance(document, dict) or document.get("schema") != ANALYTICS_SCHEMA:
            return False
        capture = document.get("capture") or {}
        return isinstance(capture, dict) and capture.get("state") in (None, "final")

    def _availability_records(self, files, changing=False):
        if not isinstance(files, list) or not files or len(files) > MAX_FILES_PER_UPLOAD:
            raise ValueError("Choose between 1 and %s summaries." % MAX_FILES_PER_UPLOAD)
        parsed = []
        total = 0
        for item in files:
            if not isinstance(item, dict):
                raise ValueError("Each summary must contain a filename and content.")
            record = self._parse(item.get("name"), item.get("content"))
            total += len(record[2])
            if total > MAX_TOTAL_UPLOAD_BYTES:
                raise ValueError("The selected summaries exceed the 256 MB limit.")
            if changing and item.get("source_sha256") != record[3]:
                raise ValueError("A summary changed. Reload it before changing analytics availability.")
            parsed.append(record)
        return parsed

    def availability(self, files):
        parsed = self._availability_records(files)
        with self.lock:
            listing = self.list()
            selected = {item["sha256"] for item in listing["session_summary_files"]}
            records = [{"filename": name, "sha256": digest,
                        "eligible": self._analytics_eligible(document),
                        "available": self._analytics_eligible(document) and digest in selected}
                       for name, document, _, digest in parsed]
            return {"files": records, "total_count": len(records),
                    "eligible_count": sum(item["eligible"] for item in records),
                    "available_count": sum(item["available"] for item in records),
                    "global_available_count": listing["session_summary_count"]}

    def set_availability(self, files, enabled, reviews=None):
        if not isinstance(enabled, bool):
            raise ValueError("Analytics availability must be true or false.")
        parsed = self._availability_records(files, changing=True)
        if reviews is not None and (not isinstance(reviews, list) or len(reviews) > MAX_FILES_PER_UPLOAD or not enabled):
            raise ValueError("Reviews must be a list captured while making sessions available.")
        if reviews:
            identities = {digest: {"summary_id": document.get("summary_id"), "revision": document.get("revision"), "source_sha256": digest}
                          for _, document, _, digest in parsed if self._analytics_eligible(document)}
            for review in reviews:
                if not isinstance(review, dict) or review.get("source_sha256") not in identities:
                    raise ValueError("A review does not match the summaries being selected.")
                self._validated_review(review, identities[review["source_sha256"]])
        with self.lock:
            if self.sessions_root.is_symlink():
                raise ValueError("The summary library contains an unsafe symlink.")
            eligible = [record for record in parsed if self._analytics_eligible(record[1])]
            disabled = self._disabled_analytics_hashes()
            digests = {record[3] for record in eligible}
            changed_paths = []
            if enabled:
                targets = [self.sessions_root / self._record_name(name, document["schema"], digest)
                           for name, document, _, digest in eligible]
                changed_paths = [path for path in targets if not path.exists()]
                disabled.difference_update(digests)
            else:
                targets = [self.sessions_root / item["id"] for item in self.list()["session_summary_files"]
                           if item["sha256"] in digests]
                for snapshot in self.active_snapshots:
                    if any((snapshot / path.name).is_file() for path in targets):
                        raise ValueError("Analytics is using this summary. Try again after the current run finishes.")
                disabled.update(digests)
            changed_paths.extend([self.index_path, self.availability_path, self.review_sources_path, self.user_reviews_path])
            if any(path.is_symlink() for path in changed_paths):
                raise ValueError("The summary library contains an unsafe symlink.")
            before = {path: path.read_bytes() if path.exists() else None for path in changed_paths}
            try:
                if enabled and eligible:
                    self.add([{"name": name, "content": raw.decode("utf-8")}
                              for name, _, raw, _ in eligible])
                    self._register_review_sources(files)
                self._write(self.availability_path, json.dumps({"disabled_sha256": sorted(disabled)}).encode("utf-8"))
                for review in reviews or []:
                    self.record_user_review(review)
                return self.availability(files)
            except Exception:
                for path, content in before.items():
                    if content is None:
                        path.unlink(missing_ok=True)
                    else:
                        self._write(path, content)
                raise

    def add(self, files):
        if not isinstance(files, list) or not files:
            raise ValueError("Upload one or more summary files.")
        if len(files) > MAX_FILES_PER_UPLOAD:
            raise ValueError("Upload no more than %s summary files at a time." % MAX_FILES_PER_UPLOAD)
        parsed = []
        total = 0
        for item in files:
            if not isinstance(item, dict):
                raise ValueError("Each upload must contain a filename and content.")
            name, document, encoded, digest = self._parse(item.get("name"), item.get("content"))
            total += len(encoded)
            if total > MAX_TOTAL_UPLOAD_BYTES:
                raise ValueError("The combined upload exceeds the 256 MB limit.")
            parsed.append((name, document, encoded, digest))
        with self.lock:
            self._ensure_dirs()
            added = []
            duplicates = []
            index = self._read_index()
            for name, document, encoded, digest in parsed:
                local_name = self._record_name(name, document["schema"], digest)
                destination = self.sessions_root / local_name
                if destination.is_symlink():
                    raise ValueError("The summary library contains an unsafe symlink.")
                if destination.exists():
                    metadata = self._metadata(destination, document)
                    metadata["original_name"] = name
                    metadata["name"] = name
                    duplicates.append(metadata)
                    continue
                self._write(destination, encoded)
                metadata = self._metadata(destination, document)
                metadata["original_name"] = name
                metadata["name"] = name
                added.append(metadata)
                index[local_name] = name
            self._write(self.index_path, json.dumps(index, ensure_ascii=False, indent=2).encode("utf-8"))
            return {**self.list(), "added": added, "duplicates": duplicates}

    def remove(self, identifier):
        if not isinstance(identifier, str) or Path(identifier).name != identifier or not SAFE_FILENAME.fullmatch(identifier):
            raise ValueError("Invalid summary identifier.")
        with self.lock:
            path = (self.sessions_root / identifier).resolve()
            if path.parent != self.sessions_root or not path.is_file() or path.is_symlink():
                raise ValueError("Summary was not found in the library.")
            for snapshot in self.active_snapshots:
                if (snapshot / identifier).is_file():
                    raise ValueError("Analytics is using this summary. Try again after the current run finishes.")
            disabled = self._disabled_analytics_hashes()
            removed_digest = self._digest(path.read_bytes())
            path.unlink()
            for snapshot in self.library_root.glob(".analytics-snapshots/*"):
                candidate = snapshot / identifier
                if candidate.is_file() and not candidate.is_symlink():
                    candidate.unlink()
            index = self._read_index()
            index.pop(identifier, None)
            self._write(self.index_path, json.dumps(index, ensure_ascii=False, indent=2).encode("utf-8"))
            if removed_digest in disabled and not any(item["sha256"] == removed_digest for item in self.list()["sessions"]):
                disabled.remove(removed_digest)
                self._write(self.availability_path, json.dumps({"disabled_sha256": sorted(disabled)}).encode("utf-8"))
            if not any(item["sha256"] == removed_digest for item in self.list()["sessions"]):
                sources = self._review_sources()
                sources.pop(removed_digest, None)
                self._write(self.review_sources_path, json.dumps(sources, ensure_ascii=False, indent=2).encode("utf-8"))
                reviews = self._user_reviews()
                reviews.pop(removed_digest, None)
                self._write(self.user_reviews_path, json.dumps(reviews, ensure_ascii=False, indent=2).encode("utf-8"))
            return self.list()

    def path(self):
        return self.sessions_root

    def settings(self):
        """Return local reader preferences without exposing summary contents."""
        with self.lock:
            data = {}
            if not self.settings_path.is_symlink():
                try:
                    saved = json.loads(self.settings_path.read_text(encoding="utf-8"))
                    if isinstance(saved, dict):
                        data = saved
                except (OSError, UnicodeError, ValueError, TypeError):
                    pass
            return {
                "default_folder": data.get("default_folder") if isinstance(data.get("default_folder"), str) else "",
                "start_blank": data.get("start_blank") is True,
            }

    def save_settings(self, payload):
        if not isinstance(payload, dict):
            raise ValueError("Settings must be an object.")
        with self.lock:
            data = self.settings()
            if "default_folder" in payload:
                folder = payload["default_folder"]
                if not isinstance(folder, str) or len(folder) > 4096 or any(ord(char) < 32 for char in folder):
                    raise ValueError("Choose an existing summary folder.")
                folder = folder.strip()
                if folder:
                    candidate = Path(folder).expanduser()
                    if not candidate.is_absolute() or not candidate.is_dir():
                        raise ValueError("Choose an existing absolute summary folder path.")
                    folder = str(candidate.resolve())
                self._remember_default_review_sources(data.get("default_folder"))
                data.update(default_folder=folder, start_blank=False)
            if "start_blank" in payload:
                if not isinstance(payload["start_blank"], bool):
                    raise ValueError("The blank-start setting must be true or false.")
                data["start_blank"] = payload["start_blank"]
            self._write(self.settings_path, json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8"))
            return data

    def reset(self):
        """Clear managed reader data, leaving source directories and preferences intact."""
        with self.lock:
            if self.active_snapshots:
                raise ValueError("Analytics is using saved summaries. Try again after the current run finishes.")
            snapshots = self.library_root / ".analytics-snapshots"
            if self.sessions_root.is_symlink() or snapshots.is_symlink():
                raise ValueError("The summary library contains an unsafe symlink.")
            listing = self.list()
            # Only files managed by this library are candidates; never follow
            # a selected source folder or recursively clear its contents.
            for record in listing["sessions"]:
                (self.sessions_root / record["id"]).unlink()
            for path in (self.sessions_root / "batch-review-result.json", self.index_path, self.analytics_state_path, self.availability_path, self.review_sources_path, self.user_reviews_path):
                if path.is_file() or path.is_symlink():
                    path.unlink()
            if snapshots.exists():
                shutil.rmtree(snapshots)
            settings = self.save_settings({"start_blank": True})
            return {**self.list(), **settings, "removed": listing["count"]}

    def digest(self, *, _listing=None, _feedback=None):
        """Return a stable membership/content digest for staleness checks."""
        records = (self.list() if _listing is None else _listing)["session_summary_files"]
        payload = json.dumps({"summaries": [(record["id"], record["sha256"]) for record in records],
                              "reviewed_feedback": self.reviewed_feedback() if _feedback is None else _feedback}, sort_keys=True, separators=(",", ":"))
        return self._digest(payload.encode("utf-8"))

    def analytics_status(self, *, _listing=None, _documents=None):
        """Return current and last-successful analytics membership metadata.

        The persisted state contains only hashes, counts, timestamps, and a
        job identifier.  It never copies or exposes summary content.
        """
        with self.lock:
            documents = {} if _documents is None else _documents
            listing = self.list(_documents=documents) if _listing is None else _listing
            self._remember_default_review_sources(self.settings().get("default_folder"), listing)
            feedback = self.reviewed_feedback(_listing=listing, _documents=documents)
            current_digest = self.digest(_listing=listing, _feedback=feedback)
            state = self._read_analytics_state()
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
        with self.lock:
            if self.digest() != digest:
                return False
            state = self._read_analytics_state()
            state.update({
                "last_attempt_digest": digest,
                "last_attempt_status": "running",
                "last_attempt_at": datetime.now(timezone.utc).isoformat(),
                "last_attempt_job_id": job_id if isinstance(job_id, str) else None,
                "last_attempt_session_summary_count": int(count) if isinstance(count, int) else None,
            })
            self._write(self.analytics_state_path, json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8"))
            return True

    def finish_analytics_attempt(self, digest, count, job_id, status):
        """Persist a run outcome and promote only a current successful run."""
        if status not in {"completed", "partial", "failed"}:
            raise ValueError("Unknown analytics attempt status.")
        if not isinstance(digest, str) or not digest:
            return False
        with self.lock:
            current = self.digest()
            state = self._read_analytics_state()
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
            self._write(self.analytics_state_path, json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8"))
            return promoted

    def mark_analytics_success(self, digest, count, job_id=None):
        """Persist a successful run only when its frozen source is current."""
        return self.finish_analytics_attempt(digest, count, job_id, "completed")

    def snapshot(self, destination):
        """Copy the current session set to an immutable job input directory."""
        destination = Path(destination).resolve()
        if destination == self.sessions_root or self.sessions_root in destination.parents:
            raise ValueError("Analytics snapshot must be outside the library sessions folder.")
        with self.lock:
            if destination.is_symlink():
                raise ValueError("Analytics snapshot path cannot be a symlink.")
            if destination.exists():
                raise ValueError("Analytics snapshot already exists.")
            self._remember_default_review_sources(self.settings().get("default_folder"))
            disabled = self._disabled_analytics_hashes()
            destination.mkdir(parents=True, mode=0o700)
            try:
                # Scan all JSON files and select by parsed schema.  The
                # internal uploader currently prefixes session files, but
                # older libraries or a manually restored file may not.
                for source in sorted(self.sessions_root.glob("*.json")):
                    if source.is_symlink() or not source.is_file():
                        continue
                    try:
                        document = json.loads(source.read_text(encoding="utf-8"))
                    except (OSError, UnicodeError, ValueError, TypeError):
                        continue
                    if not self._analytics_eligible(document) or self._digest(source.read_bytes()) in disabled:
                        continue
                    target = destination / source.name
                    shutil.copyfile(source, target)
                    try:
                        os.chmod(target, 0o600)
                    except OSError:
                        pass
                self._write(destination / "reviewed-feedback.json", json.dumps(self.reviewed_feedback(), ensure_ascii=False, indent=2).encode("utf-8"))
                self.active_snapshots.add(destination)
            except Exception:
                shutil.rmtree(destination, ignore_errors=True)
                raise
            return destination

    def release_snapshot(self, destination):
        if destination is None:
            return
        with self.lock:
            self.active_snapshots.discard(Path(destination).resolve())
