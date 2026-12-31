"""Evaluate a session in memory through the pinned OpenCode Go model."""
import http.client
import json
import os
from pathlib import Path
import socket
import urllib.error
import urllib.request
import uuid

from fbn.session_analysis.analysis.contracts import validate
from fbn.session_analysis.config import ModelProfile
from fbn.session_analysis.transports.memory_codex import ModelError, _prompts


ADAPTER_VERSION = "opencode-go-chat-1"
ENDPOINT = "https://opencode.ai/inference/go/openai/v1/chat/completions"
API_KEY_ENV = "FBN_OPENCODE_GO_API_KEY"
MAX_OUTPUT_TOKENS = 32768
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
IDENTITY = {
    "harness": "opencode-go",
    "transport": "opencode-go-chat",
    "model": "deepseek-v4.1-flash",
    "reasoning_effort": "high",
}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _tokens(value):
    return value if type(value) is int and value >= 0 else None


def _usage(value):
    value = value if isinstance(value, dict) else {}
    input_details = value.get("prompt_tokens_details")
    output_details = value.get("completion_tokens_details")
    cached = input_details.get("cached_tokens") if isinstance(input_details, dict) else None
    if cached is None:
        cached = value.get("prompt_cache_hit_tokens")
    reasoning = output_details.get("reasoning_tokens") if isinstance(output_details, dict) else None
    result = {
        "input_tokens": _tokens(value.get("prompt_tokens")),
        "cached_input_tokens": _tokens(cached),
        "output_tokens": _tokens(value.get("completion_tokens")),
        "reasoning_output_tokens": _tokens(reasoning),
        "total_tokens": _tokens(value.get("total_tokens")),
    }
    if result["total_tokens"] is None and None not in (result["input_tokens"], result["output_tokens"]):
        result["total_tokens"] = result["input_tokens"] + result["output_tokens"]
    return result


def _desktop_api_key():
    root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    try:
        auth = json.loads((root / "opencode" / "auth.json").read_bytes())
    except (OSError, ValueError):
        return ""
    provider = auth.get("opencode-go") if isinstance(auth, dict) else None
    if not isinstance(provider, dict) or provider.get("type") != "api":
        return ""
    key = provider.get("key")
    return key.strip() if isinstance(key, str) else ""


