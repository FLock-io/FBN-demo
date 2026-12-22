"""Connect this computer to an FBN account through the browser.

The person signs in and approves on the service's own page. The page answers to a
one-time listener on this computer's loopback address, and the code it passes is
exchanged for an API key, as OAuth does for native apps (RFC 8252, with PKCE,
RFC 7636). The key goes straight into the owner-only credentials file: it is
never printed, returned or placed in an address. The service address comes only
from the person's own settings or environment.
"""
import base64
import hashlib
import hmac
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import platform
import secrets
import socketserver
import sys
import threading
import urllib.error
import urllib.request
from urllib.parse import parse_qs, urlencode, urlsplit
import webbrowser

from . import upload_config as config
from .submission import SKILL_VERSION
from .upload import MAX_RESPONSE_BYTES, Uploader, _NoRedirect, _json


CONNECT_PAGE = "/connect"
EXCHANGE_PATH = "/api/v1/connect"
DEFAULT_TIMEOUT = 300
EXCHANGE_TIMEOUT = 30
SYSTEM_NAMES = {"Darwin": "macOS", "Windows": "Windows", "Linux": "Linux"}

# What the browser shows once FBN has its answer. Fixed text only.
PAGES = {
    "connected": ("FBN is connected", "You can close this page and go back to FBN."),
    "login_declined": ("Not connected", "FBN wasn't connected. You can close this page."),
    "key_limit_reached": ("Not connected", "This account already has the most keys allowed. Revoke one on the FBN site, "
                                           "then start again from FBN."),
}
FAILED_PAGE = ("Not connected", "Something went wrong. Go back to FBN to see what happened, then start again from there.")


def _token():
    """32 random bytes, in base64url without padding: 43 characters."""
    return secrets.token_urlsafe(32)


def _challenge(verifier):
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


class _Listener(ThreadingHTTPServer):
    """Waits on this computer for one answer that carries the expected state."""

    daemon_threads = True
    # Elsewhere this only avoids a wait after a restart. On Windows it would let another program share the port.
    allow_reuse_address = False

    def __init__(self, state):
        self.state = state
        self.answer = None
        self.result = None
        self.answered, self.finished, self.shown = threading.Event(), threading.Event(), threading.Event()
        self._lock = threading.Lock()
        super().__init__(("127.0.0.1", 0), _Callback)

    def server_bind(self):
        # HTTPServer looks up this computer's name here, which can be slow and isn't needed.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]

    def handle_error(self, request, client_address):
        """A browser closing a connection early isn't worth a traceback."""

    def accept(self, answer):
        with self._lock:
            if self.answer is not None:
                return False
            self.answer = answer
        self.answered.set()
        return True


