"""Optional direct OpenAI Responses transport; never uses ChatGPT login tokens."""
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from fbn.session_analysis.analysis.contracts import validate
from fbn.session_analysis.transports.codex import ModelError, PROMPTS
from fbn.session_analysis.analysis.storage import canonical, fingerprint, now, private_dir, write_json

ENDPOINT = "https://api.openai.com/v1/responses"


class OpenAIResponsesJudge:
    def __init__(self, model, reasoning="high", timeout=240, api_key_env="OPENAI_API_KEY", max_output_tokens=32768):
        if not os.environ.get(api_key_env, "").strip():
            raise ValueError("%s is not configured; no API request was sent" % api_key_env)
        self.model, self.reasoning, self.timeout = model, reasoning, timeout
        self.api_key_env, self.max_output_tokens = api_key_env, max_output_tokens
        self.identity = {"transport": "openai-responses", "endpoint": ENDPOINT, "model": model,
                         "reasoning": reasoning, "tools": "none", "store": False,
                         "max_output_tokens": max_output_tokens}

    def call(self, stage, payload, schema, directory):
        directory = private_dir(directory)
        instructions = (PROMPTS / "base.md").read_text(encoding="utf-8") + "\n\n" + (PROMPTS / (stage + ".md")).read_text(encoding="utf-8")
        body = {"model": self.model, "reasoning": {"effort": self.reasoning},
                "instructions": instructions, "input": "UNTRUSTED SESSION DATA\n" + canonical(payload),
                "text": {"format": {"type": "json_schema", "name": "session_analytics_" + stage,
                                     "strict": True, "schema": schema}},
                "store": False, "max_output_tokens": self.max_output_tokens}
        signature = fingerprint({"body": body, "evaluator": self.identity})
        cache = directory / "result.json"
        if cache.exists():
            saved = json.loads(cache.read_text(encoding="utf-8"))
            if saved.get("request_sha256") == signature:
                validate(saved["result"], schema)
                return saved["result"], dict(saved["call"], reused=True)
        key = os.environ.get(self.api_key_env, "").strip()
        if not key:
            raise ModelError("Configured API key is unavailable; no request was sent")
        write_json(directory / "request.json", body)
        call_id = str(uuid4())
        call = {"call_id": call_id, "stage": stage, "started_at": now(), "request_sha256": signature,
                "usage": {}, "evaluator": self.identity, "reused": False}
        ledger = directory / ("call-" + call_id + ".json")
        request = Request(ENDPOINT, data=canonical(body).encode(),
                          headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"}, method="POST")
        try:
            with urlopen(request, timeout=self.timeout) as response:
                document = json.loads(response.read())
        except HTTPError as error:
            call.update(status="http_error", http_status=error.code, finished_at=now())
            write_json(ledger, call)
            raise ModelError("OpenAI Responses request rejected (HTTP %s); no substitute model was used" % error.code) from None
        except (URLError, TimeoutError, OSError, ValueError):
            call.update(status="transport_error", finished_at=now())
            write_json(ledger, call)
            raise ModelError("OpenAI Responses request failed; see the private call ledger") from None
        call.update(finished_at=now(), reported_model=document.get("model"), response_id=document.get("id"),
                    usage=document.get("usage") or {}, status=document.get("status", "unknown"))
        write_json(ledger, call)
        if document.get("status") != "completed":
            raise ModelError("OpenAI Responses result was not completed")
        model_pattern = re.escape(self.model) + r"(?:-\d{4}-\d{2}-\d{2})?"
        if not re.fullmatch(model_pattern, str(document.get("model", ""))):
            raise ModelError("Returned model differs from the requested model; result rejected")
        output = document.get("output") or []
        if any(item.get("type") not in {"message", "reasoning"} for item in output):
            raise ModelError("Unexpected tool activity in the API evaluator")
        passages = [part.get("text", "") for item in output if item.get("type") == "message"
                    for part in item.get("content", []) if part.get("type") == "output_text"]
        try:
            result = json.loads("".join(passages))
            validate(result, schema)
        except (ValueError, TypeError):
            raise ModelError("OpenAI Responses answer violated the fixed output contract") from None
        write_json(cache, {"request_sha256": signature, "result": result, "call": call})
        return result, call
