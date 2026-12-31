"""Manage FBN summary uploads: login, setup, mode, status, sending and pending files.

`login` connects an account in the browser. `setup` runs only in the person's own
terminal and reads an API key without echoing it. Every other command prints one
JSON line with fixed status codes, so agents and host extensions can read it;
`login` does too when it isn't run in a terminal, after a first line with the
address to open. No command prints the key.
"""
import argparse
import getpass
import json
from pathlib import Path
import sys

from fbn.shared.portable import use_utf8_streams
from . import login as browser_login
from . import upload_config as config
from .upload import (MODE_QUESTION, SETUP_HINT, SHARE_QUESTION, Uploader, apply_decision,
                     pending_files, retry_reviewed, send_saved_file)


LOGIN_MESSAGES = {
    "connected": "Connected. The key is stored owner-only on this computer.",
    "already_connected": "This computer is already connected. Use --new to connect it again, for example to another account.",
    "env_key_in_use": "FBN_API_KEY is set, and it takes the place of a login. Unset it to connect in the browser.",
    "invalid_base_url": "FBN_BASE_URL isn't a usable address. Use https://host with no path, or unset it.",
    "browser_unavailable": "There's no browser on this computer that can finish the login. Create an API key on the FBN site "
                           "and add it with `upload setup` in your own terminal.",
    "login_unsupported": "This service doesn't offer browser login. Create an API key on its site and add it with `upload setup`.",
    "login_timeout": "Nobody approved the connection in time. Run the login again when you're ready.",
    "login_declined": "You declined the connection. Nothing was changed.",
    "login_cancelled": "The login was stopped. Nothing was changed.",
    "login_failed": "The service didn't accept the login. Run it again.",
    "key_limit_reached": "This account already has the most keys allowed. Revoke one on the FBN site, then run the login again.",
    "key_not_saved": "The service created a key, but it couldn't be saved on this computer. Revoke it on the FBN site, "
                     "check the FBN settings folder, then run the login again.",
    "unreachable": "Couldn't reach the service. Check your connection.",
    "rate_limited": "The service is rate limiting requests. Try again later.",
}

SUCCESS = {"uploaded", "duplicate", "declined", "off", "awaiting_decision", "complete", "ok"}


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        _emit({"status": "failed", "error_code": "invalid_arguments"})
        raise SystemExit(2)


def _emit(value, stream=None):
    stream = stream or sys.stdout
    stream.write(json.dumps(value, ensure_ascii=False, allow_nan=False) + "\n")
    stream.flush()


def _setup(args, environ, stdin, stdout):
    def say(text):
        stdout.write(text + "\n")
        stdout.flush()

    if not stdin.isatty():
        _emit({"status": "failed", "error_code": "terminal_required", "hint": SETUP_HINT}, stdout)
        return 1
    settings = config.load_settings(environ)
    base_url = args.base_url or settings.base_url
    if base_url is None:
        say("FBN_BASE_URL isn't a usable address. Use https://host with no path, or unset it.")
        return 1
    try:
        base_url = config.normalize_base_url(base_url)
    except config.UploadConfigError as error:
        say("That address can't be used (%s). Use https://host, with no path." % error)
        return 1
    say("FBN upload setup. Reports omit conversation text, quotes, file paths and exact timestamps.")
    say("By setting up uploads, you agree to the Terms of Use and acknowledge the Privacy Policy:")
    say("https://benchmark.flock.io/FBN%20Terms%20of%20Use.pdf")
    say("https://benchmark.flock.io/FBN%20Privacy%20Policy.pdf")
    say("Service: %s" % base_url)
    key, source = config.read_api_key(environ)
    if source == "env":
        say("Using the API key from FBN_API_KEY. It won't be stored.")
    else:
        key = getpass.getpass("FBN API key (input hidden; create one at %s): " % base_url).strip()
        if not config.API_KEY.fullmatch(key):
            say("That doesn't look like an FBN API key (flk_ followed by 43 characters). Nothing was saved.")
            return 1
    try:
        check = Uploader(base_url, key, timeout=30, retries=1, max_wait=10).whoami()
    except config.UploadConfigError:
        check = {"status": "invalid_api_key_format"}
    if check["status"] != "ok":
        messages = {"unauthorized": "The service rejected this key. Create a new key at %s." % base_url,
                    "unreachable": "Couldn't reach the service. Check the address and your connection.",
                    "rate_limited": "The service is rate limiting requests. Try again later."}
        say(messages.get(check["status"], "The service gave an unexpected answer (%s)." % check["status"])
            + " Nothing was saved.")
        return 1
    if source != "env":
        config.store_api_key(key, environ)
    key = None
    mode = args.mode or settings.mode or _ask_mode()
    settings = config.save_settings(mode=mode, base_url=args.base_url, environ=environ)
    say("Key verified (%s). Upload mode: %s. Service: %s." % (check["prefix"], settings.mode, base_url))
    if source != "env":
        say("The key is stored owner-only in %s." % (config.config_directory(environ) / "credentials.json"))
    return 0


