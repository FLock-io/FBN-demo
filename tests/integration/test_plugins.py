"""The files that let Claude Code, Codex and pi install this repository as a plugin."""
import json
from pathlib import Path
import re
import unittest

from fbn.session_analysis.capture.claude_code import _FBN_SKILL


ROOT = Path(__file__).resolve().parents[2]


def manifest(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def frontmatter(path):
    text = path.read_text(encoding="utf-8")
    return dict(line.split(": ", 1) for line in text.split("---\n")[1].splitlines() if ": " in line)


class PluginTests(unittest.TestCase):
    def test_claude_code_and_codex_offer_the_same_plugin_from_the_same_marketplace(self):
        for market, plugin in ((".claude-plugin/marketplace.json", ".claude-plugin/plugin.json"),
                               (".agents/plugins/marketplace.json", ".codex-plugin/plugin.json")):
            with self.subTest(plugin=plugin):
                listing, details = manifest(market), manifest(plugin)
                self.assertEqual((listing["name"], [item["name"] for item in listing["plugins"]]), ("flock", ["fbn"]))
                self.assertEqual(details["name"], "fbn")
                source = listing["plugins"][0]["source"]
                self.assertEqual(source if isinstance(source, str) else source["path"], "./")
                # Without a version, each commit is an update. A fixed version would keep installed copies as they are.
                self.assertNotIn("version", details)
                self.assertNotIn("version", listing["plugins"][0])

    def test_plugins_load_the_maintained_skills_and_extension(self):
        claude = [ROOT / path for path in manifest(".claude-plugin/plugin.json")["skills"]]
        self.assertEqual(claude, [ROOT / "claude"])
        self.assertEqual(frontmatter(claude[0] / "SKILL.md")["name"], "session-analysis")
        codex = ROOT / manifest(".codex-plugin/plugin.json")["skills"]
        self.assertEqual(codex, ROOT / "fbn" / "session_analysis" / "skill")
        self.assertEqual(frontmatter(codex / "SKILL.md")["name"], "fbn-session-analysis")
        # Codex isn't told about a skill that disallows implicit use, so the suggested prompt has to name it.
        self.assertIn("allow_implicit_invocation: false", (codex / "agents" / "openai.yaml").read_text(encoding="utf-8"))
        self.assertEqual(manifest(".codex-plugin/plugin.json")["interface"]["defaultPrompt"], ["$fbn:fbn-session-analysis"])
        package = manifest("package.json")
        self.assertIn("pi-package", package["keywords"])
        self.assertTrue(package["private"])
        # Without this, Node.js warns on standard error whenever it loads one of the TypeScript entries.
        self.assertEqual(package["type"], "module")
        # The browser scripts are plain scripts, which the tests load as CommonJS.
        self.assertEqual(manifest("web/package.json"), {"type": "commonjs"})
        self.assertEqual([(ROOT / path).is_file() for path in package["pi"]["extensions"]], [True])
        # pi runs npm install in a git package, so nothing may be installed or run by it.
        self.assertFalse({"dependencies", "devDependencies", "scripts"} & set(package))

    def test_capture_recognises_the_name_claude_code_gives_the_skill(self):
        # Claude Code records "<plugin>:<skill>". Under any other name, a second run would count the first as work.
        name = manifest(".claude-plugin/plugin.json")["name"] + ":" + frontmatter(ROOT / "claude" / "SKILL.md")["name"]
        self.assertRegex(name, _FBN_SKILL)
        self.assertRegex("/" + name, _FBN_SKILL)
        self.assertRegex(frontmatter(ROOT / "claude" / "fbn-session-analysis-chat" / "SKILL.md")["name"], _FBN_SKILL)

    def test_skill_links_resolve_inside_the_plugin(self):
        for skill in (ROOT / "claude", ROOT / "fbn" / "session_analysis" / "skill"):
            links = re.findall(r"\]\((?!https?:|#)([^)#]+)", (skill / "SKILL.md").read_text(encoding="utf-8"))
            self.assertTrue(links)
            for link in links:
                with self.subTest(skill=skill.name, link=link):
                    self.assertTrue((skill / link).is_file())

    def test_the_hosted_demonstration_leaves_the_plugin_files_out(self):
        ignored = (ROOT / ".vercelignore").read_text(encoding="utf-8").split()
        for name in (".agents/", ".claude-plugin/", ".codex-plugin/", "/package.json"):
            self.assertIn(name, ignored)


if __name__ == "__main__":
    unittest.main()
