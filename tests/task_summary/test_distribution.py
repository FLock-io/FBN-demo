"""Generated distribution, isolation and archive-integrity regressions."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import warnings
import zipfile

from scripts.build_skill import build, archive_files, archive_matches

ROOT = Path(__file__).resolve().parents[2]


class DistributionTests(unittest.TestCase):
    def test_generated_archive_contains_exact_current_payload_and_is_reproducible(self):
        with tempfile.TemporaryDirectory() as folder:
            first, second = Path(folder) / "first.zip", Path(folder) / "second.zip"
            build(archive_path=first)
            build(archive_path=second)
            self.assertTrue(archive_matches(first, archive_files()))
            self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_archive_check_rejects_missing_extra_changed_and_duplicate_members(self):
        expected = {"skill/a.py": b"first", "skill/b.py": b"second"}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"test.zip"
            for entries in (
                [("skill/a.py", b"first")],
                list(expected.items()) + [("skill/extra.py", b"extra")],
                list(expected.items()) + [("skill/a.py", b"first")],
                [("skill/a.py", b"changed"), ("skill/b.py", b"second")],
            ):
                with warnings.catch_warnings(), zipfile.ZipFile(path, "w") as archive:
                    warnings.simplefilter("ignore", UserWarning)
                    for name, content in entries:
                        archive.writestr(name, content)
                self.assertFalse(archive_matches(path, expected))
            with zipfile.ZipFile(path, "w") as archive:
                for name, content in expected.items():
                    archive.writestr(name, content)
            self.assertTrue(archive_matches(path, expected))

    def test_real_archive_runs_task_flow_without_companion_or_repository(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            archive_path = work / "bundle.zip"
            build(archive_path=archive_path)
            with zipfile.ZipFile(archive_path) as archive:
                archive.extractall(work)
            bundle = work/"fbn-session-analysis"
            env = dict(os.environ, PYTHONPATH="", PYTHONDONTWRITEBYTECODE="1")
            code = (
                'import json,sys; '
                # Python 3.12's stdlib may optionally import fcntl. Simulate its
                # absence instead of treating that incidental import as a runtime
                # dependency on the companion's Unix file locking.
                'sys.modules["fcntl"]=None; '
                'from fbn.session_analysis.summary.cli import SummaryService; '
                'assert sys.modules["fcntl"] is None; '
                'assert not any(k.startswith(("fbn.app", "fbn.dashboard", "fbn.session_analysis.analysis", "fbn.session_analysis.transports")) for k in sys.modules); '
                'service=SummaryService(sys.argv[2]); '
                'draft=service.prepare(session_file=sys.argv[1],from_turn="t1",invocation_turn="t3"); '
                'saved=service.save(draft["summary_id"],True,control_turn="t3"); '
                'print(json.dumps(saved["summary"]["usage"]["resources"]))'
            )
            env["PYTHONPATH"] = str(bundle/"scripts")
            result = subprocess.run([sys.executable,"-c",code,str(bundle/"examples/fictional-session.jsonl"),str(work/"out")],
                                    cwd=work, env=env, text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout)["total_tokens"], 170)
            for command in ("task-summary", "batch-summary", "analytics", "session-analysis"):
                help_result = subprocess.run([sys.executable, "-m", "fbn", command, "--help"],
                                             cwd=work, env=env, text=True, capture_output=True)
                self.assertEqual(help_result.returncode, 0, help_result.stderr)

    def test_current_entry_commands_work(self):
        for command in (
            ["-m", "fbn", "session-analysis", "--help"],
            ["-m", "fbn", "task-summary", "--help"],
            ["-m", "fbn", "batch-summary", "--help"],
            ["-m", "fbn", "analytics", "--help"],
            ["fbn/session_analysis/skill/scripts/fbn_summary.py", "--help"],
            ["fbn/session_analysis/skill/scripts/fbn_batch_summary.py", "--help"],
            ["fbn/session_analysis/skill/scripts/fbn_session_analysis.py", "--help"],
        ):
            result = subprocess.run([sys.executable]+command,cwd=ROOT,text=True,capture_output=True)
            self.assertEqual(result.returncode,0,result.stderr)
