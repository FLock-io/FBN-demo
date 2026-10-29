"""Folder-backed session reviews, shared by standalone and companion interfaces."""
import hashlib
import json
import os
import secrets
import threading
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlsplit, parse_qs, unquote

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_FOLDER = ROOT / 'data/local/batch-summary-sample-test-v3-20261026'
PAGE = ROOT / 'web/task-summary/index.html'

class Batch:
    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.output = self.folder / 'batch-review-result.json'
        self.files = {}
        for path in sorted(self.folder.glob('*.json')):
            if path.is_symlink() or path == self.output:
                continue
            try:
                record = json.loads(path.read_text())
                if isinstance(record, dict) and record.get('schema') in ('fbn-session-summary-1', 'fbn-task-summary-1', 'fbn-task-summary-0'):
                    self.files[path.name] = path
            except (ValueError, OSError):
                continue
        if not self.files:
            raise ValueError('No supported summary JSON files found in this folder.')
        self.read_reviews()  # Fail visibly rather than overwriting corrupt feedback.

    def read_reviews(self):
        if self.output.exists():
            data = json.loads(self.output.read_text())
            if data.get('schema') != 'fbn-batch-review-1' or not isinstance(data.get('reviews'), dict):
                raise ValueError('Existing review result has an unsupported format.')
            return data
        return {'schema': 'fbn-batch-review-1', 'batch_folder': str(self.folder), 'reviews': {}}

    def document(self, name):
        raw = self.files[name].read_bytes()
        return json.loads(raw), hashlib.sha256(raw).hexdigest()

    def save(self, payload):
        name = payload['file']
        document, digest = self.document(name)
        if payload.get('source_sha256') != digest:
            raise ValueError('The summary changed. Reload and review the current version.')
        if type(payload.get('will_use')) is not bool:
            raise ValueError('Answer whether you will use the result.')
        if payload.get('happy_with_work') not in ('positive', 'neutral', 'negative'):
            raise ValueError('Select Positive, Neutral or Negative.')
        if type(payload.get('worked_score')) is not int or not 1 <= payload['worked_score'] <= 5:
            raise ValueError('Select a score from 1 to 5.')
        data = self.read_reviews()
        data['reviews'][name] = {k: payload[k] for k in ('will_use', 'happy_with_work', 'worked_score')}
        data['reviews'][name].update(summary_id=document.get('summary_id'), revision=document.get('revision'), source_sha256=digest, reviewed_at=datetime.now(timezone.utc).isoformat())
        data['updated_at'] = datetime.now(timezone.utc).isoformat()
        temp = self.output.with_suffix('.json.tmp')
        try:
            with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), 'w') as stream:
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temp, self.output)
        finally:
            temp.unlink(missing_ok=True)
        return data


class ReviewService:
    def __init__(self, batch=None):
        self.token = secrets.token_urlsafe(32)
        self.batches = {}
        self.default_key = self.register(batch) if batch else None
        self.lock = threading.RLock()

    def register(self, batch):
        key = secrets.token_urlsafe(16)
        self.batches[key] = batch
        return key

    def metadata(self, key):
        batch = self.batches[key]
        return dict(batch_id=key, folder=str(batch.folder), output=str(batch.output),
                    files=list(batch.files), result=batch.read_reviews())

    def get(self, path):
        with self.lock:
            uri = urlsplit(path)
            if uri.path == '/api/config':
                return dict(token=self.token, default_folder=str(DEFAULT_FOLDER))
            key = parse_qs(uri.query).get('batch_id', [None])[0]
            if key is None:
                if self.default_key is None:
                    self.default_key = self.register(Batch(DEFAULT_FOLDER))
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
                folder = Path(payload.get('folder') or str(DEFAULT_FOLDER)).expanduser().resolve()
                if not folder.is_dir():
                    raise ValueError('Choose an existing folder.')
                return dict(folder=str(folder), parent=str(folder.parent), directories=sorted(
                    p.name for p in folder.iterdir() if p.is_dir() and not p.name.startswith('.')))
            if path == '/api/review':
                return self.batches[payload['batch_id']].save(payload)
            raise ValueError('Unknown review route.')
