import contextlib
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fbn.session_analysis.cli import main
from fbn.session_analysis.config import resolve_profile
from fbn.session_analysis.submission import validate_submission
from tests.session_analysis.test_dsh_capture import _ID, _index, _response, _row, _user, _zip
from tests.session_analysis.test_workflow import FakeExecutor
from tests.task_analytics.test_pipeline import fixture


def session_events(data):
    rows = [_row("session/created", {})]
    for turn, (user, assistant) in enumerate(zip(data["conversation"]["messages"][::2],
                                                data["conversation"]["messages"][1::2]), 1):
        rows.extend([
            _row("turn/start", {"turn": turn}),
            _user(user["text"]),
            _row("step/start", {"turn": turn, "step": 1}),
            _row("request/header", {"header": {"config": {"provider": "fictional", "model": "fictional-model",
                                                          "reasoningEffort": "medium"}}}),
            _response(turn, 1, [{"type": "text", "text": assistant["text"]}],
                      {"inputTokens": 10, "outputTokens": 5, "cacheReadTokens": 2,
                       "cacheWriteTokens": 0, "reasoningTokens": 1}),
            _row("turn/end", {"turn": turn, "reason": {"kind": "completed"}}),
        ])
    return _index(rows)


class DshIntegrationTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.data = fixture()
        self.events = session_events(self.data)
        self.worker = FakeExecutor(self.data)
        self.worker.profile = resolve_profile(source_harness="dsh")

    def test_batch_zip_routes_both_stages_and_saves_without_source_identity(self):
        source = self.root / ("dsh-session-" + _ID + ".zip")
        source.write_bytes(_zip(self.events))
        output_root = self.root / "reports"
        output = StringIO()
        with contextlib.redirect_stdout(output), patch(
            "fbn.session_analysis.transports.opencode_go.OpenCodeGoExecutor", return_value=self.worker
        ):
            code = main(["--source-harness", "dsh", "--sessions-dir", str(self.root),
                         "--submission-root", str(output_root)])
        result = json.loads(output.getvalue())
        self.assertEqual(code, 0, result)
        saved = Path(result["saved_submission"])
        validate_submission(result["submission"])
        self.assertEqual(json.loads(saved.read_bytes()), result["submission"])
        self.assertNotIn(_ID, str(saved))
        self.assertNotIn(_ID, saved.read_text())
        self.assertNotIn(self.data["conversation"]["messages"][0]["text"], saved.read_text())
        self.assertEqual(self.worker.profile.model, "deepseek-v4.1-flash")
        self.assertEqual([call[0] for call in self.worker.requests], ["evidence", "assessment"])
        submission = result["submission"]
        self.assertEqual(submission["provenance"]["evaluator"]["harness"], "opencode-go")
        work = submission["work_setup"][0]
        self.assertEqual((work["harness"], work["model"], work["provider"], work["reasoning_effort"]),
                         ("dsh", "fictional-model", "fictional", "medium"))
        self.assertEqual(submission["work_usage"]["total_tokens"], 51)
        self.assertIsNone(submission["human_feedback"])
