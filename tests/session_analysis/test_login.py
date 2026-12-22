"""Browser login against a loopback fictional service, with a fictional browser."""
import base64
import hashlib
import io
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock
import urllib.error
from urllib.parse import parse_qs, urlsplit
import urllib.request

from fbn.session_analysis import login as browser_login, upload_cli, upload_config as config
from tests.session_analysis.test_upload import CLOSED_SERVICE, FAKE_KEY, FakeService


NEW_KEY = "flk_" + "n" * 43
CODE = "c" * 43
SUPPORTED = (405, {}, {"error": "Method not allowed"})


def created_key(request):
    return {"apiKey": NEW_KEY, "key": {"id": "key_1", "name": "FBN login", "prefix": NEW_KEY[:12]}}


def visit(url, host=None):
    """What a browser does with an address: return (status, page)."""
    request = urllib.request.Request(url, headers={"Host": host} if host else {})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=20) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        with error:
            return error.code, error.read().decode("utf-8")


class Browser:
    """Follows the login address as a person would, answering with `answer(query)` in order."""

    def __init__(self, *answers):
        self.answers, self.pages, self.url, self.thread = answers, [], None, None

    def __call__(self, url):
        self.url = url
        self.query = {name: values[0] for name, values in parse_qs(urlsplit(url).query).items()}
        self.thread = threading.Thread(target=self._answer, daemon=True)
        self.thread.start()
        return True

    def _answer(self):
        for answer in self.answers:
            self.pages.append(visit(*answer(self.query)))


def callback(query, tail, path="/callback"):
    return "http://127.0.0.1:%s%s?%s" % (query["port"], path, tail)


def approve(query):
    return (callback(query, "code=%s&state=%s" % (CODE, query["state"])),)


def decline(query):
    return (callback(query, "error=declined&state=%s" % query["state"]),)


class LoginCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.environ = {"FBN_CONFIG_DIR": str(self.root / "config"), "FBN_BASE_URL": CLOSED_SERVICE, "DISPLAY": ":0"}

    def service(self, *responses):
        fake = FakeService(responses)
        self.addCleanup(fake.close)
        self.environ["FBN_BASE_URL"] = fake.url
        return fake

    def login(self, browser, **options):
        options.setdefault("timeout", 20)
        status = browser_login.login(environ=self.environ, open_browser=browser, **options)
        if browser.thread:
            browser.thread.join(20)
        return status

    def stored(self):
        return config.read_api_key(self.environ)


class LoginTests(LoginCase):
    def test_an_approved_login_stores_the_key_and_proves_it_started_the_login(self):
        fake = self.service(SUPPORTED, (201, {}, created_key))
        browser = Browser(approve)
        self.assertEqual(self.login(browser), "connected")
        self.assertEqual(self.stored(), (NEW_KEY, "file"))

        self.assertTrue(browser.url.startswith(fake.url + "/connect?"))
        self.assertEqual(set(browser.query), {"port", "state", "challenge", "name"})
        self.assertTrue(browser.query["name"].startswith("FBN login"))
        sent = json.loads(fake.requests[-1]["body"])
        self.assertEqual((fake.requests[-1]["path"], sent["code"]), ("/api/v1/connect", CODE))
        digest = base64.urlsafe_b64encode(hashlib.sha256(sent["verifier"].encode()).digest()).decode().rstrip("=")
        self.assertEqual(browser.query["challenge"], digest)
        self.assertNotIn(sent["verifier"], browser.url)

        status, page = browser.pages[0]
        self.assertEqual(status, 200)
        self.assertIn("FBN is connected", page)
        for secret in (NEW_KEY, CODE, browser.query["state"]):
            self.assertNotIn(secret, page)

    def test_only_an_answer_to_this_login_counts(self):
        self.service(SUPPORTED, (201, {}, created_key))
        browser = Browser(
            lambda query: (callback(query, "code=%s&state=%s" % (CODE, "x" * 43)),),
            lambda query: (callback(query, "code=%s" % CODE),),
            lambda query: (callback(query, "code=%s&state=%s&state=x" % (CODE, query["state"])),),
            lambda query: (callback(query, "code=%s&state=%s" % (CODE, query["state"]), "/other"),),
            lambda query: (approve(query)[0], "evil.example:%s" % query["port"]),
            approve)
        self.assertEqual(self.login(browser), "connected")
        self.assertEqual([status for status, _page in browser.pages], [404] * 5 + [200])

    def test_a_declined_login_changes_nothing(self):
        fake = self.service(SUPPORTED)
        browser = Browser(decline)
        self.assertEqual(self.login(browser), "login_declined")
        self.assertIn("Not connected", browser.pages[0][1])
        self.assertEqual((self.stored(), len(fake.requests)), ((None, "missing"), 1))

    def test_no_answer_times_out(self):
        self.service(SUPPORTED)
        self.assertEqual(self.login(Browser(), timeout=0.2), "login_timeout")

    def test_service_answers_map_to_fixed_codes(self):
        for response, expected in (((400, {}, {}), "login_failed"), ((409, {}, {}), "key_limit_reached"),
                                   ((429, {}, {}), "rate_limited"), ((500, {}, {}), "server_error"),
                                   ((302, {"Location": "http://127.0.0.1:9/"}, {}), "unexpected_response"),
                                   ((201, {}, {"apiKey": "secret-but-malformed"}), "unexpected_response"),
                                   ((201, {}, b"not json"), "unexpected_response")):
            with self.subTest(expected=expected, status=response[0]):
                self.service(SUPPORTED, response)
                browser = Browser(approve)
                self.assertEqual(self.login(browser), expected)
                self.assertIn("Not connected", browser.pages[0][1])
                self.assertEqual(self.stored(), (None, "missing"))

    def test_nobody_is_sent_to_a_service_that_cannot_finish(self):
        browser = Browser(approve)
        self.assertEqual(self.login(browser), "unreachable")
        self.service((404, {}, {}))
        self.assertEqual(self.login(browser), "login_unsupported")
        self.assertIsNone(browser.url)

    def test_a_working_key_is_kept_unless_a_new_login_is_asked_for(self):
        config.store_api_key(FAKE_KEY, self.environ)
        browser = Browser(approve)
        self.service((200, {}, {"prefix": FAKE_KEY[:12]}))
        self.assertEqual(self.login(browser), "already_connected")
        self.service((503, {}, {}))
        self.assertEqual(self.login(browser), "server_error")
        self.assertIsNone(browser.url)
        self.assertEqual(self.stored(), (FAKE_KEY, "file"))

        self.service((401, {}, {}), SUPPORTED, (201, {}, created_key))
        self.assertEqual(self.login(Browser(approve)), "connected")
        self.assertEqual(self.stored(), (NEW_KEY, "file"))
        config.store_api_key(FAKE_KEY, self.environ)
        self.service(SUPPORTED, (201, {}, created_key))
        self.assertEqual(self.login(Browser(approve), new=True), "connected")
        self.assertEqual(self.stored(), (NEW_KEY, "file"))

    def test_an_environment_key_is_not_hidden_by_a_login(self):
        self.environ["FBN_API_KEY"] = FAKE_KEY
        self.assertEqual(self.login(Browser()), "env_key_in_use")

    def test_a_remote_machine_is_sent_to_setup(self):
        self.environ["SSH_CONNECTION"] = "203.0.113.7 50000 203.0.113.8 22"
        browser = Browser()
        self.assertEqual(self.login(browser), "browser_unavailable")
        self.environ.pop("SSH_CONNECTION")
        self.environ.pop("DISPLAY")
        with mock.patch.object(browser_login.sys, "platform", "linux"):
            self.assertEqual(self.login(browser), "browser_unavailable")
        self.assertIsNone(browser.url)

    def test_a_key_that_cannot_be_stored_is_reported(self):
        self.service(SUPPORTED, (201, {}, created_key))
        (self.root / "config").mkdir()
        (self.root / "config" / "credentials.json").symlink_to(self.root / "elsewhere.json")
        self.assertEqual(self.login(Browser(approve)), "key_not_saved")
        self.assertFalse((self.root / "elsewhere.json").exists())


