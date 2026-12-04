#!/usr/bin/env python3
"""Exercise the installed OpenCode runtime with isolated fictional sessions.

## Glossary

MCP is the host's model/tool protocol. A fixture evaluator returns
declared fictional drafts; --live-evaluator uses FBN's existing authenticated
OpenCode Go integration. TypeScript is the language of the registered FBN entry
point. Neither mode changes the user's normal host profile.
"""
import argparse
from base64 import b64encode
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request


ROOT = Path(__file__).resolve().parents[1]
CLI = "/Applications/OpenCode.app/Contents/Resources/opencode-cli"
sys.path.insert(0, str(ROOT))


def _free_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


class _FictionalModel:
    """Drive real native tool execution without asking a model to choose data."""
    def __init__(self):
        self.requests = []
        self.lock = threading.Lock()

    def reply(self, body):
        with self.lock:
            self.requests.append(body)
        tools = body.get("tools", [])
        tool_messages = [row for row in body.get("messages", []) if row.get("role") == "tool"]
        if tool_messages:
            return {"role": "assistant", "content": "Fictional FBN runtime test finished."}, "stop"
        user_rows = [row for row in body.get("messages", []) if row.get("role") == "user"]
        content = user_rows[-1].get("content", "") if user_rows else ""
        text = " ".join(row.get("text", "") for row in content if isinstance(row, dict)) if isinstance(content, list) else str(content)
        for prompt, reply in (("Create a weekly usage report.", "The report is ready."),
                              ("The dates are wrong. Please fix them.", "The dates are corrected."),
                              ("I will use this report. Getting here was frustrating.", "Understood; we will keep this version.")):
            if text.startswith(prompt):
                return {"role": "assistant", "content": reply}, "stop"
        name = next((tool["function"]["name"] for tool in tools
                     if tool.get("type") == "function"
                     and tool.get("function", {}).get("name", "").endswith("summarize_current_session")), None)
        if name is None:
            return {"role": "assistant", "content": "No FBN test tool was exposed."}, "stop"
        directory = next((line.split("FBN_TEST_OUTPUT=", 1)[1].strip().split()[0]
                          for line in text.splitlines() if "FBN_TEST_OUTPUT=" in line), None)
        arguments = {"output_directory": directory} if directory else {"no_save": True}
        return {"role": "assistant", "content": None,
                "tool_calls": [{"id": "call_fbn_fixture", "type": "function",
                                "function": {"name": name, "arguments": json.dumps(arguments)}}]}, "tool_calls"


@contextmanager
def _provider():
    model = _FictionalModel()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            message, finish = model.reply(body)
            if body.get("stream"):
                if "tool_calls" in message:
                    message = {**message, "tool_calls": [{"index": index, **call}
                               for index, call in enumerate(message["tool_calls"])]}
                chunks = [{"id": "chatcmpl_fbn_fixture", "object": "chat.completion.chunk", "model": "fixture-model",
                           "choices": [{"index": 0, "delta": message, "finish_reason": None}]},
                          {"id": "chatcmpl_fbn_fixture", "object": "chat.completion.chunk", "model": "fixture-model",
                           "choices": [{"index": 0, "delta": {}, "finish_reason": finish}],
                           "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}]
                raw = ("".join("data: " + json.dumps(chunk) + "\n\n" for chunk in chunks)
                       + "data: [DONE]\n\n").encode()
                content_type = "text/event-stream"
            else:
                raw = json.dumps({"id": "chatcmpl_fbn_fixture", "object": "chat.completion", "model": "fixture-model",
                                  "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                                  "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}}).encode()
                content_type = "application/json"
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield model, "http://127.0.0.1:%s/v1" % server.server_port
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)


def _startup(process):
    deadline = time.monotonic() + 15
    pending = b""
    with selectors.DefaultSelector() as selector:
        selector.register(process.stdout, selectors.EVENT_READ)
        while time.monotonic() < deadline:
            if not selector.select(deadline - time.monotonic()):
                break
            chunk = os.read(process.stdout.fileno(), 65536)
            pending += chunk
            while b"\n" in pending:
                raw, pending = pending.split(b"\n", 1)
                line = raw.decode().strip()
                if line.startswith("server password "):
                    return line[len("server password "):]
            if not chunk and process.poll() is not None:
                break
    raise RuntimeError("isolated_server_start_failed")


