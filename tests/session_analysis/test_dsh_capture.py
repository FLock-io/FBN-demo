from copy import deepcopy
from io import BytesIO
import json
import unittest
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from fbn.session_analysis.capture.dsh import DshExportError, read_export, read_snapshot
from fbn.session_analysis.input import normalize_memory

_START = 1794644517940
_ID = "fictional-dsh-session"
_FINGERPRINT = "fictional-fingerprint"


def _row(name, data, surface=False):
    return {"type": name, "data": data, **({"surfaceOp": "append"} if surface else {})}


def _index(rows):
    for seq, row in enumerate(rows):
        row.update(seq=seq, time=_START + seq * 100)
    return rows


def _user(text, kind="user", attachments=False):
    blocks = [{"type": "text", "text": text}]
    if attachments:
        blocks.append({"type": "file", "attachment": {"name": "fictional attachment name"}})
    return _row("user/message", {"source": {"kind": kind}, "role": "user", "content": blocks}, True)


def _response(turn, step, content, usage, model="fictional-model", stream=None):
    message = {"source": {"kind": "model", "provider": "fictional", "model": model},
               "role": "assistant", "content": content}
    return _row("assistant/message", {"turn": turn, "step": step, "message": message,
                                      "usage": usage, "stream": stream or []}, True)


def _log():
    return _index([
        _row("session/created", {}),
        _row("turn/start", {"turn": 1}),
        _user("Use the supplied sample to draft a label.", attachments=True),
        _user("fictional injected context", "agent-instructions"),
        _row("step/start", {"turn": 1, "step": 1}),
        _row("request/header", {"header": {"config": {"provider": "fictional", "model": "fictional-model",
                                                     "reasoningEffort": "high"}}}),
        _response(1, 1, [{"type": "reasoning", "text": "fictional reasoning trace"},
                         {"type": "text", "text": "I checked the sample."},
                         {"type": "tool-call", "id": "fictional-call", "name": "bash"}],
                  {"inputTokens": 20, "cacheReadTokens": 5, "cacheWriteTokens": 2,
                   "outputTokens": 10, "reasoningTokens": 3, "totalTokens": 37},
                  stream=[{"type": "reasoning-chunks", "time0": _START + 450, "texts": ["", "read"],
                           "dt": [15], "index": 0}]),
        _row("tool/call", {"turn": 1, "step": 1, "callId": "fictional-call", "name": "bash",
                           "arguments": "fictional internal tool arguments"}),
        _row("tool/result", {"turn": 1, "step": 1,
                             "message": {"role": "tool", "source": {"kind": "tool", "callId": "fictional-call"},
                                         "content": [{"type": "text", "text": "fictional internal tool result"}]}}, True),
        _row("step/end", {"turn": 1, "step": 1}),
        _row("step/start", {"turn": 1, "step": 2}),
        _response(1, 2, [{"type": "text", "text": "Blue sprout."}],
                  {"inputTokens": 4, "cacheReadTokens": 0, "cacheWriteTokens": 0,
                   "outputTokens": 2, "reasoningTokens": 0}, model="fictional-other"),
        _row("step/end", {"turn": 1, "step": 2}),
        _row("turn/end", {"turn": 1, "reason": {"kind": "completed"}}),
        _row("command/run", {"command": "export"}),
        _row("command/done", {"command": "export"}),
    ])


def _zip(events, *, filename="session.v4.jsonl", version=4, suffix=b"", extra=(), newline=True):
    header = {"type": "session", "version": version, "id": _ID, "createdAt": _START,
              "cwd": "fictional private workspace", "isSeeded": False, "delegationDepth": 0}
    raw_log = b"\n".join(json.dumps(row).encode() for row in [header, *events])
    raw_log += b"\n" if newline else b""
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr(filename, raw_log + suffix)
        for name, contents in extra:
            archive.writestr(name, contents)
    return buffer.getvalue()


