"""Declared evaluator test double behind the real Codex native adapter.

Only model drafting is replaced. Hook binding, native capture, the controller,
question transport, publication and cancellation use maintained production code.
This server is never a production registration or evidence of model access.
"""
import os
from pathlib import Path
import sys
import threading


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from fbn.session_analysis.analysis.contracts import unknown_claim
from fbn.session_analysis.codex_adapter import SUMMARY_TOOL, StdioServer, _metadata
from fbn.session_analysis.input import InputError
from fbn.session_analysis.transports import memory_codex


CURRENT = threading.local()
CALLS = {}
IDLE = {}
LOCK = threading.Lock()


class FixtureEvaluator:
    def __init__(self, profile):
        self.profile = profile
        self.cancelled = threading.Event()

    def set_cancellation(self, event):
        self.cancelled = event

    def call(self, stage, payload, schema):
        if self.cancelled.is_set():
            raise InputError("cancelled")
        messages = payload["messages"] if stage == "evidence" else payload["dialogue"]["messages"]
        with LOCK:
            CALLS.setdefault(CURRENT.owner, []).append({"stage": stage, "retained_messages": len(messages)})
        first = next(message for message in messages if message["role"] == "user")
        if stage == "evidence":
            draft = {
                "narrative": {"schema": "fbn-session-narrative-1",
                    "objective": {"text": "Declared fictional lifecycle check.", "source_refs": [first["ref"]]},
                    "requirements": [], "work": [], "outputs": [], "unresolved_items": []},
                "evidence": [{"id": "q1", "source_ref": first["ref"], "quote": first["text"],
                    "occurrence": 0, "speaker_context": "own_user_statement"}],
                "events": [], "inspected_user_refs": [row["ref"] for row in messages if row["role"] == "user"],
                "unresolved_user_refs": [],
            }
        else:
            draft = {
                "classification": {"objective": "Declared fictional lifecycle check", "primary_category": "other",
                    "secondary_categories": [], "task_type": "fixture_validation", "difficulty": "unknown",
                    "multiple_objectives": False, "evidence_ids": ["q1"], "rationale": "Declared model-boundary test double."},
                "assessment": {key: unknown_claim("no_feedback") for key in ("acceptance", "satisfaction", "task_success")},
                "additional_evidence": [], "event_updates": [],
                "latest_substantive_output_refs": [row["ref"] for row in messages if row["role"] == "assistant"][-1:],
                "inspected_message_refs": [row["ref"] for row in messages],
            }
        return draft, {"stage": stage, "evaluator": self.profile.identity,
                       "reported_model": None, "actual_model_status": "unverified",
                       "usage": {}, "adapter_version": "declared-native-lifecycle-fixture"}


class FixtureServer(StdioServer):
    def __init__(self):
        super().__init__()
        self.tools = list(self.tools) + [{"name": "fixture_state", "description": "Declared native lifecycle test diagnostics only.",
            "inputSchema": {"type": "object", "properties": {"wait_idle": {"type": "boolean"}}, "additionalProperties": False}}]

    def _handle_tool(self, params, request_id):
        if params.get("name") == "fixture_state":
            meta = params.get("_meta", {})
            owner = meta.get("threadId")
            if not isinstance(owner, str):
                raise InputError("codex_session_context_required")
            with LOCK:
                idle = IDLE.get(owner)
            if params.get("arguments", {}).get("wait_idle", True) and idle is not None:
                idle.wait(timeout=5)
            with LOCK, self.tool._lock:
                return {"status": "fixture_state", "evaluator_mode": "declared_fixture_only",
                    "calls": list(CALLS.get(owner, [])), "active_controllers": len(self.tool._controllers),
                    "pid": os.getpid()}
        if params.get("name") != SUMMARY_TOOL:
            return super()._handle_tool(params, request_id)
        CURRENT.owner = _metadata(params)[0]
        with LOCK:
            idle = IDLE.setdefault(CURRENT.owner, threading.Event())
            idle.clear()
        try:
            return super()._handle_tool(params, request_id)
        finally:
            idle.set()
            del CURRENT.owner


if __name__ == "__main__":
    memory_codex.CodexMemoryExecutor = FixtureEvaluator
    raise SystemExit(FixtureServer().serve())