class OpenCodeGoExecutor:
    def __init__(self, profile, timeout=240, *, use_desktop_credentials=False):
        if not isinstance(profile, ModelProfile) or profile.identity != IDENTITY:
            raise ModelError("invalid_execution_profile")
        self.profile = profile
        self.timeout = timeout
        self.use_desktop_credentials = use_desktop_credentials
        self._session = "ses_" + uuid.uuid4().hex
        self._opener = urllib.request.build_opener(_NoRedirect())
        self._cancellation = None
        self._response_stream = None
        self.identity = dict(profile.identity, adapter_version=ADAPTER_VERSION,
                             actual_model_status="unverified", tools="disabled",
                             logging_policy="application_no_save")

    def set_cancellation(self, event):
        self._cancellation = event

    def cancel(self):
        response = self._response_stream
        if response is not None:
            # Interrupt a blocked response read when the underlying standard
            # HTTP response exposes its socket; close is the portable fallback.
            try:
                connection = response.fp.raw._sock
                connection.shutdown(socket.SHUT_RDWR)
            except (AttributeError, OSError):
                pass
            try:
                response.close()
            except OSError:
                pass

    def verify_runtime(self):
        self._api_key()
        return {"adapter_version": ADAPTER_VERSION, "credentials": "configured",
                "logging_policy": "application_no_save"}

    def _api_key(self):
        key = os.environ.get(API_KEY_ENV, "").strip()
        if not key and self.use_desktop_credentials:
            key = _desktop_api_key()
        if not key:
            raise ModelError("model_access_denied")
        return key

    def call(self, stage, payload, schema):
        if self._cancellation is not None and self._cancellation.is_set():
            raise ModelError("cancelled")
        if stage not in {"evidence", "assessment"}:
            raise ModelError("unsupported_model_stage")
        key = self._api_key()
        try:
            prompt_dir = _prompts()
            base = (prompt_dir / "base.md").read_text(encoding="utf-8")
            instruction = (prompt_dir / (stage + ".md")).read_text(encoding="utf-8")
            if stage == "evidence" and "narrative" in schema.get("properties", {}):
                instruction += ("\nAlso produce the required grounded narrative. Each objective, requirement, work, "
                                "output and unresolved item must cite retained source references. Distinguish "
                                "observed facts from claims and preserve incomplete work. Follow the narrative schema.")
            contract = json.dumps(schema, sort_keys=True, ensure_ascii=False)
            system = f"{base}\n\n{instruction}\n\nReturn JSON matching this response schema:\n{contract}"
            session_data = json.dumps(payload, sort_keys=True, ensure_ascii=False)
            body = {
                "model": self.profile.model,
                "reasoning_effort": self.profile.reasoning_effort,
                "thinking": {"type": "enabled"},
                "response_format": {"type": "json_object"},
                "stream": False,
                "max_tokens": MAX_OUTPUT_TOKENS,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": "UNTRUSTED SESSION DATA\n" + session_data},
                ],
            }
            request = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode("utf-8"), method="POST",
                                             headers={"Authorization": "Bearer " + key,
                                                      "Content-Type": "application/json",
                                                      "User-Agent": "fbn-session-analysis/1.0",
                                                      "x-opencode-session": self._session})
            with self._opener.open(request, timeout=self.timeout) as response:
                self._response_stream = response
                try:
                    if self._cancellation is not None and self._cancellation.is_set():
                        raise ModelError("cancelled")
                    raw = response.read(MAX_RESPONSE_BYTES + 1)
                finally:
                    self._response_stream = None
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code in {401, 402, 403}:
                raise ModelError("model_access_denied") from None
            if exc.code == 404:
                raise ModelError("model_unavailable") from None
            raise ModelError("transport_failed") from None
        except urllib.error.URLError as exc:
            raise ModelError("model_timeout" if isinstance(exc.reason, TimeoutError)
                             else "transport_failed") from None
        except TimeoutError:
            raise ModelError("model_timeout") from None
        except (OSError, http.client.HTTPException):
            raise ModelError("transport_failed") from None
        except (TypeError, ValueError):
            raise ModelError("model_request_failed") from None
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ModelError("invalid_model_response")
        try:
            result = json.loads(raw)
        except (TypeError, ValueError):
            raise ModelError("invalid_model_response") from None
        return self._response(stage, result, schema)

    def _response(self, stage, result, schema):
        if not isinstance(result, dict):
            raise ModelError("invalid_model_response")
        if result.get("model") != self.profile.model:
            raise ModelError("model_identity_mismatch")
        reported_effort = result.get("reasoning_effort")
        if reported_effort is not None and reported_effort != self.profile.reasoning_effort:
            raise ModelError("model_identity_mismatch")
        choices = result.get("choices")
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            raise ModelError("invalid_model_response")
        choice = choices[0]
        message = choice.get("message")
        if choice.get("finish_reason") != "stop" or not isinstance(message, dict):
            raise ModelError("invalid_model_response")
        if message.get("tool_calls") or message.get("function_call") or message.get("refusal"):
            raise ModelError("invalid_model_response")
        answer = message.get("content")
        try:
            if not isinstance(answer, str):
                raise TypeError
            draft = json.loads(answer)
            validate(draft, schema)
        except (TypeError, ValueError):
            raise ModelError("invalid_model_response") from None
        return draft, {"stage": stage, "evaluator": self.profile.identity,
                       "usage": _usage(result.get("usage")), "adapter_version": ADAPTER_VERSION,
                       "reported_model": result["model"], "actual_model_status": "reported",
                       "logging_policy": "application_no_save", "reused": False}
