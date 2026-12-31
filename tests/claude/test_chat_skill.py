"""Run the Claude chat skill helper from source and from an extracted bundle."""
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile

from fbn.session_analysis.analysis.storage import fingerprint
from tests.session_analysis.test_upload import FAKE_KEY, FakeService, created

ROOT = Path(__file__).resolve().parents[2]
NAME = "fbn-session-analysis-chat"
SOURCE_HELPER = ROOT / "claude" / NAME / "scripts" / "analyze.py"
FEEDBACK = {"will_use": True, "happy_with_work": "positive", "worked_score": 5}


# A fictional session identifier, spelled so that the privacy check finds none in the source.
SESSION = "-".join(("0f0e0d0c", "1111", "4222", "8333", "444455556666"))


def run(helper, args, cwd, payload=None, environ=None):
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    # The checks may themselves run inside Claude Code; never read that session.
    env.pop("CLAUDE_CODE_SESSION_ID", None)
    env.update(environ or {})
    env.pop("PYTHONPATH", None)
    # The helper always writes UTF-8, which isn't the default encoding on Windows.
    result = subprocess.run([sys.executable, str(helper), *args], cwd=cwd, env=env, capture_output=True, encoding="utf-8",
                            input=None if payload is None else json.dumps(payload), timeout=120)
    return result.returncode, json.loads(result.stdout)


def write_log(root, long_reply=""):
    """A fictional Claude Code log whose last prompt asks for this analysis."""
    path = Path(root) / "projects" / "-fictional" / (SESSION + ".jsonl")
    path.parent.mkdir(parents=True, exist_ok=True)
    usage = {"input_tokens": 5, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 15, "output_tokens": 4,
             "output_tokens_details": {"thinking_tokens": 1}}
    rows, parent = [], None
    for index, (kind, text) in enumerate((("user", "Write a short greeting."),
                                          ("assistant", "Hello and welcome!" + long_reply),
                                          ("user", "Use FBN to analyse this conversation."))):
        message = {"role": kind, "content": text}
        row = {"type": kind, "uuid": "row-%d" % index, "parentUuid": parent, "sessionId": SESSION, "isSidechain": False,
               "version": "2.1.300", "timestamp": "2026-03-01T10:00:%02d.000Z" % (index * 30), "message": message}
        if kind == "assistant":
            message.update(content=[{"type": "text", "text": text}], model="claude-opus-4-8", stop_reason="end_turn", usage=usage)
            row.update(requestId="req-1", effort="high")
        rows.append(row)
        parent = row["uuid"]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    return {"CLAUDE_CONFIG_DIR": str(root), "CLAUDE_CODE_SESSION_ID": SESSION}


