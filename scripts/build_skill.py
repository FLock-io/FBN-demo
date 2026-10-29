#!/usr/bin/env python3
"""Build a portable summary skill directly from maintained source."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "fbn/task_summary/skill"
ARCHIVE = ROOT / "output/build/fbn-task-summary.zip"
MODULES = (
    "__init__.py", "shared/__init__.py", "shared/feedback.py",
    "task_summary/__init__.py", "task_summary/capture/__init__.py",
    "task_summary/capture/sources.py", "task_summary/capture/conversation.py",
    "task_summary/capture/instructions.py", "task_summary/task.py",
    "task_summary/state.py", "task_summary/cli.py", "task_summary/batch.py",
)


def archive_files():
    """Assemble only instructions, examples, launchers and summary dependencies."""
    files = {"scripts/fbn/" + name: (ROOT / "fbn" / name).read_bytes() for name in MODULES}
    manifest = {"source": "fbn/task_summary", "sha256": {
        name: hashlib.sha256(content).hexdigest() for name, content in sorted(files.items())}}
    files["bundle-manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    for name in ("SKILL.md", "README.md", "agents/openai.yaml", "scripts/fbn_summary.py", "scripts/fbn_batch_summary.py"):
        files[name] = (SKILL / name).read_bytes()
    for folder, suffixes in (("references", {".md"}), ("examples", {".json", ".jsonl", ".csv"})):
        for path in sorted((SKILL / folder).rglob("*")):
            if path.is_file() and path.suffix in suffixes:
                files[path.relative_to(SKILL).as_posix()] = path.read_bytes()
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
    """Check a temporary build or write a reproducible, ignored release archive."""
    payload = archive_files()
    if check:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fbn-task-summary.zip"
            build(archive_path=path)
            return [] if archive_matches(path, payload) else ["archive content mismatch"]
    archive_path = Path(archive_path)
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in sorted(payload.items()):
            info = zipfile.ZipInfo(name, date_time=(2000, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, content)
    return []


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Build and verify in a temporary directory without changing source or local data.")
    parser.add_argument("--zip", type=Path, default=ARCHIVE, dest="archive")
    args = parser.parse_args(argv)
    changes = build(args.check, args.archive)
    print(json.dumps({"bundle_valid": not changes, "changed": changes,
                      "archive": None if args.check else str(args.archive)}))
    return 1 if changes else 0


if __name__ == "__main__":
    sys.exit(main())
