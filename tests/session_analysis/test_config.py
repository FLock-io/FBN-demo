import dataclasses
import json
from pathlib import Path
import tempfile
import unittest

from fbn.session_analysis.config import ConfigurationError, DEFAULT_CONFIG, ModelProfile, resolve_profile


class ProfileTests(unittest.TestCase):
    def test_exact_immutable_default(self):
        profile = resolve_profile()
        self.assertEqual(profile.model, "gpt-6-luna")
        self.assertEqual(profile.reasoning_effort, "medium")
        self.assertIs(profile.default_save_submission, True)
        self.assertTrue(profile.is_current())
        with self.assertRaises(dataclasses.FrozenInstanceError):
            profile.model = "parent-model"

    def test_opencode_profile_is_pinned_without_fallback(self):
        profile = resolve_profile(source_harness="opencode")
        self.assertEqual(profile.identity, {"harness": "opencode-go", "transport": "opencode-go-chat",
                                            "model": "deepseek-v4.1-flash", "reasoning_effort": "high"})
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "models.json"
            config = json.loads(DEFAULT_CONFIG.read_text())
            config["harnesses"]["opencode-go"]["reasoning_effort"] = "max"
            path.write_text(json.dumps(config))
            with self.assertRaisesRegex(ConfigurationError, "unsupported_execution_profile"):
                resolve_profile(config_path=path, source_harness="opencode")
            del config["harnesses"]["opencode-go"]
            path.write_text(json.dumps(config))
            self.assertEqual(resolve_profile(config_path=path).identity, ModelProfile().identity)
            with self.assertRaisesRegex(ConfigurationError, "profile_unavailable"):
                resolve_profile(config_path=path, source_harness="opencode")

    def test_complete_config_and_freshness(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "models.json"
            path.write_bytes(DEFAULT_CONFIG.read_bytes())
            profile = resolve_profile(config_path=path)
            path.write_text(path.read_text() + "\n")
            self.assertFalse(profile.is_current())

    def test_submission_save_default_is_configurable_without_changing_evaluator_identity(self):
        original = json.loads(DEFAULT_CONFIG.read_text())
        identities = []
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "models.json"
            for enabled in (True, False):
                original["output"]["save_submission"] = enabled
                path.write_text(json.dumps(original))
                profile = resolve_profile(config_path=path)
                self.assertIs(profile.default_save_submission, enabled)
                identities.append(profile.identity)
        self.assertEqual(identities[0], identities[1])

    def test_missing_unknown_extra_and_fallback_rejected(self):
        with self.assertRaises(ConfigurationError):
            resolve_profile("unknown-private-harness")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "models.json"
            original = json.loads(DEFAULT_CONFIG.read_text())
            invalid = [dict(original, private_marker="PRIVATE-CONFIG"), dict(original, allow_model_fallback=True),
                       dict(original, output={"save_submission": "true", "save_private_archive": False}),
                       dict(original, output={"save_submission": True, "save_private_archive": True}),
                       {"harnesses": original["harnesses"]}]
            for value in invalid:
                path.write_text(json.dumps(value))
                with self.assertRaises(ConfigurationError) as raised:
                    resolve_profile(config_path=path)
                self.assertNotIn("PRIVATE-CONFIG", str(raised.exception))

    def test_model_and_effort_never_substituted(self):
        for values in ({"model": "gpt-6.1-luna"}, {"reasoning_effort": "high"}, {"transport": "private-endpoint"}):
            with self.assertRaises(ConfigurationError):
                ModelProfile(**values)


if __name__ == "__main__":
    unittest.main()
