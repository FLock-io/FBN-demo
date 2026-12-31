"""Resolve one frozen, explicit execution profile before processing session data."""
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
from typing import Optional


DEFAULT_CONFIG = Path(__file__).with_name("skill") / "models.json"
# The extracted skill exposes its editable configuration beside SKILL.md.
_bundle_root = Path(__file__).resolve().parents[3]
if Path(__file__).resolve().parents[2].name == "scripts" and (_bundle_root / "models.json").is_file():
    DEFAULT_CONFIG = _bundle_root / "models.json"
MODEL = "gpt-6-luna"
REASONING = "medium"
GO_HARNESS = "opencode-go"
ANTIGRAVITY_HARNESS = "antigravity"
PROFILES = {
    "codex": ("codex-cli", MODEL, REASONING),
    GO_HARNESS: ("opencode-go-chat", "deepseek-v4.1-flash", "high"),
    ANTIGRAVITY_HARNESS: ("antigravity-cli", "gemini-4-hydrogen", "medium"),
}
# pi sessions and saved Claude Code logs use the default Codex evaluator so they stay comparable
# with Codex sessions. A running Claude Code session is assessed by Claude itself instead.
SOURCE_EVALUATORS = {"codex": "codex", "opencode": GO_HARNESS, "pi": "codex", "dsh": GO_HARNESS,
                     "claude-code": "codex", "antigravity": ANTIGRAVITY_HARNESS}


class ConfigurationError(ValueError):
    """A public error code; configuration contents never enter diagnostics."""
    def __init__(self, code="invalid_configuration"):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class ModelProfile:
    harness: str = "codex"
    transport: str = "codex-cli"
    model: str = MODEL
    reasoning_effort: str = REASONING
    default_save_submission: bool = field(default=True, repr=False, compare=False)
    config_path: Optional[Path] = field(default=None, repr=False, compare=False)
    config_sha256: Optional[str] = field(default=None, repr=False, compare=False)

    def __post_init__(self):
        if type(self.default_save_submission) is not bool:
            raise ConfigurationError("invalid_save_default")
        expected = PROFILES.get(self.harness)
        if expected is None or self.transport != expected[0]:
            raise ConfigurationError("unsupported_harness")
        if (self.model, self.reasoning_effort) != expected[1:]:
            raise ConfigurationError("unsupported_execution_profile")

    @property
    def identity(self):
        return {"harness": self.harness, "transport": self.transport,
                "model": self.model, "reasoning_effort": self.reasoning_effort}

    def is_current(self):
        if self.config_path is None:
            return True
        try:
            return hashlib.sha256(self.config_path.read_bytes()).hexdigest() == self.config_sha256
        except OSError:
            return False


def _keys(value, allowed):
    if not isinstance(value, dict) or set(value) != set(allowed):
        raise ConfigurationError()


def resolve_profile(harness=None, config_path=None, *, source_harness=None):
    """Select the pinned evaluator for the source format, with no fallback."""
    if harness is not None and harness not in PROFILES:
        raise ConfigurationError("unsupported_harness")
    if source_harness is not None:
        required = SOURCE_EVALUATORS.get(source_harness)
        if required is None:
            raise ConfigurationError("unsupported_source_harness")
        if harness is not None and harness != required:
            raise ConfigurationError("evaluator_source_mismatch")
        harness = required
    if harness is None:
        harness = "codex"
    path = Path(config_path) if config_path is not None else DEFAULT_CONFIG
    try:
        before = path.stat()
        raw = path.read_bytes()
        after = path.stat()
        if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
            raise ConfigurationError("configuration_changed")
        value = json.loads(raw)
    except (OSError, ValueError, TypeError):
        raise ConfigurationError() from None
    _keys(value, {"schema_version", "skill", "default_harness", "allow_model_fallback", "output", "harnesses"})
    if type(value["schema_version"]) is not int or value["schema_version"] != 1 or value["skill"] != "fbn-session-analysis":
        raise ConfigurationError()
    if value["default_harness"] != "codex" or value["allow_model_fallback"] is not False:
        raise ConfigurationError("unsupported_execution_profile")
    _keys(value["output"], {"save_submission", "save_private_archive"})
    if type(value["output"]["save_submission"]) is not bool:
        raise ConfigurationError("invalid_save_default")
    if value["output"]["save_private_archive"] is not False:
        raise ConfigurationError("private_archive_requires_invocation_option")
    profiles = value["harnesses"]
    if not isinstance(profiles, dict) or "codex" not in profiles or set(profiles) - PROFILES.keys():
        raise ConfigurationError()
    if harness not in profiles:
        raise ConfigurationError("profile_unavailable")
    validated = {}
    for name, settings in profiles.items():
        _keys(settings, {"transport", "model", "reasoning_effort"})
        validated[name] = ModelProfile(
            harness=name, **settings, default_save_submission=value["output"]["save_submission"],
            config_path=path.resolve(), config_sha256=hashlib.sha256(raw).hexdigest(),
        )
    return validated[harness]
