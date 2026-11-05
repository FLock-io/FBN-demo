#!/usr/bin/env python3
"""Prepare a static-only Vercel build from an explicit local snapshot."""
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.build_hosted import build


def stage(snapshot, destination):
    root = (ROOT / 'data/local/hosted-snapshots').resolve()
    snapshot, destination = Path(snapshot).resolve(), Path(destination).resolve()
    if not snapshot.is_relative_to(root) or not destination.is_relative_to(root) or destination == root:
        raise ValueError('Snapshot and staging directory must be under data/local/hosted-snapshots.')
    if destination.exists() or destination.is_relative_to(snapshot) or snapshot.is_relative_to(destination):
        raise ValueError('Choose a new staging directory separate from the snapshot.')
    project = json.loads((ROOT / '.vercel/project.json').read_text())
    if not all(isinstance(project.get(key), str) and project[key] for key in ('projectId', 'orgId')):
        raise ValueError('A linked Vercel project is required.')
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temp = Path(tempfile.mkdtemp(prefix='.stage-', dir=destination.parent))
    try:
        vercel = temp / '.vercel'
        output = vercel / 'output'
        output.mkdir(parents=True)
        (vercel / 'project.json').write_text(json.dumps({key: project[key] for key in ('projectId', 'orgId')}))
        headers = {'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy':
                   "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"}
        config = {'version': 3, 'routes': [{'src': '/api(?:/.*)?', 'status': 404},
                                           {'src': '/(.*)', 'headers': headers, 'continue': True}]}
        (output / 'config.json').write_text(json.dumps(config))
        build(snapshot, output / 'static')
        temp.rename(destination)
    finally:
        if temp.exists():
            shutil.rmtree(temp)
    print('Static-only Vercel staging directory prepared; no server functions included.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    try:
        stage(args.snapshot, args.output)
    except (OSError, ValueError, KeyError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
