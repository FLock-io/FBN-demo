"""Operating-system differences that broke FBN on Windows."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

from fbn.session_analysis.capture.dsh_local import _read_log
from fbn.session_analysis.input import stable_read
from fbn.shared import portable
from fbn.shared.portable import file_signature, try_lock, wait_readable

ROOT = Path(__file__).resolve().parents[2]
# Remove what Windows lacks and stand in for its lock module, then use the real code.
WITHOUT_POSIX = '''
import json, os, subprocess, sys, types  # subprocess treats msvcrt as proof of Windows
from pathlib import Path
locked = []
sys.modules["fcntl"] = None
sys.modules["tzdata"] = None  # with PYTHONTZPATH empty, no named time zone can be found
sys.modules["msvcrt"] = types.SimpleNamespace(LK_NBLCK=2, locking=lambda *call: locked.append(call))
for name in ("fchmod", "O_NOFOLLOW", "O_NONBLOCK"):
    if hasattr(os, name):
        delattr(os, name)
import fbn.dashboard.captured_tasks
import fbn.session_analysis.cli, fbn.session_analysis.codex_skill, fbn.session_analysis.opencode_skill
import fbn.session_analysis.dsh_adapter, fbn.session_analysis.runner_protocol, fbn.session_analysis.upload_cli
import fbn.session_analysis.workflow
from fbn.session_analysis.analysis.configuration_activity import build_configuration_activity
from fbn.session_analysis.analysis.storage import run_lock
from fbn.session_analysis.output_policy import atomic_write_json
folder = Path(sys.argv[1])
with run_lock(folder / "run"):
    saved = atomic_write_json(folder / "saved.json", {"text": "\\u7f8e"})
activity = build_configuration_activity([], as_of="2026-03-01T00:00:00Z")
print(json.dumps({"locks": len(locked), "as_of": activity["as_of"], "saved": json.loads(saved.read_text(encoding="utf-8"))["text"]}))
'''


class PortableTests(unittest.TestCase):
    def test_runs_without_posix_only_modules(self):
        """Regression: importing FBN failed on Windows, which has no fcntl and no time zone database."""
        with tempfile.TemporaryDirectory() as folder:
            done = subprocess.run([sys.executable, "-c", WITHOUT_POSIX, folder], cwd=ROOT, capture_output=True, text=True,
                                  timeout=60, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONTZPATH=""))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), {"locks": 1, "as_of": "2026-03-01T08:00:00+08:00", "saved": "\u7f8e"})

    def test_lock_excludes_a_second_holder_until_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fictional.lock"
            with path.open("a") as first, path.open("a") as second:
                self.assertTrue(try_lock(first.fileno()))
                self.assertFalse(try_lock(second.fileno()))
                first.close()
                self.assertTrue(try_lock(second.fileno()))

    def test_reads_a_log_that_was_written_over_time(self):
        """Regression: on Windows, a log changed after its creation always counted as changed during the read."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fictional.jsonl"
            path.write_bytes(b"first\n")
            time.sleep(0.05)
            with path.open("ab") as stream:
                stream.write(b"second\n")
            for read in (stable_read, _read_log):
                with self.subTest(read=read.__name__):
                    self.assertEqual(read(path), b"first\nsecond\n")

    def test_change_time_counts_except_on_windows(self):
        opened = dict(st_dev=1, st_ino=2, st_size=3, st_mtime_ns=4, st_ctime_ns=5)
        by_path = dict(opened, st_ctime_ns=1)
        for system, same in (("posix", False), ("nt", True)):
            with self.subTest(system=system), mock.patch.object(portable.os, "name", system):
                self.assertEqual(file_signature(SimpleNamespace(**opened)) == file_signature(SimpleNamespace(**by_path)), same)
                for field in ("st_ino", "st_size", "st_mtime_ns"):
                    changed = SimpleNamespace(**dict(opened, **{field: 9}))
                    self.assertNotEqual(file_signature(SimpleNamespace(**opened)), file_signature(changed))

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
