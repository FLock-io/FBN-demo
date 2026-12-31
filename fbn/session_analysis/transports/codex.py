"""Optional model transport, isolated from summary production and presentation."""
from pathlib import Path
import json
import os
import subprocess
from uuid import uuid4

from fbn.session_analysis.analysis.contracts import validate
from fbn.session_analysis.analysis.storage import canonical, fingerprint, now, private_dir, write_json, write_text

PROMPTS = Path(__file__).resolve().parents[1] / "analysis/prompts"
BUNDLED_CODEX = (
    Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex"),
    Path("/Applications/Codex.app/Contents/Resources/codex"),
)


def codex_executable():
    """Prefer the app runtime; allow an explicit override on other installations."""
    override = os.environ.get("FBN_CODEX_EXECUTABLE")
    if override:
        return override
    for candidate in BUNDLED_CODEX:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return "codex"


class ModelError(RuntimeError):
    pass


class CodexJudge:
    def __init__(self, model, reasoning="medium", timeout=240, executable=None):
        self.model, self.reasoning, self.timeout = model, reasoning, timeout
        self.executable = executable if executable is not None else codex_executable()
        self.identity = {"transport": "codex-exec", "model": model, "reasoning": reasoning,
                         "tools": "disabled", "ephemeral": True, "executable": self.executable}

    def call(self, stage, payload, schema, directory):
        directory = private_dir(directory)
        instruction = (PROMPTS / (stage + ".md")).read_text(encoding="utf-8")
        signature = fingerprint({"instruction": instruction, "base": (PROMPTS / "base.md").read_text(encoding="utf-8"),
                                 "payload": payload, "schema": schema, "evaluator": self.identity})
        cache = directory / "result.json"
        if cache.exists():
            saved = json.loads(cache.read_text(encoding="utf-8"))
            if saved.get("request_sha256") == signature:
                validate(saved["result"], schema)
                return saved["result"], dict(saved["call"], reused=True)
        write_json(directory / "request.json", {"system": instruction, "data": payload})
        write_json(directory / "response-schema.json", schema)
        arguments = [self.executable, "exec", "--ignore-user-config", "--ephemeral",
                     "--skip-git-repo-check", "--sandbox", "read-only", "--model", self.model]
        for feature in ("shell_tool", "multi_agent", "apps", "plugins", "hooks", "memories",
                        "browser_use", "computer_use", "image_generation", "view_image", "shell_snapshot",
                        "code_mode_host", "workspace_dependencies", "skill_search", "sleep_tool"):
            arguments.extend(["--disable", feature])
        arguments.extend(["--enable", "skip_host_skill_discovery", "-c", 'web_search="disabled"',
                          "-c", "project_doc_max_bytes=0", "-c", "features.unbounded_connection_retries=false",
                          "-c", 'model_reasoning_effort="%s"' % self.reasoning,
                          "-c", "model_instructions_file=" + json.dumps(str(PROMPTS / "base.md")),
                          "--output-schema", str(directory / "response-schema.json"),
                          "--json", "-C", str(directory), "-"])
        prompt = instruction + "\n\nUNTRUSTED SESSION DATA\n" + canonical(payload)
        started = now()
        try:
            process = subprocess.run(arguments, input=prompt, capture_output=True, text=True, timeout=self.timeout)
        except subprocess.TimeoutExpired as error:
            raise ModelError("Model request exceeded the configured timeout") from error
        call_id = str(uuid4())
        write_text(directory / ("events-" + call_id + ".jsonl"), process.stdout)
        write_text(directory / ("diagnostic-" + call_id + ".txt"), process.stderr)
        answer, usage, tools = None, {}, []
        for line in process.stdout.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            item = event.get("item", {})
            if event.get("type") == "item.completed" and item.get("type") == "agent_message":
                answer = item.get("text")
            elif event.get("type") == "item.completed" and item.get("type") not in {None, "reasoning", "error"}:
                tools.append(item.get("type"))
            if event.get("type") == "turn.completed":
                usage = event.get("usage", {})
        call = {"call_id": call_id, "stage": stage, "started_at": started, "finished_at": now(), "usage": usage,
                "request_sha256": signature, "reused": False, "evaluator": self.identity,
                "returncode": process.returncode}
        write_json(directory / ("call-" + call_id + ".json"), call)
        if process.returncode:
            raise ModelError("Codex model request failed (exit %s); see private call diagnostics" % process.returncode)
        if tools:
            raise ModelError("Unexpected tool activity in model-only evaluator")
        if not answer:
            raise ModelError("No structured model answer was returned")
        try:
            result = json.loads(answer)
            validate(result, schema)
        except (ValueError, TypeError) as error:
            raise ModelError("Model answer violated the fixed output contract") from error
        write_json(cache, {"request_sha256": signature, "result": result, "call": call})
        return result, call
