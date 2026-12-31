"""Antigravity installation checks using disposable workspaces and bundles."""
import importlib.util
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import tests  # Isolate upload settings before invoking any FBN process.

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "fbn/session_analysis/skill/scripts"
SPEC = importlib.util.spec_from_file_location("antigravity_installer", SCRIPTS / "install_antigravity.py")
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


class AntigravityInstallTests(unittest.TestCase):
    def assert_inspection_permission_instructions(self, text):
        first_step = text.split("\n1. ", 1)[1].split("\n2. ", 1)[0]
        self.assertIn("For the first inspection, set `BypassSandbox: true` in `run_command`", first_step)
        self.assertIn("one-command permission", first_step)
        self.assertIn("Run this inspection once", first_step)
        self.assertIn("stop if permission is denied", first_step)
        self.assertIn("Never change permissions or request permanent approval", first_step)
        error_step = text.split("\n4. ", 1)[1].split("\n5. ", 1)[0]
        self.assertIn("including inspection failure", error_step)
        self.assertIn("stop immediately", error_step)
        self.assertIn("Never retry with a sandbox override", error_step)

    def test_checkout_alias_uses_absolute_launchers(self):
        with tempfile.TemporaryDirectory(prefix="fbn agy's ") as folder:
            target = installer.install(Path(folder))
            text = (target / "SKILL.md").read_text()
            self.assertIn(shlex.quote(str(SCRIPTS / "fbn_antigravity_session.py")), text)
            self.assertIn(shlex.quote(str(SCRIPTS / "fbn_upload.py")), text)
            self.assertNotIn("{{FBN_", text)
            self.assertIn("## Glossary", text)
            self.assert_inspection_permission_instructions(text)
            self.assertFalse((Path(folder) / ".agents/hooks.json").exists())
            original = (target / "SKILL.md").read_bytes()
            with self.assertRaisesRegex(ValueError, "skill_already_exists"):
                installer.install(Path(folder))
            self.assertEqual(original, (target / "SKILL.md").read_bytes())

    def test_failed_publication_does_not_leave_partial_skill(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            with patch.object(installer.os, "link", side_effect=PermissionError()):
                with self.assertRaises(PermissionError):
                    installer.install(workspace)
            self.assertEqual(list((workspace / ".agents/skills").iterdir()), [])
            self.assertTrue((installer.install(workspace) / "SKILL.md").is_file())

    def test_existing_symlink_is_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            target = workspace / ".agents/skills" / installer.SKILL_NAME
            target.parent.mkdir(parents=True)
            target.symlink_to(workspace / "missing")
            with self.assertRaisesRegex(ValueError, "skill_already_exists"):
                installer.install(workspace)
            self.assertTrue(target.is_symlink())

    def test_global_install_uses_isolated_home(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(installer.Path, "home", return_value=Path(folder)):
                target = installer.install(global_install=True)
            self.assertEqual(target, Path(folder) / ".gemini/config/skills" / installer.SKILL_NAME)

    def test_invalid_scope_and_workspace(self):
        for kwargs in ({}, {"workspace": ROOT, "global_install": True}, {"workspace": Path("relative")}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                installer.install(**kwargs)

    def test_missing_resources_does_not_create_installation(self):
        with tempfile.TemporaryDirectory() as folder:
            workspace = Path(folder)
            scripts = workspace / "missing/runtime/skill/scripts"
            with self.assertRaisesRegex(ValueError, "installation_resources_missing"):
                installer.install(workspace, scripts=scripts)
            self.assertFalse((workspace / ".agents").exists())

    def test_extracted_bundle_installs_and_runs_outside_checkout(self):
        with tempfile.TemporaryDirectory(prefix="fbn portable ' ") as folder:
            root = Path(folder)
            archive_path = root / "skill.zip"
            subprocess.run([sys.executable, str(ROOT / "scripts/build_skill.py"), "--zip", str(archive_path)],
                           cwd=root, check=True, capture_output=True, text=True)
            with zipfile.ZipFile(archive_path) as archive:
                self.assertEqual(sum(Path(name).name == "SKILL.md" for name in archive.namelist()), 1)
                archive.extractall(root / "extracted")
            scripts = (root / "extracted/fbn-session-analysis/scripts").resolve()
            workspace = root / "workspace"
            workspace.mkdir()
            result = subprocess.run([sys.executable, str(scripts / "install_antigravity.py"),
                                     "--workspace", str(workspace)], cwd=root,
                                    check=True, capture_output=True, text=True)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "installed")
            content = (Path(payload["skill_directory"]) / "SKILL.md").read_text()
            self.assertIn(shlex.quote(str(scripts / "fbn_antigravity_session.py")), content)
            self.assertIn(shlex.quote(str(scripts / "fbn_upload.py")), content)
            self.assertNotIn(str(ROOT), content)
            self.assertIn("gemini-4-hydrogen-medium", content)
            self.assertNotIn("opencode.ai", content)
            self.assert_inspection_permission_instructions(content)
            selected = subprocess.run(
                [sys.executable, str(scripts / "fbn_session_analysis.py"), "--source-harness", "antigravity",
                 "--operation", "prepare", "--session-file", str(root / "transcript.jsonl")],
                cwd=root, check=True, capture_output=True, text=True,
                env={key: value for key, value in os.environ.items() if key not in {"PYTHONPATH", "GEMINI_API_KEY"}})
            prepared = json.loads(selected.stdout)
            self.assertEqual((prepared["harness"], prepared["model"], prepared["reasoning_effort"]),
                             ("antigravity", "gemini-4-hydrogen", "medium"))
            self.assertEqual(prepared["network_requests_performed"], 0)
            upload_config = root / "upload-config"
            upload_config.mkdir()
            upload_environment = {
                key: value for key, value in os.environ.items()
                if key not in {"PYTHONPATH", "FBN_API_KEY", "FBN_BASE_URL", "FBN_CONFIG_DIR"}
            }
            upload_environment.update(HOME=str(root), FBN_CONFIG_DIR=str(upload_config))
            upload_status = subprocess.run(
                [sys.executable, str(scripts / "fbn_upload.py"), "status"],
                cwd=root, env=upload_environment, check=True, capture_output=True, text=True)
            status = json.loads(upload_status.stdout)
            self.assertEqual((status["status"], status["service"], status["service_source"]),
                             ("ok", "benchmark.flock.io", "default"))
            self.assertEqual((status["api_key"], status["missing"]), ("missing", ["api_key"]))
            self.assertEqual(list(upload_config.iterdir()), [])
            for helper in ("fbn_antigravity_session.py", "fbn_upload.py"):
                process = subprocess.run([sys.executable, str(scripts / helper), "--help"],
                                         cwd=root, capture_output=True, text=True,
                                         env={key: value for key, value in os.environ.items() if key != "PYTHONPATH"})
                self.assertEqual(process.returncode, 0, process.stderr)


if __name__ == "__main__":
    unittest.main()
