"""Fictional regression cases for the repository privacy check."""
import importlib.util
from io import BytesIO
from pathlib import Path
import unittest
import zipfile

spec = importlib.util.spec_from_file_location("privacy", Path(__file__).resolve().parents[2]/"scripts/check_repository_privacy.py")
privacy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(privacy)


class RepositoryPrivacyTests(unittest.TestCase):
    def test_locations_reported_without_exposing_values(self):
        identity = "/" + "Users" + "/fictional-person/project"
        email = "fictional-person" + "@" + "example.invalid"
        issues = privacy.findings("guide.md", (identity + "\n" + email).encode())
        self.assertEqual(issues, [("guide.md:1", "personal home path"), ("guide.md:2", "email address")])
        self.assertNotIn(identity, str(issues))
        self.assertNotIn(email, str(issues))

    def test_embedded_archive_is_inspected(self):
        buf = BytesIO()
        with zipfile.ZipFile(buf, "w") as archive:
            archive.writestr("skill/guide.md", "/" + "home" + "/fictional-person/project")
        self.assertEqual(privacy.findings("bundle.zip", buf.getvalue()),
                         [("bundle.zip!skill/guide.md:1", "personal home path")])

    def test_private_files_and_unreviewed_binary_fail(self):
        self.assertTrue(privacy.findings("data/local/state.json", b"{}"))
        self.assertTrue(privacy.findings(".env", b""))
        self.assertTrue(privacy.findings("draft.pdf", b"%PDF\xff"))

    def test_only_exact_public_resources_are_allowed(self):
        for name in privacy.PUBLIC_RESOURCES:
            with self.subTest(name=name):
                self.assertEqual(privacy.findings(name, b"public source"), [])
                self.assertEqual(privacy.findings("bundle.zip!fbn-session-analysis/" + name, b"public source"), [])
                self.assertTrue(privacy.findings(name, ("ghp" + "_" + "x" * 30).encode()))
        for name in (".codex/config.toml", ".codex/auth.json", ".codex/extensions/private.ts", ".agents/skills/private.md",
                     ".agents/plugins/private.json"):
            with self.subTest(name=name):
                self.assertEqual(privacy.findings(name, b"{}"), [(name, "private configuration file")])

    def test_credential_and_host_identifiers(self):
        values = ["ghp" + "_" + "x"*30, "prj" + "_" + "x"*20, "flk" + "_" + "x"*43,
                  "https://example.invalid/?" + "token=" + "fictional-secret"]
        for value in values:
            with self.subTest(value=value):
                self.assertTrue(privacy.findings("example.txt", value.encode()))

    def test_portable_paths_and_public_links_remain_usable(self):
        text = 'python3 "$FBN_SKILL_DIR/scripts/fbn_summary.py"\n~/.codex\nhttps://github.com/FLock-io/FBN-demo'
        self.assertEqual(privacy.findings("guide.md", text.encode()), [])


if __name__ == "__main__":
    unittest.main()
