from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

from fbn.session_analysis.analysis.storage import fingerprint
from fbn.session_analysis.config import ModelProfile
from fbn.session_analysis.input import InputError, capture_session, eligible_fingerprint
from fbn.session_analysis.invocation import InvocationController
from fbn.session_analysis.live_input import LiveSessionInput
from fbn.session_analysis.output_policy import OutputPolicy
from tests.session_analysis.test_workflow import FakeExecutor
from tests.task_analytics.test_pipeline import fixture


def captured(data, physical="fictional-physical-fingerprint"):
    return {"summary": deepcopy(data), "file_sha256": physical,
            "source_path": "private-host-snapshot", "eligible_fingerprint": "untrusted-supplied-value"}


class LiveInputTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = fixture()
        self.data["configuration"]["harness"] = {"name": "codex"}

    def source(self, reader=None, adapter="fictional-adapter-v1", **kwargs):
        return LiveSessionInput(source_harness="codex", reader=reader or (lambda _: captured(self.data)),
                                adapter_identity=adapter, **kwargs)

    def run_source(self, source, worker=None, policy=None):
        controller = InvocationController("fictional-live-context", feedback_handler=lambda _: None)
        return controller.run(source, ModelProfile(), policy or OutputPolicy(save_submission=False),
                              worker or FakeExecutor(self.data))

    def test_normalizes_private_snapshot_and_recomputes_eligible_fingerprint(self):
        snapshot = captured(self.data)
        normalized = capture_session(self.source(lambda _: snapshot))
        self.assertEqual(normalized["eligible_fingerprint"], eligible_fingerprint(self.data))
        self.assertNotEqual(normalized["eligible_fingerprint"], snapshot["eligible_fingerprint"])
        self.assertEqual(normalized["source_kind"], "codex")
        snapshot["summary"]["conversation"]["messages"][0]["text"] = "changed after capture"
        self.assertEqual(normalized["summary"]["conversation"]["messages"][0]["text"], self.data["conversation"]["messages"][0]["text"])

    def test_requires_live_mode_supported_source_reader_and_adapter_identity(self):
        invalid = [LiveSessionInput(source_harness="pi", reader=lambda _: captured(self.data), adapter_identity="v1"),
                   LiveSessionInput(source_harness="codex", mode="batch", reader=lambda _: captured(self.data), adapter_identity="v1"),
                   LiveSessionInput(source_harness="codex", reader=None, adapter_identity="v1"),
                   self.source(adapter=""), self.source(adapter="x" * 257)]
        for source in invalid:
            with self.subTest(source=source), self.assertRaises(InputError) as error:
                capture_session(source)
            self.assertEqual(error.exception.code, "live_session_context_required")

    def test_source_harness_mismatch_stops_before_model_work(self):
        self.data["configuration"]["harness"]["name"] = "dsh"
        worker = FakeExecutor(self.data)
        result = self.run_source(self.source(), worker)
        self.assertEqual(result.error_code, "live_session_harness_mismatch")
        self.assertEqual(worker.requests, [])

    def test_invalid_snapshot_shape_has_public_failure_without_payload(self):
        for snapshot in (None, [], {}, {"summary": self.data, "file_sha256": None},
                         {"summary": {"private": "fictional-private-marker"}, "file_sha256": "hash"}):
            with self.subTest(snapshot=snapshot), self.assertRaises(InputError) as error:
                capture_session(self.source(lambda _, value=snapshot: value))
            self.assertNotIn("fictional-private-marker", str(error.exception))

    def test_maximum_input_size_is_forwarded_and_deferred_without_truncation(self):
        seen = []

        def reader(limit):
            seen.append(limit)
            return captured(self.data)

        with self.assertRaises(InputError) as error:
            capture_session(self.source(reader), max_chars=10)
        self.assertEqual(error.exception.code, "evidence_too_large")
        self.assertEqual(seen, [10])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_changed_eligible_prefix_prevents_publication(self):
        calls = []

        def reader(_):
            data = deepcopy(self.data)
            if calls:
                data["conversation"]["messages"][0]["text"] += " Earlier work changed."
            calls.append(True)
            return captured(data)

        path = self.root / "submission.json"
        result = self.run_source(self.source(reader), policy=OutputPolicy(True, path))
        self.assertEqual((result.status, result.error_code), ("deferred", "source_or_review_changed"))
        self.assertEqual(len(calls), 2)
        self.assertFalse(path.exists())

    def test_changed_physical_record_with_same_frozen_work_is_accepted(self):
        calls = []

        def reader(_):
            calls.append(True)
            return captured(self.data, "physical-%d" % len(calls))

        path = self.root / "submission.json"
        result = self.run_source(self.source(reader), policy=OutputPolicy(True, path))
        self.assertEqual(result.status, "complete", result.as_dict())
        self.assertEqual(len(calls), 2)
        self.assertTrue(path.exists())
        self.assertNotIn("private-host-snapshot", path.read_text())

    def test_adapter_identity_changes_invalidate_archive_reuse(self):
        archive = self.root / "private.json"
        policy = OutputPolicy(save_submission=False, save_private_archive=True, private_archive_path=archive)
        with patch("fbn.session_analysis.workflow.implementation_identity", return_value="fixed-fictional-core"):
            first = self.run_source(self.source(), policy=policy)
            self.assertEqual(first.status, "complete", first.as_dict())
            same_worker = FakeExecutor(self.data)
            same = self.run_source(self.source(resume_archive=archive), same_worker)
            self.assertEqual(same.status, "complete", same.as_dict())
            self.assertEqual(same_worker.requests, [])
            self.assertEqual(same.reused_stages, ["narrative_evidence", "assessment"])
            changed_worker = FakeExecutor(self.data)
            changed = self.run_source(self.source(adapter="fictional-adapter-v2", resume_archive=archive), changed_worker)
            self.assertEqual(changed.status, "complete", changed.as_dict())
            self.assertEqual(len(changed_worker.requests), 2)
            self.assertEqual(changed.reused_stages, [])


if __name__ == "__main__":
    unittest.main()