def _ask_mode():
    while True:
        answer = input("Upload mode — ask (each time), auto (always) or never [ask]: ").strip().lower() or "ask"
        if answer in config.MODES:
            return answer


def _login(args, environ, stdin, stdout):
    terminal = stdin.isatty() and stdout.isatty() and not args.json

    def waiting(url, opened):
        if terminal:
            stdout.write(("Approve the connection in your browser. If no page opened, open this address on this computer:\n%s\n"
                          if opened else "Open this address on this computer to approve the connection:\n%s\n") % url)
            stdout.flush()
        else:
            _emit({"status": "waiting", "url": url, "browser_opened": opened, "expires_in_seconds": args.timeout}, stdout)

    try:
        status = browser_login.login(environ=environ, new=args.new, use_browser=not args.no_browser,
                                     timeout=args.timeout, waiting=waiting)
    except KeyboardInterrupt:
        status = "login_cancelled"
    connected = status in {"connected", "already_connected"}
    settings = config.load_settings(environ)
    message = LOGIN_MESSAGES.get(status, "The service gave an unexpected answer (%s)." % status)
    if terminal:
        stdout.write(message + "\n")
        stdout.flush()
        if connected and (args.mode or settings.mode is None):
            settings = config.save_settings(mode=args.mode or _ask_mode(), environ=environ)
        if connected:
            stdout.write("Upload mode: %s. Service: %s.\n" % (settings.mode, settings.base_url))
    else:
        if connected and args.mode:
            settings = config.save_settings(mode=args.mode, environ=environ)
        _emit(dict(settings.public(), status=status, message=message), stdout)
    return 0 if connected else 1


def _seconds(value):
    number = int(value)
    if not 10 <= number <= 900:
        raise ValueError(value)
    return number


