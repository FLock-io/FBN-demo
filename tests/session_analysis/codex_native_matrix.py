"""Actual Codex lifecycle cases with a declared fixture-only FBN evaluator.

Outer work/tool turns use existing authenticated Codex execution. Only FBN's
model drafting is a test double; session identity, hooks, native forms and
publication are real. The test never supplies a forged source binding.
"""
import importlib.util
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
SPEC = importlib.util.spec_from_file_location("fbn_codex_matrix_smoke", ROOT / "integrations/codex/smoke.py")
smoke = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = smoke
SPEC.loader.exec_module(smoke)

from fbn.session_analysis.submission import validate_submission


FIXTURE_SERVER = ROOT / "tests/session_analysis/codex_fixture_server.py"
EVIDENCE = Path("/private/tmp/fbn-codex-native-matrix-evidence.json")


class ExpectedShutdown(Exception):
    pass


class MatrixClient(smoke.Client):
    def __init__(self):
        super().__init__(["-B", str(FIXTURE_SERVER)])
        self.case = None
        self.owner = None
        self.turn_id = None
        self.case_forms = []
        self.shutdown_seen = False
        self.deferred_forms = []

    def handle(self, message):
        if message is not None and message.get("method") == "mcpServer/elicitation/request":
            if self.turn_id is None:
                self.deferred_forms.append(message)
                return
            params = message["params"]
            request = params.get("request", params)
            smoke.require(params.get("serverName") == "fbn" and params.get("threadId") == self.owner,
                          "fixture_form_owner_mismatch")
            fields = request["requestedSchema"]["properties"]
            smoke.require(set(fields) == {"will_use", "happy_with_work", "worked_score"}
                          and fields["worked_score"]["enum"] == ["1", "2", "3", "4", "5", "Skip"],
                          "fixture_form_contract_mismatch")
            self.case_forms.append({"case": self.case})
            if self.case == "skip":
                self.send({"id": message["id"], "result": {"action": "accept",
                    "content": dict.fromkeys(fields, "Skip")}})
            elif self.case == "dismiss":
                self.send({"id": message["id"], "result": {"action": "cancel", "content": None}})
            elif self.case == "cancel":
                self.request("turn/interrupt", {"threadId": self.owner, "turnId": self.turn_id})
                self.send({"id": message["id"], "result": {"action": "cancel", "content": None}})
            elif self.case == "shutdown":
                self.shutdown_seen = True
                raise ExpectedShutdown()
            else:
                raise RuntimeError("unexpected_fixture_form")
            return
        return super().handle(message)

    def flush_forms(self):
        pending, self.deferred_forms = self.deferred_forms, []
        for message in pending:
            self.handle(message)


def initialize(client):
    client.request("initialize", {"clientInfo": {"name": "fbn-native-lifecycle-fixture", "version": "1.0.0"},
                                  "capabilities": {"experimentalApi": True}})
    client.send({"method": "initialized", "params": {}})


def state(client, thread):
    response = client.request("mcpServer/tool/call", {"threadId": thread, "server": "fbn",
                                                   "tool": "fixture_state", "arguments": {}})
    if "result" in response and "content" not in response:
        response = response["result"]
    record = json.loads(response["content"][0]["text"])
    smoke.require(record.get("evaluator_mode") == "declared_fixture_only", "fixture_server_not_registered")
    return record


def tool_result(client, thread, turn):
    calls = [item for item in client.tool_results
             if item.get("_test_thread_id") == thread and item.get("_test_turn_id") == turn]
    smoke.require(len(calls) == 1 and calls[0].get("server") == "fbn"
                  and calls[0].get("tool") == "summarize_current_session", "fixture_tool_call_count_mismatch")
    result = calls[0].get("result") or {}
    contents = result.get("content", [])
    smoke.require(len(contents) == 1 and contents[0].get("type") == "text", "fixture_tool_result_missing")
    return json.loads(contents[0]["text"])


def tool_record_shapes(client, thread):
    """Inspect only this test's native log; emit static tool names/field names."""
    detail = client.request("thread/read", {"threadId": thread})["thread"]
    smoke.require(detail.get("id") == thread and isinstance(detail.get("path"), str), "fixture_native_log_unavailable")
    allowed = {"mcp__fbn__summarize_current_session", "mcp__fbn", "summarize_current_session", "bind_current_session", "fixture_state", "functions", "exec"}
    shapes = []
    for line in Path(detail["path"]).read_bytes().splitlines():
        row = json.loads(line)
        payload = row.get("payload", {})
        if not isinstance(payload, dict):
            continue
        if row.get("type") == "response_item" and payload.get("type") == "function_call":
            if payload.get("name") in allowed or payload.get("namespace") in allowed:
                shape = {"record_type": "response_item", "payload_type": "function_call", "fields": sorted(payload),
                    **{key: payload[key] for key in ("name", "namespace") if payload.get(key) in allowed}}
                if shape not in shapes:
                    shapes.append(shape)
        if payload.get("type") == "item_completed" and isinstance(payload.get("item"), dict):
            item = payload["item"]
            if item.get("server") == "fbn" and item.get("tool") in allowed:
                shape = {"record_type": row.get("type"), "payload_type": "item_completed", "fields": sorted(item),
                         "server": "fbn", "tool": item["tool"],
                         "item_type": item.get("type") if item.get("type") in {"McpToolCall", "mcpToolCall"} else "<other>"}
                if shape not in shapes:
                    shapes.append(shape)
    return shapes


