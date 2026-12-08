"""All repository regression checks.

Tests never read the person's own upload settings or key, and never reach the
real upload service. Importing this package points FBN at an empty temporary
settings folder with uploads switched off, removes any key from the environment
and points the service address at a closed loopback port instead of the built-in
default. Subprocesses inherit this. Upload tests create their own settings
folders and a loopback service.
"""
import atexit
import json
import os
from pathlib import Path
import shutil
import tempfile

# Nothing listens here, so even a test that wrongly sends would reach nothing.
CLOSED_SERVICE = "http://127.0.0.1:9"


def _isolate_upload_settings():
    if os.environ.get("FBN_TEST_UPLOAD_ISOLATED") == "1" and os.environ.get("FBN_CONFIG_DIR"):
        return
    folder = Path(tempfile.mkdtemp(prefix="fbn-test-config-"))
    (folder / "upload.json").write_text(json.dumps({"version": 1, "mode": "never", "base_url": None}))
    atexit.register(shutil.rmtree, folder, True)
    os.environ["FBN_CONFIG_DIR"] = str(folder)
    os.environ["FBN_TEST_UPLOAD_ISOLATED"] = "1"
    os.environ.pop("FBN_API_KEY", None)
    os.environ["FBN_BASE_URL"] = CLOSED_SERVICE


_isolate_upload_settings()