class _Callback(BaseHTTPRequestHandler):
    timeout = 10
    server_version, sys_version = "FBN", ""

    def log_message(self, *_args):
        """The address holds the code, so requests are never logged."""

    def do_GET(self):
        answer = self._read_answer()
        if answer is None or not self.server.accept(answer):
            return self._page(404, ("Nothing here", "Start again from FBN."))
        # The page says what really happened, so it waits for the exchange.
        self.server.finished.wait(EXCHANGE_TIMEOUT + 15)
        try:
            self._page(200, PAGES.get(self.server.result, FAILED_PAGE))
        finally:
            self.server.shown.set()

    def _read_answer(self):
        # Another site's name pointed at this computer doesn't count as this address.
        if self.headers.get("Host") != "127.0.0.1:%d" % self.server.server_port:
            return None
        try:
            parts = urlsplit(self.path)
            query = parse_qs(parts.query, max_num_fields=10)
        except ValueError:
            return None
        if parts.path != "/callback" or any(len(values) != 1 for values in query.values()):
            return None
        state = query.get("state", [""])[0]
        if not hmac.compare_digest(state.encode("utf-8", "replace"), self.server.state.encode("ascii")):
            return None
        if "error" in query:
            return {"error": query["error"][0]}
        return {"code": query["code"][0]} if "code" in query else None

    def _page(self, status, text):
        body = ("<!doctype html><html lang=\"en\"><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width\">"
                "<title>%s</title><style>body{font:16px/1.5 system-ui,sans-serif;max-width:32rem;margin:15vh auto;padding:0 1rem}"
                "</style><h1>%s</h1><p>%s</p></html>" % (text[0], text[0], text[1])).encode("utf-8")
        self.send_response(status)
        for name, value in (("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(body))),
                            ("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"),
                            ("X-Content-Type-Options", "nosniff"), ("Connection", "close"),
                            ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")):
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()


def _request(url, body=None):
    """Return (status, parsed JSON or None), or (None, None) when the service can't be reached."""
    request = urllib.request.Request(url, method="GET" if body is None else "POST",
                                     data=None if body is None else json.dumps(body).encode("utf-8"))
    request.add_header("Accept", "application/json")
    request.add_header("User-Agent", "fbn-session-analysis/" + SKILL_VERSION)
    if body is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.build_opener(_NoRedirect).open(request, timeout=EXCHANGE_TIMEOUT) as response:
            return response.status, _json(response.read(MAX_RESPONSE_BYTES))
    except urllib.error.HTTPError as error:
        with error:
            return error.code, None
    except (OSError, HTTPException, ValueError):
        return None, None


def _failure(status):
    if status is None:
        return "unreachable"
    if status >= 500:
        return "server_error"
    return {400: "login_failed", 404: "login_unsupported", 409: "key_limit_reached",
            429: "rate_limited"}.get(status, "unexpected_response")


def _exchange(base_url, code, verifier, environ):
    status, body = _request(base_url + EXCHANGE_PATH, {"code": code, "verifier": verifier})
    if status != 201:
        return _failure(status)
    key = body.get("apiKey") if isinstance(body, dict) else None
    if not isinstance(key, str) or not config.API_KEY.fullmatch(key):
        return "unexpected_response"
    try:
        config.store_api_key(key, environ)
    except (OSError, config.UploadConfigError):
        return "key_not_saved"
    return "connected"


def _browser_is_elsewhere(environ):
    """Over SSH, or on a Linux machine without a display, the person's browser can't reach this computer's loopback address."""
    if environ.get("SSH_CONNECTION") or environ.get("SSH_TTY"):
        return True
    return sys.platform.startswith("linux") and not (environ.get("DISPLAY") or environ.get("WAYLAND_DISPLAY")
                                                     or environ.get("WSL_DISTRO_NAME"))


def _open(url, open_browser):
    try:
        return bool(open_browser(url))
    except (OSError, webbrowser.Error):
        return False


def login(*, environ=None, new=False, use_browser=True, timeout=DEFAULT_TIMEOUT, waiting=None, open_browser=webbrowser.open):
    """Connect this computer, and return one fixed status code.

    waiting: called once with the address to approve at and whether a browser was opened.
    """
    environ = os.environ if environ is None else environ
    key, _source = config.read_api_key(environ)
    if environ.get(config.KEY_ENV):
        return "env_key_in_use"
    base_url = config.load_settings(environ).base_url
    if base_url is None:
        return "invalid_base_url"
    if key is not None and not new:
        check = Uploader(base_url, key, timeout=EXCHANGE_TIMEOUT, retries=0).whoami()["status"]
        if check != "unauthorized":
            return "already_connected" if check == "ok" else check
    key = None
    if use_browser and _browser_is_elsewhere(environ):
        return "browser_unavailable"
    # The service refuses GET with 405 where it has this address, so nobody is sent to a page that isn't there.
    status, _body = _request(base_url + EXCHANGE_PATH)
    if status != 405:
        return _failure(status)

    verifier, state = _token(), _token()
    name = SYSTEM_NAMES.get(platform.system())
    with _Listener(state) as listener:
        threading.Thread(target=listener.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True).start()
        try:
            url = base_url + CONNECT_PAGE + "?" + urlencode({
                "port": listener.server_port, "state": state, "challenge": _challenge(verifier),
                "name": "FBN login (%s)" % name if name else "FBN login"})
            opened = use_browser and _open(url, open_browser)
            if waiting is not None:
                waiting(url, opened)
            if not listener.answered.wait(timeout):
                return "login_timeout"
            answer = listener.answer
            result = "login_failed"
            try:
                if "code" in answer:
                    result = _exchange(base_url, answer["code"], verifier, environ)
                elif answer["error"] == "declined":
                    result = "login_declined"
            finally:
                listener.result = result
                listener.finished.set()
            listener.shown.wait(5)
            return result
        finally:
            listener.shutdown()
