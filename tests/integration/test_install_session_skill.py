"""Exercise the assisted installers in isolated project and user folders."""
import json
import os
from pathlib import Path
import shlex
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
        self.env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home),
                        XDG_CONFIG_HOME=str(self.home / ".config"))

    def invoke(self, action, harness, scope, *extra, expect=0):
        args = [sys.executable, str(SCRIPT), action, "--harness", harness, "--scope", scope]
        if scope == "project":
            args += ["--project", str(self.project)]
        result = subprocess.run(args + list(extra), env=self.env, capture_output=True, text=True)
        self.assertEqual(result.returncode, expect, result.stdout + result.stderr)
        return json.loads(result.stdout)

    def test_antigravity_uses_both_launchers_from_this_checkout(self):
        scripts = ROOT / "fbn/session_analysis/skill/scripts"
        for scope, parent in (("user", self.home / ".gemini/config/skills"),
                              ("project", self.project / ".agents/skills")):
            with self.subTest(scope=scope):
                self.assertEqual(self.invoke("inspect", "antigravity", scope)["status"], "not_installed")
                self.assertFalse(parent.exists())
                result = self.invoke("install", "antigravity", scope)
                target = parent / "fbn-session-analysis-antigravity"
                self.assertEqual(Path(result["installation_folder"]), target)
                self.assertFalse(target.is_symlink())
                skill = target / "SKILL.md"
                content = skill.read_text(encoding="utf-8")
                for name in ("fbn_antigravity_session.py", "fbn_upload.py"):
                    self.assertIn(shlex.quote(str(scripts / name)), content)
                before = skill.stat().st_mtime_ns
                for action in ("inspect", "install"):
                    self.assertEqual(self.invoke(action, "antigravity", scope)["status"], "installed")
                self.assertEqual(skill.stat().st_mtime_ns, before)
                self.assertEqual(self.invoke("remove", "antigravity", scope)["status"], "removed")
                self.assertFalse(target.exists())

    def test_antigravity_preserves_stale_launcher_and_extra_files(self):
        folder = Path(self.invoke("install", "antigravity", "project")["installation_folder"])
        skill = folder / "SKILL.md"
        original = skill.read_bytes()
        extra = folder / "local.txt"
        extra.write_text("keep")
        self.assertEqual(self.invoke("inspect", "antigravity", "project", expect=1)["reason"],
                         "unexpected_skill_files")
        self.assertEqual(self.invoke("remove", "antigravity", "project", expect=1)["status"], "remove_conflict")
        self.assertEqual(extra.read_text(), "keep")
        extra.unlink()
        for helper in (b"fbn_antigravity_session.py", b"fbn_upload.py"):
            stale = original.replace(helper, b"old_" + helper)
            skill.write_bytes(stale)
            for action in ("inspect", "install", "remove"):
                result = self.invoke(action, "antigravity", "project", "--replace-link", expect=1)
                self.assertEqual(result["reason"], "different_checkout_or_edited_skill")
                self.assertEqual(skill.read_bytes(), stale)

    def test_antigravity_refuses_redirected_parent_and_skill(self):
        (self.project / ".agents").symlink_to(self.home, target_is_directory=True)
        result = self.invoke("install", "antigravity", "project", expect=1)
        self.assertEqual(result["status"], "installation_folder_outside_scope")
        self.assertFalse((self.home / "skills").exists())
        target = Path(self.invoke("install", "antigravity", "user")["installation_folder"])
        skill = target / "SKILL.md"
        original = skill.rename(self.home / "original.md")
        skill.symlink_to(original)
        for action in ("inspect", "install", "remove"):
            self.invoke(action, "antigravity", "user", expect=1)
        self.assertTrue(skill.is_symlink())
        self.assertTrue(original.is_file())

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