def main(argv=None, *, environ=None, stdin=None, stdout=None):
    use_utf8_streams()
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    parser = _Parser(prog="python3 -m fbn upload", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    login = commands.add_parser("login", help="Connect your account in the browser.")
    login.add_argument("--new", action="store_true", help="Connect again although this computer already has a working key.")
    login.add_argument("--no-browser", action="store_true", help="Print the address instead of opening it.")
    login.add_argument("--mode", choices=config.MODES, help="Also choose the upload mode.")
    login.add_argument("--json", action="store_true", help="Print JSON lines in a terminal too, and ask nothing.")
    login.add_argument("--timeout", type=_seconds, default=browser_login.DEFAULT_TIMEOUT,
                       help="Seconds to wait for the approval, 10 to 900 (default %(default)s).")
    setup = commands.add_parser("setup", help="Add an API key by hand, in your own terminal.")
    setup.add_argument("--base-url", help="Use another service address (default %s); giving the default clears an override." % config.DEFAULT_BASE_URL)
    setup.add_argument("--mode", choices=config.MODES)
    commands.add_parser("status", help="Show local upload mode, service and whether a key is configured (not verified live).")
    commands.add_parser("verify", help="Verify the existing key with the configured service; do not change settings.")
    commands.add_parser("check-history", help="Check local upload history write access without sending a report.")
    mode = commands.add_parser("mode", help="Choose ask, auto or never.")
    mode.add_argument("value", choices=config.MODES)
    send = commands.add_parser("send", help="Upload saved restricted submissions.")
    send.add_argument("files", type=Path, nargs="+")
    retry = commands.add_parser("retry", help="Retry the exact report previously approved for upload.")
    retry.add_argument("file", type=Path)
    retry.add_argument("--fingerprint", required=True, help="Use the original fingerprint returned with the report.")
    decide = commands.add_parser("decide", help="Apply one answer to an upload question from a finished run.")
    decide.add_argument("--file", type=Path, required=True)
    decide.add_argument("--field", choices=(SHARE_QUESTION["field"], MODE_QUESTION["field"]), required=True)
    decide.add_argument("--value", required=True)
    decide.add_argument("--fingerprint", required=True, help="Use the fingerprint from the pending upload block.")
    pending = commands.add_parser("pending", help="List saved submissions whose latest revision isn't uploaded.")
    pending.add_argument("--root", type=Path, help="Folder holding task-summary-YYYY-MM-DD folders.")
    commands.add_parser("remove-key", help="Delete the stored API key.")
    args = parser.parse_args(argv)
    try:
        if args.command == "login":
            return _login(args, environ, stdin, stdout)
        if args.command == "setup":
            return _setup(args, environ, stdin, stdout)
        if args.command == "status":
            _emit(dict(config.load_settings(environ).public(), status="ok"), stdout)
            return 0
        if args.command == "verify":
            settings = config.load_settings(environ)
            key, _source = config.read_api_key(environ)
            if not key or not settings.base_url:
                _emit(dict(settings.public(), status="setup_incomplete"), stdout)
                return 1
            result = Uploader(settings.base_url, key, timeout=30, retries=1, max_wait=10).whoami()
            _emit(dict(settings.public(), status=result["status"], key_verified=result["status"] == "ok"), stdout)
            return 0 if result["status"] == "ok" else 1
        if args.command == "check-history":
            config.check_ledger_writable(environ)
            _emit({"status": "ok", "history_writable": True}, stdout)
            return 0
        if args.command == "mode":
            settings = config.save_settings(mode=args.value, environ=environ)
            _emit(dict(settings.public(), status="ok"), stdout)
            return 0
        if args.command == "remove-key":
            _emit({"status": "ok", "removed": config.remove_api_key(environ)}, stdout)
            return 0
        if args.command == "pending":
            rows = pending_files(args.root, environ)
            _emit({"status": "ok", "count": len(rows), "files": rows}, stdout)
            return 0
        if args.command in {"decide", "retry"}:
            if args.command == "retry":
                block = retry_reviewed(args.file, fingerprint=args.fingerprint, environ=environ)
            else:
                block = apply_decision(args.file, args.field, args.value, fingerprint=args.fingerprint, environ=environ)
            _emit(block, stdout)
            return 0 if block["status"] in SUCCESS else 1
        results = []
        for path in args.files:
            block = send_saved_file(path, environ=environ)
            results.append(dict(block, file=str(path)))
            if block["status"] in {"unauthorized", "setup_incomplete", "rate_limited"}:
                break
        _emit({"status": "complete" if all(r["status"] in SUCCESS for r in results)
               and len(results) == len(args.files) else "incomplete", "results": results}, stdout)
        return 0 if all(r["status"] in SUCCESS for r in results) and len(results) == len(args.files) else 1
    except config.UploadConfigError as error:
        _emit({"status": "failed", "error_code": str(error)}, stdout)
        return 1
    except (OSError, KeyboardInterrupt):
        _emit({"status": "failed", "error_code": "upload_command_failed"}, stdout)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
