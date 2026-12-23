"""One ephemeral host invocation around the canonical analysis workflow."""
from copy import deepcopy
import os
from pathlib import Path
import re
import tempfile
import threading
import time
import uuid

from .input import InputError
from .output_policy import default_submission_directory
from .submission import validate_feedback
from .workflow import FeedbackPending, WorkflowResult, run_session_analysis


PROTOCOL_VERSION = 1
_ACTIVE = set()
_ACTIVE_LOCK = threading.Lock()


class ProtocolError(InputError):
    def __init__(self, code="invalid_runner_message"):
        super().__init__(code, "failed")


def validate_command(message, run_id):
    """Strict host answers never contain source paths or selectable sessions."""
    if (type(message) is not dict or set(message) != {"protocol_version", "run_id", "event", "payload"}
            or type(message["protocol_version"]) is not int or message["protocol_version"] != PROTOCOL_VERSION
            or message["run_id"] != run_id or type(message["payload"]) is not dict):
        raise ProtocolError()
    payload = message["payload"]
    if message["event"] == "cancel":
        if payload:
            raise ProtocolError()
    elif message["event"] == "feedback":
        if set(payload) != {"request_id", "answers"} or not isinstance(payload["request_id"], str):
            raise ProtocolError()
        answers = payload["answers"]
        if answers is not None and (type(answers) is not dict or set(answers) != {"will_use", "happy_with_work", "worked_score"}):
            raise ProtocolError("invalid_feedback")
        try:
            validate_feedback(answers)
        except ValueError:
            raise ProtocolError("invalid_feedback") from None
    elif message["event"] == "verify":
        if (set(payload) != {"request_id", "source"} or not isinstance(payload["request_id"], str)
                or type(payload["source"]) is not dict):
            raise ProtocolError("invalid_verification")
    else:
        raise ProtocolError("unexpected_runner_message")
    return message


def neutral_preview(record):
    """The human rates original work before seeing automatic outcome labels."""
    return {"work_turns": record.get("timing", {}).get("work_turns"),
            "source_coverage": record.get("scope", {}).get("source_coverage"),
            "work_usage": deepcopy(record.get("work_usage", {}))}


def preflight_output(policy):
    """Probe only empty writes in the selected output parents, before evaluation."""
    policy.validate()
    destinations = []
    if policy.save_submission:
        destinations.append(Path(policy.submission_path).parent if policy.submission_path is not None
                            else default_submission_directory(policy.submission_root))
    if policy.save_private_archive:
        destinations.append(Path(policy.private_archive_path).parent)
    for directory in destinations:
        while not directory.exists() and directory != directory.parent:
            directory = directory.parent
        try:
            descriptor, filename = tempfile.mkstemp(prefix=".fbn-write-check-", dir=str(directory))
            try:
                os.close(descriptor)
            finally:
                os.unlink(filename)
        except PermissionError:
            raise InputError("output_permission_denied", "failed") from None
        except OSError:
            raise InputError("invalid_save_destination", "failed") from None
    if policy.save_submission:
        from . import upload_config
        if upload_config.load_settings().mode == "auto":
            try:
                upload_config.check_ledger_writable()
            except (OSError, upload_config.UploadConfigError):
                raise InputError("upload_history_permission_denied", "failed") from None


