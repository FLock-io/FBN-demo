from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import os
import unittest

from fbn.session_analysis import output_policy
from fbn.session_analysis.config import ModelProfile
from fbn.session_analysis.input import SessionInput
from fbn.session_analysis.output_policy import OutputPolicy, OutputPolicyError, default_submission_directory, save_submission_record
from fbn.session_analysis.submission import validate_submission
from fbn.session_analysis.workflow import run_session_analysis
from tests.session_analysis.test_workflow import FakeExecutor, MARKER
from tests.task_analytics.test_pipeline import fixture


class DefaultSavingTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.data = fixture()
        self.source = SessionInput(summary=self.data)
        self.profile = ModelProfile()

    def tearDown(self):
        self.temp.cleanup()

    def run_workflow(self, policy, source=None, worker=None, **kwargs):
        return run_session_analysis(source or self.source, self.profile, policy,
                                    executor=worker or FakeExecutor(self.data), **kwargs)

    def test_default_submission_saved_but_private_archive_remains_opt_in(self):
        result = self.run_workflow(OutputPolicy(submission_root=self.root, session_name="fictional-report"))
        self.assertEqual(result.status, "complete", result.as_dict())
        saved = Path(result.saved_submission)
        self.assertEqual(saved.parent, default_submission_directory(self.root))
        self.assertRegex(saved.name, r"^fictional-report-[a-f0-9]{12}\.json$")
        self.assertEqual(list(self.root.rglob("*.json")), [saved])
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        self.assertIsNone(result.saved_private_archive)
        record = json.loads(saved.read_text())
        self.assertEqual(validate_submission(record), result.submission)
        self.assertNotIn(MARKER, saved.read_text())
        self.assertNotIn(self.data["conversation"]["messages"][0]["text"], saved.read_text())
        self.assertNotIn("session_name", record)

    def test_daily_directory_uses_shanghai_across_utc_midnight_boundary(self):
        before = datetime(2026, 11, 5, 15, 59, tzinfo=timezone.utc)
        after = datetime(2026, 11, 5, 16, 0, tzinfo=timezone.utc)
        self.assertEqual(default_submission_directory(self.root, before), self.root / "task-summary-2026-11-05")
        self.assertEqual(default_submission_directory(self.root, after), self.root / "task-summary-2026-11-06")
        self.assertEqual(default_submission_directory(self.root, datetime(2026, 11, 5, 9)), self.root / "task-summary-2026-11-05")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_checkout_and_extracted_bundle_roots_are_derived_without_writes(self):
        moment = datetime(2026, 11, 5, tzinfo=timezone.utc)
        checkout_module = self.root / "checkout" / "fbn" / "session_analysis" / "output_policy.py"
        bundle_module = self.root / "portable" / "scripts" / "fbn" / "session_analysis" / "output_policy.py"
        with patch.object(output_policy, "__file__", str(checkout_module)):
            self.assertEqual(default_submission_directory(moment=moment), self.root.resolve() / "checkout" / "data" / "local" / "task-summary-2026-11-05")
        with patch.object(output_policy, "__file__", str(bundle_module)):
            self.assertEqual(default_submission_directory(moment=moment), self.root.resolve() / "portable" / "data" / "local" / "task-summary-2026-11-05")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_an_installed_plugin_saves_where_an_update_does_not_reach(self):
        moment = datetime(2026, 11, 5, tzinfo=timezone.utc)
        reports = self.root.absolute() / "config" / "reports" / "task-summary-2026-11-05"
        checkout = Path("data", "local", "task-summary-2026-11-05")
        home, module = self.root / "home", Path("fbn", "session_analysis", "output_policy.py")
        installed = [(".claude", "plugins", "cache", "flock", "fbn", "0a1b2c3d4e5f"), (".codex", "plugins", "cache", "flock", "fbn", "local"),
                     (".pi", "agent", "git", "github.com", "FLock-io", "FBN-demo"), (".pi", "git", "github.com", "FLock-io", "FBN-demo"),
                     (".pi", "agent", "npm", "node_modules", "fbn-session-analysis"), ("pi-custom", "git", "github.com", "FLock-io", "FBN-demo")]
        ordinary = [("projects", "FBN-demo"), ("agent", "git", "FBN-demo"), ("plugins", "FBN-demo"), ("pi-custom", "FBN-demo")]
        environment = {"FBN_CONFIG_DIR": str(self.root.absolute() / "config"), "PI_CODING_AGENT_DIR": str(home / "pi-custom")}
        with patch.dict(os.environ, environment):
            for parts in installed + ordinary:
                root = home.joinpath(*parts)
                expected = reports if parts in installed else root.resolve() / checkout
                with self.subTest(parts=parts), patch.object(output_policy, "__file__", str(root / module)):
                    self.assertEqual(default_submission_directory(moment=moment), expected)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_source_basename_is_indicative_and_reruns_use_distinct_random_files(self):
        source_file = self.root / "fictional-weekly-report.json"
        source_file.write_text(json.dumps(self.data))
        policy = OutputPolicy(submission_root=self.root / "results")
        results = [self.run_workflow(policy, source=SessionInput(source_file)) for _ in range(2)]
        self.assertTrue(all(result.status == "complete" for result in results), [result.as_dict() for result in results])
        paths = [Path(result.saved_submission) for result in results]
        self.assertNotEqual(paths[0], paths[1])
        self.assertTrue(all(path.name.startswith("fictional-weekly-report-") for path in paths))
        self.assertTrue(all(path.is_file() for path in paths))
        self.assertEqual(json.loads(source_file.read_text()), self.data)

    def test_name_traversal_and_unicode_are_sanitized_without_transcript_naming(self):
        policy = OutputPolicy(submission_root=self.root, session_name="../../虚构 报告!?\\demo:name")
        result = self.run_workflow(policy)
        self.assertEqual(result.status, "complete")
        path = Path(result.saved_submission)
        self.assertEqual(path.parent, default_submission_directory(self.root))
        self.assertRegex(path.name, r"^demo-name-[a-f0-9]{12}\.json$")
        record = result.submission
        long_name = OutputPolicy(submission_root=self.root, session_name="虚" * 1000).resolve_submission(record)
        self.assertLess(len(Path(long_name.submission_path).name.encode()), 255)
        self.assertEqual(long_name.submission_path.parent, path.parent)

    def test_explicit_optout_and_failed_analysis_create_no_default_directory(self):
        result = self.run_workflow(OutputPolicy(save_submission=False, submission_root=self.root))
        self.assertEqual(result.status, "complete")
        self.assertIsNone(result.saved_submission)
        self.assertEqual(list(self.root.iterdir()), [])
        def fail(*_):
            raise RuntimeError(MARKER)
        result = self.run_workflow(OutputPolicy(submission_root=self.root), worker=FakeExecutor(self.data, fail))
        self.assertEqual(result.status, "failed")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_feedback_waits_before_default_save_and_keeps_one_resolved_destination(self):
        source = SessionInput(summary=self.data, mode="in-session", cutoff_at="2026-10-25T10:00:00+08:00")
        policy = OutputPolicy(submission_root=self.root, session_name="fictional")
        pending = self.run_workflow(policy, source=source)
        self.assertEqual(pending.error_code, "feedback_required")
        self.assertEqual(list(self.root.iterdir()), [])
        identities = []
        def answer(preview, _):
            self.assertEqual(list(self.root.iterdir()), [])
            identities.append(preview["record_id"].replace("-", "")[:12])
            return {"will_use": True, "happy_with_work": "neutral", "worked_score": 4}
        result = self.run_workflow(policy, source=source, feedback_prompt=answer)
        self.assertEqual(result.status, "complete", result.as_dict())
        self.assertEqual(Path(result.saved_submission).name, "fictional-" + identities[0] + ".json")
        self.assertEqual(json.loads(Path(result.saved_submission).read_text())["human_feedback"]["worked_score"], 4)

    def test_explicit_destination_and_direct_save_helper_preserve_independent_options(self):
        custom = self.root / "explicit" / "chosen.json"
        result = self.run_workflow(OutputPolicy(submission_path=custom, submission_root=self.root / "unused"))
        self.assertEqual(result.status, "complete")
        self.assertEqual(Path(result.saved_submission), custom)
        self.assertFalse((self.root / "unused").exists())
        self.assertIsNone(result.saved_private_archive)
        direct = save_submission_record(result.submission, OutputPolicy(submission_root=self.root / "direct", session_name="direct"))
        self.assertEqual(direct.parent, default_submission_directory(self.root / "direct"))
        self.assertTrue(direct.name.startswith("direct-"))
        self.assertEqual(OutputPolicy().validate().save_submission, True)
        with self.assertRaises(OutputPolicyError):
            OutputPolicy(save_private_archive=True, submission_root=self.root).validate()

    def test_automatic_destination_still_protects_source_and_hardlinks(self):
        preview = self.run_workflow(OutputPolicy(save_submission=False)).submission
        policy = OutputPolicy(submission_root=self.root, session_name="fictional")
        destination = policy.resolve_submission(preview).submission_path
        destination.parent.mkdir(parents=True)
        source_file = self.root / "source.json"
        source_file.write_text(json.dumps(self.data))
        os.link(source_file, destination)
        original = source_file.read_bytes()
        with patch("fbn.session_analysis.workflow.build_submission", return_value=preview):
            result = self.run_workflow(policy, source=SessionInput(source_file))
        self.assertEqual(result.error_code, "output_source_collision")
        self.assertIsNone(result.saved_submission)
        self.assertEqual(source_file.read_bytes(), original)
        self.assertEqual(destination.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
