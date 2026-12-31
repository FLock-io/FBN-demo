"""Regression checks for test isolation and the browser acceptance result."""
from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tests.antigravity_acceptance import __main__ as runner
from tests.antigravity_acceptance.isolation import child_environment


class RunnerTests(unittest.TestCase):
    def test_skipped_or_empty_browser_file_cannot_pass(self):
        with TemporaryDirectory() as folder, patch.object(runner, "ROOT", Path(folder)):
            script = Path(folder) / "tests/task_summary/restricted_review.test.cjs"
            script.parent.mkdir(parents=True)
            with patch.dict(os.environ, child_environment(folder), clear=True):
                for code in ("", "require('node:test').skip('Antigravity check', () => {})"):
                    script.write_text(code)
                    with self.subTest(code=code), redirect_stdout(io.StringIO()), self.assertRaises(SystemExit):
                        runner.browser_checks()

    def test_children_drop_credentials_proxies_and_ambient_settings(self):
        names = ("FBN_API_KEY", "GEMINI_API_KEY", "HTTP_PROXY", "https_proxy", "ALL_PROXY",
                 "ANTIGRAVITY_CONVERSATION_ID", "XDG_CONFIG_HOME", "GOOGLE_API_KEY")
        with TemporaryDirectory() as folder, patch.dict(os.environ, dict.fromkeys(names, "fictional")):
            env = child_environment(folder)
            self.assertTrue(set(env).isdisjoint(names))
            self.assertEqual(env["FBN_BASE_URL"], "http://127.0.0.1:9")
            self.assertEqual(env["HOME"], str(Path(folder).resolve()))
            with self.assertRaises(ValueError):
                child_environment(folder, service="https://example.invalid")

    def test_subprocess_guards_block_unassigned_connections(self):
        # Exercise the Python audit hook without actually opening any socket.
        code = """
import sys
sys.audit('socket.connect', None, ('127.0.0.1', 12345))
for target in [('127.0.0.1', 12346), ('example.invalid', 443)]:
    try:
        sys.audit('socket.connect', None, target)
    except AssertionError:
        continue
    raise SystemExit('missing Python test network guard')
"""
        with TemporaryDirectory() as folder:
            env = child_environment(folder, service="http://127.0.0.1:12345")
            subprocess.run([sys.executable, "-c", code], env=env, cwd=folder, check=True, timeout=10)
            js = """require('node:assert/strict').throws(
              () => require('node:net').connect(9, '127.0.0.1'), /Network disabled/);"""
            subprocess.run(["node", "-e", js], env=env, cwd=folder, check=True, timeout=10)
