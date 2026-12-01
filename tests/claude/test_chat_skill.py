"""Run the Claude chat skill helper from source and from an extracted bundle."""
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2]
NAME = "fbn-session-analysis-chat"
SOURCE_HELPER = ROOT / "claude" / NAME / "scripts" / "analyze.py"
FEEDBACK = {"will_use": True, "happy_with_work": "positive", "worked_score": 5}


def run(helper, args, cwd, payload=None):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    env.pop("PYTHONPATH", None)
    result = subprocess.run([sys.executable, str(helper), *args], cwd=cwd, env=env, capture_output=True, text=True,
                            input=None if payload is None else json.dumps(payload), timeout=120)
    return result.returncode, json.loads(result.stdout)


class ChatSkillTests(unittest.TestCase):
    def assert_private_free(self, path, record_id, private_texts):
        self.assertRegex(path.name, r"^session-[0-9a-f]{12}\.json$")
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        text = path.read_text(encoding="utf-8")
        self.assertEqual(json.loads(text)["record_id"], record_id)
        for private in private_texts + ["greeting"]:
            self.assertNotIn(private, text)

    def assert_round_trip(self, helper, cwd, bundle=None):
        """Without a temporary bundle, never exercise default saving into the checkout."""
        code, contracts = run(helper, ["contracts"], cwd)
        self.assertEqual(code, 0)
        envelope = contracts["example_envelope"]
        private_texts = [row["text"] for row in envelope["messages"]]
        for surface in ("claude-chat", "claude-cowork", "claude-code"):
            with self.subTest(surface=surface):
                envelope["surface"] = surface
                code, preview = run(helper, ["preview"], cwd, envelope)
                self.assertEqual((code, preview["status"]), (0, "feedback_pending"), preview)
                submission = preview["submission"]
                self.assertEqual(submission["provenance"]["evaluator"]["harness"], surface)
                self.assertEqual(submission["work_setup"][0]["harness"], surface)
                self.assertIsNone(submission["human_feedback"])

                # Regression: finalize rejected every preview as not visible-context.
                code, pending = run(helper, ["finalize", "--no-save"], cwd, {"submission": submission, "feedback": {}})
                self.assertEqual((code, pending), (1, {"status": "deferred", "error_code": "feedback_pending"}))
                final = {"submission": submission, "feedback": FEEDBACK}
                code, done = run(helper, ["finalize", "--no-save"], cwd, final)
                self.assertEqual((code, done["status"], done["saved_submission"]), (0, "complete", None), done)
                self.assertEqual(done["submission"]["human_feedback"], dict(FEEDBACK, source="user_review"))

                with tempfile.TemporaryDirectory() as folder:
                    target = Path(folder) / "not-yet-created"
                    code, saved = run(helper, ["finalize", "--output-directory", str(target)], cwd, final)
                    self.assertEqual((code, saved["status"]), (0, "complete"), saved)
                    path = Path(saved["saved_submission"])
                    self.assertEqual(path.parent, target)
                    self.assert_private_free(path, submission["record_id"], private_texts)

                if surface == "claude-cowork":
                    code, refused = run(helper, ["finalize"], cwd, final)
                    self.assertEqual((code, refused["error_code"]), (1, "cowork_output_directory_required"))
                elif surface == "claude-code" and bundle is not None:
                    # Claude Code runs locally: default to the bundle's dated data/local folder.
                    code, saved = run(helper, ["finalize"], cwd, final)
                    self.assertEqual((code, saved["status"]), (0, "complete"), saved)
                    path = Path(saved["saved_submission"])
                    self.assertEqual(path.parent.parent, (bundle / "data" / "local").resolve())
                    self.assertRegex(path.parent.name, r"^task-summary-\d{4}-\d{2}-\d{2}$")
                    self.assert_private_free(path, submission["record_id"], private_texts)

    def test_source_helper_previews_and_finalizes(self):
        self.assert_round_trip(SOURCE_HELPER, ROOT)

    def test_built_bundle_runs_outside_checkout(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            archive_path = work / "chat-skill.zip"
            build = subprocess.run([sys.executable, str(ROOT / "claude" / "build_skill.py"), "--zip", str(archive_path)],
                                   cwd=work, capture_output=True, text=True, timeout=120)
            self.assertEqual(build.returncode, 0, build.stderr)
            with zipfile.ZipFile(archive_path) as archive:
                names = set(archive.namelist())
                archive.extractall(work / "skills")
            for name in ("SKILL.md", "bundle-manifest.json", "scripts/analyze.py", "references/workflow.md",
                         "references/base.md", "references/evidence.md", "references/assessment.md",
                         "scripts/fbn/session_analysis/submission.py"):
                self.assertIn(NAME + "/" + name, names)
            bundle = work / "skills" / NAME
            self.assert_round_trip(bundle / "scripts" / "analyze.py", work, bundle)


if __name__ == "__main__":
    unittest.main()
