"""User-level upload settings, credentials and upload ledger, outside any checkout.

Settings (`upload.json`) hold only the upload mode and service address. The API
key lives in a separate owner-only file (`credentials.json`) or in the
`FBN_API_KEY` environment variable, and is never returned by any public function
in a form that reaches output. The ledger (`uploads.json`) records which record
revisions the service has confirmed, by random record identifier only.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit

from fbn.shared.portable import restrict_to_owner, try_lock


SETTINGS_VERSION = 1
MODES = ("ask", "auto", "never")
# The FBN upload service. `upload setup --base-url` or FBN_BASE_URL override it,
# for example to reach a local test service.
DEFAULT_BASE_URL = "https://benchmark.flock.io"
API_KEY = re.compile(r"flk_[A-Za-z0-9_-]{43}")
RECORD_ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
CONFIG_ENV = "FBN_CONFIG_DIR"
KEY_ENV = "FBN_API_KEY"
URL_ENV = "FBN_BASE_URL"
MAX_FILE_BYTES = 1024 * 1024


class UploadConfigError(ValueError):
    """A content-free configuration failure code."""


@dataclass(frozen=True)
class UploadSettings:
    mode: str = None          # None means the user has not chosen yet.
    base_url: str = None      # Resolved service address, or None.
    base_url_source: str = None   # "env", "settings", "default" or "invalid_env".
    key_source: str = "missing"   # "env", "file", "missing" or "invalid".

    @property
    def missing(self):
        return [name for name, present in (("api_key", self.key_source in {"env", "file"}),
                                            ("base_url", self.base_url is not None)) if not present]

    def public(self):
        """A status view safe for agent-visible output: never the key or its prefix."""
        host = urlsplit(self.base_url).netloc if self.base_url else None
        return {"mode": self.mode or "unset", "service": host, "service_source": self.base_url_source,
                "api_key": self.key_source, "missing": self.missing}


def config_directory(environ=None):
    environ = os.environ if environ is None else environ
    if environ.get(CONFIG_ENV):
        return Path(environ[CONFIG_ENV]).expanduser().absolute()
    if os.name == "nt" and environ.get("APPDATA"):
        return Path(environ["APPDATA"]) / "fbn"
    base = environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base).expanduser().absolute() / "fbn"


def normalize_base_url(value):
    """Accept https://host[:port], or plain http only for a loopback test service."""
    if not isinstance(value, str) or not value or len(value) > 300 or any(ord(c) < 33 for c in value):
        raise UploadConfigError("invalid_base_url")
    try:
        parts = urlsplit(value.strip().rstrip("/"))
        port = parts.port
    except ValueError:
        raise UploadConfigError("invalid_base_url") from None
    if (parts.username or parts.password or parts.query or parts.fragment
            or parts.path not in {"", "/"} or not parts.hostname):
        raise UploadConfigError("invalid_base_url")
    host = parts.hostname
    if parts.scheme == "http":
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = host == "localhost"
        if not loopback:
            raise UploadConfigError("https_required")
    elif parts.scheme != "https":
        raise UploadConfigError("invalid_base_url")
    netloc = ("[%s]" % host if ":" in host else host) + (":%d" % port if port else "")
    return parts.scheme + "://" + netloc


