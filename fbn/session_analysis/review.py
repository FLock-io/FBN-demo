"""Folder-backed session reviews, shared by standalone and companion interfaces."""
import hashlib
import json
import os
import secrets
import stat
import tempfile
import threading
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlsplit, parse_qs, unquote

from .output_policy import OutputPolicyError, atomic_write_json
from .submission import SCHEMA as SUBMISSION_SCHEMA, attach_feedback, validate_feedback, validate_submission

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FOLDER = ROOT / 'data/local/task-summary-2026-11-05'
PAGE = ROOT / 'web/task-summary/index.html'
LEGACY_SCHEMAS = ('fbn-session-summary-1', 'fbn-task-summary-1', 'fbn-task-summary-0')
FEEDBACK_FIELDS = ('will_use', 'happy_with_work', 'worked_score')
REVIEW_FILENAME = 'batch-review-result.json'
STALE_SUMMARY = 'The summary changed. Reload and review the current version.'


def _read_regular_file(path):
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0)
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError('The summary must be a regular file.')
        return stream.read()


class Batch:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        if not self.folder.is_dir():
            raise ValueError('Choose an existing folder.')
        self.output = self.folder / REVIEW_FILENAME
        self.files = {}
        self.restricted_files = set()
        for directory, _, filenames in os.walk(self.folder, followlinks=False):
            for filename in filenames:
                if not filename.endswith('.json') or filename == REVIEW_FILENAME:
                    continue
                path = Path(directory) / filename
                name = path.relative_to(self.folder).as_posix()
                try:
                    record = json.loads(self._read_source_path(path))
                    schema = record.get('schema') if isinstance(record, dict) else None
                    if schema == SUBMISSION_SCHEMA:
                        validate_submission(record)
                        self.restricted_files.add(name)
                    elif schema not in LEGACY_SCHEMAS:
                        continue
                    self.files[name] = path
                except (ValueError, OSError, RecursionError, OverflowError):
                    continue
        if not self.files:
            raise ValueError('No supported summary JSON files found in this folder or its subfolders.')
        self.files = dict(sorted(self.files.items()))
        self.read_reviews()  # Fail visibly rather than overwriting corrupt feedback.

    @staticmethod
    def _read_source_path(path):
        # Reject a summary or any ancestor replaced with a symlink since discovery.
        try:
            if path.resolve(strict=True) == path:
                return _read_regular_file(path)
        except (OSError, RuntimeError):
            pass
        raise ValueError('The summary is missing or changed. Reload the folder.')

    def read_source(self, name):
        return self._read_source_path(self.files[name])

    @staticmethod
    def _read_sidecar(folder):
        if folder.resolve(strict=True) != folder:
            raise ValueError('The review folder is missing or changed. Reload the folder.')
        try:
            data = json.loads(_read_regular_file(folder / REVIEW_FILENAME))
        except FileNotFoundError:
            return {'schema': 'fbn-batch-review-1', 'batch_folder': str(folder), 'reviews': {}}
        if not isinstance(data, dict) or data.get('schema') != 'fbn-batch-review-1' or not isinstance(data.get('reviews'), dict):
            raise ValueError('Existing review result has an unsupported format.')
        return data

    def read_reviews(self):
        sidecars = {}
        reviews = {}
        for name, path in self.files.items():
            if name in self.restricted_files:
                continue
            if path.parent not in sidecars:
                sidecars[path.parent] = self._read_sidecar(path.parent)
            saved = sidecars[path.parent]['reviews']
            if path.name in saved:
                reviews[name] = saved[path.name]
        result = {'schema': 'fbn-batch-review-1', 'batch_folder': str(self.folder), 'reviews': reviews}
        timestamps = [data['updated_at'] for data in sidecars.values() if isinstance(data.get('updated_at'), str)]
        if timestamps:
            result['updated_at'] = max(timestamps)
        return result

    def document(self, name):
        raw = self.read_source(name)
        record = json.loads(raw)
        if name in self.restricted_files:
            validate_submission(record)
        elif not isinstance(record, dict) or record.get('schema') not in LEGACY_SCHEMAS:
            raise ValueError('The summary is missing or changed. Reload the folder.')
        return record, hashlib.sha256(raw).hexdigest()

    def save(self, payload):
        name = payload['file']
        document, digest = self.document(name)
        if payload.get('source_sha256') != digest:
            raise ValueError(STALE_SUMMARY)
        if name in self.restricted_files:
            if any(field not in payload for field in FEEDBACK_FIELDS):
                raise ValueError('Send all three feedback fields. Unanswered fields can be blank.')
            answers = {field: payload[field] for field in FEEDBACK_FIELDS}
            feedback = validate_feedback(answers) if any(answer is not None for answer in answers.values()) else None
            current = document['human_feedback'] or {}
            if any(current.get(field) != answers[field] for field in FEEDBACK_FIELDS):
                revised = attach_feedback(document, feedback)

                def validate_revision(record):
                    validate_submission(record)
                    if record != document and record != revised:
                        raise ValueError(STALE_SUMMARY)

                try:
                    atomic_write_json(self.files[name], revised, validator=validate_revision)
                except OutputPolicyError as error:
                    if str(error) in {'output_destination_contract_mismatch', 'output_changed_during_publication'}:
                        raise ValueError(STALE_SUMMARY) from None
                    raise
                document, digest = self.document(name)
            return dict(document=document, sha256=digest)
        if type(payload.get('will_use')) is not bool:
            raise ValueError('Answer whether you will use the result.')
        if payload.get('happy_with_work') not in ('positive', 'neutral', 'negative'):
            raise ValueError('Select Positive, Neutral or Negative.')
        if type(payload.get('worked_score')) is not int or not 1 <= payload['worked_score'] <= 5:
            raise ValueError('Select a score from 1 to 5.')
        source = self.files[name]
        output = source.parent / REVIEW_FILENAME
        data = self._read_sidecar(source.parent)
        data['reviews'][source.name] = {k: payload[k] for k in FEEDBACK_FIELDS}
        data['reviews'][source.name].update(summary_id=document.get('summary_id'), revision=document.get('revision'), source_sha256=digest, reviewed_at=datetime.now(timezone.utc).isoformat())
        data['updated_at'] = datetime.now(timezone.utc).isoformat()
        fd, temp = tempfile.mkstemp(prefix='.' + REVIEW_FILENAME, suffix='.tmp', dir=source.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, output)
        finally:
            Path(temp).unlink(missing_ok=True)
        return self.read_reviews()


