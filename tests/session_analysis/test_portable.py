"""Operating-system differences that broke FBN on Windows."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from fbn.shared.portable import try_lock, wait_readable

ROOT = Path(__file__).resolve().parents[2]
# Remove what Windows lacks and stand in for its lock module, then use the real code.
WITHOUT_POSIX = '''
import json, os, subprocess, sys, types  # subprocess treats msvcrt as proof of Windows
from pathlib import Path
locked = []
sys.modules["fcntl"] = None
sys.modules["msvcrt"] = types.SimpleNamespace(LK_NBLCK=2, locking=lambda *call: locked.append(call))
for name in ("fchmod", "O_NOFOLLOW", "O_NONBLOCK"):
    if hasattr(os, name):
        delattr(os, name)
import fbn.dashboard.captured_tasks
import fbn.session_analysis.cli, fbn.session_analysis.codex_skill, fbn.session_analysis.opencode_skill
import fbn.session_analysis.dsh_adapter, fbn.session_analysis.runner_protocol, fbn.session_analysis.upload_cli
import fbn.session_analysis.workflow
from fbn.session_analysis.analysis.storage import run_lock
from fbn.session_analysis.output_policy import atomic_write_json
folder = Path(sys.argv[1])
with run_lock(folder / "run"):
    saved = atomic_write_json(folder / "saved.json", {"text": "\\u7f8e"})
print(json.dumps({"locks": len(locked), "saved": json.loads(saved.read_text(encoding="utf-8"))["text"]}))
'''


class PortableTests(unittest.TestCase):
    def test_runs_without_posix_only_modules(self):
        """Regression: importing the workflow failed on Windows because fcntl is missing."""
        with tempfile.TemporaryDirectory() as folder:
            done = subprocess.run([sys.executable, "-c", WITHOUT_POSIX, folder], cwd=ROOT, capture_output=True, text=True,
                                  timeout=60, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), {"locks": 1, "saved": "\u7f8e"})

    def test_lock_excludes_a_second_holder_until_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fictional.lock"
            with path.open("a") as first, path.open("a") as second:
                self.assertTrue(try_lock(first.fileno()))
                self.assertFalse(try_lock(second.fileno()))
                first.close()
                self.assertTrue(try_lock(second.fileno()))

    def test_waits_for_pipe_input_and_reports_its_end(self):
        reading, writing = os.pipe()
        try:
            self.assertFalse(wait_readable(reading, 0.01))
            os.write(writing, b"answer")
            self.assertTrue(wait_readable(reading, 0.01))
            os.read(reading, 100)
            os.close(writing)
            self.assertTrue(wait_readable(reading, 0.01))
        finally:
            os.close(reading)

    def test_utf8_output_survives_a_legacy_console(self):
        done = subprocess.run([sys.executable, "-c", "from fbn.shared.portable import use_utf8_streams as use; use(); print('\\u7f8e')"],
                              cwd=ROOT, capture_output=True, timeout=60, env=dict(os.environ, PYTHONIOENCODING="cp1252"))
        self.assertEqual((done.returncode, done.stdout.decode("utf-8").strip()), (0, "\u7f8e"), done.stderr)


if __name__ == "__main__":
    unittest.main()
