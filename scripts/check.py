#!/usr/bin/env python3
"""Run the complete repository checks from any working directory."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def isolated_environment(folder):
    """Checks never use the person's own upload settings or key, nor the real service."""
    (Path(folder) / "upload.json").write_text(json.dumps({"version": 1, "mode": "never", "base_url": None}))
    environment = {key: value for key, value in os.environ.items() if key != "FBN_API_KEY"}
    # A closed loopback port replaces the built-in service address for every check.
    environment.update({"FBN_CONFIG_DIR": str(folder), "FBN_TEST_UPLOAD_ISOLATED": "1",
                        "FBN_BASE_URL": "http://127.0.0.1:9"})
    return environment


def main():
    with tempfile.TemporaryDirectory(prefix="fbn-check-config-") as folder:
        return run_checks(isolated_environment(folder))


def run_checks(environment):
    commands = [
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        ["node", "--test"] + [str(path.relative_to(ROOT)) for path in sorted((ROOT/"tests").rglob("*.test.cjs"))],
        [sys.executable, "scripts/build_skill.py", "--check"],
        [sys.executable, "claude/build_skill.py", "--check"],
        [sys.executable, "scripts/check_repository_privacy.py"],
    ]
    commands.extend(["node", "--check", str(path.relative_to(ROOT))] for path in sorted((ROOT/"web").rglob("*.js")))
    native_roots = (ROOT / ".codex" / "extensions", ROOT / ".dsh" / "extensions",
                    ROOT / "scripts" / "harness", ROOT / "integrations")
    commands.extend(["node", "--experimental-strip-types", "--check", str(path.relative_to(ROOT))]
                    for native_root in native_roots for path in sorted(native_root.rglob("*"))
                    if path.is_file() and path.suffix in {".js", ".mjs", ".ts"})
    for command in commands:
        print("Checking: " + " ".join(command), flush=True)
        result = subprocess.run(command, cwd=ROOT, env=environment)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