class ReviewService:
    def __init__(self, batch=None, *, default_folder=None):
        self.token = secrets.token_urlsafe(32)
        self.batches = {}
        self.default_folder = Path(default_folder) if default_folder is not None else (batch.folder if batch else DEFAULT_FOLDER)
        self.default_key = self.register(batch) if batch else None
        self.lock = threading.RLock()

    def register(self, batch):
        key = secrets.token_urlsafe(16)
        self.batches[key] = batch
        return key

    def metadata(self, key):
        batch = self.batches[key]
        restricted_files = [name for name in batch.files if name in batch.restricted_files]
        return dict(batch_id=key, folder=str(batch.folder), output=str(batch.output),
                    files=list(batch.files), result=batch.read_reviews(), restricted_files=restricted_files,
                    restricted_feedback={name: batch.document(name)[0]['human_feedback'] for name in restricted_files})

    def get(self, path):
        with self.lock:
            uri = urlsplit(path)
            if uri.path == '/api/config':
                result = dict(token=self.token, default_folder=str(self.default_folder))
                if not self.default_folder.is_symlink() and self.default_folder.is_dir():
                    result['preferred_folder'] = str(self.default_folder)
                return result
            key = parse_qs(uri.query).get('batch_id', [None])[0]
            if key is None:
                if self.default_key is None:
                    self.default_key = self.register(Batch(self.default_folder))
                key = self.default_key
            if uri.path == '/api/batch':
                return self.metadata(key)
            if uri.path.startswith('/api/document/'):
                document, digest = self.batches[key].document(unquote(uri.path[len('/api/document/'):]))
                return dict(document=document, sha256=digest)
            raise ValueError('Unknown review route.')

    def post(self, path, payload):
        with self.lock:
            if path == '/api/open-folder':
                return self.metadata(self.register(Batch(Path(payload['folder']).expanduser())))
            if path == '/api/folders':
                folder = Path(payload.get('folder') or self.default_folder).expanduser().resolve()
                if not folder.is_dir():
                    raise ValueError('Choose an existing folder.')
                return dict(folder=str(folder), parent=str(folder.parent), directories=sorted(
                    p.name for p in folder.iterdir() if p.is_dir() and not p.name.startswith('.')))
            if path == '/api/review':
                return self.batches[payload['batch_id']].save(payload)
            raise ValueError('Unknown review route.')
