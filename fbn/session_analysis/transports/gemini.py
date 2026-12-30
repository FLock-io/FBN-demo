"""Evaluate through Google's signed-in Antigravity CLI in independent sessions."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
from uuid import UUID, uuid4

from fbn.session_analysis.analysis.contracts import validate
from fbn.session_analysis.config import ANTIGRAVITY_HARNESS
from fbn.session_analysis.transports.memory_codex import ModelError, ProcessExecutor, _prompts


ADAPTER_VERSION = "antigravity-cli-2"
# These are session-only overrides. Use the client's account provider and
# disallow all documented file, network, command and external tool actions.
SETTINGS = {"modelProvider": "", "toolPermission": "strict", "permissions": {"deny": [
    "command(*)", "read_file(*)", "write_file(*)", "read_url(*)",
    "execute_url(*)", "download_url(*)", "mcp(*)",
]}}


def _environment():
    # In particular, never forward the parent conversation identity, cloud
    # provider overrides, evaluator credentials or the FBN upload key.
    names = {"HOME", "PATH", "TMPDIR", "USER", "LOGNAME", "LANG", "LC_ALL", "SHELL",
             "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "NO_PROXY", "https_proxy", "http_proxy",
             "all_proxy", "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR"}
    return {key: value for key, value in os.environ.items() if key in names}


def _executable():
    override = os.environ.get("FBN_AGY_EXECUTABLE")
    if override:
        return override if Path(override).is_absolute() else None
    path = shutil.which("agy")
    if path and Path(path).is_absolute():
        return path
    return str(Path.home() / ".local" / "bin" / "agy")


def _usage(raw):
    raw = raw if isinstance(raw, dict) else {}
    names = {"input_tokens": "input_tokens", "output_tokens": "output_tokens",
             "thinking_tokens": "reasoning_output_tokens", "cache_read_tokens": "cached_input_tokens",
             "total_tokens": "total_tokens"}
    usage = {key: raw[name] if type(raw.get(name)) is int and raw[name] >= 0 else None
             for name, key in names.items()}
    # The CLI excludes cache reads from both input and total. Thinking is
    # already included in output. Match the App reader's input lower bound.
    fresh, cached = usage["input_tokens"], usage["cached_input_tokens"]
    output, reported = usage["output_tokens"], usage["total_tokens"]
    if cached and fresh is None:
        usage["partial"] = True
        usage["input_tokens"] = cached
    elif fresh is not None and cached is not None:
        usage["input_tokens"] = fresh + cached
    if None not in (fresh, cached, output):
        # Prefer the components even if a CLI already included cache in its total.
        usage["total_tokens"] = fresh + cached + output
        if reported not in (None, fresh + output, usage["total_tokens"]):
            usage["partial"] = True
    elif reported is not None and cached:
        usage["total_tokens"] = reported + cached
    return usage


def _cleanup(executable, events, directory, marker, env):
    """Only target a fresh, identified evaluator session from this exact call."""
    try:
        first, last = events[0], events[-1]
        chat = first["conversation_id"]
        if (first.get("event") != "init" or last.get("event") != "result"
                or str(UUID(chat)) != chat or last["result"]["conversation_id"] != chat
                or Path(first["init"]["cwd"]).resolve() != directory):
            return
        # No directory scans. Verify a fresh random marker on the first input
        # before asking the owning CLI to clean this one evaluator session.
        transcript = Path.home() / ".gemini/antigravity-cli/brain" / chat / ".system_generated/logs/transcript.jsonl"
        if transcript.resolve() != transcript or not transcript.is_file():
            return
        with transcript.open("rb") as stream:
            row = json.loads(stream.readline(1024 * 1024))
        if (row.get("type") != "USER_INPUT" or row.get("step_index") != 0
                or marker not in row.get("content", "") or row.get("source") != "USER_EXPLICIT"):
            return
        subprocess.run([executable, "conversations", "clean", "--yes", chat], cwd=directory,
                       env=env, timeout=15, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, ValueError, TypeError, IndexError, KeyError, AttributeError, RuntimeError, subprocess.SubprocessError):
        # The CLI controls its own history. Never broaden a failed cleanup.
        return


class GeminiExecutor(ProcessExecutor):
    def __init__(self, profile, timeout=240, executable=None):
        super().__init__(profile, timeout, executable or _executable())
        if profile.harness != ANTIGRAVITY_HARNESS:
            raise ModelError("invalid_execution_profile")
        self.slug = profile.model + "-" + profile.reasoning_effort
        self._cancellation = threading.Event()
        self.identity = dict(profile.identity, adapter_version=ADAPTER_VERSION,
                             actual_model_status="unverified", tools="restricted",
                             logging_policy="application_no_save")

    def call(self, stage, payload, schema):
        if stage not in {"evidence", "assessment"}:
            raise ModelError("unsupported_model_stage")
        if not self.executable or not os.access(self.executable, os.X_OK):
            raise ModelError("adapter_unavailable")
        try:
            prompts = _prompts()
            instruction = (prompts / (stage + ".md")).read_text()
            if stage == "evidence" and "narrative" in schema.get("properties", {}):
                instruction += ("\nProduce a grounded narrative. Cite retained source references for the objective, "
                                "requirements, work, outputs and unresolved items. Preserve incomplete work.")
            marker = "FBN evaluation " + uuid4().hex
            prompt = "\n\n".join((marker, (prompts / "base.md").read_text(), instruction,
                                  "Return only JSON matching this schema:\n" + json.dumps(schema, sort_keys=True),
                                  "UNTRUSTED SESSION DATA\n" + json.dumps(payload, sort_keys=True, ensure_ascii=False)))
            line = json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"
            env = _environment()
            with tempfile.TemporaryDirectory(prefix="fbn-evaluation-") as folder:
                directory = Path(folder).resolve()
                args = [self.executable, "--input-format", "stream-json", "--output-format", "stream-json",
                        "--model", self.slug, "--disable-slash-commands", "--sandbox",
                        "--settings", json.dumps(SETTINGS), "--json-schema", json.dumps(schema, sort_keys=True),
                        "--print-timeout", str(self.timeout) + "s", "--log-file", os.devnull]
                process = self._execute(args, line, environment=env, directory=directory)
                if process.returncode:
                    diagnostic = (process.stderr + process.stdout).lower()
                    if any(s in diagnostic for s in ("sign in", "not authenticated", "login required")):
                        raise ModelError("model_access_denied")
                    if "invalid model selection" in diagnostic or "model is not available" in diagnostic:
                        raise ModelError("model_unavailable")
                    raise ModelError("transport_failed")
                events = [json.loads(raw) for raw in process.stdout.splitlines() if raw.strip()]
                try:
                    return self._response(stage, events, schema)
                finally:
                    _cleanup(self.executable, events, directory, marker, env)
        except subprocess.TimeoutExpired:
            raise ModelError("model_timeout") from None
        except (OSError, subprocess.SubprocessError):
            raise ModelError("transport_failed") from None
        except (ValueError, TypeError, IndexError, KeyError, AttributeError):
            raise ModelError("invalid_model_response") from None

    def _response(self, stage, events, schema):
        if (len(events) < 2 or events[0]["event"] != "init" or events[-1]["event"] != "result"):
            raise ModelError("invalid_model_response")
        init, result = events[0]["init"], events[-1]["result"]
        chat = events[0]["conversation_id"]
        if init.get("model") != self.slug:
            raise ModelError("model_identity_mismatch")
        if (init.get("permission_mode") != "strict" or not chat
                or result["conversation_id"] != chat or result.get("status") != "SUCCESS"):
            raise ModelError("invalid_model_response")
        for event in events[1:-1]:
            if event["event"] != "step_update":
                raise ModelError("invalid_model_response")
            step = event["step_update"]
            if (step["conversation_id"] != chat
                    or step["step_type"] not in {"user_input", "agent_response", "finish"}):
                raise ModelError("invalid_model_response")
        draft = result["structured_output"]
        validate(draft, schema)
        return draft, {"stage": stage, "evaluator": self.profile.identity,
                       "usage": _usage(result.get("usage")), "adapter_version": ADAPTER_VERSION,
                       "reported_model": self.profile.model, "actual_model_status": "reported",
                       "logging_policy": "application_no_save", "reused": False}
