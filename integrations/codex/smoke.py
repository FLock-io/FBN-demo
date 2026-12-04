#!/usr/bin/env python3
"""Controlled Codex client smoke test; uses only declared fictional work.

The dedicated stdio app-server receives process-local FBN registration. No
personal configuration, credentials or security settings are edited. Hook trust
is honoured: an untrusted hook is a real unmet prerequisite, never bypassed.
"""
import json
from dataclasses import dataclass
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from typing import Optional


ROOT = Path(__file__).resolve().parents[2]
RUNTIME_ROOT = ROOT / "scripts" if (ROOT / "scripts" / "fbn").is_dir() else ROOT
CODEX = "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"
sys.path.insert(0, str(RUNTIME_ROOT))

from fbn.session_analysis.input import SessionInput, capture_session
from fbn.session_analysis.submission import TOKEN_KEYS, validate_submission
from fbn.session_analysis.workflow import STAGES


def toml(value):
    if type(value) is dict:
        return "{" + ",".join(key + "=" + toml(item) for key, item in value.items()) + "}"
    if type(value) is list:
        return "[" + ",".join(map(toml, value)) + "]"
    return json.dumps(value)


def registration_overrides(server_args=None):
    hooks = json.loads((ROOT / ".codex/hooks.json").read_text())["hooks"]
    node = shutil.which("node")
    if node is None:
        raise RuntimeError("node_runtime_unavailable")
    args = ["--experimental-strip-types", str(ROOT / ".codex/extensions/fbn-session-analysis.ts"),
            "--python", sys.executable]
    for argument in server_args or []:
        args.append("--python-arg=" + argument)
    server = {"command": node, "args": args,
              "cwd": str(ROOT), "startup_timeout_sec": 30, "tool_timeout_sec": 1800}
    return ["-c", "mcp_servers.fbn=" + toml(server),
            "-c", "hooks.PreToolUse=" + toml(hooks["PreToolUse"])]


class Client:
    def __init__(self, server_args=None, feedback_choices=None):
        args = [CODEX, "app-server", "--listen", "stdio://", "--strict-config", *registration_overrides(server_args)]
        self.child = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, text=True)
        self.messages = queue.Queue()
        self.next_id = 0
        self.notifications = []
        self.forms = []
        self.tool_results = []
        self.feedback_choices = feedback_choices
        self._responses = {}
        def reader():
            for line in self.child.stdout:
                try:
                    self.messages.put(json.loads(line))
                except ValueError:
                    pass
            self.messages.put(None)
        threading.Thread(target=reader, daemon=True).start()

    def send(self, message):
        self.child.stdin.write(json.dumps(message) + "\n")
        self.child.stdin.flush()

    def handle(self, message):
        if message is None:
            raise RuntimeError("app_server_stopped")
        method = message.get("method")
        if method and "id" in message:
            if method == "mcpServer/elicitation/request":
                params = message["params"]
                if params.get("serverName") != "fbn":
                    raise RuntimeError("unexpected_feedback_server")
                request = params.get("request", params)
                schema = request["requestedSchema"]
                fields = schema["properties"]
                if set(fields) != {"will_use", "happy_with_work", "worked_score"}:
                    raise RuntimeError("unexpected_feedback_form")
                if fields["worked_score"]["enum"] != ["1", "2", "3", "4", "5", "Skip"]:
                    raise RuntimeError("incorrect_score_order")
                if self.feedback_choices is None:
                    choices = {"will_use": "Yes", "happy_with_work": "Neutral", "worked_score": "4"}
                else:
                    choices = self.feedback_choices.get(params["threadId"])
                    if choices is None:
                        raise RuntimeError("unexpected_feedback_owner")
                self.forms.append({"thread": params["threadId"], "fields": list(fields), "choices": dict(choices)})
                self.send({"jsonrpc": "2.0", "id": message["id"], "result": {
                    "action": "accept", "content": dict(choices)}})
            else:
                # Never approve unrelated nested commands or alter permission modes.
                self.send({"jsonrpc": "2.0", "id": message["id"],
                           "error": {"code": -32000, "message": "Controlled test does not authorise this request"}})
                raise RuntimeError("unexpected_client_action:" + method)
        elif method:
            self.notifications.append(message)
            if method == "item/completed":
                item = message.get("params", {}).get("item", {})
                if item.get("type") == "mcpToolCall":
                    self.tool_results.append(dict(item,
                        _test_thread_id=message["params"].get("threadId"),
                        _test_turn_id=message["params"].get("turnId")))
        else:
            self._responses[message.get("id")] = message

    def request(self, method, params, timeout=45):
        self.next_id += 1
        request_id = self.next_id
        self.send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params})
        deadline = time.monotonic() + timeout
        while request_id not in self._responses:
            self.handle(self.messages.get(timeout=max(0.1, deadline - time.monotonic())))
        response = self._responses.pop(request_id)
        if "error" in response:
            raise RuntimeError(method + ":request_failed:" + str(response["error"].get("code")))
        return response["result"]

    def start_turn(self, thread, text, effort="medium"):
        result = self.request("turn/start", {"threadId": thread,
            "input": [{"type": "text", "text": text}], "effort": effort})
        return result["turn"]["id"]

    def turn(self, thread, text, timeout=900, effort="medium"):
        return self.wait_turn(thread, self.start_turn(thread, text, effort), timeout)

    def wait_turn(self, thread, turn_id, timeout=900):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for message in self.notifications:
                if (message["method"] == "turn/completed" and message["params"].get("threadId") == thread
                        and message["params"].get("turn", {}).get("id") == turn_id):
                    return message["params"]["turn"]
            try:
                self.handle(self.messages.get(timeout=min(30, max(0.1, deadline - time.monotonic()))))
            except queue.Empty:
                continue
        raise RuntimeError("controlled_turn_timeout")

    def close(self):
        if self.child.poll() is None:
            self.child.stdin.close()
            try:
                self.child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.child.terminate()
                self.child.wait(timeout=10)


