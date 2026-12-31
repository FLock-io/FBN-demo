"""Explicit runtime-bound input, alongside the unchanged saved-source readers."""
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Callable, Optional

from .input import InputError, SessionInput, eligible_fingerprint, normalize_memory


@dataclass(frozen=True)
class LiveSessionInput(SessionInput):
    """A host adapter supplies and revalidates the exact selected work.

    ``reader`` returns the existing normalized capture shape. It owns native
    session/header/boundary checks. Calling it again verifies the same boundary,
    not a newly chosen current session. All source values remain private.
    """

    mode: str = "in-session"
    reader: Optional[Callable] = field(default=None, repr=False, compare=False)
    adapter_identity: str = ""

    def capture_normalized(self, max_chars=120000):
        if (self.mode != "in-session" or self.source_harness not in {"codex", "opencode", "dsh", "antigravity"}
                or not callable(self.reader) or not isinstance(self.adapter_identity, str)
                or not self.adapter_identity or len(self.adapter_identity) > 256):
            raise InputError("live_session_context_required", "failed")
        captured = self.reader(max_chars)
        if not isinstance(captured, dict):
            raise InputError("invalid_live_snapshot", "failed")
        try:
            summary = deepcopy(captured["summary"])
            physical = captured["file_sha256"]
            if not isinstance(physical, str) or not physical:
                raise ValueError()
            normalized = normalize_memory(summary, physical, captured.get("source_path", "memory"), max_chars)
        except (KeyError, TypeError, ValueError) as error:
            if isinstance(error, InputError):
                raise
            raise InputError("invalid_live_snapshot", "failed") from None
        recorded = summary.get("configuration", {}).get("harness", {}).get("name")
        if recorded != self.source_harness:
            raise InputError("live_session_harness_mismatch", "failed")
        normalized["eligible_fingerprint"] = eligible_fingerprint(summary)
        normalized["source_kind"] = captured.get("source_kind", self.source_harness)
        return normalized
