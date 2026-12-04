from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import threading
import unittest

from fbn.session_analysis.config import ModelProfile
from fbn.session_analysis.input import SessionInput
from fbn.session_analysis.invocation import (
    InvocationController, ProtocolError, neutral_preview, preflight_output,
    validate_command,
)
from fbn.session_analysis.output_policy import OutputPolicy
from fbn.session_analysis.workflow import FeedbackPending, QUESTIONS
from tests.session_analysis.test_workflow import FakeExecutor, MARKER
from tests.task_analytics.test_pipeline import fixture


ANSWERS = {"will_use": True, "happy_with_work": "neutral", "worked_score": 4}


def command(controller, event, payload):
    return {"protocol_version": 1, "run_id": controller.run_id, "event": event, "payload": payload}


class InvocationTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.data = fixture()
        self.source = SessionInput(summary=self.data, mode="in-session",
                                   cutoff_at="2026-10-25T10:00:00+08:00")
        self.policy = OutputPolicy(True, self.root / "submission.json")
        self.profile = ModelProfile()

    def run_controller(self, controller, executor=None, policy=None):
        return controller.run(self.source, self.profile, policy or self.policy,
                              executor or FakeExecutor(self.data))

    def test_commands_bind_version_run_event_and_exact_feedback_shape(self):
        controller = InvocationController("fictional-context")
        good = command(controller, "feedback", {"request_id": "request", "answers": ANSWERS})
        self.assertEqual(validate_command(good, controller.run_id), good)
        invalid = [dict(good, protocol_version=True), dict(good, protocol_version=2),
                   dict(good, run_id="different-run"), dict(good, event="start"),
                   dict(good, extra="fictional-private-value"), dict(good, payload=[]),
                   command(controller, "cancel", {"unexpected": True}),
                   command(controller, "feedback", {"request_id": "request", "answers": {}}),
                   command(controller, "feedback", {"request_id": "request", "answers": dict(ANSWERS, worked_score=True)}),
                   command(controller, "feedback", {"request_id": "request", "answers": dict(ANSWERS, worked_score=6)}),
                   command(controller, "feedback", {"request_id": "request", "answers": dict(ANSWERS, note="private")})]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ProtocolError):
                validate_command(value, controller.run_id)

    def test_one_grouped_request_has_neutral_preview_and_no_private_data(self):
        events, requests = [], []

        def answer(request):
            requests.append(request)
            return deepcopy(ANSWERS)

        controller = InvocationController("private-runtime-identity", events.append, answer)
        result = self.run_controller(controller)
        self.assertEqual(result.status, "complete", result.as_dict())
        self.assertEqual(len(requests), 1)
        request = requests[0]
        self.assertEqual(tuple(request["payload"]["questions"]), QUESTIONS)
        self.assertEqual(request["payload"]["questions"][2]["answers"], [1, 2, 3, 4, 5, None])
        self.assertEqual(set(request["payload"]["preview"]), {"work_turns", "source_coverage", "work_usage"})
        self.assertNotIn("outcomes", request["payload"]["preview"])
        self.assertEqual(result.submission["human_feedback"], dict(ANSWERS, source="user_review"))
        encoded = json.dumps(events)
        for private in (MARKER, self.data["conversation"]["messages"][0]["text"], "private-runtime-identity"):
            self.assertNotIn(private, encoded)
        self.assertEqual(sum(event["event"] == "started" for event in events), 1)
        self.assertEqual(sum(event["event"] == "completed" for event in events), 1)

    def test_feedback_rejects_wrong_run_stale_and_conflicting_answers(self):
        events, rejected = [], []
        controller = None

        def sink(event):
            events.append(event)
            if event["event"] != "feedback_required":
                return
            request = event["payload"]["request_id"]
            good = command(controller, "feedback", {"request_id": request, "answers": deepcopy(ANSWERS)})
            for invalid in (dict(good, run_id="another-run"),
                            command(controller, "feedback", {"request_id": "old-request", "answers": ANSWERS})):
                try:
                    controller.receive(invalid)
                except ProtocolError as error:
                    rejected.append(error.code)
            self.assertTrue(controller.receive(good))
            self.assertFalse(controller.receive(good))
            with self.assertRaises(ProtocolError) as conflict:
                controller.receive(command(controller, "feedback", {"request_id": request, "answers": dict(ANSWERS, worked_score=1)}))
            self.assertEqual(conflict.exception.code, "conflicting_feedback")

        controller = InvocationController("feedback-binding", sink)
        result = self.run_controller(controller)
        self.assertEqual(result.status, "complete", result.as_dict())
        self.assertEqual(rejected, ["invalid_runner_message", "stale_feedback"])
        request = next(event for event in events if event["event"] == "feedback_required")
        same = command(controller, "feedback", {"request_id": request["payload"]["request_id"], "answers": ANSWERS})
        self.assertFalse(controller.receive(same))
        self.assertEqual(result.submission["human_feedback"]["worked_score"], 4)

    def test_skip_is_explicit_and_dismissal_or_timeout_never_publishes(self):
        for answer in (None, {"will_use": None, "happy_with_work": None, "worked_score": None}):
            with self.subTest(answer=answer):
                controller = InvocationController("explicit-skip", feedback_handler=lambda _, value=answer: value)
                result = self.run_controller(controller, policy=OutputPolicy(save_submission=False))
                self.assertEqual(result.status, "complete", result.as_dict())
        for mode in ("dismissed", "unanswered"):
            with self.subTest(mode=mode):
                def dismiss(_):
                    raise FeedbackPending()
                controller = InvocationController("pending-feedback", feedback_handler=dismiss if mode == "dismissed" else None,
                                                  feedback_timeout=0.02)
                result = self.run_controller(controller)
                self.assertEqual((result.status, result.error_code), ("deferred", "feedback_required"))
                self.assertFalse(self.policy.submission_path.exists())

    def test_cancellation_during_model_work_stops_next_stage_and_save(self):
        events = []
        controller = InvocationController("model-cancel", events.append, lambda _: ANSWERS)
        worker = FakeExecutor(self.data, hook=lambda *_: controller.cancel())
        result = self.run_controller(controller, worker)
        self.assertEqual((result.status, result.error_code), ("deferred", "cancelled"))
        self.assertEqual(len(worker.requests), 1)
        self.assertFalse(self.policy.submission_path.exists())
        self.assertFalse(any(event["event"] == "feedback_required" for event in events))

    def test_cancellation_before_publication_prevents_save_and_releases_context(self):
        controller = None

        def sink(event):
            if event["event"] == "progress" and event["payload"]["stage"] == "publication":
                controller.cancel()

        controller = InvocationController("publication-cancel", sink, lambda _: ANSWERS)
        result = self.run_controller(controller)
        self.assertEqual((result.status, result.error_code), ("deferred", "cancelled"))
        self.assertFalse(self.policy.submission_path.exists())
        replacement = InvocationController("publication-cancel", feedback_handler=lambda _: None)
        self.assertEqual(self.run_controller(replacement).status, "complete")

    def test_commit_excludes_racing_cancellation_and_retains_saved_result(self):
        controller = InvocationController("commit-race")
        entered, release, cancellation_started = threading.Event(), threading.Event(), threading.Event()
        published, cancelled = [], []

        def publish():
            entered.set()
            if not release.wait(2):
                raise RuntimeError("test publication was not released")
            self.policy.submission_path.write_text("fictional committed artifact")
            return "committed"

        publication = threading.Thread(target=lambda: published.append(controller.publication(publish)))
        publication.start()
        self.assertTrue(entered.wait(2))

        def cancel():
            cancellation_started.set()
            cancelled.append(controller.cancel())

        cancellation = threading.Thread(target=cancel)
        cancellation.start()
        self.assertTrue(cancellation_started.wait(2))
        release.set()
        publication.join(2)
        cancellation.join(2)
        self.assertFalse(publication.is_alive())
        self.assertFalse(cancellation.is_alive())
        self.assertEqual(published, ["committed"])
        self.assertEqual(cancelled, [False])
        self.assertFalse(controller.cancel_event.is_set())
        self.assertTrue(self.policy.submission_path.exists())

    def test_repeated_finalization_returns_same_result_without_work_or_new_revision(self):
        events = []
        controller = InvocationController("idempotent-run", events.append, lambda _: ANSWERS)
        worker = FakeExecutor(self.data)
        first = self.run_controller(controller, worker)
        before = self.policy.submission_path.read_bytes()
        replacement = FakeExecutor(self.data)
        second = self.run_controller(controller, replacement)
        self.assertEqual(first.as_dict(), second.as_dict())
        self.assertEqual(self.policy.submission_path.read_bytes(), before)
        self.assertEqual(replacement.requests, [])
        self.assertEqual(len(worker.requests), 2)
        self.assertFalse(controller.cancel())
        self.assertEqual(sum(event["event"] == "completed" for event in events), 1)

    def test_same_context_rejected_while_other_chat_runs_and_guard_is_released(self):
        waiting = threading.Event()
        requests, results = [], []

        def sink(event):
            if event["event"] == "feedback_required":
                requests.append(event)
                waiting.set()

        first = InvocationController("same-context", sink, feedback_timeout=2)
        thread = threading.Thread(target=lambda: results.append(self.run_controller(first, policy=OutputPolicy(save_submission=False))))
        thread.start()
        self.addCleanup(lambda: (first.cancel(), thread.join(2)))
        self.assertTrue(waiting.wait(2))
        worker = FakeExecutor(self.data)
        duplicate = InvocationController("same-context", feedback_handler=lambda _: None)
        blocked = self.run_controller(duplicate, worker, OutputPolicy(save_submission=False))
        self.assertEqual(blocked.error_code, "invocation_already_running")
        self.assertEqual(worker.requests, [])
        other = InvocationController("different-context", feedback_handler=lambda _: None)
        self.assertEqual(self.run_controller(other, policy=OutputPolicy(save_submission=False)).status, "complete")
        first.receive(command(first, "feedback", {"request_id": requests[0]["payload"]["request_id"], "answers": ANSWERS}))
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(results[0].status, "complete")
        after = InvocationController("same-context", feedback_handler=lambda _: None)
        self.assertEqual(self.run_controller(after, policy=OutputPolicy(save_submission=False)).status, "complete")

    def test_output_preflight_uses_empty_probes_and_no_save_never_probes(self):
        preflight_output(self.policy)
        self.assertEqual(list(self.root.iterdir()), [])
        with patch("fbn.session_analysis.invocation.tempfile.mkstemp", side_effect=PermissionError("fictional private path")):
            with self.assertRaises(Exception) as error:
                preflight_output(self.policy)
        self.assertEqual(error.exception.code, "output_permission_denied")
        self.assertNotIn("fictional private path", str(error.exception))
        with patch("fbn.session_analysis.invocation.tempfile.mkstemp") as create:
            preflight_output(OutputPolicy(save_submission=False))
        create.assert_not_called()

    def test_neutral_preview_is_detached_from_restricted_record(self):
        record = {"timing": {"work_turns": 2}, "scope": {"source_coverage": "partial"},
                  "work_usage": {"total_tokens": 10}, "outcomes": {"acceptance": "accepted"}}
        preview = neutral_preview(record)
        preview["work_usage"]["total_tokens"] = 99
        self.assertEqual(record["work_usage"]["total_tokens"], 10)
        self.assertNotIn("accepted", json.dumps(preview))


if __name__ == "__main__":
    unittest.main()
