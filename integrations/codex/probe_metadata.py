#!/usr/bin/env python3
"""Fictional-test MCP server exposing metadata capabilities, never identities.

This is a capability probe, not an analysis adapter or a production registration.
It runs only when explicitly selected by the dedicated probe client below.
"""
import json
from pathlib import Path
import sys
import tempfile
import threading
import time


ROOT = Path(__file__).resolve().parents[2]
RUNTIME_ROOT = ROOT / "scripts" if (ROOT / "scripts" / "fbn").is_dir() else ROOT
sys.path.insert(0, str(RUNTIME_ROOT))
from fbn.session_analysis.codex_adapter import BIND_TOOL, StdioServer, _Binding, _feedback_answers, _feedback_schema, _metadata, _source_reader, _tool_result
from fbn.session_analysis.input import InputError
from fbn.session_analysis.workflow import QUESTIONS


class MetadataProbeServer(StdioServer):
    def _call(self, request):
        params = request.get("params", {})
        if params.get("name") == BIND_TOOL:
            return super()._call(request)
        meta = params.get("_meta", {})
        turn = meta.get("x-codex-turn-metadata") if isinstance(meta, dict) else None
        decoded = turn
        if isinstance(turn, str):
            try:
                decoded = json.loads(turn)
            except ValueError:
                decoded = None
        value = {"probe": "native_model_mcp_metadata",
                 "metadata_fields": {key: type(item).__name__ for key, item in meta.items()} if isinstance(meta, dict) else {},
                 "turn_fields": {key: type(item).__name__ for key, item in decoded.items()} if isinstance(decoded, dict) else {},
                 "thread_session_equal": meta.get("threadId") == meta.get("sessionId") if isinstance(meta, dict) else False}
        try:
            key = _metadata(params)
            value["adapter_metadata_valid"] = True
            value["runtime_hook_binding_present"] = key in self.tool._bindings
        except InputError as error:
            value["adapter_metadata_valid"] = False
            value["error_code"] = error.code
        if "--forms" in sys.argv:
            response = self.request("elicitation/create", {"mode": "form",
                "message": "Rate declared fictional probe work. These are controlled test answers, not human feedback on real work.",
                "requestedSchema": _feedback_schema(QUESTIONS)}, request["id"], threading.Event())
            value["native_form_valid"] = _feedback_answers(response) == {
                "will_use": True, "happy_with_work": "neutral", "worked_score": 4}
        self.send({"jsonrpc": "2.0", "id": request["id"], "result": _tool_result(value)})


def probe():
    from smoke import Client
    forms = "--forms" in sys.argv
    source_probe = "--source" in sys.argv
    client = Client(["-B", str(Path(__file__).resolve()), "--server", *(["--forms"] if forms else [])])
    threads = []
    try:
        client.request("initialize", {"clientInfo": {"name": "fbn-metadata-probe", "version": "1.0.0"},
                                      "capabilities": {"experimentalApi": True}})
        client.send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
        with tempfile.TemporaryDirectory(prefix="fbn-codex-metadata-") as folder:
            turns = []
            for _ in range(2 if forms else 1):
                created = client.request("thread/start", {"cwd": folder, "model": "gpt-6-luna",
                    "baseInstructions": "This is a declared fictional FBN runtime capability probe. Call only the requested FBN tool once; do not inspect files or run commands."})
                thread = created["thread"]["id"]
                threads.append(thread)
                if source_probe:
                    work = client.turn(thread, "Write exactly one declared fictional sentence about a blue satellite. Do not use any tools.")
                    if work.get("status") != "completed":
                        raise RuntimeError("fictional_source_work_incomplete")
                result = client.request("turn/start", {"threadId": thread, "effort": "medium", "input": [{"type": "text", "text":
                    "Call the fbn summarize_current_session tool once with no_save=true. It is a declared fictional metadata/form probe; do not call any other tools."}]})
                turns.append((thread, result["turn"]["id"]))
            for thread, turn_id in turns:
                result = client.wait_turn(thread, turn_id)
                print(json.dumps({"stage": "model_turn", "status": result.get("status")}), flush=True)
                if source_probe:
                    detail = client.request("thread/read", {"threadId": thread})["thread"]
                    path = detail.get("path")
                    if not isinstance(path, str):
                        raise RuntimeError("native_transcript_path_unavailable")
                    try:
                        captured = _source_reader(_Binding(thread, turn_id, "controlled-source-probe", Path(path), time.monotonic()), 120000)
                    except InputError as error:
                        print(json.dumps({"stage": "native_source_reader", "status": "failed", "error_code": error.code}), flush=True)
                        return 1
                    print(json.dumps({"stage": "native_source_reader", "status": "complete",
                        "retained_work_turns": captured["summary"]["usage"]["turns"],
                        "retained_messages": len(captured["packet"]["messages"]),
                        "excludes_probe_turn": captured["summary"]["usage"]["turns"] == 1}), flush=True)
            found = 0
            for call in client.tool_results:
                for content in (call.get("result") or {}).get("content", []):
                    if content.get("type") == "text":
                        value = json.loads(content["text"])
                        if value.get("probe") == "native_model_mcp_metadata":
                            print(json.dumps(value), flush=True)
                            found += 1
            if forms:
                owners_match = {form["thread"] for form in client.forms} == set(threads)
                print(json.dumps({"stage": "native_form_ownership", "forms": len(client.forms), "separate_threads": owners_match}), flush=True)
                return 0 if found == 2 and len(client.forms) == 2 and owners_match else 1
            return 0 if found else 1
    except Exception as error:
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


if __name__ == "__main__":
    raise SystemExit(MetadataProbeServer().serve() if "--server" in sys.argv else probe())
