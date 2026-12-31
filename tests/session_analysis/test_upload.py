"""Upload settings, client, decisions and command, against a loopback fictional service."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import threading
import unittest
from unittest import mock

from fbn.session_analysis import upload, upload_cli, upload_config as config
from fbn.session_analysis.config import resolve_profile
from fbn.session_analysis.submission import attach_feedback, build_submission


FAKE_KEY = "flk_" + "a" * 43
CLOSED_SERVICE = "http://127.0.0.1:9"


def fictional_record():
    return build_submission({}, {"schema": "fbn-session-analytics-1", "quality": {"processing_status": "complete"}},
                            resolve_profile(), [])


def created(request, record=None):
    sent = json.loads(_file_part(request["body"]))
    return {"id": "cmfictional01", "recordId": sent["record_id"], "revision": sent["revision"],
            "status": "created", "sizeBytes": 10, "createdAt": "2026-01-01T00:00:00.000Z"}


def duplicate(request):
    return dict(created(request), status="duplicate")


def _file_part(body):
    head, _separator, rest = body.partition(b"\r\n\r\n")
    return rest.rsplit(b"\r\n--", 1)[0]


class FakeService:
    """Answers each request with the next scripted (status, headers, payload)."""

    def __init__(self, responses):
        self.responses, self.requests = list(responses), []
        service = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def _answer(self):
                length = int(self.headers.get("Content-Length") or 0)
                request = {"method": self.command, "path": self.path, "headers": dict(self.headers),
                           "body": self.rfile.read(length) if length else b""}
                service.requests.append(request)
                status, headers, payload = service.responses.pop(0) if service.responses else (500, {}, {"error": "x"})
                payload = payload(request) if callable(payload) else payload
                data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _answer

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        # The default interval makes every shutdown wait half a second.
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.server.server_port

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class UploadTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        # Never the built-in service: a closed port until a test starts its fake service.
        self.environ = {"FBN_CONFIG_DIR": str(self.root / "config"), "FBN_BASE_URL": CLOSED_SERVICE}
        self.sleeps = []

    def service(self, *responses):
        fake = FakeService(responses)
        self.addCleanup(fake.close)
        self.environ.update({"FBN_BASE_URL": fake.url, "FBN_API_KEY": FAKE_KEY})
        return fake

    def uploader(self, fake, **options):
        return upload.Uploader(fake.url, FAKE_KEY, sleep=self.sleeps.append, **options)

    def saved(self, record=None, folder="task-summary-2026-01-01", name="session-one.json"):
        path = self.root / "data" / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(record or fictional_record()))
        return path


class SettingsTests(UploadTestCase):
    def test_service_address_requires_https_except_loopback(self):
        self.assertEqual(config.normalize_base_url("https://fbn.example/"), "https://fbn.example")
        self.assertEqual(config.normalize_base_url("http://127.0.0.1:8080"), "http://127.0.0.1:8080")
        for value, code in (("http://fbn.example", "https_required"), ("https://fbn.example/api", "invalid_base_url"),
                            ("https://user:pw" + "@" + "fbn.example", "invalid_base_url"), ("ftp://fbn.example", "invalid_base_url"),
                            ("https://fbn.example?x=1", "invalid_base_url")):
            with self.assertRaises(config.UploadConfigError) as raised:
                config.normalize_base_url(value)
            self.assertEqual(str(raised.exception), code)

    def test_mode_address_and_key_persist_separately_and_owner_only(self):
        self.environ.pop("FBN_BASE_URL")  # No request is made; read the stored address.
        self.assertIsNone(config.load_settings(self.environ).mode)
        config.save_settings(mode="ask", base_url="https://fbn.example", environ=self.environ)
        config.store_api_key(FAKE_KEY, self.environ)
        settings = config.load_settings(self.environ)
        self.assertEqual((settings.mode, settings.base_url, settings.key_source), ("ask", "https://fbn.example", "file"))
        folder = self.root / "config"
        self.assertNotIn(FAKE_KEY, (folder / "upload.json").read_text())
        self.assertEqual(stat.S_IMODE((folder / "credentials.json").stat().st_mode), 0o600)
        self.assertNotIn(FAKE_KEY, json.dumps(settings.public()))
        self.assertTrue(config.remove_api_key(self.environ))
        self.assertEqual(config.load_settings(self.environ).key_source, "missing")

    def test_built_in_service_and_stored_overrides(self):
        environ = {"FBN_CONFIG_DIR": self.environ["FBN_CONFIG_DIR"]}
        settings = config.load_settings(environ)
        self.assertEqual((settings.base_url, settings.base_url_source), ("https://benchmark.flock.io", "default"))
        self.assertEqual(settings.public()["service"], "benchmark.flock.io")
        self.assertEqual(config.normalize_base_url(config.DEFAULT_BASE_URL), config.DEFAULT_BASE_URL)
        config.save_settings(base_url="http://127.0.0.1:8080", environ=environ)
        self.assertEqual(config.load_settings(environ).base_url_source, "settings")
        config.save_settings(base_url="https://benchmark.flock.io/", environ=environ)
        self.assertEqual(config.load_settings(environ).base_url_source, "default")
        self.assertIsNone(json.loads((self.root / "config" / "upload.json").read_text())["base_url"])
        invalid = config.load_settings(dict(environ, FBN_BASE_URL="http://fbn.example"))
        self.assertEqual((invalid.base_url, invalid.base_url_source), (None, "invalid_env"))

    def test_environment_key_wins_and_malformed_keys_are_never_used(self):
        config.store_api_key(FAKE_KEY, self.environ)
        self.assertEqual(config.read_api_key(dict(self.environ, FBN_API_KEY="not-a-key")), (None, "invalid"))
        with self.assertRaises(config.UploadConfigError):
            config.store_api_key("flk_short", self.environ)


class UploaderTests(UploadTestCase):
    def test_created_receipt_and_request_shape(self):
        fake = self.service((201, {}, created))
        record = fictional_record()
        result = self.uploader(fake).send(record)
        self.assertEqual(result["status"], "uploaded")
        self.assertEqual(result["receipt_id"], "cmfictional01")
        request = fake.requests[0]
        self.assertEqual((request["method"], request["path"]), ("POST", "/api/v1/submissions"))
        self.assertEqual(request["headers"]["Authorization"], "Bearer " + FAKE_KEY)
        self.assertIn("multipart/form-data; boundary=", request["headers"]["Content-Type"])
        self.assertIn(('filename="%s.json"' % record["record_id"]).encode(), request["body"])
        self.assertEqual(json.loads(_file_part(request["body"])), record)

    def test_service_outcomes_map_to_fixed_codes_without_echoing_values(self):
        record = fictional_record()
        cases = [
            ((200, {}, duplicate), "duplicate"),
            ((409, {}, {"error": "x", "code": "stale_revision"}), "stale_revision"),
            ((409, {}, {"error": "x", "code": "revision_conflict"}), "revision_conflict"),
            ((401, {}, {"error": "Invalid API key."}), "unauthorized"),
            ((413, {}, {"error": "too big"}), "too_large"),
            ((415, {}, {"error": "x"}), "request_rejected"),
        ]
        for response, expected in cases:
            with self.subTest(expected):
                fake = self.service(response)
                self.assertEqual(self.uploader(fake).send(record)["status"], expected)
        fake = self.service((422, {}, {"error": "PRIVATE_MESSAGE", "code": "invalid_structure", "issues": [
            {"path": "/analytics/outcomes", "code": "unknown_field"},
            {"path": "/PRIVATE VALUE with spaces", "code": "type"},
            {"path": "/timing", "code": "not-a-code"}]}))
        result = self.uploader(fake).send(record)
        self.assertEqual((result["status"], result["rejection_code"]), ("rejected", "invalid_structure"))
        self.assertEqual(result["issues"], [{"path": "/analytics/outcomes", "code": "unknown_field"}])
        self.assertNotIn("PRIVATE", json.dumps(result))

    def test_rate_limit_waits_only_for_a_bounded_retry_after(self):
        fake = self.service((429, {"Retry-After": "1"}, {"error": "x"}), (201, {}, created))
        self.assertEqual(self.uploader(fake).send(fictional_record())["status"], "uploaded")
        self.assertEqual(self.sleeps, [1])
        fake = self.service((429, {"Retry-After": "999"}, {"error": "x"}))
        self.sleeps.clear()
        self.assertEqual(self.uploader(fake, max_wait=60).send(fictional_record())["status"], "rate_limited")
        self.assertEqual((self.sleeps, len(fake.requests)), ([], 1))

    def test_server_errors_back_off_then_stop(self):
        fake = self.service((500, {}, {}), (503, {}, {}), (201, {}, created))
        self.assertEqual(self.uploader(fake).send(fictional_record())["status"], "uploaded")
        self.assertEqual(self.sleeps, [2, 4])
        fake = self.service(*[(500, {}, {})] * 4)
        self.sleeps.clear()
        self.assertEqual(self.uploader(fake).send(fictional_record())["status"], "server_error")
        self.assertEqual((self.sleeps, len(fake.requests)), ([2, 4, 8], 4))

    def test_unreachable_service_is_reported_after_retries(self):
        fake = self.service()
        url = fake.url
        fake.close()
        result = upload.Uploader(url, FAKE_KEY, retries=1, timeout=2, sleep=self.sleeps.append).send(fictional_record())
        self.assertEqual((result["status"], self.sleeps), ("unreachable", [2]))

    def test_redirects_are_not_followed_so_the_key_stays_with_the_service(self):
        target = self.service((201, {}, created))
        fake = self.service((302, {"Location": target.url + "/elsewhere"}, {}))
        self.assertEqual(self.uploader(fake).send(fictional_record())["status"], "unexpected_response")
        self.assertEqual(target.requests, [])

    def test_invalid_records_and_mismatched_receipts_are_rejected(self):
        fake = self.service((201, {}, lambda request: dict(created(request), recordId="other")))
        self.assertEqual(self.uploader(fake).send({"schema": "fbn-private-session-archive-1"})["status"], "invalid_local")
        self.assertEqual(fake.requests, [])
        self.assertEqual(self.uploader(fake).send(fictional_record())["status"], "unexpected_response")

    def test_key_never_appears_in_results_or_representation(self):
        fake = self.service((401, {}, {"error": FAKE_KEY}), (500, {}, {}))
        client = self.uploader(fake, retries=0)
        outputs = [client.send(fictional_record()), client.send(fictional_record()), client.whoami(), repr(client)]
        self.assertNotIn(FAKE_KEY, json.dumps(outputs, default=str))

    def test_whoami_returns_only_the_public_prefix(self):
        fake = self.service((200, {}, {"prefix": "flk_abcdefgh"}), (401, {}, {"error": "x"}))
        client = self.uploader(fake)
        self.assertEqual(client.whoami(), {"status": "ok", "prefix": "flk_abcdefgh"})
        self.assertEqual(client.whoami(), {"status": "unauthorized"})
        self.assertEqual(fake.requests[0]["path"], "/api/v1/whoami")


class DecisionTests(UploadTestCase):
    def complete(self, path):
        return {"status": "complete", "saved_submission": str(path)}

    def test_auto_upload_with_saved_key_targets_production_by_default(self):
        environ = {"FBN_CONFIG_DIR": self.environ["FBN_CONFIG_DIR"]}
        config.save_settings(mode="auto", environ=environ)
        config.store_api_key(FAKE_KEY, environ)
        record = fictional_record()
        path = self.saved(record)
        # Capture the final request without ever opening a network connection.
        with mock.patch("urllib.request.build_opener") as build:
            opener = build.return_value
            response = opener.open.return_value.__enter__.return_value
            response.status = 201
            response.read.return_value = json.dumps({
                "status": "created", "id": "fictional", "recordId": record["record_id"],
                "revision": record["revision"],
            }).encode()
            result = upload.after_save(self.complete(path), interactive=True, environ=environ)
        self.assertEqual(result["status"], "uploaded")
        opener.open.assert_called_once()
        request = opener.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://benchmark.flock.io/api/v1/submissions")
        self.assertEqual(request.get_header("Authorization"), "Bearer " + FAKE_KEY)

    def test_modes_decide_after_an_in_session_save(self):
        fake = self.service((201, {}, created))
        path = self.saved()
        unset = upload.after_save(self.complete(path), interactive=True, environ=self.environ)
        self.assertEqual((unset["status"], unset["question"]["field"]), ("setup_required", "upload_mode"))
        self.assertEqual(upload.after_save(self.complete(path), interactive=False, environ=self.environ)["status"], "off")
        config.save_settings(mode="ask", environ=self.environ)
        asked = upload.after_save(self.complete(path), interactive=True, environ=self.environ)
        self.assertEqual((asked["status"], asked["question"]["field"], asked["file"]), ("awaiting_decision", "share", str(path)))
        config.save_settings(mode="never", environ=self.environ)
        self.assertEqual(upload.after_save(self.complete(path), interactive=True, environ=self.environ)["status"], "off")
        self.assertEqual(fake.requests, [])
        config.save_settings(mode="auto", environ=self.environ)
        sent = upload.after_save(self.complete(path), interactive=True, environ=self.environ)
        self.assertEqual((sent["status"], sent["mode"]), ("uploaded", "auto"))
        record = json.loads(path.read_text())
        self.assertEqual(config.confirmed_revision(record["record_id"], self.environ), record["revision"])

    def test_previews_and_failed_runs_never_upload(self):
        fake = self.service((201, {}, created))
        config.save_settings(mode="auto", environ=self.environ)
        for result in ({"status": "complete", "saved_submission": None}, {"status": "failed"}):
            self.assertEqual(upload.after_save(result, interactive=True, environ=self.environ)["status"], "not_saved")
        self.assertEqual(fake.requests, [])

    def test_explicit_batch_upload_is_per_run_consent(self):
        fake = self.service((201, {}, created))
        config.save_settings(mode="never", environ=self.environ)
        sent = upload.after_save(self.complete(self.saved()), interactive=False, explicit=True, environ=self.environ)
        self.assertEqual((sent["status"], len(fake.requests)), ("uploaded", 1))

    def test_missing_setup_is_reported_without_a_request(self):
        config.save_settings(mode="auto", environ=self.environ)
        result = upload.after_save(self.complete(self.saved()), interactive=True, environ=self.environ)
        self.assertEqual((result["status"], result["missing"]), ("setup_incomplete", ["api_key"]))
        self.assertIn("own terminal", result["hint"])

    def test_answers_drive_the_state_machine(self):
        fake = self.service((201, {}, created))
        path = self.saved()
        then = upload.apply_decision(path, "upload_mode", "ask", environ=self.environ)
        self.assertEqual((then["status"], then["question"]["field"]), ("awaiting_decision", "share"))
        self.assertEqual(config.load_settings(self.environ).mode, "ask")
        self.assertEqual(upload.apply_decision(path, "share", "decline", environ=self.environ)["status"], "declined")
        self.assertEqual(fake.requests, [])
        self.assertEqual(upload.apply_decision(path, "share", "upload", environ=self.environ)["status"], "uploaded")
        self.assertEqual(upload.apply_decision(path, "upload_mode", "never", environ=self.environ)["status"], "off")
        self.assertEqual(upload.apply_decision(path, "share", "yes-please", environ=self.environ)["status"], "invalid_decision")
        self.assertEqual(len(fake.requests), 1)

    def test_initial_history_denial_does_not_send_and_recovery_uses_saved_record(self):
        fake = self.service((201, {}, created))
        config.save_settings(mode="auto", environ=self.environ)
        path = self.saved()
        record = json.loads(path.read_text())
        with mock.patch.object(config, "check_ledger_writable", side_effect=PermissionError()):
            result = upload.after_save(self.complete(path), interactive=True, environ=self.environ)
        self.assertEqual(result["status"], "upload_history_permission_denied")
        self.assertEqual(result["confirmation"], "not_attempted")
        self.assertEqual(result["file"], str(path))
        self.assertEqual(result["record_id"], record["record_id"])
        self.assertEqual(fake.requests, [])
        self.assertEqual(upload.send_record(upload.read_submission_file(path), environ=self.environ)["status"], "uploaded")
        self.assertEqual(len(fake.requests), 1)

    def test_remote_acceptance_survives_ledger_failure_and_retry_is_duplicate(self):
        fake = self.service((201, {}, created), (200, {}, duplicate))
        config.save_settings(mode="auto", environ=self.environ)
        path = self.saved()
        record = json.loads(path.read_text())
        with mock.patch.object(config, "record_upload", side_effect=PermissionError("private path")):
            result = upload.after_save(self.complete(path), interactive=True, environ=self.environ)
        self.assertEqual(result["status"], "uploaded")
        self.assertEqual(result["confirmation"], "confirmed")
        self.assertEqual(result["receipt_id"], "cmfictional01")
        self.assertEqual(result["history_status"], "not_recorded")
        self.assertEqual(result["file"], str(path))
        self.assertEqual((result["record_id"], result["revision"]), (record["record_id"], record["revision"]))
        self.assertNotIn("private path", json.dumps(result))
        self.assertEqual(config.read_ledger(self.environ), {})
        retried = upload.send_record(upload.read_submission_file(path), environ=self.environ)
        self.assertEqual(retried["status"], "duplicate")
        self.assertEqual(len(fake.requests), 2)
        self.assertEqual(json.loads(_file_part(fake.requests[0]["body"])),
                         json.loads(_file_part(fake.requests[1]["body"])))
        self.assertEqual(config.confirmed_revision(record["record_id"], self.environ), record["revision"])

    def test_lost_confirmation_stays_unconfirmed_and_retry_uses_same_revision(self):
        # A response may be lost or malformed after the remote write. The
        # later duplicate confirms the same saved record, not a second evaluation.
        fake = self.service((201, {}, {"status": "created"}), (200, {}, duplicate))
        config.save_settings(mode="auto", environ=self.environ)
        path = self.saved()
        result = upload.after_save(self.complete(path), interactive=True, environ=self.environ)
        self.assertEqual(result["status"], "unexpected_response")
        self.assertEqual(result["confirmation"], "unconfirmed")
        self.assertEqual(result["file"], str(path))
        record = upload.read_submission_file(path)
        self.assertIsNone(config.confirmed_revision(record["record_id"], self.environ))
        self.assertEqual(upload.send_record(record, environ=self.environ)["status"], "duplicate")
        self.assertEqual(json.loads(_file_part(fake.requests[0]["body"])), json.loads(_file_part(fake.requests[1]["body"])))

    def test_choosing_auto_sends_this_summary(self):
        fake = self.service((201, {}, created))
        result = upload.apply_decision(self.saved(), "upload_mode", "auto", environ=self.environ)
        self.assertEqual((result["status"], result["mode"], len(fake.requests)), ("uploaded", "auto", 1))

    def test_dismissal_sends_nothing(self):
        fake = self.service((201, {}, created))
        config.save_settings(mode="ask", environ=self.environ)
        block = upload.after_save(self.complete(self.saved()), interactive=True, environ=self.environ)
        self.assertEqual(upload.resolve_interactively(block, lambda _q: None, environ=self.environ)["status"], "no_answer")
        self.assertEqual(fake.requests, [])
        asked = []
        result = upload.resolve_interactively(block, lambda q: asked.append(q["field"]) or "upload", environ=self.environ)
        self.assertEqual((result["status"], asked), ("uploaded", ["share"]))

    def test_later_feedback_revision_follows_an_upload_only_in_auto_mode(self):
        fake = self.service((201, {}, created), (201, {}, created))
        record = fictional_record()
        self.assertEqual(upload.after_feedback(record, environ=self.environ)["status"], "off")
        config.save_settings(mode="auto", environ=self.environ)
        upload.send_record(record, environ=self.environ)
        revised = attach_feedback(record, {"will_use": True, "happy_with_work": None, "worked_score": 4})
        config.save_settings(mode="ask", environ=self.environ)
        self.assertEqual(upload.after_feedback(revised, environ=self.environ)["status"], "revision_not_uploaded")
        config.save_settings(mode="auto", environ=self.environ)
        self.assertEqual(upload.after_feedback(revised, environ=self.environ)["status"], "uploaded")
        self.assertEqual(json.loads(_file_part(fake.requests[-1]["body"]))["revision"], revised["revision"])

    def test_a_failed_newer_revision_keeps_the_earlier_confirmation(self):
        fake = self.service((201, {}, created), (422, {}, {"error": "x", "code": "invalid_structure", "issues": []}),
                            (201, {}, created))
        config.save_settings(mode="auto", environ=self.environ)
        record = fictional_record()
        self.assertEqual(upload.send_record(record, environ=self.environ)["status"], "uploaded")
        second = attach_feedback(record, {"will_use": True, "happy_with_work": None, "worked_score": 4})
        self.assertEqual(upload.after_feedback(second, environ=self.environ)["status"], "rejected")
        self.assertEqual(config.confirmed_revision(record["record_id"], self.environ), record["revision"])
        self.assertEqual(config.read_ledger(self.environ)[record["record_id"]]["status"], "rejected")
        config.record_upload(record["record_id"], record["revision"], "server_error", environ=self.environ)
        self.assertEqual(config.read_ledger(self.environ)[record["record_id"]]["revision"], second["revision"])
        third = attach_feedback(second, {"will_use": False, "happy_with_work": None, "worked_score": 2})
        self.assertEqual(upload.after_feedback(third, environ=self.environ)["status"], "uploaded")
        self.assertEqual(config.confirmed_revision(record["record_id"], self.environ), third["revision"])
        self.assertEqual(len(fake.requests), 3)

    def test_pending_lists_unconfirmed_latest_revisions(self):
        self.service((201, {}, created))
        first, second = self.saved(name="one.json"), self.saved(name="two.json")
        upload.apply_decision(first, "share", "upload", environ=self.environ)
        upload.apply_decision(second, "share", "decline", environ=self.environ)
        rows = upload.pending_files(self.root / "data", self.environ)
        self.assertEqual([(Path(row["file"]).name, row["last_status"]) for row in rows], [("two.json", "declined")])


class CommandTests(UploadTestCase):
    def run_command(self, *argv, stdin=None):
        output = io.StringIO()
        code = upload_cli.main(list(argv), environ=self.environ, stdin=stdin or io.StringIO(), stdout=output)
        return code, output.getvalue()

    def test_status_mode_send_and_decide_print_json_without_the_key(self):
        self.service((201, {}, created), (200, {}, duplicate))
        path = self.saved()
        code, text = self.run_command("mode", "auto")
        self.assertEqual((code, json.loads(text)["mode"]), (0, "auto"))
        code, text = self.run_command("status")
        status = json.loads(text)
        self.assertEqual((status["api_key"], status["missing"]), ("env", []))
        code, text = self.run_command("send", str(path))
        self.assertEqual((code, json.loads(text)["results"][0]["status"]), (0, "uploaded"))
        code, text = self.run_command("decide", "--file", str(path), "--field", "share", "--value", "upload")
        self.assertEqual((code, json.loads(text)["status"]), (0, "duplicate"))
        code, text = self.run_command("send", str(self.root / "missing.json"))
        self.assertEqual((code, json.loads(text)["results"][0]["status"]), (1, "invalid_local"))
        code, text = self.run_command("pending", "--root", str(self.root / "data"))
        self.assertEqual(json.loads(text)["count"], 0)

    def test_verify_key_without_changing_it_and_check_history_without_network(self):
        fake = self.service((200, {}, {"prefix": "flk_abcdefgh"}), (401, {}, {}))
        config.save_settings(mode="never", environ=self.environ)
        code, text = self.run_command("status")
        self.assertEqual((code, json.loads(text)["api_key"]), (0, "env"))
        self.assertEqual(fake.requests, [])
        code, text = self.run_command("check-history")
        self.assertEqual((code, json.loads(text)["history_writable"]), (0, True))
        self.assertEqual(fake.requests, [])
        code, text = self.run_command("verify")
        self.assertEqual((code, json.loads(text)["key_verified"]), (0, True))
        self.assertNotIn(FAKE_KEY, text)
        code, text = self.run_command("verify")
        self.assertEqual((code, json.loads(text)["status"], json.loads(text)["key_verified"]), (1, "unauthorized", False))
        self.assertEqual([req["path"] for req in fake.requests], ["/api/v1/whoami"] * 2)
        self.assertEqual(config.load_settings(self.environ).mode, "never")

    def test_setup_needs_a_terminal_and_verifies_before_storing(self):
        code, text = self.run_command("setup")
        self.assertEqual((code, json.loads(text)["error_code"]), (1, "terminal_required"))
        fake = self.service((401, {}, {"error": "x"}), (200, {}, {"prefix": "flk_aaaaaaaa"}),
                            (200, {}, {"prefix": "flk_aaaaaaaa"}))
        self.environ.pop("FBN_API_KEY")

        class Terminal(io.StringIO):
            def isatty(self):
                return True

        with mock.patch.object(upload_cli.getpass, "getpass", return_value=FAKE_KEY) as prompt, \
                mock.patch("builtins.input", side_effect=AssertionError("setup must not ask for an address")):
            code, text = self.run_command("setup", "--mode", "ask", stdin=Terminal())
            self.assertEqual(code, 1)
            self.assertEqual(config.read_api_key(self.environ), (None, "missing"))
            code, text = self.run_command("setup", "--mode", "ask", stdin=Terminal())
            self.assertEqual(code, 0)
            self.assertIn("Service: " + fake.url, text)
            self.assertIn(fake.url, prompt.call_args[0][0])
            self.assertNotIn(FAKE_KEY, text)
            self.assertEqual(config.read_api_key(self.environ), (FAKE_KEY, "file"))
            self.assertEqual(config.load_settings(self.environ).mode, "ask")
            # An address from FBN_BASE_URL is used, never stored; --base-url stores an override.
            settings_file = self.root / "config" / "upload.json"
            self.assertIsNone(json.loads(settings_file.read_text())["base_url"])
            self.environ.pop("FBN_BASE_URL")
            code, text = self.run_command("setup", "--base-url", fake.url, stdin=Terminal())
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(settings_file.read_text())["base_url"], fake.url)
        self.assertEqual([request["path"] for request in fake.requests], ["/api/v1/whoami"] * 3)


class RepositoryDefaultsTests(unittest.TestCase):
    def test_test_runs_never_use_personal_upload_settings(self):
        self.assertEqual(os.environ.get("FBN_TEST_UPLOAD_ISOLATED"), "1")
        self.assertNotIn("FBN_API_KEY", os.environ)
        settings = config.load_settings()
        self.assertEqual((settings.mode, settings.base_url, settings.base_url_source), ("never", CLOSED_SERVICE, "env"))


if __name__ == "__main__":
    unittest.main()
