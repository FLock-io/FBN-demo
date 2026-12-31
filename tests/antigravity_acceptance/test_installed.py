"""Run the workspace skill’s published commands against a fictional chat and local service."""
import json
from pathlib import Path
import re
import shlex
import subprocess
import unittest

from fbn.session_analysis import upload_config
from fbn.session_analysis.submission import attach_feedback, validate_submission
from tests.antigravity_acceptance.isolation import child_environment
from tests.session_analysis import test_antigravity_live as live
from tests.session_analysis.test_antigravity_install import ROOT, SCRIPTS
from tests.session_analysis.test_gemini_transport import response
from tests.session_analysis.test_upload import FAKE_KEY, FakeService, _file_part, created, duplicate


def fake_client(host):
    """Replay the existing fictional drafts through the actual agy process protocol."""
    client = host.root / "agy"
    for stage in ("evidence", "assessment"):
        events = response(host.root)
        events[-1]["result"]["structured_output"], _ = host.worker.call(stage, {}, {})
        (host.root / stage).write_text("".join(json.dumps(event) + "\n" for event in events))
    client.write_text("""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

root = Path(__file__).parent
assert 'FBN_API_KEY' not in os.environ
assert sys.argv[sys.argv.index('--model') + 1] == 'gemini-4-hydrogen-medium'
assert json.loads(sys.stdin.readline())['event'] == 'user'
schema = json.loads(sys.argv[sys.argv.index('--json-schema') + 1])
stage = 'evidence' if 'narrative' in schema['properties'] else 'assessment'
with (root / 'calls').open('a') as stream:
    print(stage, file=stream)
print((root / stage).read_text(), end='')
""")
    client.chmod(0o700)
    return str(client)


