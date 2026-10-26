#!/usr/bin/env python3
"""Run the complete repository checks from any working directory."""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def main():
    commands = [
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        [sys.executable, "-m", "unittest", "discover", "-s", "session-analytics/tests", "-v"],
        ["node", "--test"] + [str(path.relative_to(ROOT)) for path in sorted((ROOT/"tests").rglob("*.test.cjs"))],
        [sys.executable, "scripts/build_skill.py", "--check"],
        [sys.executable, "scripts/check_repository_privacy.py"],
    ]
    commands.extend(["node", "--check", str(path.relative_to(ROOT))] for path in sorted((ROOT/"web").rglob("*.js")))
    for command in commands:
        print("Checking: " + " ".join(command), flush=True)
        result = subprocess.run(command, cwd=ROOT)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
