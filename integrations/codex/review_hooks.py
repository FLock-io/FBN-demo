#!/usr/bin/env python3
"""Open a dedicated client for the user's normal exact-definition hook review.

This helper registers only FBN in process-local overrides. It does not trust a
hook, change security policy, edit a profile or bypass a review requirement.
"""
import subprocess
from tempfile import TemporaryDirectory
from smoke import CODEX, registration_overrides


if __name__ == "__main__":
    print("In this dedicated Codex client, enter /hooks and review only the FBN PreToolUse binding hook.", flush=True)
    print("The hook calls fbn.bind_current_session before fbn.summarize_current_session. Exit the dedicated client after review.", flush=True)
    with TemporaryDirectory(prefix="fbn-codex-hook-review-") as folder:
        result = subprocess.run([CODEX, *registration_overrides()], cwd=folder)
    raise SystemExit(result.returncode)
