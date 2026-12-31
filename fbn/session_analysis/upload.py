"""Send validated restricted submissions to the FBN upload service.

This module is application-layer code: capture, analysis and model transports
never import it. It sends only records that pass `validate_submission`, takes the
service address and key only from user settings or the environment, and reports
fixed status codes. Server messages, the key and request details never reach
output.
"""
from copy import copy, deepcopy
import json
from pathlib import Path
import re
import socket
import time
from http.client import HTTPException
import urllib.error
import urllib.request
import uuid

from . import upload_config as config
from .analysis.storage import fingerprint as report_fingerprint
from .submission import SCHEMA, SKILL_VERSION, SubmissionError, validate_submission


MAX_SUBMISSION_BYTES = 256 * 1024
MAX_RESPONSE_BYTES = 64 * 1024
SUBMISSIONS_PATH = "/api/v1/submissions"
WHOAMI_PATH = "/api/v1/whoami"
REJECTION_CODES = {"invalid_json", "not_a_submission", "unsupported_schema_version",
                   "invalid_structure", "invalid_consistency"}
ISSUE_CODES = {"type", "enum", "range", "format", "pattern", "length", "missing",
               "unknown_field", "count", "consistency"}
ISSUE_PATH = re.compile(r"(?:/[A-Za-z0-9_]{1,80}){0,12}")
RECEIPT_ID = re.compile(r"[A-Za-z0-9_-]{1,100}")
KEY_PREFIX = re.compile(r"flk_[A-Za-z0-9_-]{8}")
# Statuses after which the same file may be sent again later without risk:
# the service deduplicates a repeated revision.
RETRYABLE = {"unreachable", "rate_limited", "server_error", "unexpected_response"}

