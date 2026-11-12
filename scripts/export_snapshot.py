#!/usr/bin/env python3
"""Export selected FBN evidence to ignored, frozen local snapshot storage."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from fbn.session_analysis.library import SessionLibrary, read_settings
from fbn.session_analysis.service import SessionAnalyticsService
from fbn.dashboard.captured_tasks import Engine
from fbn.dashboard.projection import dashboard_data
from fbn.dashboard.submissions import SNAPSHOT_FOLDER_LABEL, dashboard_submissions

REPLACEMENT = '[Signed URL removed from shared copy]'
PATTERNS = (
    ('private_key', r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----'),
    ('aws_key', r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b'),
    ('provider_key', r'\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{32,}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|xox[baprs]-[A-Za-z0-9-]{20,})'),
    ('signed_url', r'(?:X-Amz-Signature|X-Goog-Signature|[?&]sig=)'),
)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def read(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError('A required source is missing or unsafe.')
    return path.read_bytes()


def scan(raw, label):
    findings = [name for name, pattern in PATTERNS if re.search(pattern, raw.decode(), re.I if name == 'signed_url' else 0)]
    if findings:
        raise ValueError('Sharing blocked: credential-like material in %s (%s); no content logged.' % (label, ', '.join(findings)))


def pointer_parts(pointer):
    if isinstance(pointer, list):
        return pointer
    if not isinstance(pointer, str) or not pointer.startswith('/'):
        raise ValueError('Redaction requires an exact JSON pointer.')
    return [part.replace('~1', '/').replace('~0', '~') for part in pointer[1:].split('/')]


def signed_url(value, provider):
    try:
        url = urlsplit(value)
        query = parse_qs(url.query)
        if url.scheme != 'https' or not url.hostname:
            return False
        if provider == 's3':
            return bool(re.search(r'(?:^|\.)s3(?:[.-][a-z0-9-]+)?\.amazonaws\.com$', url.hostname) and query.get('X-Amz-Credential') and query.get('X-Amz-Signature'))
        if provider == 'azure':
            return bool(url.hostname.endswith(('.blob.core.windows.net', '.dfs.core.windows.net', '.oaiusercontent.com')) and query.get('sig') and query.get('sv') and query.get('se'))
    except (ValueError, TypeError, AttributeError):
        pass
    return False


def transform(raw, filename, rules):
    relevant = [rule for rule in rules if rule.get('filename') == filename]
    if not relevant:
        return raw, []
    if len(relevant) != 1:
        raise ValueError('Use one pinned redaction rule per source.')
    rule = relevant[0]
    if digest(raw) != rule.get('source_sha256') or rule.get('replacement') != REPLACEMENT:
        raise ValueError('Authorized redaction source hash or replacement does not match.')
    pointers = rule.get('pointers', [rule['pointer']] if 'pointer' in rule else [])
    if not pointers:
        raise ValueError('Authorized redaction pointers are missing.')
    document = json.loads(raw)
    seen, changes = set(), []
    for pointer in pointers:
        parts = pointer_parts(pointer)
        parent = document
        try:
            for part in parts[:-1]:
                parent = parent[int(part)] if isinstance(parent, list) else parent[part]
            key = int(parts[-1]) if isinstance(parent, list) else parts[-1]
            value = parent[key]
            if not isinstance(value, str):
                raise ValueError('Authorized redaction field is not text.')
            if rule.get('provider') == 's3':
                matches = [value] if signed_url(value, 's3') else []
                replacement = REPLACEMENT
            else:
                matches = [match.group() for match in re.finditer(r'https?://[^\s<>"\\]+', value)
                           if signed_url(match.group(), rule.get('provider'))]
                replacement = re.sub(r'https?://[^\s<>"\\]+',
                    lambda match: REPLACEMENT if signed_url(match.group(), rule.get('provider')) else match.group(), value)
            expected = rule.get('pointer_occurrences', {}).get(pointer, 1) if isinstance(pointer, str) else 1
            if not matches or len(matches) != expected:
                raise ValueError('Authorized redaction field signed URL count does not match.')
            seen.update(matches)
            parent[key] = replacement
        except (KeyError, IndexError, TypeError) as error:
            raise ValueError('Authorized redaction field is missing or has changed.') from error
        changes.append({'pointer': parts, 'replacement': REPLACEMENT, 'occurrences': len(matches)})
    occurrences = sum(item['occurrences'] for item in changes)
    if occurrences != rule.get('expected_occurrences', occurrences):
        raise ValueError('Authorized redaction occurrence count does not match.')
    if len(seen) != rule.get('expected_unique_urls', len(seen)):
        raise ValueError('Authorized unique signed URL count does not match.')
    return encode(document), [{'filename': filename, 'provider': rule['provider'], 'fields': changes,
                               'occurrences': occurrences, 'unique_urls': len(seen)}]


def signature(local, library):
    # Only selected source bytes and the exact metadata/results consulted by latest().
    listing = library.list()
    paths = {library.sessions_root / item['id'] for item in listing['session_summary_files']}
    paths.update((library.index_path, library.settings_path, library.availability_path,
                  library.review_sources_path, library.user_reviews_path, library.analytics_state_path))
    pointer = local / 'session-analytics/.latest-run.json'
    paths.add(pointer)
    output = local / 'session-analytics/ui-run'
    if pointer.exists():
        value = json.loads(read(pointer)).get('output_dir')
        if not isinstance(value, str):
            raise ValueError('Invalid saved analysis pointer.')
        output = Path(value).resolve()
        if not output.is_relative_to(local) or output.is_symlink():
            raise ValueError('Unsafe saved analysis pointer.')
    manifest_path = output / 'run-manifest.json'
    paths.update((manifest_path, output / 'reviewed-feedback.json'))
    if manifest_path.exists():
        manifest = json.loads(read(manifest_path))
        for item in manifest.get('entries', []):
            if item.get('status') == 'complete':
                name = item.get('output_file')
                if not isinstance(name, str) or Path(name).name != name:
                    raise ValueError('Unsafe saved analysis filename.')
                paths.add(output / name)
    registry = library._review_sources()
    default = library.settings().get('default_folder')
    for item in listing['session_summary_files']:
        candidates = list(registry.get(item['sha256'], []))
        if default and item.get('original_name'):
            candidates.append({'folder': default, 'filename': item['original_name']})
        candidates.append({'folder': str(library.sessions_root), 'filename': item['id']})
        for candidate in candidates:
            if isinstance(candidate, dict) and isinstance(candidate.get('folder'), str):
                base = Path(candidate['folder'])
                paths.add(base / 'batch-review-result.json')
                name = candidate.get('filename')
                if isinstance(name, str) and Path(name).name == name:
                    paths.add(base / name)
    return {str(path): digest(read(path)) for path in sorted(paths) if path.exists()}


def captured_projection(local, start=None, end=None):
    source = local / 'fbn.sqlite3'
    if source.is_symlink() or not source.is_file():
        raise ValueError('Captured-task database is missing or unsafe.')
    with tempfile.TemporaryDirectory(prefix='fbn-snapshot-db-') as folder:
        target = Path(folder)
        with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as original:
            with sqlite3.connect(target / 'fbn.sqlite3') as backup:
                original.backup(backup)
        backup_hash = digest(read(target / 'fbn.sqlite3'))
        engine = Engine(target, codex_home=target / 'no-codex', helper='/no-helper')
        projection = dashboard_data(engine.dataset(mode='actual', start=start, end=end))
        projection['_snapshot_database_sha256'] = backup_hash
        return projection


def export_snapshot(destination, *, root=ROOT, local_root=None, redaction_config=None, exported_at=None, start=None, end=None):
    root = Path(root).resolve()
    local = Path(local_root or root / 'data/local').resolve()
    destination = Path(destination).resolve()
    if destination.exists() or not destination.is_relative_to(local / 'hosted-snapshots'):
        raise ValueError('Use a new destination under the selected workspace data/local/hosted-snapshots.')
    if (local / 'task-summary-library').is_symlink():
        raise ValueError('Library cannot be a symlink.')
    library = SessionLibrary(root=root, library_root=local / 'task-summary-library')
    before = signature(local, library)
    listing = library.list()
    selected = listing['session_summary_files']
    if not selected:
        raise ValueError('No selected finalized summaries are available.')
    feedback = library.reviewed_feedback()
    latest = SessionAnalyticsService(root=root, local_root=local, library=library).latest()
    if not latest.get('available'):
        raise ValueError('Latest saved analytics is unavailable or invalid.')
    dashboard = captured_projection(local, start, end)
    captured_source_hash = dashboard.pop('_snapshot_database_sha256')
    config = json.loads(read(redaction_config)) if redaction_config else {'rules': []}
    rules = config.get('rules', [config] if 'filename' in config else [])
    if not isinstance(rules, list) or not all(isinstance(rule, dict) for rule in rules):
        raise ValueError('Invalid redaction rules.')
    timestamp = exported_at or datetime.now(timezone.utc).isoformat()
    reviews = {item['input_file']: item for item in feedback['reviews']}
    documents, sources, audits, payloads = {}, [], [], {}
    for record in selected:
        filename = record['id']
        if Path(filename).name != filename:
            raise ValueError('Unsafe summary filename.')
        raw = read(library.sessions_root / filename)
        document = json.loads(raw)
        if digest(raw) != record['sha256'] or (document.get('summary_id'), document.get('revision')) != (record['summary_id'], record['revision']):
            raise ValueError('Summary changed during export.')
        review = reviews.get(filename)
        if review and (review.get('summary_id'), review.get('revision'), review.get('source_sha256')) != (record['summary_id'], record['revision'], record['sha256']):
            raise ValueError('Review identity does not match its source.')
        shared, changes = transform(raw, filename, rules)
        scan(shared, 'summary ' + filename)
        shared_hash = digest(shared)
        path = 'summaries/' + shared_hash + '.json'
        payloads[path] = shared
        documents[filename] = {'path': path, 'sha256': shared_hash, 'source_sha256': record['sha256']}
        sources.append({'filename': filename, 'summary_id': record['summary_id'], 'revision': record['revision'],
                        'source_sha256': record['sha256'], 'shared_sha256': shared_hash, 'bytes': len(shared)})
        audits.extend(changes)
    if len(audits) != len(rules):
        raise ValueError('Every approved redaction must match exactly one selected source.')
    files = [item['filename'] for item in sources]
    index = {'schema': 'fbn-readonly-snapshot-index-1', 'exported_at': timestamp, 'files': files, 'documents': documents,
             'reviews': {name: reviews[name] for name in files if name in reviews}}
    payloads.update({'index.json': encode(index), 'analytics.json': encode(latest), 'dashboard.json': encode(dashboard)})
    for name, raw in payloads.items():
        scan(raw, name)
    if before != signature(local, library):
        raise ValueError('Sources changed during export; no snapshot saved.')
    try:
        revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        revision = None
    counts = {'summaries': len(files), 'selected_summaries': len(files), 'library_summaries': listing['summary_count'],
              'matched_reviews': len(index['reviews']), 'analyzed_sessions': len(latest['sessions']),
              'captured_tasks': len(dashboard['tasks']), 'redacted_fields': sum(len(item['fields']) for item in audits),
              'redacted_url_occurrences': sum(item['occurrences'] for item in audits)}
    manifest = {'schema': 'fbn-readonly-snapshot-1', 'exported_at': timestamp, 'counts': counts,
                'repository_revision': revision, 'sources': sources, 'redactions': audits,
                'captured_source_snapshot_sha256': captured_source_hash, 'exporter_sha256': digest(read(Path(__file__))),
                'analytics_run': latest.get('run'), 'analytics_stale': latest.get('stale'), 'dashboard_window': dashboard.get('window'),
                'files': {name: {'sha256': digest(raw), 'bytes': len(raw)} for name, raw in sorted(payloads.items())},
                'audit': {'categories': ['selected full summaries and tool evidence', 'matched human reviews',
                                         'validated saved session analytics', 'captured-task dashboard projection'],
                          'excluded': ['raw logs', 'databases', 'authentication files', 'unrelated local files'],
                          'credential_scan': 'passed', 'source_consistency': 'passed'}}
    payloads['manifest.json'] = encode(manifest)
    publish(destination, payloads)
    return manifest


def export_restricted_snapshot(destination, *, local_root=None):
    """Export only the validated restricted submissions used by the dashboard."""
    local = Path(local_root or ROOT / 'data/local').resolve()
    destination = Path(destination).resolve()
    if destination.exists() or not destination.is_relative_to(local / 'hosted-snapshots'):
        raise ValueError('Use a new destination under the selected workspace data/local/hosted-snapshots.')
    library_root = local / 'task-summary-library'
    summary_folder = read_settings(library_root)['default_folder']
    data = dashboard_submissions(local, summary_folder=summary_folder)
    if not data['available'] or not data['sessions'] or data['invalid_count']:
        raise ValueError('Restricted submissions are unavailable, empty or invalid.')
    timestamp = datetime.now(timezone.utc).isoformat()
    payloads, documents = {}, {}
    for position, session in enumerate(data['sessions'], 1):
        name = f'Session {position:03}.json'
        raw = encode(session['record'])
        checksum = digest(raw)
        path = f'summaries/{checksum}.json'
        payloads[path] = raw
        documents[name] = {'path': path, 'sha256': checksum}
    index = {'schema': 'fbn-readonly-snapshot-index-1', 'exported_at': timestamp,
             'files': list(documents), 'documents': documents, 'reviews': {}}
    projected = {**data,
                 'folder': SNAPSHOT_FOLDER_LABEL if summary_folder else data['folder'],
                 'sessions': [{**session, 'label': name.removesuffix('.json')}
                              for session, name in zip(data['sessions'], documents)]}
    payloads.update({'index.json': encode(index), 'submissions.json': encode(projected)})
    for name, raw in payloads.items():
        scan(raw, name)
    if (data != dashboard_submissions(local, summary_folder=summary_folder)
            or summary_folder != read_settings(library_root)['default_folder']):
        raise ValueError('Restricted submissions changed during export; no snapshot saved.')
    manifest = {'schema': 'fbn-restricted-snapshot-1', 'exported_at': timestamp,
                'counts': {'summaries': len(documents)},
                'audit': {'credential_scan': 'passed', 'source_consistency': 'passed'},
                'files': {name: {'sha256': digest(raw), 'bytes': len(raw)} for name, raw in sorted(payloads.items())}}
    payloads['manifest.json'] = encode(manifest)
    publish(destination, payloads)
    return manifest


def publish(destination, payloads):
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    stage = Path(tempfile.mkdtemp(prefix='.snapshot-', dir=destination.parent))
    try:
        for name, raw in payloads.items():
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            target.write_bytes(raw)
            target.chmod(0o600)
        os.rename(stage, destination)
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True)
    parser.add_argument('--restricted-submissions', action='store_true')
    parser.add_argument('--local-root', type=Path)
    parser.add_argument('--redaction-config', type=Path)
    parser.add_argument('--exported-at')
    parser.add_argument('--start')
    parser.add_argument('--end')
    args = parser.parse_args()
    try:
        if args.restricted_submissions:
            if any((args.redaction_config, args.exported_at, args.start, args.end)):
                parser.error('Legacy export options cannot be combined with --restricted-submissions.')
            result = export_restricted_snapshot(args.output, local_root=args.local_root)
        else:
            result = export_snapshot(args.output, local_root=args.local_root, redaction_config=args.redaction_config,
                                     exported_at=args.exported_at, start=args.start, end=args.end)
    except (ValueError, OSError, sqlite3.Error) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps({key: result[key] for key in ('exported_at', 'counts', 'audit')}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