@dataclass
class ExpectedRun:
    label: str
    thread_id: str
    turn_id: str
    work_model: str
    work_effort: str
    work_tokens: dict
    source_coverage: str
    feedback: dict
    choices: dict
    forbidden: tuple
    output_directory: Optional[Path]


def require(condition, code):
    if not condition:
        raise RuntimeError(code)


def capture_work_expectation(client, thread_id):
    """Read only this client's completed fictional work before invoking FBN."""
    detail = client.request("thread/read", {"threadId": thread_id})["thread"]
    require(detail.get("id") == thread_id and isinstance(detail.get("path"), str), "native_work_context_unavailable")
    captured = capture_session(SessionInput(session_file=Path(detail["path"]), source_harness="codex"))
    summary = captured["summary"]
    require(summary["usage"].get("turns") == 1 and len(captured["packet"]["messages"]) == 2,
            "unexpected_original_work_scope")
    return detail, captured


def verify_native_result(item, expected):
    """Success requires the actual native tool result and, for saves, its file."""
    require(item.get("_test_thread_id") == expected.thread_id
            and item.get("_test_turn_id") == expected.turn_id, "tool_result_owner_mismatch")
    require(item.get("server") == "fbn" and item.get("tool") == "summarize_current_session",
            "unexpected_native_tool")
    require(item.get("status") == "completed" and item.get("error") is None, "native_tool_failed")
    arguments = item.get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            arguments = None
    require(isinstance(arguments, dict) and not set(arguments) - {"no_save", "output_directory"},
            "unexpected_native_tool_arguments")
    if expected.output_directory is None:
        require(arguments.get("no_save") is True and arguments.get("output_directory") is None,
                "no_save_not_requested")
    else:
        require(arguments.get("no_save", False) is False
                and arguments.get("output_directory") == str(expected.output_directory),
                "save_directory_not_requested")
    result = item.get("result")
    require(isinstance(result, dict) and result.get("isError") is not True, "native_tool_failed")
    contents = result.get("content")
    require(isinstance(contents, list) and len(contents) == 1 and contents[0].get("type") == "text",
            "native_tool_payload_invalid")
    try:
        envelope = json.loads(contents[0]["text"])
    except (KeyError, TypeError, ValueError):
        raise RuntimeError("native_tool_payload_invalid") from None
    require(isinstance(envelope, dict) and envelope.get("status") == "complete"
            and envelope.get("error_code") is None, "native_workflow_incomplete")
    require(envelope.get("stages") == dict.fromkeys(STAGES, "complete"), "native_stages_incomplete")
    require(envelope.get("saved_private_archive") is None and envelope.get("reused_stages") == [],
            "unexpected_private_archive_or_stage_reuse")
    record = envelope.get("submission")
    try:
        validate_submission(record)
    except ValueError:
        raise RuntimeError("invalid_restricted_submission") from None
    evaluator = record["provenance"]["evaluator"]
    require((evaluator["harness"], evaluator["model"], evaluator["reasoning_effort"])
            == ("codex", "gpt-6-luna", "medium"), "evaluator_profile_mismatch")
    require(record["provenance"]["model_requests"] == 2, "unexpected_evaluator_request_count")
    evaluation_usage = record["provenance"]["evaluation_usage"]
    require(evaluation_usage["missing"] is False
            and all(type(evaluation_usage[key]) is int and evaluation_usage[key] > 0
                    for key in ("input_tokens", "output_tokens", "total_tokens")), "evaluator_usage_missing")
    require({key: record["work_usage"][key] for key in TOKEN_KEYS} == expected.work_tokens,
            "original_work_usage_mismatch")
    require(record["work_usage"]["missing"] == all(value is None for value in expected.work_tokens.values()),
            "original_work_usage_coverage_mismatch")
    require(record["timing"]["work_turns"] == 1 and record["quality"]["retained_message_count"] == 2,
            "invocation_or_feedback_entered_work")
    require(record["scope"]["source_coverage"] == expected.source_coverage
            and record["quality"]["source_coverage"] == expected.source_coverage, "source_coverage_changed")
    require(record["quality"]["processing_status"] == "complete"
            and record["quality"]["analysis_coverage"] == "all_retained_messages_declared"
            and record["quality"]["input_truncated"] is False, "analysis_coverage_incomplete")
    require(len(record["work_setup"]) == 1, "unexpected_work_setup_count")
    setup = record["work_setup"][0]
    require((setup["harness"], setup["model"], setup["reasoning_effort"])
            == ("codex", expected.work_model, expected.work_effort), "original_work_profile_mismatch")
    require(record["human_feedback"] == dict(expected.feedback, source="user_review"),
            "feedback_owner_or_value_mismatch")
    serialized = json.dumps(record, ensure_ascii=False, sort_keys=True)
    require(not any(value and value in serialized for value in expected.forbidden), "source_content_in_submission")
    saved = envelope.get("saved_submission")
    if expected.output_directory is None:
        require(saved is None, "preview_was_saved")
    else:
        require(isinstance(saved, str) and Path(saved).is_absolute(), "saved_report_missing")
        path = Path(saved)
        require(path.parent.resolve() == expected.output_directory.resolve() and path.is_file(),
                "saved_report_outside_requested_directory")
        require(list(expected.output_directory.iterdir()) == [path], "unexpected_report_artifacts")
        try:
            saved_record = json.loads(path.read_bytes())
            validate_submission(saved_record)
        except (OSError, ValueError):
            raise RuntimeError("saved_report_invalid") from None
        require(saved_record == record, "saved_report_differs_from_tool_result")
    return record


