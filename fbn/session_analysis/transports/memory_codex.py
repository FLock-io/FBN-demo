"""Model-only Codex requests with application-owned private data kept in memory.

Payloads and answers use process pipes; this application does not save them.
Codex is requested to use ephemeral sessions and disabled history. These settings
are application policy, not operating-system enforcement of harness persistence.
"""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import threading
import time

from fbn.session_analysis.config import ModelProfile


ADAPTER_VERSION = "codex-memory-2"
DISABLED_FEATURES = (
    "shell_tool", "multi_agent", "multi_agent_v2", "apps", "plugins", "hooks", "memories",
    "browser_use", "computer_use", "image_generation", "view_image", "shell_snapshot",
    "code_mode_host", "workspace_dependencies", "skill_search", "sleep_tool", "chronicle",
    "context_management", "daemon_auto_start", "unbounded_connection_retries",
)


class ModelError(RuntimeError):
    """Only stable public error codes leave this adapter."""
    def __init__(self, code="model_request_failed"):
        self.code = code
        super().__init__(code)


def codex_executable():
    explicit = os.environ.get("FBN_CODEX_EXECUTABLE")
    if explicit:
        return explicit
    for candidate in (
        "/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin/codex",
        "/Applications/Codex.app/Contents/Resources/codex",
    ):
        if Path(candidate).is_file() and os.access(candidate, os.X_OK):
            return candidate
    return shutil.which("codex") or "codex"


def _environment():
    names = {"HOME", "PATH", "TMPDIR", "USER", "LOGNAME", "LANG", "LC_ALL", "SHELL",
             "HTTPS_PROXY", "HTTP_PROXY", "ALL_PROXY", "NO_PROXY", "https_proxy", "http_proxy",
             "all_proxy", "no_proxy", "SSL_CERT_FILE", "SSL_CERT_DIR", "CODEX_HOME", "OPENAI_API_KEY",
             # Windows programs cannot start or find the user's folders without these.
             "SYSTEMROOT", "COMSPEC", "PATHEXT", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP"}
    env = {name: value for name, value in os.environ.items() if name in names}
    env.update(RUST_LOG="off", RUST_BACKTRACE="0")
    return env


def _prompts():
    return Path(__file__).resolve().parents[1] / "analysis" / "prompts"


def _model_unavailable(diagnostic):
    diagnostic = diagnostic.lower()
    return "model" in diagnostic and any(word in diagnostic for word in
           ("not supported", "not available", "not found", "does not exist", "access", "unavailable"))


def _reported_models(metadata):
    """Read runtime model metadata without interpreting generated content.

    Codex event versions place metadata at different depths (including an item,
    turn or response). Text and structured generated bodies remain untrusted
    output, and a model-looking string inside them is not an identity report.
    """
    content_fields = {"text", "content", "arguments", "result", "parsed", "input", "output",
                      "stdout", "stderr", "message", "data"}
    models = set()
    if isinstance(metadata, dict):
        for key, value in metadata.items():
            if key == "model" and isinstance(value, str):
                models.add(value)
            elif key not in content_fields and isinstance(value, (dict, list)):
                models.update(_reported_models(value))
    elif isinstance(metadata, list):
        for value in metadata:
            models.update(_reported_models(value))
    return models


class ProcessExecutor:
    """Run one model command with cancellable pipes and an owned process group."""

    def __init__(self, profile, timeout, executable):
        if not isinstance(profile, ModelProfile):
            raise ModelError("invalid_execution_profile")
        self.profile = profile
        self.timeout = timeout
        self.executable = executable
        self._cancellation = None
        self._process = None
        self._process_lock = threading.Lock()

    def set_cancellation(self, event):
        self._cancellation = event

    def cancel(self):
        with self._process_lock:
            self._signal_process(self._process)

    @staticmethod
    def _signal_process(process, force=False):
        # Do not poll/reap an exited leader before signalling its descendants.
        # Its unreaped identity reserves this invocation's process-group ID.
        if process is None or process.returncode is not None:
            return
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL if force else signal.SIGTERM)
            elif force:
                process.kill()
            else:
                process.terminate()
        except OSError:
            pass

    def _execute(self, arguments, prompt, *, environment=None, directory=None):
        env = _environment() if environment is None else environment
        # Preserve the existing execution path unless an invocation explicitly
        # opts into lifecycle control. No legacy caller needs a new protocol.
        if self._cancellation is None:
            return subprocess.run(arguments, input=prompt, capture_output=True,
                                  encoding="utf-8", timeout=self.timeout, env=env, cwd=directory)
        if self._cancellation.is_set():
            raise ModelError("cancelled")
        deadline = time.monotonic() + self.timeout
        process = subprocess.Popen(arguments, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, encoding="utf-8", env=env, cwd=directory,
                                   start_new_session=os.name == "posix")
        with self._process_lock:
            self._process = process
        supplied = False
        stdin_stream = None
        manual_stdin = os.name == "posix"
        try:
            if manual_stdin:
                # Retried communicate(input=None) does not resume partially sent
                # input on supported Python versions. Own stdin independently;
                # communicate keeps exclusive ownership of output and reaping.
                stdin_stream = process.stdin
                process.stdin = None
                pending_input = memoryview(prompt.encode(stdin_stream.encoding, stdin_stream.errors))
                input_offset = 0
                os.set_blocking(stdin_stream.fileno(), False)
            while True:
                if self._cancellation.is_set():
                    raise ModelError("cancelled")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise subprocess.TimeoutExpired(arguments, self.timeout)
                if stdin_stream is not None:
                    # Bound writes so output draining, cancellation and the
                    # deadline remain responsive even for a fast reader.
                    for _ in range(16):
                        if input_offset == len(pending_input):
                            break
                        try:
                            input_offset += os.write(stdin_stream.fileno(),
                                                     pending_input[input_offset:input_offset + 4096])
                        except BlockingIOError:
                            break
                        except BrokenPipeError:
                            input_offset = len(pending_input)
                            break
                    if input_offset == len(pending_input):
                        try:
                            stdin_stream.close()
                        except OSError:
                            pass
                        stdin_stream = None
                try:
                    # Serialize reaping with cancel(), so cancellation cannot
                    # signal a group ID after a completed process was reaped.
                    with self._process_lock:
                        stdout, stderr = process.communicate(input=prompt if not manual_stdin and not supplied else None,
                                                             timeout=min(0.2, remaining))
                    return subprocess.CompletedProcess(arguments, process.returncode, stdout, stderr)
                except subprocess.TimeoutExpired:
                    supplied = True
        finally:
            with self._process_lock:
                try:
                    if stdin_stream is not None:
                        try:
                            stdin_stream.close()
                        except OSError:
                            pass
                    if process.returncode is None:
                        self._signal_process(process)
                        try:
                            process.communicate(timeout=1)
                        except subprocess.TimeoutExpired:
                            self._signal_process(process, force=True)
                            try:
                                process.communicate(timeout=1)
                            except subprocess.TimeoutExpired:
                                # A descendant may have escaped the owned group
                                # while retaining a pipe; never wait indefinitely.
                                for stream in (process.stdin, process.stdout, process.stderr):
                                    if stream is not None:
                                        stream.close()
                                process.wait(timeout=1)
                finally:
                    self._process = None


