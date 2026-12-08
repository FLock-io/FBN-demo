"""Manage FBN summary uploads: setup, mode, status, sending and pending files.

`setup` runs only in the person's own terminal and reads the API key without
echoing it. Every other command prints one JSON line with fixed status codes, so
agents and host extensions can read it. No command prints the key.
"""
import argparse
import getpass
import json
from pathlib import Path
import sys

from . import upload_config as config
from .upload import (MODE_QUESTION, SETUP_HINT, SHARE_QUESTION, Uploader, apply_decision,
                     pending_files, read_submission_file, send_record)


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
    say("FBN upload setup. Summaries are sent only as restricted reports, never conversation text.")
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
    mode = args.mode or settings.mode
    while mode not in config.MODES:
        answer = input("Upload mode — ask (each time), auto (always) or never [ask]: ").strip().lower() or "ask"
        mode = answer if answer in config.MODES else None
    settings = config.save_settings(mode=mode, base_url=args.base_url, environ=environ)
    say("Key verified (%s). Upload mode: %s. Service: %s." % (check["prefix"], settings.mode, base_url))
    if source != "env":
        say("The key is stored owner-only in %s." % (config.config_directory(environ) / "credentials.json"))
    return 0


def main(argv=None, *, environ=None, stdin=None, stdout=None):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    parser = _Parser(prog="python3 -m fbn upload", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("setup", help="Add your API key, in your own terminal.")
    setup.add_argument("--base-url", help="Use another service address (default %s); giving the default clears an override." % config.DEFAULT_BASE_URL)
    setup.add_argument("--mode", choices=config.MODES)
    commands.add_parser("status", help="Show the mode, service and where the key comes from.")
    mode = commands.add_parser("mode", help="Choose ask, auto or never.")
    mode.add_argument("value", choices=config.MODES)
    send = commands.add_parser("send", help="Upload saved restricted submissions.")
    send.add_argument("files", type=Path, nargs="+")
    decide = commands.add_parser("decide", help="Apply one answer to an upload question from a finished run.")
    decide.add_argument("--file", type=Path, required=True)
    decide.add_argument("--field", choices=(SHARE_QUESTION["field"], MODE_QUESTION["field"]), required=True)
    decide.add_argument("--value", required=True)
    pending = commands.add_parser("pending", help="List saved submissions whose latest revision isn't uploaded.")
    pending.add_argument("--root", type=Path, help="Folder holding task-summary-YYYY-MM-DD folders.")
    commands.add_parser("remove-key", help="Delete the stored API key.")
    args = parser.parse_args(argv)
    try:
        if args.command == "setup":
            return _setup(args, environ, stdin, stdout)
        if args.command == "status":
            _emit(dict(config.load_settings(environ).public(), status="ok"), stdout)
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
        if args.command == "decide":
            block = apply_decision(args.file, args.field, args.value, environ=environ)
            _emit(block, stdout)
            return 0 if block["status"] in SUCCESS else 1
        results = []
        for path in args.files:
            record = read_submission_file(path)
            if record is None:
                block = {"status": "invalid_local"}
            else:
                block = send_record(record, environ=environ)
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
