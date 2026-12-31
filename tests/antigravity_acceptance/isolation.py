"""Clean test environments for the skill launchers and browser checks."""
import json
import os
from pathlib import Path
import re

GUARDS = Path(__file__).resolve().parent / "guards"
CLOSED = "http://127.0.0.1:9"


def child_environment(home, *, service=None):
    """Allow only the specified fake HTTP service in a Python child. Node needs no network."""
    if service is not None and not re.fullmatch(r"http://127\.0\.0\.1:[1-9][0-9]{0,4}", service):
        raise ValueError("A local mock service is required")
    home = Path(home).resolve()
    env = {key: os.environ[key] for key in ("PATH", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT")
           if key in os.environ}
    env.update(HOME=str(home), FBN_CONFIG_DIR=str(home / ".config/fbn"),
               FBN_TEST_UPLOAD_ISOLATED="1", FBN_BASE_URL=service or CLOSED,
               FBN_AGY_EXECUTABLE=str(home / "disabled-agy"),
               NO_PROXY="127.0.0.1", no_proxy="127.0.0.1",
               PYTHONPATH=str(GUARDS), PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1",
               NODE_OPTIONS="--require=" + json.dumps(str(GUARDS / "offline.cjs")))
    return env