def _result(value):
    if isinstance(value, dict):
        if value.get("status") in {"complete", "deferred", "failed"} and ("saved_submission" in value or "error_code" in value):
            return value
        for item in value.values():
            found = _result(item)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _result(item)
            if found:
                return found
    elif isinstance(value, str):
        try:
            decoded = json.loads(value)
        except ValueError:
            return None
        if decoded != value:
            return _result(decoded)
    return None


def run(live):
    from fbn.session_analysis.transports.opencode_go import _desktop_api_key, API_KEY_ENV
    environment = os.environ.copy()
    if live and not environment.get(API_KEY_ENV):
        key = _desktop_api_key()
        if not key:
            raise RuntimeError("existing_evaluator_credentials_unavailable")
        environment[API_KEY_ENV] = key
    with tempfile.TemporaryDirectory(prefix="fbn-opencode-smoke-", dir="/private/tmp") as folder, _provider() as (model, endpoint):
        base = Path(folder)
        for name in ("DATA", "STATE", "CONFIG", "CACHE"):
            environment["XDG_%s_HOME" % name] = str(base / name.lower())
        environment["OPENCODE_CONFIG_CONTENT"] = json.dumps({
            "providers": {"fbn-fixture": {"name": "FBN declared fictional driver", "package": "@ai-sdk/openai-compatible",
                          "settings": {"baseURL": endpoint, "apiKey": "fictional"},
                          "models": {"fixture-model": {"name": "Fictional work model", "limit": {"context": 128000, "output": 4000},
                                     "capabilities": {"tools": True, "input": ["text"], "output": ["text"]}}}}},
            "model": "fbn-fixture/fixture-model"})
        port = _free_port()
        process = subprocess.Popen([CLI, "serve", "--hostname", "127.0.0.1", "--port", str(port)],
                                   cwd=base, env=environment, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        try:
            password = _startup(process)
            def drain():
                for _line in process.stdout:
                    pass
            threading.Thread(target=drain, daemon=True).start()
            headers = {"Authorization": "Basic " + b64encode(("opencode:" + password).encode()).decode(),
                       "Content-Type": "application/json"}

            def request(method, path, body=None):
                data = json.dumps(body).encode() if body is not None else None
                req = urllib.request.Request("http://127.0.0.1:%s%s" % (port, path), data=data, headers=headers, method=method)
                try:
                    with urllib.request.urlopen(req, timeout=15) as response:
                        return json.load(response) if response.status != 204 else None
                except urllib.error.HTTPError as error:
                    route = re.sub(r"/(?:ses|frm|msg|per)_[^/]+", "/{id}", path)
                    raise RuntimeError("native_http_%s_%s_%s" % (error.code, method, route)) from None

            state = base / "state" / "opencode"
            state.mkdir(parents=True, exist_ok=True)
            service = state / "service.json"
            service.write_text(json.dumps({"url": "http://127.0.0.1:%s" % port, "password": password}))
            service.chmod(0o600)
            node = shutil.which("node")
            if node is None:
                raise RuntimeError("typescript_runtime_unavailable")
            command = [node, "--experimental-strip-types",
                       str(ROOT / ".opencode/extensions/fbn-session-analysis.ts"),
                       "--python", sys.executable]
            trace = base / "fixture-public-status.jsonl"
            if not live:
                wrapper = base / "fixture_mcp.py"
                wrapper.write_text(
                    "import sys\nfrom pathlib import Path\nsys.path.insert(0, " + repr(str(ROOT)) + ")\n"
                    "import json, threading\nfrom fbn.session_analysis import opencode_mcp\n"
                    "from tests.session_analysis.test_workflow import FakeExecutor\n"
                    "trace = Path(" + repr(str(trace)) + ")\n"
                    "local = threading.local()\n"
                    "def status(event):\n"
                    "    payload = event.get('payload', {})\n"
                    "    with trace.open('a') as stream:\n"
                    "        stream.write(json.dumps({'case': getattr(local, 'case', None), 'event': event.get('event'), 'stage': payload.get('stage'), 'status': payload.get('status'), 'code': payload.get('error_code')}) + '\\n')\n"
                    "class ProbeController(opencode_mcp.InvocationController):\n"
                    "    def __init__(self, *args, **kwargs):\n"
                    "        super().__init__(*args, event_sink=status, **kwargs)\n"
                    "        local.controller = self\n"
                    "class FixtureExecutor(FakeExecutor):\n"
                    "    def call(self, stage, payload, schema):\n"
                    "        if stage == 'evidence':\n"
                    "            for case in ('answered', 'skip', 'dismissed', 'preview', 'interrupted', 'timed_out', 'shutdown'):\n"
                    "                if any('FBN_CASE=' + case in row.get('text', '') for row in payload.get('messages', [])):\n"
                    "                    local.case = case\n"
                    "                    if case == 'timed_out': local.controller.feedback_timeout = 1.5\n"
                    "        return super().call(stage, payload, schema)\n"
                    "def fixture_executor(profile, **kwargs):\n"
                    "    executor = FixtureExecutor()\n    executor.profile = profile\n    return executor\n"
                    "opencode_mcp.InvocationController = ProbeController\n"
                    "opencode_mcp.OpenCodeGoExecutor = fixture_executor\nopencode_mcp.main()\n")
                command.extend(["--python-arg=-B", "--python-arg=" + str(wrapper)])
            request("PUT", "/api/experimental/mcp/fbn", {"config": {"type": "local", "command": command,
                    "cwd": str(ROOT), "codemode": False, "timeout": {"startup": 30000, "catalog": 30000, "execution": 1800000}}})
            def create(case):
                created = request("POST", "/api/session", {"title": "FBN fictional " + case,
                                  "location": {"directory": str(base)}, "model": {"providerID": "fbn-fixture", "id": "fixture-model"}})["data"]
                sid = created["id"]
                for index, prompt in enumerate(("Create a weekly usage report.", "The dates are wrong. Please fix them.",
                                                "I will use this report. Getting here was frustrating.")):
                    if index == 0:
                        prompt += " FBN_CASE=" + case
                    request("POST", "/api/session/%s/prompt" % sid, {"text": prompt})
                    request("POST", "/api/experimental/session/%s/wait" % sid)
                destination = base / ("saved-" + case)
                if case == "permission":
                    destination.mkdir(mode=0o500)
                return {"case": case, "sid": sid, "destination": destination, "form_done": False, "done": False}

            def start(job):
                output = "" if job["case"] == "preview" else "\nFBN_TEST_OUTPUT=" + str(job["destination"])
                request("POST", "/api/session/%s/prompt" % job["sid"],
                        {"text": "Run the FBN summarize_current_session tool once for this fictional test." + output})

            def trace_events():
                return [json.loads(line) for line in trace.read_text().splitlines()] if trace.exists() else []

            def validate_form(form, sid):
                if form["sessionID"] != sid or [field["key"] for field in form["fields"]] != ["will_use", "happy_with_work", "worked_score"]:
                    raise RuntimeError("native_form_binding_or_shape_failed")
                if [option["value"] for option in form["fields"][2]["options"]] != ["1", "2", "3", "4", "5", "Skip"]:
                    raise RuntimeError("native_rating_order_failed")

            cases = ["answered"] if live else ["answered", "skip", "dismissed", "preview", "interrupted", "timed_out", "permission"]
            results = []
            jobs = [create(case) for case in cases]
            for job in jobs:
                start(job)
            paired = live
            deadline = time.monotonic() + (1100 if live else 60)
            while time.monotonic() < deadline and not all(job["done"] for job in jobs):
                pending_forms = {}
                for job in jobs:
                    sid = job["sid"]
                    for permission in request("GET", "/api/session/%s/permission" % sid)["data"]:
                        if "fbn" not in json.dumps(permission).lower():
                            raise RuntimeError("unexpected_native_permission")
                        request("POST", "/api/session/%s/permission/%s/reply" % (sid, permission["id"]), {"decision": "once"})
                    pending_forms[job["case"]] = request("GET", "/api/session/%s/form" % sid)["data"]
                if not paired:
                    if not pending_forms["answered"] or not pending_forms["skip"]:
                        threading.Event().wait(0.1)
                        continue
                    first, second = jobs[:2]
                    form = pending_forms["answered"][0]
                    try:
                        request("POST", "/api/session/%s/form/%s/reply" % (second["sid"], form["id"]),
                                {"answer": {"will_use": "Yes", "happy_with_work": "Neutral", "worked_score": "4"}})
                    except RuntimeError as error:
                        if not str(error).startswith("native_http_404_"):
                            raise
                    else:
                        raise RuntimeError("cross_session_reply_was_accepted")
                    paired = True
                for job in jobs:
                    if job["done"]:
                        continue
                    case, sid, destination = job["case"], job["sid"], job["destination"]
                    forms = pending_forms[case]
                    if forms and not job["form_done"]:
                        form = forms[0]
                        validate_form(form, sid)
                        path = "/api/session/%s/form/%s" % (sid, form["id"])
                        if case == "dismissed":
                            request("DELETE", path)
                        elif case == "interrupted":
                            request("POST", "/api/session/%s/interrupt" % sid)
                        elif case == "timed_out":
                            pass  # Declared test deadline; never fabricate a skip.
                        else:
                            answer = dict.fromkeys(("will_use", "happy_with_work", "worked_score"), "Skip") if case == "skip" else {
                                "will_use": "Yes", "happy_with_work": "Neutral", "worked_score": "4"}
                            request("POST", path + "/reply", {"answer": answer})
                        job["form_done"] = True
                    native = request("GET", "/api/experimental/session/%s/export" % sid)["data"]
                    result = _result(native)
                    if case == "interrupted":
                        terminal = [event for event in trace_events() if event.get("case") == case and event["event"] == "deferred"]
                        if not terminal or request("GET", "/api/session/%s/form" % sid)["data"]:
                            continue
                        result = {"status": terminal[-1]["status"], "error_code": terminal[-1]["code"]}
                    if result is None:
                        continue
                    expected = "failed" if case == "permission" else "deferred" if case in {"dismissed", "interrupted", "timed_out"} else "complete"
                    if result["status"] != expected or (not job["form_done"] and case != "permission"):
                        raise RuntimeError("native_workflow_" + str(result.get("error_code") or result["status"]))
                    files = list(destination.glob("*.json"))
                    expected_files = 0 if case in {"dismissed", "interrupted", "timed_out", "preview", "permission"} else 1
                    if len(files) != expected_files:
                        raise RuntimeError("publication_count_failed")
                    if case == "permission":
                        if result.get("error_code") != "output_permission_denied" or forms:
                            raise RuntimeError("permission_preflight_did_not_stop_run")
                        destination.chmod(0o700)
                    if case in {"dismissed", "interrupted", "timed_out"} and request("GET", "/api/session/%s/form" % sid)["data"]:
                        raise RuntimeError("pending_form_was_not_cleaned_up")
                    record = json.loads(files[0].read_text()) if files else result.get("submission")
                    if record is not None and record["timing"]["work_turns"] != 3:
                        raise RuntimeError("invocation_not_excluded")
                    job["done"] = True
                    results.append({"case": case, "status": result["status"], "saved_files": len(files),
                                    "grouped_feedback": case != "permission", "runtime_bound_tool": True})
                threading.Event().wait(0.1)
            if not all(job["done"] for job in jobs):
                pending = [job["case"] for job in jobs if not job["done"]]
                raise RuntimeError("native_workflow_timeout:" + json.dumps({"pending": pending, "public_status": trace_events()}))
            if not live:
                shutdown = create("shutdown")
                start(shutdown)
                deadline = time.monotonic() + 20
                while time.monotonic() < deadline:
                    forms = request("GET", "/api/session/%s/form" % shutdown["sid"])["data"]
                    if forms:
                        validate_form(forms[0], shutdown["sid"])
                        break
                    threading.Event().wait(0.1)
                else:
                    raise RuntimeError("shutdown_form_not_opened")
                process.terminate()
                process.wait(timeout=10)
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    settled = [event for event in trace_events() if event.get("case") == "shutdown" and event["event"] == "deferred"]
                    if settled:
                        break
                    threading.Event().wait(0.1)
                else:
                    raise RuntimeError("shutdown_did_not_settle_controller")
                if list(shutdown["destination"].glob("*.json")):
                    raise RuntimeError("shutdown_published_a_report")
                results.append({"case": "shutdown", "status": "deferred", "saved_files": 0,
                                "grouped_feedback": True, "runtime_bound_tool": True})
            else:
                request("DELETE", "/api/experimental/mcp/fbn")
            return {"host": "OpenCode Desktop runtime", "evaluation": "live" if live else "declared_fixture",
                    "normal_profile_changed": False, "concurrent_form_isolation": None if live else paired,
                    "cases": results}
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fixture-evaluator", action="store_true")
    mode.add_argument("--live-evaluator", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.live_evaluator), allow_nan=False))
        return 0
    except Exception as error:
        print(json.dumps({"status": "failed", "error": str(error) if isinstance(error, RuntimeError) else type(error).__name__}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
