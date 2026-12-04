from copy import deepcopy
import io
import json
from pathlib import Path
import queue
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from fbn.session_analysis.analysis.storage import fingerprint
from fbn.session_analysis.config import ModelProfile
from fbn.session_analysis.input import SessionInput
from fbn.session_analysis.invocation import ProtocolError
from fbn.session_analysis.live_input import LiveSessionInput
from fbn.session_analysis.output_policy import OutputPolicy
from fbn.session_analysis.runner_protocol import MAX_CONTROL_BYTES, read_message, serve
from tests.session_analysis.test_workflow import FakeExecutor
from tests.task_analytics.test_pipeline import fixture


PRIVATE_MARKER = "FICTIONAL_PRIVATE_RUNNER_MARKER"
ANSWERS = {"will_use": False, "happy_with_work": "positive", "worked_score": 5}
TERMINAL = {"completed", "failed", "deferred"}


def snapshot(marker=PRIVATE_MARKER):
    data = fixture()
    data["configuration"]["harness"] = {"name": "codex"}
    data["conversation"]["messages"][0]["text"] += " " + marker
    return {"summary": data, "file_sha256": fingerprint(data), "source_path": "fictional-private-source-path"}


def fake_runner():
    """Executable test harness using real process streams and the actual core."""
    def factory(payload, controller):
        initial = snapshot(payload["marker"])
        reads = []

        def reader(_):
            reads.append(True)
            if payload.get("verify") and len(reads) > 1:
                return controller.request_source(timeout=0.5)
            return deepcopy(initial)

        source = LiveSessionInput(source_harness="codex", reader=reader,
                                  adapter_identity="fictional-pipe-adapter-v1")
        destination = payload.get("output")
        return {"source": source, "profile": ModelProfile(),
                "policy": OutputPolicy(save_submission=destination is not None,
                                       submission_path=Path(destination) if destination else None),
                "context_key": "fictional-private-runtime-binding",
                "executor": FakeExecutor(initial["summary"])}

    return serve(factory, feedback_timeout=0.3)


class RunnerProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.processes = []
        self.addCleanup(self.cleanup_processes)

    def cleanup_processes(self):
        for process in self.processes:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=3)
            process.reader_thread.join(timeout=1)
            for stream in (process.stdin, process.stdout, process.stderr):
                if stream is not None and not stream.closed:
                    stream.close()

    def launch(self, verify=False, start=True):
        process = subprocess.Popen([sys.executable, "-B", "-m", "tests.session_analysis.test_runner_protocol", "--fake-runner"],
                                   cwd=str(Path(__file__).resolve().parents[2]),
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   bufsize=0)
        process.events, process.lines = queue.Queue(), []

        def read():
            for line in process.stdout:
                process.lines.append(line)
                try:
                    process.events.put(json.loads(line))
                except (ValueError, UnicodeError):
                    process.events.put({"event": "invalid-output", "line": line.decode(errors="replace")})
            process.events.put(None)

        process.reader_thread = threading.Thread(target=read, daemon=True, name="fictional-host-reader")
        process.reader_thread.start()
        self.processes.append(process)
        if start:
            self.send(process, {"protocol_version": 1, "event": "start", "payload": {
                "marker": PRIVATE_MARKER, "verify": verify, "output": str(self.root / "submission.json")}})
        return process

    def send(self, process, value):
        process.stdin.write((json.dumps(value) + "\n").encode())
        process.stdin.flush()

    def until(self, process, target):
        targets = {target} if isinstance(target, str) else set(target)
        for _ in range(30):
            event = process.events.get(timeout=3)
            self.assertIsNotNone(event, "child exited before expected event")
            self.assertEqual(set(event), {"protocol_version", "run_id", "event", "payload"})
            self.assertEqual(event["protocol_version"], 1)
            self.assertIsInstance(event["run_id"], str)
            if event["event"] in targets:
                return event
            self.assertNotIn(event["event"], TERMINAL, event)
        self.fail("runner emitted too many events without expected state")

    def reply(self, process, request, event="feedback", payload=None, run_id=None):
        self.send(process, {"protocol_version": 1, "run_id": run_id or request["run_id"], "event": event,
                            "payload": payload if payload is not None else {
                                "request_id": request["payload"]["request_id"], "answers": ANSWERS}})

    def test_private_source_verification_roundtrip_publishes_only_restricted_record(self):
        process = self.launch(verify=True)
        started = self.until(process, "started")
        request = self.until(process, "feedback_required")
        self.assertEqual(request["run_id"], started["run_id"])
        self.assertEqual([q["field"] for q in request["payload"]["questions"]],
                         ["will_use", "happy_with_work", "worked_score"])
        self.assertEqual(set(request["payload"]["preview"]), {"work_turns", "source_coverage", "work_usage"})
        self.reply(process, request)
        verify = self.until(process, "verify_required")
        self.assertEqual(set(verify["payload"]), {"request_id"})
        self.reply(process, verify, event="verify", payload={"request_id": verify["payload"]["request_id"],
                                                           "source": snapshot()})
        result = self.until(process, "completed")
        self.assertEqual(process.wait(timeout=3), 0)
        record = json.loads((self.root / "submission.json").read_text())
        self.assertEqual(record, result["payload"]["submission"])
        self.assertEqual(record["human_feedback"], dict(ANSWERS, source="user_review"))
        self.assertEqual(list(self.root.iterdir()), [self.root / "submission.json"])
        exposed = b"".join(process.lines).decode() + json.dumps(record)
        for private in (PRIVATE_MARKER, "fictional-private-source-path", "fictional-private-runtime-binding"):
            self.assertNotIn(private, exposed)

    def test_reverification_rejects_changed_eligible_work_without_saving(self):
        process = self.launch(verify=True)
        request = self.until(process, "feedback_required")
        self.reply(process, request)
        verify = self.until(process, "verify_required")
        changed = snapshot()
        changed["summary"]["conversation"]["messages"][0]["text"] += " Changed earlier work."
        self.reply(process, verify, event="verify", payload={"request_id": verify["payload"]["request_id"], "source": changed})
        final = self.until(process, "deferred")
        self.assertEqual(final["payload"]["error_code"], "source_or_review_changed")
        self.assertEqual(process.wait(timeout=3), 1)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_verification_timeout_and_wrong_request_prevent_publication(self):
        for case in ("timeout", "stale-request"):
            with self.subTest(case=case):
                process = self.launch(verify=True)
                request = self.until(process, "feedback_required")
                self.reply(process, request)
                verify = self.until(process, "verify_required")
                if case == "stale-request":
                    self.reply(process, verify, event="verify", payload={"request_id": "old-request", "source": snapshot()})
                final = self.until(process, {"failed", "deferred"})
                self.assertEqual(final["payload"]["error_code"],
                                 "source_verification_unavailable" if case == "timeout" else "stale_verification")
                self.assertEqual(process.wait(timeout=3), 1)
                self.assertEqual(list(self.root.iterdir()), [])

    def test_private_verification_can_exceed_control_limit_without_being_echoed(self):
        process = self.launch(verify=True)
        request = self.until(process, "feedback_required")
        self.reply(process, request)
        verify = self.until(process, "verify_required")
        private = snapshot()
        private["native_metadata"] = "FICTIONAL_PRIVATE_NATIVE_METADATA" * 3000
        self.reply(process, verify, event="verify", payload={"request_id": verify["payload"]["request_id"], "source": private})
        self.until(process, "completed")
        self.assertEqual(process.wait(timeout=3), 0)
        self.assertNotIn("FICTIONAL_PRIVATE_NATIVE_METADATA", b"".join(process.lines).decode())

    def test_eof_and_unanswered_feedback_are_deferred_not_skipped(self):
        for reason in ("eof", "timeout"):
            with self.subTest(reason=reason):
                process = self.launch()
                self.until(process, "feedback_required")
                if reason == "eof":
                    process.stdin.close()
                final = self.until(process, "deferred")
                self.assertEqual(final["payload"]["error_code"], "feedback_required")
                self.assertEqual(process.wait(timeout=3), 1)
                self.assertEqual(list(self.root.iterdir()), [])

    def test_explicit_all_skip_completes_and_cancel_prevents_publication(self):
        process = self.launch()
        request = self.until(process, "feedback_required")
        self.reply(process, request, payload={"request_id": request["payload"]["request_id"], "answers": None})
        final = self.until(process, "completed")
        self.assertIsNone(final["payload"]["submission"]["human_feedback"])
        self.assertEqual(process.wait(timeout=3), 0)
        (self.root / "submission.json").unlink()
        process = self.launch()
        request = self.until(process, "feedback_required")
        self.reply(process, request, event="cancel", payload={})
        final = self.until(process, "deferred")
        self.assertEqual(final["payload"]["error_code"], "cancelled")
        self.assertEqual(process.wait(timeout=3), 1)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_wrong_run_stale_request_version_and_event_order_fail_closed(self):
        for case in ("wrong-run", "stale-request", "version", "unexpected-start", "verify-before-request"):
            with self.subTest(case=case):
                process = self.launch()
                request = self.until(process, "feedback_required")
                message = {"protocol_version": 1, "run_id": request["run_id"], "event": "feedback",
                           "payload": {"request_id": request["payload"]["request_id"], "answers": ANSWERS}}
                if case == "wrong-run":
                    message["run_id"] = "other-chat-run"
                elif case == "stale-request":
                    message["payload"]["request_id"] = "stale-request"
                elif case == "version":
                    message["protocol_version"] = 99
                elif case == "unexpected-start":
                    message["event"] = "start"
                else:
                    message["event"] = "verify"
                    message["payload"] = {"request_id": "unrequested-verification", "source": snapshot()}
                self.send(process, message)
                final = self.until(process, "failed")
                self.assertIn(final["payload"]["error_code"],
                              {"invalid_runner_message", "stale_feedback", "unexpected_runner_message", "stale_verification"})
                self.assertEqual(process.wait(timeout=3), 1)
                self.assertEqual(list(self.root.iterdir()), [])

    def test_malformed_oversized_or_incomplete_control_input_is_public_failure(self):
        oversized = b'{"event":"feedback","payload":{"junk":"' + b'x' * (MAX_CONTROL_BYTES + 1) + b'"}}\n'
        for raw in (b'{"payload":', b'not json\n', oversized):
            with self.subTest(length=len(raw)):
                process = self.launch()
                self.until(process, "feedback_required")
                process.stdin.write(raw)
                process.stdin.close()
                final = self.until(process, "failed")
                self.assertIn(final["payload"]["error_code"],
                              {"runner_message_too_large_or_incomplete", "invalid_runner_message"})
                self.assertEqual(process.wait(timeout=3), 1)
                self.assertEqual(list(self.root.iterdir()), [])

    def test_start_requires_exact_envelope_and_supported_version(self):
        for start in ({"protocol_version": 2, "event": "start", "payload": {}},
                      {"protocol_version": 1, "event": "start", "payload": {}, "run_id": "host-chosen"},
                      {"protocol_version": 1, "event": "feedback", "payload": {}}):
            with self.subTest(start=start):
                process = self.launch(start=False)
                self.send(process, start)
                final = self.until(process, "failed")
                self.assertEqual(final["payload"]["error_code"], "invalid_runner_start")
                self.assertEqual(process.wait(timeout=3), 1)

    def test_reader_checks_size_line_completion_and_object_payload(self):
        self.assertIsNone(read_message(io.BytesIO(b"")))
        self.assertEqual(read_message(io.BytesIO(b'{"event":"start"}\n')), {"event": "start"})
        for raw, limit in ((b'{}', 10), (b'{}\n', 2), (b'[]\n', 20), (b'null\n', 20), (b'\xff\n', 20)):
            with self.subTest(raw=raw), self.assertRaises(ProtocolError):
                read_message(io.BytesIO(raw), limit)

    def test_broken_output_before_started_releases_input_listener(self):
        class BrokenOutput:
            def write(self, _):
                raise BrokenPipeError("fictional closed host stream")

            def flush(self):
                pass

        created = []
        real_thread = threading.Thread

        def track_thread(*args, **kwargs):
            thread = real_thread(*args, **kwargs)
            created.append(thread)
            return thread

        def factory(payload, controller):
            return {"source": SessionInput(summary=fixture()), "profile": ModelProfile(),
                    "policy": OutputPolicy(save_submission=False), "context_key": "closed-output-host",
                    "executor": FakeExecutor()}

        bootstrap = io.BytesIO(b'{"protocol_version":1,"event":"start","payload":{}}\n')
        with patch("fbn.session_analysis.runner_protocol.threading.Thread", side_effect=track_thread):
            code = serve(factory, input_stream=bootstrap, output_stream=BrokenOutput())
        self.assertEqual(code, 1)
        listeners = [thread for thread in created if thread.name == "fbn-runner-input"]
        self.assertEqual(len(listeners), 1)
        self.assertFalse(listeners[0].is_alive(), "failed startup left the input listener blocked")


if __name__ == "__main__":
    if sys.argv[1:] == ["--fake-runner"]:
        raise SystemExit(fake_runner())
    unittest.main()
