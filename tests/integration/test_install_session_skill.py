"""Apply the actual CLI installation route to isolated Codex, OpenCode and DSH folders."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/install_session_skill.py"
PATHS = {
    "codex": (".agents/skills/fbn-session-analysis", ".agents/skills/fbn-session-analysis"),
    "opencode": (".config/opencode/skills/fbn-session-analysis-opencode", ".opencode/skills/fbn-session-analysis-opencode"),
    "dsh": (".dsh/skills/fbn-session-analysis-dsh", ".dsh/skills/fbn-session-analysis-dsh"),
}


class InstallSessionSkillTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / "home"
        self.home.mkdir()
        self.project = Path(self.temp.name) / "work"
        self.project.mkdir()
        self.env = dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / ".config"))

    def invoke(self, action, harness, scope, *extra, expect=0):
        args = [sys.executable, str(SCRIPT), action, "--harness", harness, "--scope", scope]
        if scope == "project":
            args += ["--project", str(self.project)]
        result = subprocess.run(args + list(extra), env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, expect, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_clean_existing_reinstall_and_shared_removal_for_every_harness(self):
        for scope, base, idx in (("user", self.home, 0), ("project", self.project, 1)):
            for harness, paths in PATHS.items():
                with self.subTest(scope=scope, harness=harness):
                    self.assertEqual(self.invoke("inspect", harness, scope)["status"], "not_installed")
                    first = self.invoke("install", harness, scope)
                    self.assertEqual(first["status"], "installed")
                    link = base / paths[idx]
                    self.assertTrue(link.is_symlink())
                    self.assertTrue((link / "SKILL.md").is_file())
                    before = link.readlink()
                    self.assertEqual(self.invoke("install", harness, scope)["status"], "installed")
                    self.assertEqual(link.readlink(), before)
            # OpenCode's removal cannot remove Codex's shared discovery link.
            codex = base / PATHS["codex"][idx]
            dsh = base / PATHS["dsh"][idx]
            self.assertEqual(self.invoke("remove", "opencode", scope)["status"], "removed")
            self.assertTrue(codex.is_symlink())
            self.assertTrue(dsh.is_symlink())
            self.assertEqual(self.invoke("install", "opencode", scope)["status"], "installed")
            self.assertEqual(self.invoke("remove", "dsh", scope)["status"], "removed")
            self.assertTrue(codex.is_symlink())
            self.assertTrue((base / PATHS["opencode"][idx]).is_symlink())
            self.assertEqual(self.invoke("install", "dsh", scope)["status"], "installed")

    def test_existing_conflict_requires_explicit_replacement_and_never_removes_regular_file(self):
        path = self.home / PATHS["opencode"][0]
        path.parent.mkdir(parents=True)
        path.write_text("not FBN")
        self.assertEqual(self.invoke("install", "opencode", "user", "--replace-link", expect=1)["status"], "conflict")
        self.assertEqual(path.read_text(), "not FBN")
        self.assertEqual(self.invoke("remove", "opencode", "user", expect=1)["status"], "remove_conflict")
        path.unlink()
        stale = self.home / "old-fbn" / ".opencode/skills/fbn-session-analysis-opencode"
        path.symlink_to(stale)
        self.assertEqual(self.invoke("install", "opencode", "user", expect=1)["status"], "confirmation_required")
        self.assertEqual(path.readlink(), stale)
        self.assertEqual(self.invoke("install", "opencode", "user", "--replace-link")["status"], "installed")


if __name__ == "__main__":
    unittest.main()