class ChatSkillTests(unittest.TestCase):
    def assert_private_free(self, path, record_id, private_texts):
        self.assertRegex(path.name, r"^session-[0-9a-f]{12}\.json$")
        if os.name == "posix":  # Windows has no owner-only mode; the user's folder already is private there.
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        text = path.read_text(encoding="utf-8")
        self.assertEqual(json.loads(text)["record_id"], record_id)
        for private in private_texts + ["greeting"]:
            self.assertNotIn(private, text)

    def assert_round_trip(self, helper, cwd, bundle=None):
        """Without a temporary bundle, never exercise default saving into the checkout."""
        code, contracts = run(helper, ["contracts"], cwd)
        self.assertEqual(code, 0)
        envelope = contracts["example_envelope"]
        private_texts = [row["text"] for row in envelope["messages"]]
        for surface in ("claude-chat", "claude-cowork", "claude-code"):
            with self.subTest(surface=surface):
                envelope["surface"] = surface
                code, preview = run(helper, ["preview"], cwd, envelope)
                self.assertEqual((code, preview["status"]), (0, "feedback_pending"), preview)
                submission = preview["submission"]
                self.assertEqual(submission["provenance"]["evaluator"]["harness"], surface)
                self.assertEqual(submission["work_setup"][0]["harness"], surface)
                self.assertIsNone(submission["human_feedback"])

                # Regression: finalize rejected every preview as not visible-context.
                code, pending = run(helper, ["finalize", "--no-save"], cwd, {"submission": submission, "feedback": {}})
                self.assertEqual((code, pending), (1, {"status": "deferred", "error_code": "feedback_pending"}))
                final = {"submission": submission, "feedback": FEEDBACK}
                code, done = run(helper, ["finalize", "--no-save"], cwd, final)
                self.assertEqual((code, done["status"], done["saved_submission"]), (0, "complete", None), done)
                self.assertEqual(done["submission"]["human_feedback"], dict(FEEDBACK, source="user_review"))

                with tempfile.TemporaryDirectory() as folder:
                    target = Path(folder) / "not-yet-created"
                    code, saved = run(helper, ["finalize", "--output-directory", str(target)], cwd, final)
                    self.assertEqual((code, saved["status"]), (0, "complete"), saved)
                    if surface != "claude-code":
                        self.assertEqual(saved["upload"], {"mode": "unset", "status": "unsupported_surface"})
                    path = Path(saved["saved_submission"])
                    self.assertEqual(path.parent, target)
                    self.assert_private_free(path, submission["record_id"], private_texts)

                if surface == "claude-cowork":
                    code, refused = run(helper, ["finalize"], cwd, final)
                    self.assertEqual((code, refused["error_code"]), (1, "cowork_output_directory_required"))
                elif surface == "claude-code" and bundle is not None:
                    # Claude Code runs locally: default to the bundle's dated data/local folder.
                    code, saved = run(helper, ["finalize"], cwd, final)
                    self.assertEqual((code, saved["status"]), (0, "complete"), saved)
                    path = Path(saved["saved_submission"])
                    self.assertEqual(path.parent.parent, (bundle / "data" / "local").resolve())
                    self.assertRegex(path.parent.name, r"^task-summary-\d{4}-\d{2}-\d{2}$")
                    self.assert_private_free(path, submission["record_id"], private_texts)

    def assert_log_round_trip(self, helper, cwd):
        """Claude Code measures its own session from the log instead of retyping it."""
        code, contracts = run(helper, ["contracts"], cwd)
        draft = contracts["example_envelope"]
        with tempfile.TemporaryDirectory() as folder:
            environ = write_log(folder)
            code, page = run(helper, ["session"], cwd, environ=environ)
            self.assertEqual((code, page["status"], page["source_mode"]), (0, "ready", "claude_code_log"), page)
            self.assertEqual([(row["ref"], row["role"], row["text"]) for row in page["messages"]],
                             [("m1", "user", "Write a short greeting."), ("m2", "assistant", "Hello and welcome!")])
            self.assertEqual((page["work_setup"], page["next_after"]), (["claude-opus-4-8 · high"], None))
            envelope = {"surface": "claude-code", "session_freeze": page["session_freeze"],
                        "narrative_evidence": draft["narrative_evidence"], "assessment": draft["assessment"]}
            code, preview = run(helper, ["preview"], cwd, envelope, environ)
            self.assertEqual((code, preview["status"], preview["source_mode"]), (0, "feedback_pending", "claude_code_log"), preview)
            record = preview["submission"]
            setup = record["work_setup"][0]
            self.assertEqual((setup["harness"], setup["provider"], setup["model"], setup["reasoning_effort"], setup["runtime_version"]),
                             ("claude-code", "anthropic", "claude-opus-4-8", "high", "2.1.300"))
            self.assertEqual((record["work_usage"]["total_tokens"], record["work_usage"]["partial"]), (24, False))
            self.assertEqual((record["timing"]["elapsed_minutes"], record["timing"]["work_turns"]), (0.5, 1))
            self.assertEqual(record["scope"]["execution_status"], "completed")
            self.assertNotIn(SESSION, json.dumps(preview))
            code, done = run(helper, ["finalize", "--no-save"], cwd, {"submission": record, "feedback": FEEDBACK}, environ)
            self.assertEqual((code, done["status"], done["source_mode"]), (0, "complete", "claude_code_log"), done)

            envelope["surface"] = "claude-chat"
            self.assertEqual(run(helper, ["preview"], cwd, envelope, environ)[1]["error_code"], "invalid_envelope")

    def test_log_pages_shorten_long_texts(self):
        with tempfile.TemporaryDirectory() as folder:
            environ = write_log(folder, " Fictional detail." * 200)
            page = run(SOURCE_HELPER, ["session"], ROOT, environ=environ)[1]
            self.assertEqual(len(page["messages"][1]["text"]), 1200)
            self.assertEqual(page["messages"][1]["omitted_characters"], 18 + 18 * 200 - 1200)
            full = run(SOURCE_HELPER, ["session", "--freeze", page["session_freeze"], "--message", "m2"], ROOT, environ=environ)[1]
            self.assertEqual(len(full["messages"][0]["text"]), 18 + 18 * 200)
            rest = run(SOURCE_HELPER, ["session", "--freeze", page["session_freeze"], "--after", "m1"], ROOT, environ=environ)[1]
            self.assertEqual([row["ref"] for row in rest["messages"]], ["m2"])
            unknown = run(SOURCE_HELPER, ["session", "--after", "m9"], ROOT, environ=environ)
            self.assertEqual(unknown, (1, {"status": "failed", "error_code": "unknown_message_reference"}))

    def test_unreadable_log_falls_back_to_visible_context(self):
        with tempfile.TemporaryDirectory() as folder:
            environ = write_log(folder)
            for changes in ({"CLAUDE_CODE_SESSION_ID": ""}, {"CLAUDE_CONFIG_DIR": folder + "/missing"}):
                code, result = run(SOURCE_HELPER, ["session"], ROOT, environ=dict(environ, **changes))
                self.assertEqual((code, result["status"], result["fallback"]), (0, "unavailable", "model_visible_context"))

    def test_account_command_needs_no_checkout_and_never_reaches_the_real_service(self):
        with tempfile.TemporaryDirectory() as folder:
            environ = {"FBN_CONFIG_DIR": folder + "/config", "FBN_BASE_URL": "http://127.0.0.1:9"}
            code, status = run(SOURCE_HELPER, ["account", "mode", "auto"], folder, environ=environ)
            self.assertEqual((code, status["mode"], status["missing"]), (0, "auto", ["api_key"]))
            # A Linux machine without a display stops earlier when a browser is wanted.
            code, login = run(SOURCE_HELPER, ["account", "login", "--json", "--no-browser"], folder, environ=environ)
            self.assertEqual((code, login["status"]), (1, "unreachable"))

    def test_a_missing_or_rejected_key_asks_to_connect(self):
        """Regression: in auto mode the block had only a hint, so nobody was asked to log in."""
        envelope = run(SOURCE_HELPER, ["contracts"], ROOT)[1]["example_envelope"]
        envelope["surface"] = "claude-code"
        submission = run(SOURCE_HELPER, ["preview"], ROOT, envelope)[1]["submission"]
        final = {"submission": submission, "feedback": FEEDBACK}
        service = FakeService([(401, {}, {"error": "Invalid API key."}), (401, {}, {"error": "Invalid API key."}),
                               (201, {}, created)])
        self.addCleanup(service.close)
        with tempfile.TemporaryDirectory() as folder:
            environ = {"FBN_CONFIG_DIR": folder + "/config", "FBN_BASE_URL": service.url}
            run(SOURCE_HELPER, ["account", "mode", "auto"], folder, environ=environ)

            def finish(name, **extra):
                return run(SOURCE_HELPER, ["finalize", "--output-directory", str(Path(folder) / name)], ROOT, final,
                           dict(environ, **extra))[1]

            for name, extra, status in (("missing", {}, "setup_incomplete"),
                                        ("rejected", {"FBN_API_KEY": FAKE_KEY}, "unauthorized")):
                with self.subTest(status=status):
                    done = finish(name, **extra)
                    block = done["upload"]
                    self.assertEqual((done["status"], block["mode"], block["status"]), ("complete", "auto", status))
                    self.assertEqual((block["question"]["field"], [row["value"] for row in block["question"]["answers"]]),
                                     ("connect", ["login", "later"]))
                    self.assertEqual(block["file"], done["saved_submission"])
                    self.assertEqual(block["fingerprint"], fingerprint(done["submission"]))
                    self.assertNotIn("hint", block)
            # Login was offered once. The guarded account command never asks a second time.
            retry = ["account", "retry", block["file"], "--fingerprint", block["fingerprint"]]
            code, again = run(SOURCE_HELPER, retry, ROOT, environ=dict(environ, FBN_API_KEY=FAKE_KEY))
            self.assertEqual((code, again["status"], again["file"]), (1, "unauthorized", block["file"]))
            self.assertNotIn("question", again)
            self.assertEqual(again["fingerprint"], block["fingerprint"])
            saved = Path(block["file"])
            original = saved.read_bytes()
            edited = json.loads(original)
            edited["revision"] += 1
            saved.write_text(json.dumps(edited))
            code, changed = run(SOURCE_HELPER, retry, ROOT, environ=dict(environ, FBN_API_KEY=FAKE_KEY))
            self.assertEqual((code, changed["status"], len(service.requests)), (1, "submission_changed", 2))
            saved.write_bytes(original)
            sent = run(SOURCE_HELPER, retry, ROOT, environ=dict(environ, FBN_API_KEY=FAKE_KEY))[1]
            self.assertEqual((sent["status"], "question" in sent), ("uploaded", False))

    def test_never_invalidates_pending_choices_and_retries(self):
        envelope = run(SOURCE_HELPER, ["contracts"], ROOT)[1]["example_envelope"]
        envelope["surface"] = "claude-code"
        submission = run(SOURCE_HELPER, ["preview"], ROOT, envelope)[1]["submission"]
        service = FakeService([(201, {}, created)])
        self.addCleanup(service.close)
        with tempfile.TemporaryDirectory() as folder:
            env = {"FBN_CONFIG_DIR": folder + "/config", "FBN_BASE_URL": service.url, "FBN_API_KEY": FAKE_KEY}
            run(SOURCE_HELPER, ["account", "mode", "ask"], folder, environ=env)
            _, done = run(SOURCE_HELPER, ["finalize", "--output-directory", folder], folder,
                          {"submission": submission, "feedback": FEEDBACK}, env)
            block = done["upload"]
            self.assertEqual(block["status"], "awaiting_decision")
            run(SOURCE_HELPER, ["account", "mode", "never"], folder, environ=env)
            for args in (["upload", "--file", block["file"], "--field", "share", "--value", "upload"],
                         ["account", "retry", block["file"]]):
                code, refused = run(SOURCE_HELPER, [*args, "--fingerprint", block["fingerprint"]], folder, environ=env)
                self.assertEqual((code, refused["status"], refused["mode"]), (1, "upload_mode_changed", "never"))
                self.assertNotIn("question", refused)
            self.assertEqual(service.requests, [])

    def test_source_helper_previews_and_finalizes(self):
        self.assert_round_trip(SOURCE_HELPER, ROOT)
        self.assert_log_round_trip(SOURCE_HELPER, ROOT)

    def test_built_bundle_runs_outside_checkout(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            archive_path = work / "chat-skill.zip"
            build = subprocess.run([sys.executable, str(ROOT / "claude" / "build_skill.py"), "--zip", str(archive_path)],
                                   cwd=work, capture_output=True, text=True, timeout=120)
            self.assertEqual(build.returncode, 0, build.stderr)
            with zipfile.ZipFile(archive_path) as archive:
                names = set(archive.namelist())
                archive.extractall(work / "skills")
            for name in ("SKILL.md", "bundle-manifest.json", "scripts/analyze.py", "references/workflow.md",
                         "references/base.md", "references/evidence.md", "references/assessment.md",
                         "scripts/fbn/session_analysis/submission.py"):
                self.assertIn(NAME + "/" + name, names)
            bundle = work / "skills" / NAME
            self.assert_round_trip(bundle / "scripts" / "analyze.py", work, bundle)
            self.assert_log_round_trip(bundle / "scripts" / "analyze.py", work)


if __name__ == "__main__":
    unittest.main()
