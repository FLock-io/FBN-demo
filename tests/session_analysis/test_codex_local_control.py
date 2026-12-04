from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from fbn.session_analysis.input import SessionInput, capture_session, _native_codex_control
from tests.session_analysis.test_capture import rollout


LAUNCHER = "/fictional/skill/scripts/fbn_codex_session.py"
COMMAND = "python3 " + LAUNCHER + " --no-save-submission"


def raw_call(name, arguments, kind="function_call", **extra):
    return {"type": "response_item", "payload": {
        "type": kind, "name": name, "call_id": "fictional-local-call",
        ("input" if kind == "custom_tool_call" else "arguments"): arguments, **extra}}


def tool_detail(row):
    if row["type"] == "event_msg":
        return {"detail": row["payload"]["item"]}
    return {"detail": row["payload"]}


def turn(identity, user, operation=None):
    rows = deepcopy(rollout()[1:])
    for row in rows:
        if "turn_id" in row["payload"]:
            row["payload"]["turn_id"] = identity
    rows[2]["payload"]["content"] = user
    rows[3]["payload"]["content"] = "Fictional turn finished."
    if operation:
        rows.insert(-1, deepcopy(operation))
    return rows


class LocalControlTests(unittest.TestCase):
    def capture(self, rows):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "fictional-source.jsonl"
            stamped = deepcopy(rows)
            for index, row in enumerate(stamped):
                row["timestamp"] = "2026-11-05T09:%02d:%02d+08:00" % (index // 60, index % 60)
            path.write_text("".join(json.dumps(row) + "\n" for row in stamped))
            return capture_session(SessionInput(path))

    def test_direct_and_nested_literal_launcher_operations_are_controls(self):
        operations = [
            raw_call("exec_command", json.dumps({"cmd": COMMAND})),
            raw_call("functions.exec_command", {"cmd": COMMAND}),
            raw_call("exec", 'text(await tools.exec_command({cmd: ' + json.dumps(COMMAND)
                     + ', workdir: "/fictional", max_output_tokens: 2000}));', "custom_tool_call", namespace="functions"),
            raw_call("functions.exec", 'await tools.exec_command({"workdir":"/fictional","cmd":'
                     + json.dumps(COMMAND) + '});', "custom_tool_call"),
            raw_call("functions.exec", "await tools.exec_command({cmd: 'python3 " + LAUNCHER
                     + "', tty: true});", "custom_tool_call"),
            {"type": "event_msg", "payload": {"type": "item_completed", "item": {
                "type": "CommandExecution", "command": ["/bin/zsh", "-lc", COMMAND]}}},
        ]
        for operation in operations:
            with self.subTest(operation=operation):
                self.assertTrue(_native_codex_control(tool_detail(operation)))
                captured = self.capture(rollout() + turn("local-analysis", "Please summarise this conversation now.", operation))
                self.assertEqual(captured["summary"]["usage"]["turns"], 1)
                self.assertEqual(len(captured["packet"]["messages"]), 2)

    def test_probes_tests_reads_discussions_and_strings_remain_work(self):
        commands = [COMMAND + " --inspect", "python3 " + LAUNCHER + " --help",
                    "cat " + LAUNCHER, "rg fbn_codex_session.py /fictional",
                    "python3 -m unittest tests.session_analysis.test_codex_skill",
                    "python3 -c " + json.dumps("print('python3 " + LAUNCHER + "')"),
                    "echo " + COMMAND, "python3 " + LAUNCHER + "; cat /fictional/readme",
                    "python3 " + LAUNCHER + " --output-directory /fictional --inspect"]
        operations = [raw_call("exec_command", json.dumps({"cmd": command})) for command in commands]
        operations += [
            raw_call("functions.exec", 'text("tools.exec_command({cmd: ' + json.dumps(COMMAND).replace('"', '\\"')
                     + '})");', "custom_tool_call"),
            raw_call("functions.exec", '// await tools.exec_command({cmd: ' + json.dumps(COMMAND) + '});', "custom_tool_call"),
            raw_call("functions.exec", '/* tools.exec_command({cmd: ' + json.dumps(COMMAND) + '}); */', "custom_tool_call"),
            raw_call("functions.exec", 'await tools.exec_command({cmd: ' + json.dumps(COMMAND + " --inspect") + '});', "custom_tool_call"),
            raw_call("functions.exec", 'await tools.exec_command({cmd: launcherCommand});', "custom_tool_call"),
            raw_call("functions.exec", 'await tools.exec_command({cmd: ' + json.dumps(COMMAND) + ', ...options});', "custom_tool_call"),
            raw_call("functions.exec", 'await tools.exec_command({cmd: ' + json.dumps(COMMAND) + ', cmd:"cat /fictional"});', "custom_tool_call"),
            raw_call("functions.exec", 'if (false) await tools.exec_command({cmd:' + json.dumps(COMMAND) + '});', "custom_tool_call"),
            raw_call("functions.exec", 'if (false) { await tools.exec_command({cmd:' + json.dumps(COMMAND) + '}); }', "custom_tool_call"),
            raw_call("functions.exec", 'const example = () => tools.exec_command({cmd:' + json.dumps(COMMAND) + '});', "custom_tool_call"),
            raw_call("functions.exec", 'function example() { return tools.exec_command({cmd:' + json.dumps(COMMAND) + '}); }', "custom_tool_call"),
            raw_call("functions.exec", 'false && await tools.exec_command({cmd:' + json.dumps(COMMAND) + '});', "custom_tool_call"),
            raw_call("functions.exec", 'false ? await tools.exec_command({cmd:' + json.dumps(COMMAND) + '}) : null;', "custom_tool_call"),
            raw_call("functions.exec", 'await Promise.allSettled([tools.exec_command({cmd:' + json.dumps(COMMAND) + '})]);', "custom_tool_call"),
            raw_call("functions.exec", 'await tools.exec_command({cmd: ' + json.dumps(COMMAND) + ', prefix_rule:["python3"]});', "custom_tool_call"),
        ]
        for operation in operations:
            with self.subTest(operation=operation):
                self.assertFalse(_native_codex_control(tool_detail(operation)))
                captured = self.capture(rollout() + turn("implementation-work", "Explain the local analysis helper.", operation))
                self.assertEqual(captured["summary"]["usage"]["turns"], 2)
        discussion = self.capture(rollout() + turn("discussion", "Explain how fbn_codex_session.py works."))
        self.assertEqual(discussion["summary"]["usage"]["turns"], 2)

    def test_repeated_local_runs_and_feedback_are_excluded_but_later_work_remains(self):
        direct = raw_call("exec_command", json.dumps({"cmd": COMMAND}))
        nested = raw_call("functions.exec", 'text(await tools.exec_command({cmd:' + json.dumps(COMMAND) + '}));', "custom_tool_call")
        later = turn("later-work", "Write a second fictional report.")
        final_work = turn("last-work", "Explain the final fictional result.")
        rows = (rollout() + turn("analysis-one", "Please summarise this conversation now.", direct)
                + turn("feedback-one", "Yes, positive, 5") + later
                + turn("analysis-two", "Please summarise this conversation now.", nested)
                + turn("feedback-two", "Skip the feedback") + final_work)
        captured = self.capture(rows)
        self.assertEqual(captured["summary"]["usage"]["turns"], 3)
        text = json.dumps(captured["packet"]["messages"])
        self.assertIn("Write a second fictional report.", text)
        self.assertIn("Explain the final fictional result.", text)
        self.assertNotIn("summarise this conversation", text)
        self.assertNotIn("Yes, positive", text)
        self.assertNotIn("Skip the feedback", text)


if __name__ == "__main__":
    unittest.main()
