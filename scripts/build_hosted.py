"""Build browser assets for the fictional demo or an explicitly selected snapshot."""
import argparse
from datetime import date, datetime
import hashlib
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "public"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from fbn.app.assets import public_assets
from fbn.dashboard.submissions import FOLDER, SNAPSHOT_FOLDER_LABEL, WINDOWS
from fbn.session_analysis.submission import validate_submission


def validate_restricted_snapshot(source, manifest, index, inventory):
    inventory = set(inventory) - {'manifest.json'}
    if set(manifest) != {'schema', 'exported_at', 'counts', 'audit', 'files'}:
        raise ValueError('Invalid restricted snapshot manifest.')
    timestamp = datetime.fromisoformat(manifest['exported_at'])
    if timestamp.tzinfo is None or manifest['audit'] != {'credential_scan': 'passed', 'source_consistency': 'passed'}:
        raise ValueError('Invalid restricted snapshot audit.')
    if set(manifest['files']) != inventory:
        raise ValueError('Restricted snapshot manifest does not match the inventory.')
    for name in inventory:
        raw = (source / name).read_bytes()
        if manifest['files'][name] != {'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)}:
            raise ValueError('Restricted snapshot content hash does not match.')
    data = json.loads((source / 'submissions.json').read_bytes())
    if (set(data) - {'date_windows'} != {'schema', 'available', 'folder', 'sessions', 'invalid_count'}
            or data['schema'] != 'fbn-dashboard-submissions-1' or data['available'] is not True
            or data['folder'] not in (FOLDER, SNAPSHOT_FOLDER_LABEL)
            or type(data['invalid_count']) is not int or data['invalid_count'] != 0
            or not isinstance(data['sessions'], list) or not data['sessions']):
        raise ValueError('Invalid restricted submissions payload.')
    names = [f'Session {position:03}.json' for position in range(1, len(data['sessions']) + 1)]
    if (manifest['counts'] != {'summaries': len(names)}
            or set(index) != {'schema', 'exported_at', 'files', 'documents', 'reviews'}
            or index['schema'] != 'fbn-readonly-snapshot-index-1' or index['exported_at'] != manifest['exported_at']
            or index['files'] != names or index['reviews'] != {}):
        raise ValueError('Invalid restricted summary index.')
    ids, dates = set(), {}
    for name, session in zip(names, data['sessions']):
        if set(session) != {'label', 'record'} or session['label'] != name.removesuffix('.json'):
            raise ValueError('Invalid restricted session label.')
        record = validate_submission(session['record'])
        identity = record['record_id']
        entry = index['documents'][name]
        if (identity in ids or set(entry) != {'path', 'sha256'}
                or json.loads((source / entry['path']).read_bytes()) != record):
            raise ValueError('Restricted summary does not match its indexed record.')
        ids.add(identity)
        if record['timing'].get('work_date'):
            dates[identity] = date.fromisoformat(record['timing']['work_date'])
    windows = data.get('date_windows')
    if not dates and 'date_windows' not in data:
        return
    if not dates or not isinstance(windows, dict) or set(windows) != {'as_of', 'dated_record_ids', 'windows'}:
        raise ValueError('Invalid restricted date windows.')
    end = date.fromisoformat(windows['as_of'])
    expected = {str(days): sorted(identity for identity, work_date in dates.items()
                                 if 0 <= (end - work_date).days < days) for days in WINDOWS}
    if windows['as_of'] != end.isoformat() or windows['dated_record_ids'] != sorted(dates) or windows['windows'] != expected:
        raise ValueError('Restricted date windows do not match the submissions.')


def snapshot_files(source):
    """Validate and select named files; never publish a directory wholesale."""
    source = source.resolve()
    manifest_path = source / 'manifest.json'
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise ValueError('Snapshot manifest must be an ordinary file inside export.')
    manifest = json.loads(manifest_path.read_bytes())
    restricted = manifest.get('schema') == 'fbn-restricted-snapshot-1'
    required = ['manifest.json', 'index.json'] + (['submissions.json'] if restricted else ['analytics.json', 'dashboard.json'])
    index = json.loads((source / "index.json").read_text())
    if not isinstance(index.get("files"), list) or len(set(index["files"])) != len(index["files"]):
        raise ValueError("Snapshot needs a unique summary selection")
    if set(index["documents"]) != set(index["files"]):
        raise ValueError("Snapshot document inventory does not match selection")
    for name in index["files"]:
        entry = index["documents"][name]
        digest, path = entry["sha256"], entry["path"]
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest) or path != f"summaries/{digest}.json":
            raise ValueError("Invalid snapshot summary path")
        if hashlib.sha256((source / path).read_bytes()).hexdigest() != digest:
            raise ValueError("Snapshot summary content hash does not match")
        required.append(path)
    files = []
    for name in dict.fromkeys(required):
        path = source / name
        if not path.is_file() or path.is_symlink() or not path.resolve().is_relative_to(source):
            raise ValueError("Snapshot files must be ordinary files inside export")
        json.loads(path.read_text())
        files.append((name, path))
    if restricted:
        validate_restricted_snapshot(source, manifest, index, required)
    return files


def build(snapshot=None, output=None):
    output = Path(output or OUTPUT).resolve()
    if snapshot and (Path(snapshot).resolve().is_relative_to(output) or output.is_relative_to(Path(snapshot).resolve())):
        raise ValueError("Build output cannot contain the snapshot source")
    if ROOT.is_relative_to(output):
        raise ValueError("Build output cannot contain the source repository")
    selected = snapshot_files(Path(snapshot)) if snapshot else []
    restricted = any(name == "submissions.json" for name, _ in selected)
    if output.exists():
        shutil.rmtree(output)
    for url, source in public_assets():
        target = output / url.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.suffix == ".html":
            text = source.read_text()
            adapter = "snapshot.js" if snapshot else "hosted.js"
            marker = ' data-restricted="true"' if restricted else ''
            text = text.replace("<head>", f'<head><script src="/{adapter}"{marker}></script>', 1)
            if not snapshot:
                text = text.replace("local personal evidence and a fictional community preview", "fictional task enrichment and a full conceptual community preview")
            target.write_text(text)
        else:
            shutil.copyfile(source, target)
    if snapshot:
        shutil.copyfile(ROOT / "web/shared/snapshot.js", output / "snapshot.js")
        (output / "hosted.js").unlink(missing_ok=True)
        for name, source in selected:
            target = output / "snapshot" / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
    print(f"Built {sum(p.is_file() for p in output.rglob('*'))} allowlisted browser/snapshot files")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, help="Explicit exported snapshot directory; default is fictional demo")
    parser.add_argument("--output", type=Path, help="Build output directory (default: ignored public/)")
    args = parser.parse_args()
    build(args.snapshot, args.output)