def verify_native_runs(client, expectations, outcomes):
    """Forms alone never prove successful source, evaluation or publication."""
    require(len(expectations) == 2 and len({run.thread_id for run in expectations}) == 2,
            "two_native_conversations_required")
    require(len(client.forms) == 2 and {form["thread"] for form in client.forms}
            == {run.thread_id for run in expectations}, "native_form_owner_mismatch")
    require(len(client.tool_results) == 2, "unexpected_native_tool_call_count")
    records = []
    for expected in expectations:
        require(outcomes.get(expected.thread_id, {}).get("status") == "completed", "native_turn_incomplete")
        forms = [form for form in client.forms if form["thread"] == expected.thread_id]
        require(len(forms) == 1 and forms[0]["choices"] == expected.choices, "native_form_answer_mismatch")
        calls = [item for item in client.tool_results if item.get("_test_thread_id") == expected.thread_id]
        require(len(calls) == 1, "native_tool_owner_mismatch")
        records.append(verify_native_result(calls[0], expected))
    require(records[0]["record_id"] != records[1]["record_id"], "report_identity_reused")
    return records


def main():
    feedback_choices = {}
    client = Client(feedback_choices=feedback_choices)
    threads = []
    try:
        client.request("initialize", {"clientInfo": {"name": "fbn-controlled-smoke", "version": "1.0.0"},
                                      "capabilities": {"experimentalApi": True}})
        client.send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
        with tempfile.TemporaryDirectory(prefix="fbn-codex-fictional-") as folder:
            expectations = []
            original_details = []
            for label, effort, choices, feedback in (
                ("alpha", "low", {"will_use": "Yes", "happy_with_work": "Neutral", "worked_score": "4"},
                 {"will_use": True, "happy_with_work": "neutral", "worked_score": 4}),
                ("beta", "medium", {"will_use": "No", "happy_with_work": "Positive", "worked_score": "2"},
                 {"will_use": False, "happy_with_work": "positive", "worked_score": 2}),
            ):
                created = client.request("thread/start", {"cwd": folder, "model": "gpt-6-luna",
                    "baseInstructions": "This is a declared fictional FBN integration test. Use only the requested local FBN tool; do not inspect files or run commands.",
                    "developerInstructions": "Never call bind_current_session yourself. A trusted PreToolUse hook supplies its source binding."})
                thread = created["thread"]["id"]
                threads.append(thread)
                hooks = client.request("hooks/list", {"threadId": thread})
                # Keep diagnostics to field names and statuses, never runtime identities.
                def hook_states(value):
                    found = []
                    if isinstance(value, dict):
                        found += [{key: item} for key, item in value.items()
                                  if key.lower() in {"trusted", "enabled", "status", "reviewstatus", "truststatus"}
                                  and isinstance(item, (str, bool))]
                        for item in value.values():
                            found += hook_states(item)
                    elif isinstance(value, list):
                        for item in value:
                            found += hook_states(item)
                    return found
                print(json.dumps({"stage": "hook_inventory", "label": label,
                                  "keys": list(hooks) if isinstance(hooks, dict) else [],
                                  "states": hook_states(hooks)}), flush=True)
                marker = "FBN-CODEX-FICTIONAL-" + label.upper()
                work = client.turn(thread, "Write exactly one fictional sentence about a blue satellite named " + marker
                                   + ". Do not use tools.", effort=effort)
                require(work.get("status") == "completed", "fictional_work_incomplete")
                print(json.dumps({"stage": "fictional_work", "label": label, "status": work.get("status")}), flush=True)
                detail, capture = capture_work_expectation(client, thread)
                segment, = capture["summary"]["configuration"]["segments"]
                work_model = segment["configuration"]["model"]
                require(segment["configuration"].get("effort") == effort, "native_work_effort_not_recorded")
                feedback_choices[thread] = choices
                output = Path(folder) / "reports" / label if label == "alpha" else None
                private_values = (marker, thread, detail.get("sessionId"), detail["path"], folder,
                                  capture["summary"]["summary_id"], work["id"])
                expectations.append(ExpectedRun(label, thread, "", work_model, effort,
                    {key: capture["summary"]["usage"].get("resources", {}).get(key) for key in TOKEN_KEYS},
                    capture["packet"]["source_coverage"], feedback, choices, private_values, output))
                original_details.extend(private_values)
            require(not client.tool_results, "unexpected_tool_in_original_work")
            for expected in expectations:
                controls = {"output_directory": str(expected.output_directory)} if expected.output_directory else {"no_save": True}
                expected.turn_id = client.start_turn(expected.thread_id,
                    "Use the fbn summarize_current_session tool exactly once with these save controls: " + json.dumps(controls)
                    + ". Do not use any other tool or choose a source file. The test client will supply declared fictional feedback.")
            all_forbidden = tuple(value for value in original_details if isinstance(value, str) and value) + tuple(run.turn_id for run in expectations)
            outcomes = {}
            for expected in expectations:
                expected.forbidden = all_forbidden
                outcomes[expected.thread_id] = client.wait_turn(expected.thread_id, expected.turn_id, timeout=1800)
            records = verify_native_runs(client, expectations, outcomes)
            for expected, record in zip(expectations, records):
                print(json.dumps({"stage": "fbn_tool_verified", "label": expected.label, "status": "complete",
                    "saved": expected.output_directory is not None, "model_requests": record["provenance"]["model_requests"],
                    "work_turns": record["timing"]["work_turns"], "work_effort": expected.work_effort,
                    "feedback_score": record["human_feedback"]["worked_score"]}), flush=True)
            print(json.dumps({"stage": "complete", "native_forms": 2, "separate_threads": True,
                              "saved_reports": 1, "previews": 1}), flush=True)
    except Exception as error:
        # Only deliberate public codes; no raw source/provider diagnostics.
        code = str(error) if isinstance(error, RuntimeError) else type(error).__name__
        print(json.dumps({"stage": "failed", "error_code": code}), flush=True)
        return 1
    finally:
        for thread in threads:
            try:
                client.request("thread/archive", {"threadId": thread}, timeout=10)
            except Exception:
                pass
        client.close()
    return 0


if __name__ == "__main__":
    if "--fixture-evaluator" in sys.argv:
        try:
            from tests.session_analysis.codex_native_matrix import main as fixture_matrix
        except ImportError:
            print(json.dumps({"status": "failed", "error_code": "fixture_matrix_requires_source_checkout"}), flush=True)
            raise SystemExit(2)
        raise SystemExit(fixture_matrix())
    raise SystemExit(main())