SHARE_QUESTION = {
    "field": "share",
    "question": "Upload this report to FBN?",
    "detail": ("Sends only the saved report: dates, model and settings, token and tool counts, "
               "outcome labels and your feedback answers. It never contains conversation text, quotes, "
               "file paths or session identifiers. The upload is linked to the account that owns your API key."),
    "answers": [{"value": "upload", "label": "Upload"}, {"value": "decline", "label": "Don't upload"}],
}
MODE_QUESTION = {
    "field": "upload_mode",
    "question": "How should FBN upload your reports?",
    "detail": ("FBN can send each saved report (no conversation text) to the FBN upload service, "
               "linked to the account that owns your API key. You can change this later with "
               "`python3 -m fbn upload mode`."),
    "answers": [{"value": "ask", "label": "Ask me each time"},
                {"value": "auto", "label": "Upload automatically"},
                {"value": "never", "label": "Never upload (keep local)"}],
}
SETUP_HINT = ("Run `python3 -m fbn login` from the FBN checkout (or `python3 scripts/fbn_upload.py login` "
              "from an extracted skill bundle) to connect your account in the browser. Where this computer has no "
              "browser, run `upload setup` (or `fbn_upload.py setup`) in your own terminal instead. "
              "Never paste an API key into a chat.")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect could carry the Authorization header to another host."""

    def redirect_request(self, *args, **kwargs):
        return None


def _block(mode, status, **extra):
    value = {"mode": mode or "unset", "status": status}
    value.update({key: item for key, item in extra.items() if item is not None})
    return value


class Uploader:
    """One configured client. The key stays inside this object."""

    def __init__(self, base_url, api_key, *, timeout=60, retries=3, max_wait=120, sleep=time.sleep,
                 retry_allowed=None):
        self._base_url = config.normalize_base_url(base_url)
        if not isinstance(api_key, str) or not config.API_KEY.fullmatch(api_key):
            raise config.UploadConfigError("invalid_api_key_format")
        self._api_key = api_key
        self.timeout, self.retries, self.max_wait, self._sleep = timeout, retries, max_wait, sleep
        self._retry_allowed = retry_allowed

    def __repr__(self):
        return "Uploader(%r)" % self._base_url

    def with_retry_guard(self, allowed):
        """Add this report's consent check without changing a reusable client."""
        client = copy(self)
        previous = self._retry_allowed
        client._retry_allowed = allowed if previous is None else lambda: previous() and allowed()
        return client

    def _request(self, method, path, body=None, content_type=None):
        request = urllib.request.Request(self._base_url + path, data=body, method=method)
        request.add_header("Authorization", "Bearer " + self._api_key)
        request.add_header("Accept", "application/json")
        request.add_header("User-Agent", "fbn-session-analysis/" + SKILL_VERSION)
        if content_type:
            request.add_header("Content-Type", content_type)
        opener = urllib.request.build_opener(_NoRedirect)
        try:
            with opener.open(request, timeout=self.timeout) as response:
                return response.status, response.headers, response.read(MAX_RESPONSE_BYTES)
        except urllib.error.HTTPError as error:
            try:
                return error.code, error.headers, error.read(MAX_RESPONSE_BYTES)
            finally:
                error.close()

    def _wait_for_retry(self, seconds):
        if self._retry_allowed is not None and not self._retry_allowed():
            return False
        self._sleep(seconds)
        # A request may already have reached the service. Preserve its outcome
        # if a new preference prevents another attempt.
        return self._retry_allowed is None or self._retry_allowed()

    def _attempts(self, method, path, body=None, content_type=None):
        """Return (status, headers, raw, failure) after the allowed retries."""
        delay = 2
        for attempt in range(self.retries + 1):
            last = attempt == self.retries
            try:
                status, headers, raw = self._request(method, path, body, content_type)
            except (OSError, HTTPException, socket.timeout, ValueError):
                if last or not self._wait_for_retry(delay):
                    return None, None, b"", "unreachable"
                delay *= 2
                continue
            if status == 429:
                try:
                    wait = int(headers.get("Retry-After", ""))
                except (TypeError, ValueError):
                    wait = 60
                if last or not 0 <= wait <= self.max_wait or not self._wait_for_retry(max(wait, 1)):
                    return status, headers, raw, "rate_limited"
                continue
            if status >= 500:
                if last or not self._wait_for_retry(delay):
                    return status, headers, raw, "server_error"
                delay *= 2
                continue
            return status, headers, raw, None
        return None, None, b"", "unreachable"

    def whoami(self):
        status, _headers, raw, failure = self._attempts("GET", WHOAMI_PATH)
        if failure:
            return {"status": failure}
        if status == 401:
            return {"status": "unauthorized"}
        body = _json(raw)
        if status == 200 and isinstance(body, dict) and isinstance(body.get("prefix"), str) \
                and KEY_PREFIX.fullmatch(body["prefix"]):
            return {"status": "ok", "prefix": body["prefix"]}
        return {"status": "unexpected_response"}

    def send(self, record):
        """Send one validated record; return a fixed-code result, never raising."""
        try:
            validate_submission(record)
            body = json.dumps(record, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        except (SubmissionError, ValueError, TypeError, KeyError, RecursionError):
            return {"status": "invalid_local"}
        if len(body) > MAX_SUBMISSION_BYTES:
            return {"status": "too_large"}
        record_id, revision = record["record_id"], record["revision"]
        boundary = "fbn-" + uuid.uuid4().hex
        payload = b"".join([
            ("--%s\r\n" % boundary).encode("ascii"),
            ('Content-Disposition: form-data; name="file"; filename="%s.json"\r\n' % record_id).encode("ascii"),
            b"Content-Type: application/json\r\n\r\n", body, ("\r\n--%s--\r\n" % boundary).encode("ascii")])
        status, _headers, raw, failure = self._attempts(
            "POST", SUBMISSIONS_PATH, payload, "multipart/form-data; boundary=" + boundary)
        result = {"record_id": record_id, "revision": revision}
        if failure:
            return dict(result, status=failure)
        body = _json(raw)
        if status in (200, 201):
            expected = "created" if status == 201 else "duplicate"
            if (isinstance(body, dict) and body.get("status") == expected and body.get("recordId") == record_id
                    and type(body.get("revision")) is int and body["revision"] == revision
                    and isinstance(body.get("id"), str)
                    and RECEIPT_ID.fullmatch(body["id"])):
                return dict(result, status="uploaded" if status == 201 else "duplicate", receipt_id=body["id"])
            return dict(result, status="unexpected_response")
        if status == 409:
            code = _response_code(body)
            return dict(result, status=code if code in {"stale_revision", "revision_conflict"} else "conflict")
        if status == 422:
            code = _response_code(body)
            issues = []
            for issue in (body.get("issues") if isinstance(body, dict) and isinstance(body.get("issues"), list) else [])[:20]:
                if (isinstance(issue, dict) and isinstance(issue.get("path"), str) and ISSUE_PATH.fullmatch(issue["path"])
                        and _response_code(issue) in ISSUE_CODES):
                    issues.append({"path": issue["path"], "code": issue["code"]})
            return dict(result, status="rejected", rejection_code=code if code in REJECTION_CODES else "unknown",
                        issues=issues)
        known = {401: "unauthorized", 413: "too_large", 400: "request_rejected", 405: "request_rejected",
                 415: "request_rejected"}
        return dict(result, status=known.get(status, "unexpected_response"))


def _response_code(entry):
    code = entry.get("code") if isinstance(entry, dict) else None
    return code if isinstance(code, str) else None


def _json(raw):
    try:
        return json.loads(raw.decode("utf-8")) if raw else None
    except (UnicodeError, ValueError, RecursionError):
        return None


def configured_uploader(environ=None, **options):
    """Return (uploader, settings) or (None, settings) when setup is incomplete."""
    settings = config.load_settings(environ)
    key, _source = config.read_api_key(environ)
    if key is None or settings.base_url is None:
        return None, settings
    return Uploader(settings.base_url, key, **options), settings


IN_SESSION = {"timeout": 30, "retries": 2, "max_wait": 30}


def send_record(record, *, environ=None, uploader=None, settings=None, expected_mode=None, **options):
    """Send one record with the configured service and update the ledger."""
    if expected_mode is not None:
        def retry_allowed():
            return config.load_settings(environ).mode == expected_mode

        if uploader is None:
            options["retry_allowed"] = retry_allowed
        elif isinstance(uploader, Uploader):
            uploader = uploader.with_retry_guard(retry_allowed)

    result = _send_with_history(record, environ, uploader, settings, expected_mode, options)
    # A last attempt, rejected key or receipt can arrive after the user
    # revokes consent. Keep the outcome but suppress obsolete login advice.
    if expected_mode is not None:
        current = config.load_settings(environ).mode
        if current != expected_mode and result["status"] in {"unauthorized", "setup_incomplete"}:
            return _block(current, "upload_mode_changed")
        result["mode"] = current or "unset"
    return result


def _send_with_history(record, environ, uploader, settings, expected_mode, options):
    if uploader is None:
        uploader, settings = configured_uploader(environ, **options)
    elif expected_mode is not None or settings is None:
        settings = config.load_settings(environ)
    if expected_mode is not None and settings.mode != expected_mode:
        return _block(settings.mode, "upload_mode_changed")
    if uploader is None:
        return _block(settings.mode, "setup_incomplete", missing=settings.missing, hint=SETUP_HINT)
    # Do not send when the history cannot be written. In particular, DSH
    # workspace access may allow the report but deny the user config folder.
    history_writable = True
    try:
        config.check_ledger_writable(environ)
    except (OSError, config.UploadConfigError):
        history_writable = False
    # Check even on a failed probe. A newer Never choice also invalidates
    # recovery advice that would otherwise be based on an earlier preference.
    if expected_mode is not None:
        settings = config.load_settings(environ)
        if settings.mode != expected_mode:
            return _block(settings.mode, "upload_mode_changed")
    if not history_writable:
        return _block(settings.mode, "upload_history_permission_denied",
                      record_id=record.get("record_id"), revision=record.get("revision"),
                      history_status="not_recorded", confirmation="not_attempted")
    sent = uploader.send(record)
    extra = {key: sent.get(key) for key in ("record_id", "receipt_id", "revision", "rejection_code", "issues")}
    if sent.get("revision") is not None:
        try:
            config.record_upload(sent["record_id"], sent["revision"], sent["status"], sent.get("receipt_id"), environ)
        except (OSError, config.UploadConfigError):
            # Remote acceptance is independent of the local ledger. Returning
            # the receipt prevents a committed report from looking like failed
            # evaluation. Re-send ONLY that saved record/revision if needed.
            extra["history_status"] = "not_recorded"
    if sent["status"] in config.CONFIRMED:
        extra["confirmation"] = "confirmed"
    elif sent["status"] in RETRYABLE:
        extra["confirmation"] = "unconfirmed"
    if sent["status"] == "unauthorized":
        extra["hint"] = SETUP_HINT
    return _block(settings.mode, sent["status"], **extra)


def read_submission_file(path):
    """Load a saved file and accept it only as a valid restricted submission."""
    try:
        path = Path(path)
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_SUBMISSION_BYTES * 4:
            raise ValueError()
        record = json.loads(path.read_bytes())
        if type(record) is not dict or record.get("schema") != SCHEMA:
            raise ValueError()
        validate_submission(record)
        return record
    except (OSError, ValueError, UnicodeError, SubmissionError, RecursionError):
        return None


def _send_reviewed(record, fingerprint, path, *, environ, uploader, settings, interactive, explicit=False):
    """Bind recovery to the same validated report, even without a receipt."""
    options = IN_SESSION if interactive else {}
    block = send_record(record, environ=environ, uploader=uploader, settings=settings,
                        expected_mode=None if explicit else settings.mode, **options)
    retry = (block["status"] in RETRYABLE or block["status"] == "upload_history_permission_denied"
             or (block.get("confirmation") == "confirmed" and block.get("history_status") == "not_recorded"))
    if retry or block["status"] in {"setup_incomplete", "unauthorized"}:
        block["fingerprint"] = fingerprint
        if path is not None:
            block["file"] = str(path)
        if retry and path is not None and block["mode"] in {"ask", "auto"}:
            block["retry"] = "python3 -m fbn upload retry FILE --fingerprint FINGERPRINT"
    return block


def send_saved_file(path, *, environ=None):
    """An explicit standalone send reviews the file as it is now. Bind any retry to that snapshot."""
    record = read_submission_file(path)
    if record is None:
        return _block(config.load_settings(environ).mode, "invalid_local")
    return _send_reviewed(record, report_fingerprint(record), path, environ=environ, uploader=None,
                          settings=None, interactive=False, explicit=True)


def after_save(result, *, interactive, explicit=False, environ=None, uploader=None):
    """Decide what happens to a just-saved submission; return the upload block.

    interactive: an in-session run where the host can ask a question.
    explicit: the user asked for this run's upload (`--upload`), overriding the mode.
    """
    settings = config.load_settings(environ)
    mode = settings.mode
    saved = result.get("saved_submission") if isinstance(result, dict) else None
    if not isinstance(result, dict) or result.get("status") != "complete" or not saved:
        return _block(mode, "not_saved")
    if not explicit and (mode == "never" or not interactive):
        return _block(mode, "off")

    record = read_submission_file(saved)
    if record is None:
        return _block(mode, "invalid_local")
    # Hosts that only supply a path start the review from this validated snapshot.
    fingerprint = report_fingerprint(result.get("submission", record))
    if fingerprint != report_fingerprint(record):
        return _block(mode, "submission_changed")
    if not explicit and mode is None:
        return _block(mode, "setup_required", question=deepcopy(MODE_QUESTION), file=saved, fingerprint=fingerprint)
    if not explicit and mode == "ask":
        return _block(mode, "awaiting_decision", question=deepcopy(SHARE_QUESTION), file=saved, fingerprint=fingerprint)
    return _send_reviewed(record, fingerprint, saved, environ=environ, uploader=uploader, settings=settings,
                          interactive=interactive, explicit=explicit)


def _reviewed_file(path, fingerprint):
    """Read once, before changing preferences or history. Send this exact object."""
    if not isinstance(fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
        return None, "invalid_decision"
    record = read_submission_file(path)
    if record is None:
        return None, "invalid_local"
    if report_fingerprint(record) != fingerprint:
        return None, "submission_changed"
    return record, None


def retry_reviewed(path, *, fingerprint=None, environ=None, uploader=None, interactive=True):
    """Retry a previously approved upload without answering a new share question."""
    record, error = _reviewed_file(path, fingerprint)
    settings = config.load_settings(environ)
    if error:
        return _block(settings.mode, error)
    if settings.mode not in {"ask", "auto"}:
        return _block(settings.mode, "upload_mode_changed")
    return _send_reviewed(record, fingerprint, path, environ=environ, uploader=uploader, settings=settings,
                          interactive=interactive)


def apply_decision(path, field, value, *, fingerprint=None, environ=None, uploader=None, interactive=True):
    """Apply a choice only while both the report and the question remain current."""
    record, error = _reviewed_file(path, fingerprint)
    settings = config.load_settings(environ)
    if error:
        return _block(settings.mode, error)
    if field == MODE_QUESTION["field"] and value in config.MODES:
        if settings.mode is not None:
            return _block(settings.mode, "upload_mode_changed")
        settings = config.save_settings(mode=value, environ=environ, only_if_unset=True)
        if settings is None or settings.mode != value:
            return _block(config.load_settings(environ).mode, "upload_mode_changed")
        if value == "never":
            return _block("never", "off")
        if value == "ask":
            return _block("ask", "awaiting_decision", question=deepcopy(SHARE_QUESTION), file=str(path),
                          fingerprint=fingerprint)
    elif field != SHARE_QUESTION["field"] or value not in {"upload", "decline"}:
        return _block(settings.mode, "invalid_decision")
    elif settings.mode != "ask":
        return _block(settings.mode, "upload_mode_changed")
    if value == "decline":
        try:
            config.record_upload(record["record_id"], record["revision"], "declined", environ=environ)
        except (OSError, config.UploadConfigError):
            return _block(settings.mode, "declined", history_status="not_recorded", file=str(path))
        return _block(settings.mode, "declined")
    return _send_reviewed(record, fingerprint, path, environ=environ, uploader=uploader, settings=settings,
                          interactive=interactive)


def after_feedback(record, *, path=None, environ=None, uploader=None):
    """Follow a confirmed upload only in auto mode. Recovery requires the revision's saved path."""
    settings = config.load_settings(environ)
    previous = config.confirmed_revision(record.get("record_id"), environ)
    if previous is None or previous >= record.get("revision", 0):
        return _block(settings.mode, "off")
    if settings.mode != "auto":
        return _block(settings.mode, "revision_not_uploaded")
    return _send_reviewed(record, report_fingerprint(record), path, environ=environ, uploader=uploader,
                          settings=settings, interactive=False)


def answer_value(question, label):
    """Map a host-rendered option label back to its value; None if unknown."""
    for answer in question.get("answers", []):
        if answer.get("label") == label:
            return answer.get("value")
    return None


def resolve_interactively(block, choose, *, environ=None, uploader=None, limit=3):
    """For in-process hosts: ask each pending question through `choose`.

    `choose(question)` returns an answer value, or None when the person dismissed
    the prompt. A dismissal stops the loop; nothing is sent.
    """
    for _ in range(limit):
        if block.get("status") not in {"awaiting_decision", "setup_required"}:
            return block
        try:
            value = choose(deepcopy(block["question"]))
        except Exception:
            value = None
        if value is None:
            return _block(block.get("mode"), "no_answer")
        block = apply_decision(block["file"], block["question"]["field"], value,
                               fingerprint=block.get("fingerprint"), environ=environ, uploader=uploader)
    return block


def pending_files(root=None, environ=None):
    """Saved submissions under the dated folders whose revision is not confirmed."""
    from .output_policy import default_submission_directory
    base = Path(root).expanduser().absolute() if root else default_submission_directory().parent
    ledger = config.read_ledger(environ)
    rows = []
    for path in sorted(base.glob("task-summary-*/*.json")):
        record = read_submission_file(path)
        if record is None:
            continue
        entry = ledger.get(record["record_id"])
        confirmed = config.confirmed_revision_of(entry)
        if confirmed is None or confirmed < record["revision"]:
            rows.append({"file": str(path), "revision": record["revision"],
                         "last_status": entry.get("status") if entry else None})
    return rows