class LoginCommandTests(LoginCase):
    def run_command(self, *argv, browser, terminal=False):
        class Stream(io.StringIO):
            def isatty(self):
                return terminal

        output = Stream()
        real = browser_login.login

        def with_browser(**options):
            return real(open_browser=browser, **options)

        with mock.patch.object(browser_login, "login", with_browser):
            code = upload_cli.main(["login", *argv], environ=self.environ, stdin=Stream(), stdout=output)
        return code, output.getvalue()

    def test_an_agent_reads_two_json_lines_without_the_key(self):
        self.service(SUPPORTED, (201, {}, created_key))
        browser = Browser(approve)
        code, text = self.run_command("--mode", "ask", browser=browser)
        waiting, done = [json.loads(line) for line in text.splitlines()]
        self.assertEqual((code, waiting["status"], waiting["url"], waiting["browser_opened"]), (0, "waiting", browser.url, True))
        self.assertEqual((done["status"], done["api_key"], done["mode"], done["missing"]), ("connected", "file", "ask", []))
        self.assertNotIn(NEW_KEY, text)
        self.assertNotIn(NEW_KEY[:12], text)

    def test_a_person_reads_sentences_and_chooses_the_mode(self):
        self.service(SUPPORTED, (201, {}, created_key))
        with mock.patch("builtins.input", side_effect=["sometimes", "auto"]):
            code, text = self.run_command(browser=Browser(approve), terminal=True)
        self.assertEqual((code, config.load_settings(self.environ).mode), (0, "auto"))
        self.assertIn("Connected.", text)
        self.assertNotIn("{", text)
        self.assertNotIn(NEW_KEY[:12], text)

    def test_json_is_kept_in_an_agents_terminal(self):
        self.service(SUPPORTED, (201, {}, created_key))
        with mock.patch("builtins.input", side_effect=AssertionError("an agent can't answer this")):
            code, text = self.run_command("--json", browser=Browser(approve), terminal=True)
        self.assertEqual((code, json.loads(text.splitlines()[-1])["status"]), (0, "connected"))

    def test_every_outcome_has_an_explanation_and_failures_change_no_setting(self):
        code, text = self.run_command("--mode", "auto", browser=Browser())
        result = json.loads(text)
        self.assertEqual((code, result["status"], result["mode"]), (1, "unreachable", "unset"))
        self.assertIn("Couldn't reach the service", result["message"])

    def test_the_address_can_be_printed_without_opening_a_browser(self):
        self.service(SUPPORTED)
        browser = Browser()
        real = browser_login.login
        with mock.patch.object(browser_login, "login", lambda **options: real(**dict(options, timeout=0.2))):
            code, text = self.run_command("--no-browser", browser=browser)
        waiting, done = [json.loads(line) for line in text.splitlines()]
        self.assertEqual((waiting["browser_opened"], done["status"], code, browser.url), (False, "login_timeout", 1, None))


if __name__ == "__main__":
    unittest.main()
