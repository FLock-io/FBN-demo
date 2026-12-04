#!/usr/bin/env python3
"""Run the complete repository checks from any working directory."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    commands = [
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        ["node", "--test"] + [str(path.relative_to(ROOT)) for path in sorted((ROOT/"tests").rglob("*.test.cjs"))],
        [sys.executable, "scripts/build_skill.py", "--check"],
        [sys.executable, "claude/build_skill.py", "--check"],
        [sys.executable, "scripts/check_repository_privacy.py"],
    ]
    commands.extend(["node", "--check", str(path.relative_to(ROOT))] for path in sorted((ROOT/"web").rglob("*.js")))
    native_roots = (ROOT / ".codex" / "extensions", ROOT / ".opencode" / "extensions",
                    ROOT / ".dsh" / "extensions", ROOT / "scripts" / "harness", ROOT / "integrations")
    commands.extend(["node", "--experimental-strip-types", "--check", str(path.relative_to(ROOT))]
                    for native_root in native_roots for path in sorted(native_root.rglob("*"))
                    if path.is_file() and path.suffix in {".js", ".mjs", ".ts"})
    for command in commands:
        print("Checking: " + " ".join(command), flush=True)
        result = subprocess.run(command, cwd=ROOT)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