class CodexMemoryExecutor(ProcessExecutor):
    def __init__(self, profile, timeout=240, executable=None):
        super().__init__(profile, timeout, executable or codex_executable())
        self.identity = dict(profile.identity, adapter_version=ADAPTER_VERSION,
                             actual_model_status="unverified", tools="disabled", ephemeral=True,
                             logging_policy="application_no_save")

    def verify_runtime(self):
        """Check required executable flags using public help, without a model call."""
        try:
            help_result = subprocess.run([self.executable, "exec", "--help"], capture_output=True,
                                         text=True, timeout=10, env=_environment())
            required = ("--ephemeral", "--ignore-user-config", "--ignore-rules", "--output-schema", "--json")
            if help_result.returncode or any(flag not in help_result.stdout for flag in required):
                raise ModelError("unsupported_codex_runtime")
        except (OSError, subprocess.SubprocessError):
            raise ModelError("adapter_unavailable") from None
        return {"adapter_version": ADAPTER_VERSION, "runtime_flags": "supported",
                "logging_policy": "application_no_save"}

    def _arguments(self, directory, schema_path, base_path):
        args = [self.executable, "exec", "--ignore-user-config", "--ignore-rules", "--ephemeral",
                "--skip-git-repo-check", "--sandbox", "read-only", "--model", self.profile.model]
        for feature in DISABLED_FEATURES:
            args.extend(["--disable", feature])
        args.extend(["--enable", "skip_host_skill_discovery"])
        options = {
            "web_search": "disabled", "project_doc_max_bytes": 0,
            "model_reasoning_effort": self.profile.reasoning_effort,
            "model_instructions_file": str(base_path), "history.persistence": "none",
            "feedback.enabled": False, "otel.log_user_prompt": False,
            "mcp_servers": {}, "hooks": {},
        }
        for key, value in options.items():
            # JSON primitives are TOML primitives; empty tables use TOML syntax.
            args.extend(["-c", key + "=" + ("{}" if value == {} else json.dumps(value))])
        args.extend(["--output-schema", str(schema_path), "--json", "-C", str(directory), "-"])
        return args

    def call(self, stage, payload, schema):
        if stage not in {"evidence", "assessment"}:
            raise ModelError("unsupported_model_stage")
        self.verify_runtime()
        try:
            prompt_dir = _prompts()
            instruction = (prompt_dir / (stage + ".md")).read_text(encoding="utf-8")
            base = (prompt_dir / "base.md").read_text(encoding="utf-8")
            if stage == "evidence" and "narrative" in schema.get("properties", {}):
                instruction += ("\nAlso produce the required grounded narrative. Each objective, requirement, work, "
                                "output and unresolved item must cite retained source references. Distinguish "
                                "observed facts from claims and preserve incomplete work. Follow the narrative schema.")
            prompt = instruction + "\n\nUNTRUSTED SESSION DATA\n" + json.dumps(payload, ensure_ascii=False, sort_keys=True)
            # These files contain only maintained instructions and a public
            # response contract. Session payload and answers never enter them.
            with tempfile.TemporaryDirectory(prefix="fbn-public-contract-") as folder:
                directory = Path(folder)
                schema_path, base_path = directory / "response-schema.json", directory / "base.md"
                schema_path.write_text(json.dumps(schema, sort_keys=True))
                base_path.write_text(base, encoding="utf-8")
                process = self._execute(self._arguments(directory, schema_path, base_path), prompt)
            return self._response(stage, process, schema)
        except subprocess.TimeoutExpired:
            raise ModelError("model_timeout") from None
        except OSError:
            raise ModelError("transport_failed") from None
        except (ValueError, TypeError):
            raise ModelError("model_request_failed") from None

    def _response(self, stage, process, schema):
        if process.returncode:
            inaccessible = _model_unavailable(process.stderr + process.stdout)
            raise ModelError("model_unavailable" if inaccessible else "transport_failed")
        answer, raw_usage, reported_models = None, {}, set()
        reconnecting = False
        for line in process.stdout.splitlines():
            try:
                event = json.loads(line)
            except (ValueError, TypeError):
                continue
            if not isinstance(event, dict):
                continue
            reported_models.update(_reported_models(event))
            item = event.get("item") or {}
            if not isinstance(item, dict):
                raise ModelError("invalid_model_response")
            if event.get("type") == "item.completed":
                if item.get("type") == "agent_message":
                    answer = item.get("text")
                elif item.get("type") not in {None, "reasoning", "error"}:
                    raise ModelError("unexpected_model_tool_activity")
            # Codex emits transient reconnect notices as errors even when
            # the same turn later succeeds. Require a new answer and completion.
            if event.get("type") == "error" and str(event.get("message")).startswith("Reconnecting... "):
                reconnecting = True
                answer = None
                continue
            if event.get("type") in {"error", "turn.failed"}:
                raise ModelError("model_unavailable" if _model_unavailable(json.dumps(event)) else "transport_failed")
            if event.get("type") == "turn.completed":
                if reconnecting and not isinstance(answer, str):
                    raise ModelError("transport_failed")
                reconnecting = False
                raw_usage = event.get("usage") or {}
                if not isinstance(raw_usage, dict):
                    raise ModelError("invalid_model_response")
        if reconnecting:
            raise ModelError("transport_failed")
        if reported_models and reported_models != {self.profile.model}:
            raise ModelError("model_identity_mismatch")
        if not isinstance(answer, str):
            raise ModelError("missing_model_answer")
        try:
            from fbn.session_analysis.analysis.contracts import validate
            result = json.loads(answer)
            validate(result, schema)
        except (ValueError, TypeError, ImportError):
            raise ModelError("invalid_model_response") from None
        usage = {key: raw_usage.get(key) if type(raw_usage.get(key)) is int and raw_usage[key] >= 0 else None
                 for key in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens", "total_tokens")}
        if usage["total_tokens"] is None and usage["input_tokens"] is not None and usage["output_tokens"] is not None:
            usage["total_tokens"] = usage["input_tokens"] + usage["output_tokens"]
        return result, {"stage": stage, "evaluator": self.profile.identity, "usage": usage,
                        "adapter_version": ADAPTER_VERSION,
                        "reported_model": self.profile.model if reported_models else None,
                        "actual_model_status": "reported" if reported_models else "unverified",
                        "logging_policy": "application_no_save", "reused": False}
