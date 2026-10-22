#!/usr/bin/env python3
"""Maintainer helper: sync canonical code and optionally create a portable ZIP."""
import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

MODULES = ("sources.py", "feedback.py", "conversation.py", "task_summary.py", "skill_state.py", "task_summary_cli.py", "batch_summary.py")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--zip", type=Path, dest="archive")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    source = root.parent/"collector"
    destination = root/"scripts/fbn_capture"
    if not source.is_dir():
        parser.error("Run this maintainer command in the FBN-demo checkout. The runtime helper needs no checkout.")
    changed = []
    checksums = {}
    for name in MODULES:
        data = (source/name).read_bytes()
        checksums[name] = hashlib.sha256(data).hexdigest()
        target = destination/name
        if not target.is_file() or target.read_bytes() != data:
            changed.append(name)
            if not args.check:
                destination.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
    init = destination/"__init__.py"
    init_text = '"""Generated from FBN-demo/collector; edit canonical modules, then rebuild."""\n'
    if not init.is_file() or init.read_text() != init_text:
        changed.append("__init__.py")
        if not args.check:
            init.write_text(init_text)
    manifest = {"source": "FBN-demo/collector", "sha256": checksums}
    manifest_path = root/"bundle-manifest.json"
    manifest_text = json.dumps(manifest, indent=2, sort_keys=True)+"\n"
    if not manifest_path.is_file() or manifest_path.read_text() != manifest_text:
        changed.append("bundle-manifest.json")
        if not args.check:
            manifest_path.write_text(manifest_text)
    if args.check and changed:
        print("Bundle is stale: "+", ".join(changed), file=sys.stderr)
        return 1
    if args.archive:
        args.archive.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(str(args.archive), "w", zipfile.ZIP_DEFLATED) as archive:
            allowed = [root/"SKILL.md", root/"README.md", manifest_path]
            for folder in ("agents", "scripts", "references", "examples", "tests"):
                allowed.extend(p for p in (root/folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc")
            for path in sorted(allowed):
                archive.write(str(path), str(Path("fbn-task-summary")/path.relative_to(root)))
    print(json.dumps({"bundle_synced": True, "changed": changed, "archive": str(args.archive) if args.archive else None}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