class DshCaptureTests(unittest.TestCase):
    def test_exports_preserve_root_turns_routes_and_measurements(self):
        raw = _zip(_log(), extra=[("subagents/fictional-child/session.v4.jsonl", "ignored descendant"),
                                  ("media/fictional.png", "ignored attachment"),
                                  ("../out-of-scope", "ignored member")])
        summary = read_export(raw, _FINGERPRINT)
        packet = normalize_memory(summary, _FINGERPRINT)["packet"]
        self.assertEqual([m["text"] for m in packet["messages"]],
                         ["Use the supplied sample to draft a label.", "I checked the sample.", "Blue sprout."])
        self.assertEqual([m["kind"] for m in packet["messages"]],
                         ["task_request", "assistant_update", "assistant_final"])
        self.assertEqual(packet["messages"][0]["attachment_count"], 1)
        self.assertEqual(summary["usage"]["tool_names"], {"shell": 1})
        self.assertEqual(summary["usage"]["resources"], {"input_tokens": 31, "cached_input_tokens": 5,
                         "output_tokens": 12, "reasoning_output_tokens": 3, "total_tokens": 43})
        self.assertEqual(summary["usage"]["resource_coverage"]["status"], "recorded_turns")
        self.assertEqual(summary["usage"]["first_token_ms"], 65)
        segments = summary["configuration"]["segments"]
        self.assertEqual([s["turns"] for s in segments], [1, 0])
        self.assertEqual([s["configuration"]["model"] for s in segments], ["fictional-model", "fictional-other"])
        self.assertEqual([s["configuration"]["effort"] for s in segments], ["high", "unknown"])
        serialized = json.dumps(summary)
        for omitted in ("fictional internal", "fictional injected", "fictional reasoning trace",
                        "fictional private workspace", _ID, "ignored descendant"):
            self.assertNotIn(omitted, serialized)

    def test_uses_last_stream_sample_once_and_labels_partial_usage(self):
        rows = _log()
        rows[11]["data"].pop("usage")
        rows.insert(11, _row("assistant/attempt", {"turn": 1, "step": 2, "stream": [
            {"type": "chunk", "chunk": {"type": "usage", "usage": {"inputTokens": 0, "outputTokens": 1}}},
            {"type": "chunk", "chunk": {"type": "usage", "usage": {"inputTokens": 2, "outputTokens": 1}}},
        ]}))
        summary = read_export(_zip(_index(rows)), _FINGERPRINT)
        self.assertEqual(summary["usage"]["resources"]["total_tokens"], 40)
        self.assertEqual(summary["usage"]["resource_coverage"]["status"], "partial_lower_bound")
        self.assertIsNone(summary["configuration"]["segments"][1]["resources"]["total_tokens"])

    def test_maps_explicitly_disabled_reasoning_to_none(self):
        rows = _log()
        rows[5]["data"]["header"]["config"]["reasoningEffort"] = "off"
        summary = read_export(_zip(rows), _FINGERPRINT)
        self.assertEqual(summary["configuration"]["segments"][0]["configuration"]["effort"], "none")

    def test_counts_nested_dispatch_once_and_tracks_missing_retry_attempt(self):
        rows = _log()
        nested = {"name": "read", "rootCallId": "fictional-call", "parentCallId": "fictional-call",
                  "subCallId": "fictional-subcall", "arguments": "fictional dispatch value"}
        rows[8:8] = [_row("tool/ptc-dispatch-start", nested), _row("tool/ptc-dispatch", nested)]
        index = next(i for i, row in enumerate(rows) if row["type"] == "assistant/message" and row["data"]["step"] == 2)
        rows.insert(index, _row("llm/retry-started", {"turn": 1, "step": 2}))
        result = read_export(_zip(_index(rows)), _FINGERPRINT)
        self.assertEqual(result["usage"]["tool_names"], {"shell": 1, "read_file": 1})
        self.assertEqual(result["usage"]["resources"]["total_tokens"], 43)
        self.assertEqual(result["usage"]["resource_coverage"]["status"], "partial_lower_bound")
        self.assertNotIn("fictional dispatch value", json.dumps(result))

    def test_open_suffix_is_deferred_and_closed_interruption_is_retained(self):
        rows = _log()[:14]
        rows += [_row("turn/start", {"turn": 2}), _user("Second request."), _row("step/start", {"turn": 2, "step": 1})]
        with self.assertRaises(DshExportError) as raised:
            read_export(_zip(_index(rows)), _FINGERPRINT)
        self.assertEqual((raised.exception.code, raised.exception.status), ("unfinished_work", "deferred"))
        rows.append(_row("turn/end", {"turn": 2, "reason": {"kind": "aborted"}}))
        result = read_export(_zip(_index(rows)), _FINGERPRINT)
        self.assertEqual(result["session"]["final_status"], "interrupted")
        self.assertEqual(result["session"]["status_counts"], {"completed": 1, "interrupted": 1})
        self.assertEqual(result["usage"]["user_followups"], 1)
        self.assertEqual(result["usage"]["resources"]["total_tokens"], 43)
        self.assertEqual(result["usage"]["resource_coverage"]["status"], "partial_lower_bound")

    def test_native_identity_and_sequence_cutoff(self):
        rows = _log()[:14]
        batch = read_export(_zip(rows), _FINGERPRINT)
        rows += [_row("turn/start", {"turn": 2}), _user("Exclude the active invocation."),
                 _row("turn/end", {"turn": 2, "reason": {"kind": "completed"}})]
        source = {"session_id": _ID, "events": _index(rows)}
        frozen = read_snapshot(source, _FINGERPRINT, expected_session_id=_ID, completed_before=16)
        self.assertEqual(frozen, batch)
        with self.assertRaisesRegex(DshExportError, "^dsh_session_mismatch$"):
            read_snapshot({"session_id": "other", "events": None}, _FINGERPRINT,
                          expected_session_id=_ID, completed_before=14)
        with self.assertRaisesRegex(DshExportError, "^no_eligible_work$"):
            read_snapshot(source, _FINGERPRINT, expected_session_id=_ID, completed_before=13)
        with self.assertRaisesRegex(DshExportError, "^invalid_cutoff$"):
            read_snapshot(source, _FINGERPRINT, expected_session_id=_ID, completed_before=18)

    def test_malformed_ambiguous_unsupported_and_oversized_exports(self):
        rows = _log()
        broken_order = deepcopy(rows)
        broken_order[3]["seq"] = 2
        cases = [
            (b"not a ZIP", "invalid_dsh_export"),
            (_zip(rows, filename="subagents/a/session.v4.jsonl"), "invalid_dsh_export"),
            (_zip(rows, extra=[("session.v3.jsonl", "")]), "invalid_dsh_export"),
            (_zip(rows, filename="session.v3.jsonl", version=3), "unsupported_dsh_export_version"),
            (_zip(rows, version=3), "unsupported_dsh_export_version"),
            (_zip(rows, suffix=b"{malformed}\n"), "invalid_dsh_export"),
            (_zip(rows, newline=False), "incomplete_source_line"),
            (_zip(broken_order), "invalid_dsh_event_sequence"),
        ]
        for raw, code in cases:
            with self.subTest(code=code), self.assertRaisesRegex(DshExportError, "^" + code + "$"):
                read_export(raw, _FINGERPRINT)
        raw = _zip(rows)
        with patch("fbn.session_analysis.capture.dsh._MAX_LOG_BYTES", len(raw) + 10):
            with self.assertRaisesRegex(DshExportError, "^source_too_large$"):
                read_export(raw, _FINGERPRINT)