def main():
    client = MatrixClient()
    owner = None
    pids = set()
    results = []
    shapes = []
    failed = None
    last_report = None
    published_reports = []
    cleanup = {"archive_confirmed": None, "dedicated_client_closed": False,
               "fixture_children_closed": False, "fixture_reports_removed": False}
    try:
        initialize(client)
        # A short disposable path keeps the work-model's save-control copying
        # separate from the binding/transport behaviour being verified.
        with TemporaryDirectory(prefix="fbn-codex-native-", dir="/private/tmp") as folder:
            created = client.request("thread/start", {"cwd": folder, "model": "gpt-6-luna",
                "baseInstructions": "Declared fictional native FBN lifecycle test. Use no tool except the specifically requested fbn summarize_current_session tool, once per request. Its arguments permit only output_directory and no_save. Never add test labels or case fields. Never call bind_current_session or fixture_state.",
                "developerInstructions": "The native client supplies declared fictional answers. Stop after each requested FBN tool result; do not retry failed or deferred cases."})
            owner = created["thread"]["id"]
            client.owner = owner
            work = client.turn(owner, "Write exactly one fictional sentence about a purple test satellite. Do not use tools.")
            smoke.require(work.get("status") == "completed", "fixture_original_work_incomplete")
            baseline = state(client, owner)
            pids.add(baseline["pid"])
            smoke.require(baseline["calls"] == [], "unexpected_fixture_evaluation_before_invocation")
            for case in ("skip", "dismiss", "cancel", "permission", "shutdown"):
                client.case = case
                client.case_forms = []
                before = state(client, owner)
                pids.add(before["pid"])
                output = Path(folder) / case
                if case == "permission":
                    smoke.require(os.geteuid() != 0, "permission_case_requires_unprivileged_user")
                    output = Path("/private/etc/fbn-declared-fictional-output")
                    smoke.require(not output.exists(), "permission_case_destination_already_exists")
                args = {"output_directory": str(output)}
                text = "Use the fbn summarize_current_session tool exactly once with this complete argument object: " + json.dumps(args) + ". Copy that object exactly without adding any fields. Use no other tool; do not retry after its result. The test client supplies declared fictional feedback."
                client.turn_id = None
                client.turn_id = client.start_turn(owner, text)
                if case == "shutdown":
                    try:
                        client.flush_forms()
                        client.wait_turn(owner, client.turn_id, timeout=300)
                    except ExpectedShutdown:
                        pass
                    smoke.require(client.shutdown_seen and len(client.case_forms) == 1, "native_shutdown_seam_not_reached")
                    client.close()
                    cleanup["dedicated_client_closed"] = client.child.poll() is not None
                    smoke.require(cleanup["dedicated_client_closed"], "native_client_did_not_close")
                    smoke.require(not list(output.glob("*.json")), "shutdown_published_report")
                    results.append({"case": case, "status": "passed", "native_pending_form_interrupted_by_host_shutdown": True,
                                    "saved_reports": 0, "evaluator_mode": "declared_fixture_only"})
                    break
                client.flush_forms()
                outcome = client.wait_turn(owner, client.turn_id, timeout=300)
                after = state(client, owner)
                pids.add(after["pid"])
                smoke.require(after["active_controllers"] == 0, "native_controller_left_running")
                calls = after["calls"][len(before["calls"]):]
                smoke.require(all(call["retained_messages"] == 2 for call in calls), "control_dialogue_entered_fixture_input")
                if case == "cancel":
                    smoke.require(outcome.get("status") == "interrupted" and len(client.case_forms) == 1,
                                  "native_turn_not_cancelled")
                    smoke.require(not list(output.glob("*.json")), "cancel_published_report")
                else:
                    smoke.require(outcome.get("status") == "completed", "native_fixture_turn_incomplete")
                    report = tool_result(client, owner, client.turn_id)
                    if report.get("status") == "complete" and isinstance(report.get("saved_submission"), str):
                        published_reports.append((Path(report["saved_submission"]), validate_submission(report["submission"])))
                    last_report = {"status": report.get("status"), "error_code": report.get("error_code"),
                                   "native_forms": len(client.case_forms)}
                    matching = [item for item in client.tool_results if item.get("_test_turn_id") == client.turn_id]
                    native_args = matching[0].get("arguments", {}) if matching else {}
                    if isinstance(native_args, str):
                        native_args = json.loads(native_args)
                    last_report.update({"native_argument_fields": sorted(native_args) if isinstance(native_args, dict) else [],
                        "native_output_matches_requested": isinstance(native_args, dict) and native_args.get("output_directory") == str(output),
                        "native_output_resolves_to_requested": isinstance(native_args, dict)
                            and isinstance(native_args.get("output_directory"), str)
                            and Path(native_args["output_directory"]).resolve() == output.resolve(),
                        "requested_parent_exists": Path(folder).is_dir(), "requested_parent_write_access": os.access(folder, os.W_OK)})
                    if case == "skip":
                        smoke.require(report.get("status") == "complete" and len(client.case_forms) == 1,
                                      "explicit_skip_not_completed")
                        record = validate_submission(report["submission"])
                        smoke.require(record["human_feedback"] == {"will_use": None, "happy_with_work": None, "worked_score": None}
                                      and record["timing"]["work_turns"] == 1, "skip_feedback_or_source_mismatch")
                        path = Path(report["saved_submission"])
                        last_report["saved_parent_resolves_to_requested"] = path.parent.resolve() == output.resolve()
                        smoke.require(path.parent.resolve() == output.resolve() and path.is_file() and json.loads(path.read_bytes()) == record,
                                      "skip_report_save_mismatch")
                    elif case == "dismiss":
                        smoke.require(report.get("status") == "deferred" and report.get("error_code") == "feedback_required"
                                      and len(client.case_forms) == 1, "dismissal_was_not_deferred")
                        smoke.require(not list(output.glob("*.json")), "dismissal_published_report")
                    else:
                        smoke.require(report.get("status") == "failed" and report.get("error_code") == "output_permission_denied"
                                      and not client.case_forms and not calls and not output.exists(),
                                      "permission_failure_was_not_preflighted")
                smoke.require(len(calls) == (0 if case == "permission" else 2), "unexpected_fixture_stage_count")
                results.append({"case": case, "status": "passed", "fixture_stage_calls": len(calls),
                    "native_forms": len(client.case_forms), "active_controllers_after": 0,
                    "saved_reports": 1 if case == "skip" else 0, "evaluator_mode": "declared_fixture_only"})
                print(json.dumps(results[-1]), flush=True)
                if case == "skip":
                    shapes = tool_record_shapes(client, owner)
                    print(json.dumps({"stage": "native_tool_record_shapes", "shapes": shapes}), flush=True)
    except Exception as error:
        failed = str(error) if isinstance(error, RuntimeError) else type(error).__name__
        print(json.dumps({"status": "failed", "error_code": failed}), flush=True)
        if last_report is not None:
            print(json.dumps({"stage": "last_native_result", **last_report}), flush=True)
        if owner is not None and client.child.poll() is None:
            try:
                shapes = tool_record_shapes(client, owner)
                print(json.dumps({"stage": "native_tool_record_shapes", "shapes": shapes}), flush=True)
            except Exception as inspection_error:
                print(json.dumps({"stage": "native_tool_record_inspection_failed",
                                  "error_type": type(inspection_error).__name__}), flush=True)
    finally:
        client.close()
        cleanup["dedicated_client_closed"] = client.child.poll() is not None
        if owner is not None:
            archive_client = MatrixClient()
            try:
                initialize(archive_client)
                archive_client.request("thread/archive", {"threadId": owner}, timeout=30)
                cleanup["archive_confirmed"] = True
            except Exception:
                cleanup["archive_confirmed"] = False
            finally:
                archive_client.close()
        remaining = []
        for pid in pids:
            try:
                os.kill(pid, 0)
                remaining.append(pid)
            except ProcessLookupError:
                pass
        cleanup["fixture_children_closed"] = not remaining
        # Only exact files newly published by this fixture invocation are owned.
        # Never remove a selected parent directory or an unmatched existing file.
        report_cleanup_ok = True
        for path, record in published_reports:
            try:
                if path.exists():
                    actual = json.loads(path.read_bytes())
                    if actual != record or actual.get("record_id") != record["record_id"]:
                        report_cleanup_ok = False
                        continue
                    path.unlink()
            except (OSError, ValueError):
                report_cleanup_ok = False
        cleanup["fixture_reports_removed"] = report_cleanup_ok
        evidence = {"kind": "actual_native_lifecycle_declared_fixture_evaluator", "host": "Codex",
            "real_fbn_semantic_evaluator_requests": 0, "cases": results, "cleanup": cleanup,
            "observed_tool_record_shapes": shapes,
            "error_code": failed,
            "status": "passed" if len(results) == 5 and failed is None
                and all(cleanup.values()) else "incomplete"}
        EVIDENCE.write_text(json.dumps(evidence, indent=2) + "\n")
        print(json.dumps({"stage": "native_fixture_matrix", "status": evidence["status"],
                          "cases_passed": len(results), "cleanup": cleanup}), flush=True)
    return 0 if evidence["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