def _read_json(path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE_BYTES:
            return None
        value = json.loads(path.read_bytes())
    except (OSError, ValueError, UnicodeError):
        return None
    return value if type(value) is dict else None


def _write_json(path, value):
    """Owner-only atomic replacement in an owner-only directory."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink():
        raise UploadConfigError("config_symlink_rejected")
    descriptor, temporary = tempfile.mkstemp(prefix=".fbn-config-", dir=str(path.parent))
    try:
        with os.fdopen(descriptor, "wb") as stream:
            restrict_to_owner(stream.fileno())
            stream.write((json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8"))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def check_ledger_writable(environ=None):
    """Probe an atomic ledger write without changing settings or history.

    Probe the existing parent (or nearest existing ancestor) like report
    publication. An existing non-file or symlink cannot be replaced safely.
    A later permission change is still possible and is handled after sending.
    """
    path = config_directory(environ) / "uploads.json"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise UploadConfigError("upload_history_permission_denied")
    directory = path.parent
    while not directory.exists() and directory != directory.parent:
        directory = directory.parent
    try:
        descriptor, probe = tempfile.mkstemp(prefix=".fbn-history-check-", dir=directory)
        try:
            os.close(descriptor)
        finally:
            os.unlink(probe)
    except OSError:
        raise UploadConfigError("upload_history_permission_denied") from None


def _stored_settings(environ=None):
    value = _read_json(config_directory(environ) / "upload.json") or {}
    mode = value.get("mode") if value.get("version") == SETTINGS_VERSION else None
    base_url = value.get("base_url") if value.get("version") == SETTINGS_VERSION else None
    try:
        base_url = normalize_base_url(base_url) if base_url is not None else None
    except UploadConfigError:
        base_url = None
    return {"mode": mode if mode in MODES else None, "base_url": base_url}


def read_api_key(environ=None):
    """Return (key, source). Only the uploader may use the key itself."""
    environ = os.environ if environ is None else environ
    if environ.get(KEY_ENV):
        key = environ[KEY_ENV].strip()
        return (key, "env") if API_KEY.fullmatch(key) else (None, "invalid")
    value = _read_json(config_directory(environ) / "credentials.json")
    if value is None:
        return None, "missing"
    key = value.get("api_key")
    return (key, "file") if isinstance(key, str) and API_KEY.fullmatch(key) else (None, "invalid")


def load_settings(environ=None):
    environ = os.environ if environ is None else environ
    stored = _stored_settings(environ)
    base_url, source = None, None
    if environ.get(URL_ENV):
        try:
            base_url, source = normalize_base_url(environ[URL_ENV]), "env"
        except UploadConfigError:
            base_url, source = None, "invalid_env"
    elif stored["base_url"]:
        base_url, source = stored["base_url"], "settings"
    elif DEFAULT_BASE_URL:
        base_url, source = normalize_base_url(DEFAULT_BASE_URL), "default"
    _key, key_source = read_api_key(environ)
    return UploadSettings(mode=stored["mode"], base_url=base_url, base_url_source=source, key_source=key_source)


@contextmanager
def _settings_lock(directory):
    """Serialize preference changes across processes, never across a network request."""
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = directory / "upload.lock"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise UploadConfigError("invalid_upload_lock")
    descriptor = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        if not os.path.samestat(os.fstat(descriptor), path.lstat()):
            raise UploadConfigError("invalid_upload_lock")
        if not try_lock(descriptor):
            raise UploadConfigError("upload_settings_busy")
        yield
    finally:
        os.close(descriptor)


def save_settings(*, mode=None, base_url=None, environ=None, only_if_unset=False):
    """Update the mode and/or service address override, keeping the other value.

    Giving the default address clears an earlier override. A first-use answer
    returns None if another writer already chose a mode before we held the lock.
    """
    if mode is not None and mode not in MODES:
        raise UploadConfigError("invalid_upload_mode")
    directory = config_directory(environ)
    with _settings_lock(directory):
        current = _stored_settings(environ)
        if only_if_unset and current["mode"] is not None:
            return None
        if mode is not None:
            current["mode"] = mode
        if base_url is not None:
            base_url = normalize_base_url(base_url)
            # Store only an override, so a later change to the default reaches everyone else.
            current["base_url"] = None if base_url == normalize_base_url(DEFAULT_BASE_URL) else base_url
        _write_json(directory / "upload.json", dict(current, version=SETTINGS_VERSION))
    return load_settings(environ)


def store_api_key(key, environ=None):
    if not isinstance(key, str) or not API_KEY.fullmatch(key.strip()):
        raise UploadConfigError("invalid_api_key_format")
    _write_json(config_directory(environ) / "credentials.json", {"version": SETTINGS_VERSION, "api_key": key.strip()})


def remove_api_key(environ=None):
    path = config_directory(environ) / "credentials.json"
    try:
        path.unlink()
        return True
    except FileNotFoundError:
        return False


def read_ledger(environ=None):
    value = _read_json(config_directory(environ) / "uploads.json") or {}
    records = value.get("records") if value.get("version") == SETTINGS_VERSION else None
    if type(records) is not dict:
        return {}
    return {key: item for key, item in records.items()
            if RECORD_ID.fullmatch(key) and type(item) is dict and type(item.get("revision")) is int}


CONFIRMED = frozenset({"uploaded", "duplicate"})


def confirmed_revision_of(entry):
    """The confirmed revision recorded in one ledger entry, or None."""
    if entry is None:
        return None
    value = entry.get("confirmed_revision")
    if type(value) is int:
        return value
    return entry["revision"] if entry.get("status") in CONFIRMED else None


def record_upload(record_id, revision, status, receipt_id=None, environ=None):
    """Remember the latest attempt per record and, separately, the highest confirmed revision.

    A failed attempt at a newer revision never hides an earlier confirmed one.
    """
    if not RECORD_ID.fullmatch(str(record_id)) or type(revision) is not int:
        return
    ledger = read_ledger(environ)
    previous = ledger.get(record_id)
    confirmed = confirmed_revision_of(previous)
    if status in CONFIRMED:
        confirmed = revision if confirmed is None else max(confirmed, revision)
    elif confirmed is not None and confirmed >= revision:
        return
    if previous is not None and previous["revision"] > revision:
        entry = dict(previous)
    else:
        entry = {"revision": revision, "status": status,
                 "receipt_id": receipt_id if isinstance(receipt_id, str) else None,
                 "date": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
    entry["confirmed_revision"] = confirmed
    ledger[record_id] = entry
    _write_json(config_directory(environ) / "uploads.json", {"version": SETTINGS_VERSION, "records": ledger})


def confirmed_revision(record_id, environ=None):
    """The highest revision the service confirmed for this record, or None."""
    return confirmed_revision_of(read_ledger(environ).get(record_id))
