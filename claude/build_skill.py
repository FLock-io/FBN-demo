#!/usr/bin/env python3
"""Package the Claude chat/Cowork skill with canonical FBN validation code."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
NAME = "fbn-session-analysis-chat"
SKILL = ROOT / "claude" / NAME
# Generated archives stay in the ignored build folder; never commit them.
DEFAULT_ARCHIVE = ROOT / "output" / "build" / (NAME + ".zip")


def archive_files():
    # Reuse the maintained builder's runtime inventory; never copy runtime into source.
    spec = importlib.util.spec_from_file_location("canonical_skill_builder", ROOT / "scripts/build_skill.py")
    canonical = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(canonical)
    prefix = canonical.BUNDLE_NAME + "/"
    files = {name[len(prefix):]: data for name, data in canonical.archive_files().items()
             if name.startswith(prefix + "scripts/fbn/")}
    for path in sorted(SKILL.rglob("*")):
        if path.is_file() and path.suffix in {".py", ".md"} and "__pycache__" not in path.parts:
            files[path.relative_to(SKILL).as_posix()] = path.read_bytes()
    for name in ("base", "evidence", "assessment"):
        files["references/" + name + ".md"] = (ROOT / "fbn/session_analysis/analysis/prompts" / (name + ".md")).read_bytes()
    required = {"SKILL.md", "scripts/analyze.py", "references/workflow.md"}
    if not required <= files.keys():
        raise ValueError("Incomplete chat skill source")
    manifest = {"source": "claude/fbn-session-analysis-chat", "runtime_source": "fbn/session_analysis",
                "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())}}
    files["bundle-manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    return {NAME + "/" + name: data for name, data in files.items()}


def build(destination):
    files = archive_files()
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(files.items()):
            info = zipfile.ZipInfo(name, (2000, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    with zipfile.ZipFile(destination) as archive:
        if len(archive.namelist()) != len(files) or any(archive.read(name) != data for name, data in files.items()):
            raise ValueError("Archive verification failed")
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.check:
        with tempfile.TemporaryDirectory() as folder:
            build(Path(folder) / (NAME + ".zip"))
        print(json.dumps({"bundle_valid": True}))
    else:
        print(json.dumps({"bundle_valid": True, "archive": str(build(args.zip))}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
