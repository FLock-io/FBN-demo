#!/usr/bin/env python3
"""Check tracked working files and ZIP members without printing matched values."""
import argparse
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import zipfile
from io import BytesIO


PATTERNS = {
    "personal home path": re.compile(r"(?:/(?:Users|home)/[^\s/`\"<>]+|[A-Za-z]:\\Users\\[^\s\\]+)"),
    "email address": re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"),
    "private hosting identifier": re.compile(r"\b(?:team|prj|dpl)_[A-Za-z0-9]{12,}\b"),
    "opaque conversation identifier": re.compile(r"\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\b", re.I),
    "credential format": re.compile(
        r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----"
        r"|\bgh[pousr]_[A-Za-z0-9]{20,}\b|\bgithub_pat_[A-Za-z0-9_]{20,}\b"
        r"|\bsk-[A-Za-z0-9_-]{20,}\b|\bAKIA[A-Z0-9]{16}\b"
        r"|\bflk_[A-Za-z0-9_-]{43}(?![A-Za-z0-9_-])"
        r"|https?://[^\s<>\"]+[?&](?:token|api_key|access_token|signature)=[^\s&<>\"]+",
        re.I),
}
PRIVATE_PARTS = {".codex", ".agents", ".aws", ".vercel"}
PUBLIC_RESOURCES = {".codex/extensions/fbn-session-analysis.ts", ".codex/hooks.json", ".codex/README.md",
                    ".agents/plugins/marketplace.json"}


def findings(name, data, depth=0):
    """Return locations and categories only; never echo a sensitive value."""
    issues = []
    parts = PurePosixPath(name).parts
    if any((p in PRIVATE_PARTS and not ("/".join(parts[index:]) in PUBLIC_RESOURCES))
           or p.startswith(".env") for index, p in enumerate(parts)):
        issues.append((name, "private configuration file"))
    if any("/".join(parts[i:i+2]) in {"data/local", "output/local"} for i in range(len(parts)-1)):
        issues.append((name, "private local state"))
    if zipfile.is_zipfile(BytesIO(data)):
        if depth >= 3:
            return issues + [(name, "archive nesting exceeds inspection limit")]
        try:
            with zipfile.ZipFile(BytesIO(data)) as archive:
                for member in archive.infolist():
                    if member.is_dir():
                        continue
                    if member.file_size > 10_000_000:
                        issues.append((name + "!" + member.filename, "archive member too large to inspect"))
                        continue
                    issues.extend(findings(name + "!" + member.filename, archive.read(member), depth+1))
        except (RuntimeError, zipfile.BadZipFile):
            issues.append((name, "unreadable archive"))
        return issues
    try:
        content = data.decode("utf-8")
    except UnicodeDecodeError:
        return issues + [(name, "binary file requires manual privacy review")]
    for number, line in enumerate(content.splitlines(), 1):
        for label, pattern in PATTERNS.items():
            if pattern.search(line):
                issues.append((name + ":" + str(number), label))
    return issues


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    names = set(subprocess.check_output(["git", "ls-files", "-z"], cwd=args.root).decode().split("\0"))
    source_paths = ["fbn", "web", "tests", "scripts", "api", ".github", "docs/history", "docs/examples", "docs/proposals",
                    "integrations", ".codex/extensions", ".codex/hooks.json", ".codex/README.md",
                    ".dsh/extensions", ".dsh/skills", ".pi/extensions", ".opencode/skills", "claude",
                    ".claude-plugin", ".codex-plugin", ".agents/plugins/marketplace.json", "package.json",
                    "README.md", "AGENTS.md", "docs/architecture.md", "docs/usage.md", "docs/development.md"]
    names.update(subprocess.check_output(["git", "ls-files", "--others", "--exclude-standard", "-z", "--"] + source_paths,
                                        cwd=args.root).decode().split("\0"))
    for filename in ("fbn-session-analysis.zip", "fbn-task-summary.zip"):
        bundle = args.root / "output/build" / filename
        if bundle.is_file():
            names.add(bundle.relative_to(args.root).as_posix())
    issues, checked = [], 0
    for name in sorted(filter(None, names)):
        path = args.root / name
        if not path.exists():  # A tracked file removed by the pending cleanup.
            continue
        issues.extend(findings(name, path.read_bytes()))
        checked += 1
    for location, label in issues:
        print(location + ": " + label)
    print("Checked %s maintained working files, including archive contents; %s findings." % (checked, len(issues)))
    return 1 if issues else 0


if __name__ == "__main__":
    sys.exit(main())
