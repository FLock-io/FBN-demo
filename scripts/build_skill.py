#!/usr/bin/env python3
"""Synchronize the portable runtime and build/check a reproducible skill archive."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/fbn-task-summary"
ARCHIVE = ROOT / "dist/fbn-task-summary.zip"
MODULES = (
    "__init__.py", "feedback.py", "capture/__init__.py", "capture/sources.py",
    "capture/conversation.py", "capture/instructions.py", "summaries/__init__.py", "summaries/task.py",
    "summaries/state.py", "summaries/cli.py", "summaries/batch.py",
)
LEGACY = {
    "sources": "capture.sources", "conversation": "capture.conversation",
    "feedback": "feedback", "task_summary": "summaries.task",
    "skill_state": "summaries.state", "task_summary_cli": "summaries.cli",
    "batch_summary": "summaries.batch",
}


def runtime_files():
    files = {"fbn/" + name: (ROOT / "fbn" / name).read_bytes() for name in MODULES}
    files["fbn_capture/__init__.py"] = b'"""Compatibility imports for earlier portable distributions."""\n'
    for name, target in LEGACY.items():
        text = ('"""Generated compatibility alias; edit fbn source and rebuild."""\n'
                'import importlib\nimport sys\n\n'
                '_module = importlib.import_module("fbn.' + target + '")\n'
                'sys.modules[__name__] = _module\n')
        if name in {"batch_summary", "task_summary_cli"}:
            text += '\nif __name__ == "__main__":\n    raise SystemExit(_module.main())\n'
        files["fbn_capture/" + name + ".py"] = text.encode()
    return files


def archive_files():
    """Allowlist source artifacts; repository tests, local records and builders stay out."""
    names = ["SKILL.md", "README.md", "bundle-manifest.json", "agents/openai.yaml",
             "scripts/fbn_summary.py", "scripts/fbn_batch_summary.py"]
    files = {name: (SKILL / name).read_bytes() for name in names}
    for folder, suffixes in (("references", {".md"}), ("examples", {".json", ".jsonl", ".csv"})):
        for path in sorted((SKILL / folder).rglob("*")):
            if path.is_file() and path.suffix in suffixes:
                files[path.relative_to(SKILL).as_posix()] = path.read_bytes()
    for name in runtime_files():
        files["scripts/" + name] = (SKILL / "scripts" / name).read_bytes()
    return {"fbn-task-summary/" + name: value for name, value in files.items()}


def archive_matches(path, files):
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            return (len(names) == len(set(names)) and set(names) == set(files)
                    and all(archive.read(name) == content for name, content in files.items()))
    except (OSError, zipfile.BadZipFile, KeyError, RuntimeError):
        return False


def build(check=False, archive_path=ARCHIVE):
    files = runtime_files()
    manifest = {"source": "fbn", "sha256": {
        name: hashlib.sha256(content).hexdigest() for name, content in sorted(files.items())}}
    files["../bundle-manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    changes = []
    for name, content in files.items():
        path = SKILL / "scripts" / name
        if not path.is_file() or path.read_bytes() != content:
            changes.append(name)
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
    for folder in ("fbn", "fbn_capture"):
        for path in (SKILL / "scripts" / folder).rglob("*.py"):
            name = path.relative_to(SKILL / "scripts").as_posix()
            if name not in files:
                changes.append("unexpected runtime: " + name)
                if not check:
                    path.unlink()
    if check and changes:
        return changes
    payload = archive_files()
    if check:
        if not archive_matches(archive_path, payload):
            changes.append("archive missing or stale")
    else:
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, content in sorted(payload.items()):
                info = zipfile.ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                archive.writestr(info, content)
    return changes


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check generated runtime, manifest and archive contents without writing.")
    parser.add_argument("--zip", type=Path, default=ARCHIVE, dest="archive", help="Archive to build/check (default: dist/fbn-task-summary.zip).")
    args = parser.parse_args(argv)
    changes = build(args.check, args.archive)
    print(json.dumps({"bundle_synced": not (args.check and changes), "changed": changes,
                      "archive": str(args.archive.relative_to(ROOT)) if args.archive.is_relative_to(ROOT) else str(args.archive)}))
    return 1 if args.check and changes else 0


if __name__ == "__main__":
    sys.exit(main())
