#!/usr/bin/env python3
"""Build the portable session-analysis skill directly from maintained source."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "fbn/session_analysis/skill"
ARCHIVE = ROOT / "output/build/fbn-session-analysis.zip"
BUNDLE_NAME = "fbn-session-analysis"
HOST_RESOURCES = (
    ".codex/extensions/fbn-session-analysis.ts",
    ".codex/hooks.json",
    ".codex/README.md",
    ".dsh/extensions/fbn-session-analysis.ts",
    "scripts/harness/python-mcp.ts",
    "integrations/codex/smoke.py",
    "integrations/codex/probe_metadata.py",
    "integrations/codex/review_hooks.py",
)


def archive_files():
    """Assemble one canonical skill with maintained runtime and capture launchers."""
    files = {}
    packages = ("session_analysis", "shared")
    for package in packages:
        for path in sorted((ROOT / "fbn" / package).rglob("*.py")):
            if "skill" not in path.relative_to(ROOT / "fbn").parts and "__pycache__" not in path.parts:
                files["scripts/fbn/" + path.relative_to(ROOT / "fbn").as_posix()] = path.read_bytes()
    for name in ("__init__.py", "__main__.py"):
        files["scripts/fbn/" + name] = (ROOT / "fbn" / name).read_bytes()
    for path in sorted((ROOT / "fbn/session_analysis").rglob("*.md")):
        if "skill" not in path.relative_to(ROOT / "fbn/session_analysis").parts:
            files["scripts/fbn/" + path.relative_to(ROOT / "fbn").as_posix()] = path.read_bytes()
    config = SKILL / "models.json"
    if config.exists():
        files["scripts/fbn/session_analysis/skill/models.json"] = config.read_bytes()
    for path in sorted(SKILL.rglob("*")):
        if path.is_file() and path.suffix in {".md", ".py", ".json", ".jsonl", ".csv", ".yaml"} and "__pycache__" not in path.parts:
            files[path.relative_to(SKILL).as_posix()] = path.read_bytes()
    # Preserve native resource paths so their relative runtime discovery works
    # from an extracted bundle, without a second maintained implementation.
    for name in HOST_RESOURCES:
        files[name] = (ROOT / name).read_bytes()
    # Ship the host alias as a template, retaining one canonical SKILL.md.
    files["references/antigravity.md"] = (
        ROOT / "integrations/antigravity/skills/fbn-session-analysis-antigravity/SKILL.md"
    ).read_bytes()
    manifest = {"source": "fbn/session_analysis", "sha256": {
        name: hashlib.sha256(content).hexdigest() for name, content in sorted(files.items())}}
    files["bundle-manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    return {BUNDLE_NAME + "/" + name: value for name, value in files.items()}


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
            path = Path(folder) / (BUNDLE_NAME + ".zip")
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
