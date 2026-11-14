import json
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fbn.session_analysis.capture import dsh_local
from fbn.session_analysis.capture.dsh import read_snapshot
from fbn.session_analysis.input import InputError
from tests.session_analysis.test_dsh_capture import _ID, _START, _index, _log, _row


class DshLocalCaptureTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.log_dir = self.home / "sessions" / "--fictional-workspace--" / _ID
        self.log_dir.mkdir(parents=True)
        self.path = self.log_dir / "session.v4.jsonl"
        self.earlier = _log()
        self.current = _index(self.earlier + [
            _row("turn/start", {"turn": 2}),
            _row("user/message", {"content": [{"type": "text", "text": "Current invocation"}]}),
        ])
        environment = patch.dict("os.environ", {"DSH_SHELL": "1", "DSH_SESSION_ID": _ID, "DSH_HOME": str(self.home)})
        environment.start()
        self.addCleanup(environment.stop)

    def _record(self, events, session_id=_ID):
        header = {"id": session_id, "type": "session", "version": 4, "createdAt": _START}
        return "".join(json.dumps(row) + "\n" for row in [header, *events]).encode()

    def test_shell_session_matches_the_header_and_excludes_open_turn(self):
        self.path.write_bytes(self._record(self.current))
        other_dir = self.log_dir.parent / "unrelated-session"
        other_dir.mkdir()
        (other_dir / self.path.name).write_bytes(self._record(self.current, "unrelated-session"))
        result = dsh_local.capture_current_session()
        self.assertEqual(result["session_id"], _ID)
        self.assertEqual(result["completed_before"], len(self.earlier))
        self.assertEqual(result["snapshot"]["events"], self.earlier)
        summary = read_snapshot(result["snapshot"], "fictional-fingerprint", expected_session_id=_ID,
                                completed_before=result["completed_before"])
        self.assertEqual(summary["usage"]["resources"]["total_tokens"], 43)

        with self.path.open("ab") as stream:
            stream.write((json.dumps({"type": "step/start", "data": {"turn": 2, "step": 1},
                                      "seq": len(self.current), "time": _START}) + "\n").encode())
        self.assertEqual(dsh_local.capture_current_session(), result)

    def test_rejects_mismatched_identity_and_absent_active_invocation(self):
        self.path.write_bytes(self._record(self.current, "unrelated-session"))
        with self.assertRaisesRegex(InputError, "^dsh_session_mismatch$"):
            dsh_local.capture_current_session()
        self.path.write_bytes(self._record(self.earlier))
        with self.assertRaisesRegex(InputError, "^dsh_active_turn_unavailable$"):
            dsh_local.capture_current_session()
        with patch.dict("os.environ", {"DSH_SHELL": ""}):
            with self.assertRaisesRegex(InputError, "^dsh_session_context_required$"):
                dsh_local.capture_current_session()
        with patch.dict("os.environ", {"DSH_SESSION_ID": "../unrelated-session"}):
            with self.assertRaisesRegex(InputError, "^dsh_session_context_required$"):
                dsh_local.capture_current_session()

    def test_rejects_ambiguous_or_unsafe_artifacts(self):
        self.path.write_bytes(self._record(self.current))
        duplicate = self.home / "sessions" / "--another-workspace--" / _ID
        duplicate.mkdir(parents=True)
        with self.assertRaisesRegex(InputError, "^dsh_session_log_ambiguous$"):
            dsh_local.capture_current_session()
        duplicate.rmdir()
        other_log = self.path.with_suffix(".jsonl.zstd")
        other_log.write_bytes(b"fictional")
        with self.assertRaisesRegex(InputError, "^dsh_session_log_ambiguous$"):
            dsh_local.capture_current_session()
        other_log.unlink()
        self.path.unlink()
        self.path.symlink_to(self.home / "out-of-scope")
        with self.assertRaisesRegex(InputError, "^dsh_session_log_unsafe$"):
            dsh_local.capture_current_session()

    def test_retries_inconsistent_read_and_rejects_torn_records(self):
        raw = self._record(self.current)
        self.path.write_bytes(raw)
        with patch.object(dsh_local, "_read_log", side_effect=[InputError("source_changed_during_read"), raw]) as read:
            self.assertEqual(dsh_local.capture_current_session()["completed_before"], len(self.earlier))
            self.assertEqual(read.call_count, 2)
        self.path.write_bytes(raw[:-1])
        with self.assertRaisesRegex(InputError, "^incomplete_source_line$"):
            dsh_local.capture_current_session()

    @unittest.skipUnless(shutil.which("zstd"), "requires zstd for a compressed fixture")
    def test_reads_concatenated_zstandard_frames_and_bounds_decoded_size(self):
        raw = self._record(self.current)
        boundary = raw.find(b"\n") + 1
        encode = lambda data: subprocess.run(["zstd", "-q", "-c"], check=True, input=data,
                                             capture_output=True).stdout
        self.path.with_suffix(".jsonl.zstd").write_bytes(encode(raw[:boundary]) + encode(raw[boundary:]))
        self.assertEqual(dsh_local.capture_current_session()["snapshot"]["events"], self.earlier)
        with patch.object(dsh_local, "MAX_BYTES", len(raw) - 1):
            with self.assertRaisesRegex(InputError, "^source_too_large$"):
                dsh_local.capture_current_session()
