import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import urllib.error
from unittest.mock import patch

from fbn.session_analysis.analysis.contracts import obj, string
from fbn.session_analysis.config import ModelProfile
from fbn.session_analysis.transports.memory_codex import ModelError
from fbn.session_analysis.transports.opencode_go import API_KEY_ENV, ENDPOINT, OpenCodeGoExecutor


SCHEMA = obj({"answer": string()})
PROFILE = {"harness": "opencode-go", "transport": "opencode-go-chat",
           "model": "deepseek-v4.1-flash", "reasoning_effort": "high"}
CANARY = "FICTIONAL-PRIVATE-TRANSPORT-CANARY"


def completion():
    return {
        "model": PROFILE["model"],
        "choices": [{"finish_reason": "stop", "message": {"content": json.dumps({"answer": CANARY})}}],
        "usage": {"prompt_tokens": 11, "completion_tokens": 7, "prompt_cache_hit_tokens": 4,
                  "completion_tokens_details": {"reasoning_tokens": 2}, "private_marker": CANARY},
    }


class OpenCodeGoTransportTests(unittest.TestCase):
    def setUp(self):
        self.executor = OpenCodeGoExecutor(ModelProfile(**PROFILE))
        self.env = patch.dict(os.environ, {API_KEY_ENV: "fixture-key"})
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_stages_use_the_pinned_model_and_a_fresh_run_session(self):
        sessions = []

        def open_request(request, timeout):
            self.assertEqual(request.full_url, ENDPOINT)
            self.assertEqual(request.get_method(), "POST")
            self.assertEqual(request.get_header("Authorization"), "Bearer fixture-key")
            self.assertEqual(request.get_header("User-agent"), "fbn-session-analysis/1.0")
            self.assertGreater(timeout, 0)
            sessions.append(request.get_header("X-opencode-session"))
            body = json.loads(request.data)
            self.assertEqual(body["model"], PROFILE["model"])
            self.assertEqual(body["reasoning_effort"], "high")
            self.assertEqual(body["thinking"], {"type": "enabled"})
            self.assertEqual(body["response_format"], {"type": "json_object"})
            self.assertNotIn("tools", body)
            system, user = body["messages"]
            self.assertEqual(system["role"], "system")
            self.assertNotIn(CANARY, system["content"])
            self.assertIn(json.dumps(SCHEMA, sort_keys=True), system["content"])
            self.assertEqual(user["role"], "user")
            self.assertIn(CANARY, user["content"])
            return io.BytesIO(json.dumps(completion()).encode())

        payload = {"session_id": CANARY}
        with patch.object(self.executor._opener, "open", side_effect=open_request):
            for stage in ("evidence", "assessment"):
                answer, call = self.executor.call(stage, payload, SCHEMA)
                self.assertEqual(answer, {"answer": CANARY})
                self.assertEqual(call["stage"], stage)
                self.assertEqual(call["evaluator"], PROFILE)
                self.assertEqual(call["reported_model"], PROFILE["model"])
                self.assertEqual(call["usage"], {"input_tokens": 11, "cached_input_tokens": 4,
                                                 "output_tokens": 7, "reasoning_output_tokens": 2,
                                                 "total_tokens": 18})
                self.assertNotIn(CANARY, json.dumps(call))
        self.assertRegex(sessions[0], r"^ses_[0-9a-f]{32}$")
        self.assertEqual(sessions, [sessions[0], sessions[0]])
        self.assertNotEqual(sessions[0], CANARY)
        other = OpenCodeGoExecutor(ModelProfile(**PROFILE))
        with patch.object(other._opener, "open", side_effect=open_request):
            other.call("evidence", payload, SCHEMA)
        self.assertNotEqual(sessions[0], sessions[2])

    def test_absent_credentials_stop_before_request(self):
        with patch.dict(os.environ, {API_KEY_ENV: ""}):
            with patch.object(self.executor._opener, "open") as opener:
                with self.assertRaisesRegex(ModelError, "^model_access_denied$"):
                    self.executor.call("evidence", {}, SCHEMA)
                opener.assert_not_called()

    def test_only_desktop_can_reuse_configured_opencode_go_credentials(self):
        desktop = OpenCodeGoExecutor(ModelProfile(**PROFILE), use_desktop_credentials=True)
        with TemporaryDirectory() as directory, patch.dict(os.environ, {"XDG_DATA_HOME": directory}):
            path = Path(directory) / "opencode" / "auth.json"
            path.parent.mkdir()
            path.write_text(json.dumps({"opencode-go": {"type": "api", "key": "desktop-fixture-key"}}))
            self.assertEqual(desktop._api_key(), "fixture-key")
            with patch.dict(os.environ, {API_KEY_ENV: ""}):
                self.assertEqual(desktop._api_key(), "desktop-fixture-key")
                with self.assertRaisesRegex(ModelError, "^model_access_denied$"):
                    self.executor.verify_runtime()

    def test_http_errors_are_sanitized(self):
        for status, code in [(401, "model_access_denied"), (404, "model_unavailable"),
                             (307, "transport_failed"), (500, "transport_failed")]:
            with self.subTest(status=status):
                error = urllib.error.HTTPError(ENDPOINT, status, CANARY, {}, io.BytesIO(CANARY.encode()))
                with patch.object(self.executor._opener, "open", side_effect=error):
                    with self.assertRaisesRegex(ModelError, f"^{code}$"):
                        self.executor.call("evidence", {}, SCHEMA)

    def test_identity_mismatch_incomplete_and_invalid_responses_are_rejected(self):
        changed_model = dict(completion(), model="some-other-model")
        missing_model = completion()
        del missing_model["model"]
        wrong_effort = dict(completion(), reasoning_effort="low")
        incomplete = completion()
        incomplete["choices"][0]["finish_reason"] = "length"
        tool_calls = completion()
        tool_calls["choices"][0]["message"]["tool_calls"] = [{"id": CANARY}]
        invalid_json = completion()
        invalid_json["choices"][0]["message"]["content"] = CANARY
        invalid_contract = completion()
        invalid_contract["choices"][0]["message"]["content"] = "{}"
        for result, code in [
            (changed_model, "model_identity_mismatch"),
            (missing_model, "model_identity_mismatch"),
            (wrong_effort, "model_identity_mismatch"),
            (incomplete, "invalid_model_response"),
            (tool_calls, "invalid_model_response"),
            (invalid_json, "invalid_model_response"),
            (invalid_contract, "invalid_model_response"),
        ]:
            with self.subTest(code=code):
                response = io.BytesIO(json.dumps(result).encode())
                with patch.object(self.executor._opener, "open", return_value=response):
                    with self.assertRaisesRegex(ModelError, f"^{code}$"):
                        self.executor.call("assessment", {}, SCHEMA)
