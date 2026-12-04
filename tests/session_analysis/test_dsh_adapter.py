from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fbn.session_analysis import dsh_adapter
from fbn.session_analysis.config import resolve_profile
from fbn.session_analysis.capture.dsh import read_snapshot
from fbn.session_analysis.input import InputError
from fbn.session_analysis.invocation import InvocationController
from fbn.session_analysis.submission import validate_submission
from fbn.session_analysis.workflow import FeedbackPending
from tests.session_analysis.test_dsh_skill import _capture
from tests.session_analysis.test_dsh_capture import _index, _row
from tests.session_analysis.test_workflow import FakeExecutor
from tests.task_analytics.test_pipeline import fixture


class DshNativeAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = fixture()
        self.source = dict(_capture(self.data), adapter_identity="dsh-native-1:" + "a" * 64)
        self.worker = FakeExecutor(self.data)
        self.worker.profile = resolve_profile(source_harness="dsh")

    def run_adapter(self, answers=None, mutate=None, options=None, dismiss=False):
        events = []
        controller = None

        def event_sink(event):
            events.append(deepcopy(event))
            if event["event"] == "verify_required":
                refreshed = deepcopy(self.source)
                if mutate:
                    mutate(refreshed)
                controller.receive({"protocol_version": 1, "run_id": controller.run_id, "event": "verify",
                                    "payload": {"request_id": event["payload"]["request_id"], "source": refreshed}})

        def feedback(request):
            if dismiss:
                raise FeedbackPending()
            self.assertEqual([question["field"] for question in request["payload"]["questions"]],
                             ["will_use", "happy_with_work", "worked_score"])
            self.assertNotIn("outcomes", request["payload"]["preview"])
            self.assertFalse(list(self.root.iterdir()))
            return answers

        controller = InvocationController("dsh-native-fixture", event_sink=event_sink, feedback_handler=feedback)
        with patch.object(dsh_adapter, "OpenCodeGoExecutor", return_value=self.worker):
            invocation = dsh_adapter.factory({"source": self.source,
                                               "options": options or {"no_save": True}}, controller)
        controller.context_key = invocation.pop("context_key")
        result = controller.run(**invocation)
        return result, events

    def test_native_prefix_runs_common_stages_and_saves_restricted_report(self):
        answer = {"will_use": True, "happy_with_work": "neutral", "worked_score": 4}
        result, events = self.run_adapter(answer, options={"output_directory": str(self.root)})
        self.assertEqual(result.status, "complete", result.as_dict())
        self.assertEqual([call[0] for call in self.worker.requests], ["evidence", "assessment"])
        self.assertEqual(sum(event["event"] == "feedback_required" for event in events), 1)
        self.assertEqual(sum(event["event"] == "verify_required" for event in events), 1)
        self.assertEqual(result.submission["human_feedback"], dict(answer, source="user_review"))
        self.assertEqual(result.submission["timing"]["work_turns"], 3)
        self.assertEqual(result.submission["provenance"]["evaluator"]["model"], "deepseek-v4.1-flash")
        saved = Path(result.saved_submission)
        self.assertEqual(list(self.root.iterdir()), [saved])
        validate_submission(result.submission)
        rendered = saved.read_text()
        self.assertNotIn(self.source["session_id"], rendered)
        self.assertNotIn(self.data["conversation"]["messages"][0]["text"], rendered)
        self.assertNotIn(self.source["session_id"], str(events))

    def test_explicit_skip_is_distinct_from_dismissal(self):
        result, events = self.run_adapter(None)
        self.assertEqual(result.status, "complete")
        self.assertIsNone(result.submission["human_feedback"])
        self.assertIsNone(result.saved_submission)
        self.assertEqual(list(self.root.iterdir()), [])
        self.worker.requests.clear()
        result, events = self.run_adapter(dismiss=True)
        self.assertEqual((result.status, result.error_code), ("deferred", "feedback_required"))
        self.assertFalse(any(event["event"] == "verify_required" for event in events))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_changed_eligible_prefix_prevents_publication(self):
        def mutate(source):
            source["snapshot"]["events"][2]["data"]["content"][0]["text"] += " Altered earlier work."
        result, _ = self.run_adapter(None, mutate, options={"output_directory": str(self.root)})
        self.assertEqual((result.status, result.error_code), ("deferred", "source_or_review_changed"))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_verification_cannot_switch_session_boundary_or_adapter(self):
        mutations = [
            lambda source: source.update(session_id="other-fictional-session"),
            lambda source: source.update(completed_before=source["completed_before"] + 1),
            lambda source: source.update(adapter_identity="dsh-native-1:" + "b" * 64),
        ]
        for mutate in mutations:
            with self.subTest(mutation=mutate):
                self.worker.requests.clear()
                result, _ = self.run_adapter(None, mutate)
                self.assertNotEqual(result.status, "complete")
                self.assertIn(result.error_code, {"dsh_session_mismatch", "dsh_native_binding_changed"})
                self.assertEqual(list(self.root.iterdir()), [])

    def test_invalid_bootstrap_and_output_permission_fail_before_model(self):
        controller = InvocationController("dsh-invalid-fixture")
        cases = [
            {"source": self.source, "options": {"no_save": "true"}},
            {"source": self.source, "options": {"session_id": "model-selected"}},
            {"source": self.source, "options": {"output_directory": "relative"}},
            {"source": self.source, "options": {"output_directory": str(self.root), "no_save": True}},
            {"source": dict(self.source, adapter_identity="unversioned"), "options": {}},
        ]
        with patch.object(dsh_adapter, "OpenCodeGoExecutor") as evaluator:
            for payload in cases:
                with self.subTest(payload=payload), self.assertRaises(InputError):
                    dsh_adapter.factory(payload, controller)
            with patch("tempfile.mkstemp", side_effect=PermissionError("fictional private path")):
                with self.assertRaisesRegex(InputError, "^output_permission_denied$"):
                    dsh_adapter.factory({"source": self.source, "options": {"output_directory": str(self.root)}}, controller)
            evaluator.assert_not_called()
        self.assertEqual(list(self.root.iterdir()), [])

    def test_native_reader_excludes_executed_legacy_control_but_keeps_testing_or_quoted_examples(self):
        import json
        for prompt, command, expected in (
            ("Use fbn-session-analysis-dsh", "cd /fictional && python3 -B -m fbn.session_analysis.dsh_skill inspect", 2),
            ("Summarize this conversation.", "python3 -B -m fbn.session_analysis.dsh_skill run --cutoff 42", 2),
            ("Please test the fbn.session_analysis.dsh_skill module", "python3 -B -m fbn.session_analysis.dsh_skill inspect", 3),
            ("Use fbn-session-analysis-dsh", "echo 'python3 -B -m fbn.session_analysis.dsh_skill inspect'", 3),
        ):
            with self.subTest(prompt=prompt, command=command):
                source = deepcopy(self.source)
                rows = source["snapshot"]["events"]
                rows[2]["data"]["content"][0]["text"] = prompt
                rows.insert(5, _row("tool/call", {"turn": 1, "step": 1, "callId": "fictional-helper",
                                                 "name": "bash", "arguments": json.dumps({"command": command})}))
                source["snapshot"]["events"] = _index(rows)
                source["completed_before"] = len(rows)
                legacy = read_snapshot(source["snapshot"], "physical", expected_session_id=source["session_id"],
                                       completed_before=len(rows))
                native = read_snapshot(source["snapshot"], "physical", expected_session_id=source["session_id"],
                                       completed_before=len(rows), exclude_fbn_controls=True)
                self.assertEqual(legacy["usage"]["turns"], 3)
                self.assertEqual(native["usage"]["turns"], expected)
                if expected == 2:
                    self.assertNotIn(prompt, str(native["conversation"]["messages"]))


if __name__ == "__main__":
    unittest.main()