class InstalledWorkflowTests(unittest.TestCase):
    def setUp(self):
        host = self.host = live.AntigravityLiveTests()
        self.addCleanup(host.doCleanups)
        host.setUp()
        self.addCleanup(host.tearDown)
        self.workspace = host.root / "fictional user's workspace"
        self.workspace.mkdir()
        self.service = FakeService([(201, {}, created)])
        self.addCleanup(self.service.close)
        self.env = child_environment(host.home, service=self.service.url)
        self.env.update(FBN_API_KEY=FAKE_KEY, FBN_AGY_EXECUTABLE=fake_client(host), TMPDIR=str(host.guard))
        installer = str(ROOT / "scripts/install_session_skill.py")
        options = ["--harness", "antigravity", "--scope", "project", "--project", str(self.workspace)]
        self.assertEqual(self.command(["python3", installer, "inspect", *options])["status"], "not_installed")
        self.skill = self.workspace / ".agents/skills/fbn-session-analysis-antigravity"
        for action in ("install", "inspect"):
            result = self.command(["python3", installer, action, *options])
            self.assertEqual(result["status"], "installed")
            self.assertEqual(Path(result["installation_folder"]), self.skill)
        instructions = (self.skill / "SKILL.md").read_text(encoding="utf-8")
        # Parse the published commands, then allow only the known launchers and arguments.
        commands = [shlex.split(line) for line in re.findall(r"(?:^ *|`)(python3 [^\n`]+)", instructions, re.M)]
        session = ["python3", str(SCRIPTS / "fbn_antigravity_session.py")]
        self.assertEqual(commands, [
            [*session, "inspect"],
            [*session, "run", "--checkpoint", "CHECKPOINT"],
            ["python3", str(SCRIPTS / "fbn_upload.py"), "decide", "--file", "SAVED_PATH",
             "--field", "FIELD", "--value", "VALUE", "--fingerprint", "FINGERPRINT"],
            ["python3", str(SCRIPTS / "fbn_upload.py"), "retry", "SAVED_PATH", "--fingerprint", "FINGERPRINT"],
        ])
        self.inspect, self.analyze, self.decide, self.retry = commands
        upload_step, recovery = instructions.split("\n5. ", 1)[1].split("\n6. ", 1)
        self.assertIn("ask_question", upload_step)
        self.assertIn("upload.fingerprint", upload_step)
        self.assertIn("second upload question", upload_step)
        self.assertIn("without an explicit choice", upload_step)
        self.assertIn("submission_changed", upload_step)
        self.assertIn("upload_mode_changed", upload_step)
        self.assertIn("upload.fingerprint", recovery)
        self.assertIn("upload_mode_changed", recovery)
        self.assertRegex(upload_step.lower(), r"dismiss\w*[^.]*stop")
        self.assertIn("only with explicit approval", recovery)
        self.assertIn("Never retry after `submission_changed` or a declined upload", recovery)

    def command(self, argv, expected=0):
        proc = subprocess.run(argv, env={**self.env, **self.host.environment}, cwd=self.workspace,
                              timeout=20, text=True, capture_output=True)
        self.assertNotIn(FAKE_KEY, proc.stdout + proc.stderr)
        self.assertEqual(proc.returncode, expected, proc.stderr or proc.stdout)
        return json.loads(proc.stdout)

    def save(self):
        host = self.host
        options = ["--output-directory", str(self.workspace / "saved reports")]
        inspect = [*self.inspect, *options]
        host.rows[-1]["tool_calls"][0]["args"]["CommandLine"] = shlex.join(inspect)
        host.write()
        ready = self.command(inspect)
        self.assertEqual((ready["status"], ready["work_turns"], len(ready["questions"])), ("ready", 3, 3))
        self.assertFalse((host.root / "calls").exists())
        self.assertEqual(list(self.workspace.rglob("*.json")), [])
        self.assertEqual(self.service.requests, [])

        host.add("GENERIC", json.dumps(ready))
        host.add_call("ask_question", {"questions": ready["questions"]})
        host.add("GENERIC", "Created At: fictional\nCompleted At: fictional\nA1: Yes\nA2: Skip\nA3: 4")
        run = [ready["checkpoint"] if arg == "CHECKPOINT" else arg for arg in self.analyze] + options
        host.add_call("run_command", {"CommandLine": shlex.join(run)})
        host.write()
        host.set_step()
        result = self.command(run)
        self.assertEqual(result["status"], "complete")
        self.assertEqual((host.root / "calls").read_text().splitlines(), ["evidence", "assessment"])
        self.saved = Path(result["saved_submission"])
        self.assertEqual(self.saved.parent, Path(options[1]))
        self.record = validate_submission(json.loads(self.saved.read_bytes()))
        self.assertEqual(self.record, result["submission"])
        self.assertIsNone(self.record["human_feedback"]["happy_with_work"])
        block = result["upload"]
        self.assertEqual((block["status"], block["question"]["field"]), ("setup_required", "upload_mode"))
        self.assertEqual(self.service.requests, [])
        return block

    def choice(self, block, value):
        self.assertEqual(block["file"], str(self.saved))
        values = {"SAVED_PATH": block["file"], "FIELD": block["question"]["field"],
                  "VALUE": value, "FINGERPRINT": block["fingerprint"]}
        return [values.get(arg, arg) for arg in self.decide]

    def ask(self):
        setup = self.save()
        self.assertEqual(setup["question"]["answers"], [
            {"label": "Ask me each time", "value": "ask"},
            {"label": "Upload automatically", "value": "auto"},
            {"label": "Never upload (keep local)", "value": "never"},
        ])
        share = self.command(self.choice(setup, setup["question"]["answers"][0]["value"]))
        self.assertEqual(share["fingerprint"], setup["fingerprint"])
        self.assertEqual((share["status"], share["question"]["field"]), ("awaiting_decision", "share"))
        self.assertEqual(share["question"]["answers"], [
            {"label": "Upload", "value": "upload"}, {"label": "Don't upload", "value": "decline"},
        ])
        self.assertEqual(self.service.requests, [])
        return share

    def test_installed_commands_upload_the_reviewed_report_only_after_both_choices(self):
        share = self.ask()
        self.assertEqual(self.command(self.choice(share, "upload"))["status"], "uploaded")
        self.assertEqual(len(self.service.requests), 1)
        self.assertEqual(json.loads(_file_part(self.service.requests[0]["body"])), self.record)

    def test_assisted_installer_publishes_the_same_skill_and_commands(self):
        project = self.host.root / "dedicated installer workspace"
        project.mkdir()
        result = self.command(["python3", str(SCRIPTS / "install_antigravity.py"), "--workspace", str(project)])
        self.assertEqual(result["status"], "installed")
        direct = project / ".agents/skills/fbn-session-analysis-antigravity"
        self.assertEqual(Path(result["skill_directory"]), direct)
        self.assertEqual((direct / "SKILL.md").read_bytes(), (self.skill / "SKILL.md").read_bytes())
        self.assertEqual(self.service.requests, [])
        self.assertFalse((self.host.root / "calls").exists())

    def unconfirmed_attempt(self):
        share = self.ask()
        self.service.responses[:] = [(201, {}, {"status": "created"}), (200, {}, duplicate)]
        result = self.command(self.choice(share, "upload"), expected=1)
        self.assertEqual((result["status"], result["confirmation"]), ("unexpected_response", "unconfirmed"))
        self.assertEqual(result["file"], str(self.saved))
        self.assertTrue(result["retry"])
        self.assertEqual(len(self.service.requests), 1)
        self.assertIsNone(upload_config.confirmed_revision(self.record["record_id"], self.env))

        self.assertEqual(result["fingerprint"], share["fingerprint"])
        values = {"SAVED_PATH": result["file"], "FINGERPRINT": result["fingerprint"]}
        return [values.get(arg, arg) for arg in self.retry]

    def test_explicit_retry_confirms_the_same_saved_report_without_reevaluation(self):
        retry = self.command(self.unconfirmed_attempt())
        self.assertEqual((retry["status"], retry["confirmation"]), ("duplicate", "confirmed"))
        self.assertTrue(retry["receipt_id"])
        self.assertEqual(upload_config.confirmed_revision(self.record["record_id"], self.env), self.record["revision"])
        self.assertEqual([json.loads(_file_part(req["body"])) for req in self.service.requests],
                         [self.record, self.record])
        self.assertEqual(json.loads(self.saved.read_bytes()), self.record)
        self.assertEqual((self.host.root / "calls").read_text().splitlines(), ["evidence", "assessment"])

    def test_retry_requires_the_original_report_even_at_the_same_path_and_revision(self):
        retry = self.unconfirmed_attempt()
        original_history = upload_config.read_ledger(self.env)
        self.command(retry[:-2], expected=2)
        revised = attach_feedback(self.record, {"will_use": False, "happy_with_work": None, "worked_score": 1})
        for record in (revised, dict(self.record, human_feedback=revised["human_feedback"])):
            self.saved.write_text(json.dumps(validate_submission(record)))
            response = self.command(retry, expected=1)
            self.assertEqual(response["status"], "submission_changed")
            self.assertNotIn("retry", response)
            self.assertEqual(json.loads(self.saved.read_bytes()), record)
        self.assertEqual(upload_config.read_ledger(self.env), original_history)
        self.assertEqual(len(self.service.requests), 1)
        self.assertEqual((self.host.root / "calls").read_text().splitlines(), ["evidence", "assessment"])

    def test_new_never_setting_invalidates_both_pending_questions(self):
        setup = self.save()
        share = self.command(self.choice(setup, "ask"))
        upload_config.save_settings(mode="never", environ=self.env)
        for question, value in ((setup, "auto"), (share, "upload"), (share, "decline")):
            response = self.command(self.choice(question, value), expected=1)
            self.assertEqual(response["status"], "upload_mode_changed")
            self.assertNotIn("retry", response)
            self.assertEqual(upload_config.load_settings(self.env).mode, "never")
        self.assertEqual(self.service.requests, [])
        self.assertEqual(upload_config.read_ledger(self.env), {})
        self.assertEqual(json.loads(self.saved.read_bytes()), self.record)

    def test_new_never_setting_stops_recovery_after_an_unconfirmed_upload(self):
        retry = self.unconfirmed_attempt()
        original_history = upload_config.read_ledger(self.env)
        upload_config.save_settings(mode="never", environ=self.env)
        self.assertEqual(self.command(retry, expected=1)["status"], "upload_mode_changed")
        self.assertEqual(upload_config.load_settings(self.env).mode, "never")
        self.assertEqual(upload_config.read_ledger(self.env), original_history)
        self.assertEqual(len(self.service.requests), 1)

    def test_installed_command_refuses_a_newer_revision(self):
        share = self.ask()
        updated = attach_feedback(self.record, {"will_use": False, "happy_with_work": None, "worked_score": 1})
        self.saved.write_text(json.dumps(updated))
        reply = self.command(self.choice(share, "upload"), expected=1)
        self.assertEqual(reply["status"], "submission_changed")
        self.assertEqual(self.service.requests, [])
        self.assertEqual(json.loads(self.saved.read_bytes()), updated)

    def assert_no_consent(self, block):
        before = upload_config.load_settings(self.env)
        argv = self.choice(block, "")
        missing = argv.index("--value")
        self.command(argv[:missing] + argv[missing + 2:], expected=2)
        for value in ("", "unknown"):
            reply = self.command(self.choice(block, value), expected=1)
            self.assertEqual(reply["status"], "invalid_decision")
        self.assertEqual(upload_config.load_settings(self.env), before)
        self.assertEqual(upload_config.read_ledger(self.env), {})
        self.assertEqual(self.service.requests, [])

    def test_missing_or_invalid_choice_never_implies_consent(self):
        setup = self.save()
        self.assert_no_consent(setup)
        share = self.command(self.choice(setup, "ask"))
        self.assert_no_consent(share)
        self.assertEqual(json.loads(self.saved.read_bytes()), self.record)

    def switch_to_never(self):
        # Use a separate command, as if the user changed the setting in another terminal.
        reply = self.command([*self.decide[:2], "mode", "never"])
        self.assertEqual(reply["mode"], "never")

    def assert_stale_choice_blocked(self, question, answer):
        ledger = upload_config.config_directory(self.env) / "uploads.json"
        upload_config.record_upload(self.record["record_id"], self.record["revision"], "unreachable",
                                    environ=self.env)
        before = ledger.read_bytes()
        result = self.command(self.choice(question, answer), expected=1)
        self.assertEqual(result, {"mode": "never", "status": "upload_mode_changed"})
        self.assertEqual(upload_config.load_settings(self.env).mode, "never")
        self.assertEqual(ledger.read_bytes(), before)
        self.assertEqual(self.service.requests, [])
        self.assertEqual(json.loads(self.saved.read_bytes()), self.record)

    def test_never_in_another_terminal_prevents_first_use_auto(self):
        setup = self.save()
        self.switch_to_never()
        self.assert_stale_choice_blocked(setup, "auto")

    def test_never_in_another_terminal_invalidates_the_share_prompt(self):
        share = self.ask()
        self.switch_to_never()
        for answer in ("upload", "decline"):
            with self.subTest(answer=answer):
                self.assert_stale_choice_blocked(share, answer)

    def automatic_upload_without_receipt(self):
        setup = self.save()
        self.service.responses[:] = [(201, {}, {"status": "created"}), (200, {}, duplicate)]
        attempt = self.command(self.choice(setup, "auto"), expected=1)
        self.assertEqual(attempt["confirmation"], "unconfirmed")
        self.assertTrue(attempt["retry"])
        self.assertEqual(attempt["fingerprint"], setup["fingerprint"])
        self.assertEqual(attempt["file"], str(self.saved))
        values = {"SAVED_PATH": attempt["file"], "FINGERPRINT": attempt["fingerprint"]}
        return [values.get(arg, arg) for arg in self.retry]

    def test_never_in_another_terminal_stops_automatic_upload_recovery(self):
        retry = self.automatic_upload_without_receipt()
        history = upload_config.read_ledger(self.env)
        self.switch_to_never()
        self.assertEqual(self.command(retry, expected=1), {"mode": "never", "status": "upload_mode_changed"})
        self.assertEqual(upload_config.load_settings(self.env).mode, "never")
        self.assertEqual(upload_config.read_ledger(self.env), history)
        self.assertEqual([json.loads(_file_part(req["body"])) for req in self.service.requests], [self.record])
        self.assertEqual((self.host.root / "calls").read_text().splitlines(), ["evidence", "assessment"])

    def test_automatic_recovery_accepts_only_the_original_answers(self):
        retry = self.automatic_upload_without_receipt()
        history = upload_config.read_ledger(self.env)
        revised = attach_feedback(self.record, {"will_use": False, "happy_with_work": None, "worked_score": 1})
        edited = dict(self.record, human_feedback=revised["human_feedback"])
        for changed in (edited, revised):
            self.saved.write_text(json.dumps(validate_submission(changed)))
            self.assertEqual(self.command(retry, expected=1)["status"], "submission_changed")
            self.assertEqual(upload_config.read_ledger(self.env), history)
            self.assertEqual(len(self.service.requests), 1)
        self.saved.write_text(json.dumps(self.record))
        result = self.command(retry)
        self.assertEqual((result["status"], result["confirmation"]), ("duplicate", "confirmed"))
        self.assertEqual(upload_config.confirmed_revision(self.record["record_id"], self.env), self.record["revision"])
        self.assertEqual([json.loads(_file_part(req["body"])) for req in self.service.requests],
                         [self.record, self.record])
        self.assertEqual((self.host.root / "calls").read_text().splitlines(), ["evidence", "assessment"])
