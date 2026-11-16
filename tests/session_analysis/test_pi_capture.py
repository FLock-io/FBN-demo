from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from fbn.session_analysis.capture.pi import PiSessionError, read_session
from fbn.session_analysis.cli import main
from fbn.session_analysis.config import ConfigurationError, resolve_profile
from fbn.session_analysis.input import InputError, SessionInput, _invocation, capture_session
from fbn.session_analysis.output_policy import OutputPolicy
from fbn.session_analysis.submission import validate_submission
from fbn.session_analysis.workflow import run_session_analysis
from tests.session_analysis.test_workflow import FakeExecutor
from tests.task_analytics.test_pipeline import fixture


START = datetime(2026, 10, 25, 1, 0, tzinfo=timezone.utc)
SESSION_ID = "fictional-pi-session-identity"
USAGE = {"input": 12, "output": 5, "cacheRead": 4, "cacheWrite": 2, "totalTokens": 23,
         "cost": {"input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0, "total": 0}}


def iso(seconds):
    return (START + timedelta(seconds=seconds)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class Session:
    """Write fictional pi session entries in the documented version 3 format."""

    def __init__(self, version=3):
        header = {"type": "session", "id": SESSION_ID, "timestamp": iso(0), "cwd": "/fictional/PRIVATE_ROOT"}
        if version is not None:
            header["version"] = version
        self.lines, self.leaf, self.clock = [header], None, 0

    def add(self, kind, parent=..., **fields):
        self.clock += 1
        identity = "%08x" % (len(self.lines) + 0xa0)
        entry = {"type": kind, "id": identity, "parentId": self.leaf if parent is ... else parent,
                 "timestamp": iso(self.clock), **fields}
        self.lines.append(entry)
        self.leaf = identity
        return identity

    def message(self, message, **options):
        message.setdefault("timestamp", int((START + timedelta(seconds=self.clock + 1)).timestamp() * 1000))
        return self.add("message", message=message, **options)

    def user(self, text, images=0, **options):
        content = [{"type": "text", "text": text}] + [{"type": "image", "data": "", "mimeType": "image/png"}] * images
        return self.message({"role": "user", "content": content}, **options)

    def assistant(self, text="", stop="stop", tools=(), model="claude-sonnet-4-5", provider="anthropic",
                  usage=USAGE, **options):
        content = [{"type": "thinking", "thinking": "fictional reasoning marker"}]
        content += [{"type": "toolCall", "id": "call-%s" % name, "name": name,
                     "arguments": {"path": "fictional tool marker"}} for name in tools]
        if text:
            content.append({"type": "text", "text": text})
        message = {"role": "assistant", "content": content, "api": "anthropic-messages", "provider": provider,
                   "model": model, "stopReason": stop}
        if usage is not None:
            message["usage"] = usage
        return self.message(message, **options)

    def tool_result(self, name="read"):
        return self.message({"role": "toolResult", "toolCallId": "call-" + name, "toolName": name,
                             "content": [{"type": "text", "text": "fictional tool output marker"}], "isError": False})

    def raw(self):
        return "".join(json.dumps(line) + "\n" for line in self.lines).encode()


def worked_example():
    session = Session()
    session.add("model_change", provider="anthropic", modelId="claude-sonnet-4-5")
    session.add("thinking_level_change", thinkingLevel="high")
    session.user("Draft two short labels.", images=1)
    session.assistant("I have drafted the labels.", stop="toolUse", tools=("read", "bash"))
    session.tool_result("read")
    session.tool_result("bash")
    session.assistant("Blue. Green.", usage=dict(USAGE, input=2, output=3, cacheRead=0, cacheWrite=0))
    session.add("thinking_level_change", thinkingLevel="off")
    session.add("model_change", provider="openai", modelId="gpt-5.5")
    session.add("custom_message", customType="fictional", content="fictional extension marker", display=True)
    session.user("Make them warmer.")
    session.message({"role": "bashExecution", "command": "fictional command marker", "output": "", "exitCode": 0,
                     "cancelled": False, "truncated": False})
    session.assistant("Amber. Coral.", model="gpt-5.5", provider="openai",
                      usage=dict(USAGE, input=7, output=1, cacheRead=0, cacheWrite=0))
    session.add("compaction", summary="fictional compaction marker", firstKeptEntryId=session.leaf, tokensBefore=10)
    session.add("session_info", name="fictional session name marker")
    return session


def fixture_session():
    """A pi session with the same dialogue as the shared fictional analytics fixture."""
    session = Session()
    session.add("model_change", provider="openrouter", modelId="anthropic/claude-sonnet-4.5")
    session.add("thinking_level_change", thinkingLevel="medium")
    for message in fixture()["conversation"]["messages"]:
        if message["role"] == "user":
            session.user(message["text"])
        else:
            session.assistant(message["text"], model="anthropic/claude-sonnet-4.5", provider="openrouter")
    return session


class PiCaptureTests(unittest.TestCase):
    def test_active_branch_keeps_dialogue_configuration_and_usage(self):
        raw = worked_example().raw()
        result = read_session(raw, "fictional-fingerprint")
        self.assertEqual([(m["role"], m["kind"], m["text"]) for m in result["conversation"]["messages"]],
                         [("user", "task_request", "Draft two short labels."),
                          ("assistant", "assistant_update", "I have drafted the labels."),
                          ("assistant", "assistant_final", "Blue. Green."),
                          ("user", "followup", "Make them warmer."),
                          ("assistant", "assistant_final", "Amber. Coral.")])
        self.assertEqual(len(result["conversation"]["messages"][0]["attachments"]), 1)
        self.assertEqual(result["configuration"]["harness"], {"name": "pi"})
        segments = result["configuration"]["segments"]
        self.assertEqual([(s["configuration"]["provider"], s["configuration"]["model"], s["configuration"]["effort"], s["turns"])
                          for s in segments], [("anthropic", "claude-sonnet-4-5", "high", 1), ("openai", "gpt-5.5", "none", 1)])
        usage = result["usage"]
        self.assertEqual((usage["turns"], usage["user_followups"], usage["tool_calls"]), (2, 1, 3))
        self.assertEqual(usage["tool_names"], {"read_file": 1, "shell": 2})
        # Input includes cache reads and writes; reasoning is inside output and not reported separately.
        self.assertEqual(usage["resources"], {"input_tokens": 27, "cached_input_tokens": 4, "output_tokens": 9,
                                              "reasoning_output_tokens": None, "total_tokens": 36})
        self.assertEqual(usage["resource_coverage"], {"status": "recorded_turns"})
        self.assertEqual(result["session"]["final_status"], "completed")
        self.assertEqual(result["session"]["status_counts"], {"completed": 2})
        serialized = json.dumps(result)
        for private in ("marker", SESSION_ID, "PRIVATE_ROOT"):
            self.assertNotIn(private, serialized)
        self.assertEqual(result["summary_id"], read_session(raw, "other-fingerprint")["summary_id"])

    def test_only_the_current_branch_is_analysed(self):
        session = Session()
        session.user("First request.")
        first = session.assistant("First answer.")
        session.user("Abandoned request.")
        session.assistant("Abandoned answer.")
        session.user("Branched request.", parent=first)
        session.assistant("Branched answer.")
        result = read_session(session.raw(), "fictional-fingerprint")
        self.assertEqual([m["text"] for m in result["conversation"]["messages"]],
                         ["First request.", "First answer.", "Branched request.", "Branched answer."])
        self.assertTrue(result["capture"]["abandoned_branches"])
        self.assertEqual(result["usage"]["turns"], 2)

    def test_unfinished_turn_defers_batch_and_is_excluded_at_a_cutoff(self):
        session = Session()
        session.user("Finished request.")
        session.assistant("Finished answer.")
        session.user("Running request.")
        session.assistant("", stop="toolUse", tools=("bash",))
        with self.assertRaises(PiSessionError) as error:
            read_session(session.raw(), "fictional-fingerprint")
        self.assertEqual((error.exception.code, error.exception.status), ("unfinished_work", "deferred"))
        later = (START + timedelta(hours=1)).timestamp()
        result = read_session(session.raw(), "fictional-fingerprint", cutoff=later)
        self.assertEqual([m["text"] for m in result["conversation"]["messages"]], ["Finished request.", "Finished answer."])
        self.assertEqual(result["usage"]["turns"], 1)
        with self.assertRaises(PiSessionError) as error:
            read_session(session.raw(), "fictional-fingerprint", cutoff=(START + timedelta(seconds=2)).timestamp())
        self.assertEqual((error.exception.code, error.exception.status), ("no_eligible_work", "deferred"))

    def test_cutoff_ignores_later_entries_and_branches(self):
        session = Session()
        session.user("Before the cutoff.")
        first = session.assistant("Answer before the cutoff.")
        cutoff = (START + timedelta(seconds=session.clock, milliseconds=500)).timestamp()
        session.user("After the cutoff.", parent=first)
        session.assistant("Answer after the cutoff.")
        result = read_session(session.raw(), "fictional-fingerprint", cutoff=cutoff)
        self.assertEqual([m["text"] for m in result["conversation"]["messages"]],
                         ["Before the cutoff.", "Answer before the cutoff."])

    def test_steering_and_retries_stay_in_the_same_turn(self):
        session = Session()
        session.user("Build the page.")
        session.assistant("", stop="toolUse", tools=("write",))
        session.tool_result("write")
        session.user("Use a blue header.")
        session.assistant("", stop="error")
        session.assistant("The page is built.")
        result = read_session(session.raw(), "fictional-fingerprint")
        self.assertEqual(result["usage"]["turns"], 1)
        self.assertEqual(result["usage"]["user_followups"], 1)
        self.assertEqual(result["session"]["final_status"], "completed")
        self.assertEqual(result["usage"]["tool_names"], {"write_file": 1})

    def test_skill_instructions_and_fbn_control_turns_are_not_work(self):
        session = Session()
        session.user('<skill name="writing-helper" location="/fictional/skill/marker/SKILL.md">\n'
                     'References are relative to /fictional/skill/marker.\n\nfictional skill body marker\n</skill>\n\n'
                     'Tighten the introduction.')
        session.assistant("The introduction is tighter.")
        session.user('<skill name="fbn-session-analysis" location="/fictional/fbn/SKILL.md">\n'
                     'fictional fbn skill marker\n</skill>\n\nanalyse this session')
        session.assistant("FBN preview ready.")
        session.user("skip")
        session.assistant("Saved without feedback.")
        session.user("Please run the FBN session analysis on the previous session.")
        session.assistant("Another FBN preview.")
        result = read_session(session.raw(), "fictional-fingerprint", is_invocation=_invocation)
        self.assertEqual([m["text"] for m in result["conversation"]["messages"]],
                         ["Tighten the introduction.", "The introduction is tighter."])
        self.assertEqual(result["usage"]["turns"], 1)
        self.assertNotIn("marker", json.dumps(result))

    def test_missing_usage_is_a_partial_lower_bound(self):
        session = Session()
        session.user("Count the rows.")
        session.assistant("", stop="toolUse", tools=("read",), usage=None)
        session.assistant("There are four rows.")
        result = read_session(session.raw(), "fictional-fingerprint")
        self.assertEqual(result["usage"]["resource_coverage"], {"status": "partial_lower_bound"})
        self.assertEqual(result["usage"]["resources"]["total_tokens"], 23)

    def test_version_one_linear_session_is_read_in_file_order(self):
        session = Session(version=None)
        session.user("Linear request.")
        session.assistant("Linear answer.")
        for entry in session.lines[1:]:
            del entry["id"], entry["parentId"]
        result = read_session(session.raw(), "fictional-fingerprint")
        self.assertEqual([m["text"] for m in result["conversation"]["messages"]], ["Linear request.", "Linear answer."])

    def test_invalid_and_unsupported_files_fail_clearly(self):
        def code(raw):
            with self.assertRaises(PiSessionError) as error:
                read_session(raw, "fictional-fingerprint")
            return error.exception.code, error.exception.status

        codex = json.dumps({"type": "session_meta", "payload": {"id": "fictional"}}) + "\n"
        self.assertEqual(code(codex.encode()), ("invalid_source_header", "failed"))
        future = worked_example()
        future.lines[0]["version"] = 4
        self.assertEqual(code(future.raw()), ("unsupported_source_version", "failed"))
        duplicate = worked_example()
        duplicate.lines[3]["id"] = duplicate.lines[2]["id"]
        self.assertEqual(code(duplicate.raw()), ("malformed_source_records", "failed"))
        orphan = worked_example()
        orphan.lines[-1]["parentId"] = "deadbeef"
        self.assertEqual(code(orphan.raw()), ("malformed_source_records", "failed"))
        self.assertEqual(code(worked_example().raw()[:-1]), ("incomplete_source_line", "deferred"))
        second = worked_example()
        second.lines.append(dict(second.lines[0]))
        self.assertEqual(code(second.raw()), ("ambiguous_source_identity", "failed"))


class PiWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / "fictional-pi-session.jsonl"
        self.path.write_bytes(fixture_session().raw())

    def tearDown(self):
        self.temp.cleanup()

    def test_pi_sources_use_the_codex_evaluator(self):
        self.assertEqual(resolve_profile(source_harness="pi").harness, "codex")
        with self.assertRaises(ConfigurationError) as error:
            resolve_profile("opencode-go", source_harness="pi")
        self.assertEqual(error.exception.code, "evaluator_source_mismatch")
        output = StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(["--source-harness", "pi", "--operation", "prepare", "--session-file", str(self.path)]), 0)
        result = json.loads(output.getvalue())
        self.assertEqual((result["source_harness"], result["harness"], result["network_requests_performed"]), ("pi", "codex", 0))

    def test_capture_requires_pi_format_and_supports_cutoff(self):
        batch = capture_session(SessionInput(session_file=self.path, source_harness="pi"))
        self.assertEqual(batch["source_kind"], "pi")
        self.assertEqual(len(batch["packet"]["messages"]), 6)
        # The cutoff falls after the first reply, so only the first turn is captured.
        in_session = capture_session(SessionInput(session_file=self.path, source_harness="pi", mode="in-session",
                                                  cutoff_at="2026-10-25T01:00:04.500Z"))
        self.assertEqual([m["text"] for m in in_session["packet"]["messages"]],
                         [m["text"] for m in fixture()["conversation"]["messages"][:2]])
        with self.assertRaisesRegex(InputError, "^explicit_cutoff_required$"):
            capture_session(SessionInput(session_file=self.path, source_harness="pi", mode="in-session"))
        rollout = Path(__file__).resolve().parents[2] / "fbn/session_analysis/skill/examples/fictional-session.jsonl"
        with self.assertRaisesRegex(InputError, "^invalid_source_header$"):
            capture_session(SessionInput(session_file=rollout, source_harness="pi"))

    def test_in_session_pi_workflow_saves_a_restricted_pi_submission(self):
        questions = []
        destination = self.root / "submission.json"
        source = SessionInput(session_file=self.path, source_harness="pi", mode="in-session",
                              cutoff_at="2026-10-25T02:00:00Z")

        def answer(preview, asked):
            questions.append(asked)
            return {"will_use": True, "happy_with_work": "neutral", "worked_score": 4}

        result = run_session_analysis(source, resolve_profile(source_harness="pi"),
                                      OutputPolicy(submission_path=destination), FakeExecutor(fixture()),
                                      feedback_prompt=answer)
        self.assertEqual(result.status, "complete", result.as_dict())
        self.assertEqual(len(questions), 1)
        saved = validate_submission(json.loads(destination.read_bytes()))
        self.assertEqual(saved["work_setup"], [{"harness": "pi", "provider": "openrouter",
                                                "model": "anthropic/claude-sonnet-4.5", "reasoning_effort": "medium",
                                                "runtime_version": None, "permissions": []}])
        self.assertEqual(saved["timing"]["work_turns"], 3)
        self.assertEqual(saved["human_feedback"]["worked_score"], 4)
        self.assertEqual(saved["provenance"]["evaluator"]["harness"], "codex")
        self.assertIn("partial_usage", saved["quality"]["warning_codes"])
        serialized = json.dumps(saved)
        for private in (SESSION_ID, "PRIVATE_ROOT", "weekly usage report"):
            self.assertNotIn(private, serialized)


if __name__ == "__main__":
    unittest.main()