class InvocationController:
    """Own identity, feedback and publication once; never duplicate analysis."""

    def __init__(self, context_key, event_sink=None, feedback_handler=None, feedback_timeout=600,
                 upload_handler=None):
        if not isinstance(context_key, str) or not context_key:
            raise InputError("live_session_context_required", "failed")
        if type(feedback_timeout) not in (int, float) or not 0 < feedback_timeout <= 3600:
            raise InputError("invalid_feedback_timeout", "failed")
        self.run_id = str(uuid.uuid4())
        self.context_key = context_key
        self.event_sink = event_sink
        self.feedback_handler = feedback_handler
        self.feedback_timeout = feedback_timeout
        # Called once with the completed result, after publication is committed.
        # It returns the upload block; a failure there never changes the save.
        self.upload_handler = upload_handler
        self.cancel_event = threading.Event()
        self._condition = threading.Condition(threading.RLock())
        self._commit_lock = threading.RLock()
        self._abort = None
        self._request_id = None
        self._answer = None
        self._answered = False
        self._committed = False
        self._terminal = False
        self._result = None
        self._executing = False
        self._cancel_callbacks = []
        self._verify_id = None
        self._verification = None

    def _emit(self, event, payload):
        message = {"protocol_version": PROTOCOL_VERSION, "run_id": self.run_id,
                   "event": event, "payload": deepcopy(payload)}
        if self.event_sink is not None:
            self.event_sink(message)
        return message

    def checkpoint(self, stage):
        self.check_cancelled()
        self._emit("progress", {"stage": stage})

    def check_cancelled(self):
        if self.cancel_event.is_set():
            code, status = self._abort or ("cancelled", "deferred")
            raise InputError(code, status)

    def on_cancel(self, callback):
        with self._condition:
            self._cancel_callbacks.append(callback)
            if self.cancel_event.is_set():
                callback()

    def cancel(self, code="cancelled", status="deferred"):
        if not isinstance(code, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,80}", code):
            code = "cancelled"
        if status not in {"deferred", "failed"}:
            status = "deferred"
        with self._commit_lock:
            if self._committed or self._terminal:
                return False
            with self._condition:
                if self._abort is None:
                    self._abort = (code, status)
                self.cancel_event.set()
                self._condition.notify_all()
                callbacks = list(self._cancel_callbacks)
            for callback in callbacks:
                try:
                    callback()
                except Exception:
                    pass
            return True

    def publication(self, publish):
        """Cancellation before this lock prevents saving; after commit is final."""
        with self._commit_lock:
            self.check_cancelled()
            result = publish()
            self._committed = True
            return result

    def receive(self, message):
        command = validate_command(message, self.run_id)
        if command["event"] == "cancel":
            return self.cancel()
        with self._condition:
            payload = command["payload"]
            if command["event"] == "verify":
                if payload["request_id"] != self._verify_id or self._verification is not None or self._terminal:
                    raise ProtocolError("stale_verification")
                self._verification = deepcopy(payload["source"])
                self._condition.notify_all()
                return True
            if payload["request_id"] != self._request_id:
                raise ProtocolError("stale_feedback")
            answers = payload["answers"]
            if self._answered:
                if answers != self._answer:
                    raise ProtocolError("conflicting_feedback")
                return False
            if self._terminal or self.cancel_event.is_set():
                raise ProtocolError("stale_feedback")
            self._answer, self._answered = deepcopy(answers), True
            self._condition.notify_all()
            return True

    def _feedback(self, preview, questions):
        self.check_cancelled()
        with self._condition:
            if self._request_id is None:
                self._request_id = str(uuid.uuid4())
            request_id = self._request_id
        request = self._emit("feedback_required", {"request_id": request_id,
                             "questions": questions, "preview": neutral_preview(preview)})
        deadline = time.monotonic() + self.feedback_timeout
        if self.feedback_handler is not None:
            def provide():
                try:
                    answers = self.feedback_handler(deepcopy(request))
                    self.receive({"protocol_version": PROTOCOL_VERSION, "run_id": self.run_id,
                                  "event": "feedback", "payload": {"request_id": request_id, "answers": answers}})
                except FeedbackPending:
                    self.cancel("feedback_required")
                except InputError as error:
                    self.cancel(error.code, error.status)
                except Exception:
                    self.cancel("feedback_unavailable")
            threading.Thread(target=provide, daemon=True, name="fbn-feedback").start()
        with self._condition:
            while not self._answered:
                self.check_cancelled()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._condition.wait(remaining)
            if self._answered:
                self.check_cancelled()
                return deepcopy(self._answer)
        # Keep the publication-lock -> condition-lock order used by cancel;
        # never acquire those locks in reverse order on a timeout.
        self.cancel("feedback_required")
        self.check_cancelled()

    def request_source(self, timeout=30):
        """Ask a native host to reobserve the SAME boundary before publication.

        The source reply is private, travels only toward the runner, and is
        released as soon as its reader has consumed it.
        """
        self.check_cancelled()
        with self._condition:
            self._verify_id = str(uuid.uuid4())
            self._verification = None
            request_id = self._verify_id
        self._emit("verify_required", {"request_id": request_id})
        deadline = time.monotonic() + timeout
        with self._condition:
            try:
                while self._verification is None:
                    self.check_cancelled()
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise InputError("source_verification_unavailable")
                    self._condition.wait(remaining)
                self.check_cancelled()
                return deepcopy(self._verification)
            finally:
                self._verification = None
                self._verify_id = None

    def run(self, source, profile, policy, executor=None, attempts=2, max_chars=120000, upload_handler=None):
        if upload_handler is not None:
            self.upload_handler = upload_handler
        with self._condition:
            if self._result is not None:
                return deepcopy(self._result)
            if self._executing:
                raise InputError("invocation_already_running")
            self._executing = True
        acquired = False
        try:
            self._emit("started", {})
            with _ACTIVE_LOCK:
                if self.context_key in _ACTIVE:
                    raise InputError("invocation_already_running")
                _ACTIVE.add(self.context_key)
                acquired = True
            if executor is not None and hasattr(executor, "set_cancellation"):
                executor.set_cancellation(self.cancel_event)
            result = run_session_analysis(source, profile, policy, executor=executor,
                                          feedback_prompt=self._feedback, attempts=attempts,
                                          max_chars=max_chars, lifecycle=self)
        except InputError as error:
            result = WorkflowResult(error.status, error_code=error.code)
        except Exception:
            result = WorkflowResult("failed", error_code="invocation_failed")
        finally:
            if acquired:
                with _ACTIVE_LOCK:
                    _ACTIVE.discard(self.context_key)
        if result.status == "complete" and self.upload_handler is not None:
            try:
                result.upload = self.upload_handler(result.as_dict())
            except Exception:
                # The report may already be committed, and the remote state
                # may be ambiguous. Never describe this as failed evaluation.
                result.upload = {"mode": "unset", "status": "upload_failed",
                                 "confirmation": "unconfirmed", "file": result.saved_submission,
                                 "retry": "python3 -m fbn upload send FILE"}
        with self._condition:
            self._terminal = True
            self._result = deepcopy(result)
            self._condition.notify_all()
        self._emit("completed" if result.status == "complete" else result.status, result.as_dict())
        self._cancel_callbacks.clear()
        self._verification = None
        return deepcopy(result)
