"""Native resources execute the bundled canonical runtime outside the checkout."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from scripts.build_skill import HOST_RESOURCES, build
from tests.session_analysis.test_capture import controls
from tests.session_analysis.test_dsh_skill import _capture
from tests.task_analytics.test_pipeline import fixture, evidence_draft, assessment_draft


ROOT = Path(__file__).resolve().parents[2]


class HostBundleTests(unittest.TestCase):
    def test_extracted_codex_local_skill_runs_without_server_or_checkout(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            archive_path = work / "skill.zip"
            build(archive_path=archive_path)
            with zipfile.ZipFile(archive_path) as archive:
                archive.extractall(work)
            bundle = work / "fbn-session-analysis"
            launcher = bundle / "scripts/fbn_codex_session.py"
            identity = "fictional-bundle-local-session"
            home = work / "fictional-codex-home"
            sessions = home / "sessions"
            sessions.mkdir(parents=True)
            data = fixture()
            rows = [{"type": "session_meta", "payload": {
                "id": identity, "model_provider": "openai", "originator": "codex_cli_rs"}}]
            for index in range(3):
                turn = "work-%s" % index
                rows.extend([
                    {"type": "event_msg", "payload": {"type": "task_started", "turn_id": turn}},
                    {"type": "turn_context", "payload": {"turn_id": turn, "model": "gpt-6.1-sol", "effort": "high"}},
                    *[{"type": "response_item", "payload": {
                        "type": "message", "role": message["role"], "content": message["text"],
                        **({"phase": "final"} if message["role"] == "assistant" else {})}}
                      for message in data["conversation"]["messages"][index * 2:index * 2 + 2]],
                    {"type": "event_msg", "payload": {"type": "task_complete", "turn_id": turn}},
                ])
            for index, row in enumerate(rows):
                row["timestamp"] = "2026-11-05T09:00:%02d+08:00" % index
            rows.extend(controls()[:-1])
            transcript = sessions / ("rollout-" + identity + ".jsonl")
            transcript.write_text("".join(json.dumps(row) + "\n" for row in rows))
            env = dict(os.environ, CODEX_HOME=str(home), CODEX_THREAD_ID=identity,
                       CODEX_SESSION_ID=identity, PYTHONDONTWRITEBYTECODE="1")
            env.pop("PYTHONPATH", None)
            inspect = subprocess.run([sys.executable, "-B", str(launcher), "--inspect"],
                                     cwd=work, env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(inspect.returncode, 0, inspect.stderr + inspect.stdout)
            self.assertEqual(json.loads(inspect.stdout), {
                "status": "ready", "work_turns": 3, "evaluator_requests_performed": 0})
            self.assertEqual(inspect.stderr, "")

            first = evidence_draft(data)
            first["narrative"] = {"schema": "fbn-session-narrative-1", "objective": {
                "text": "Prepare a fictional report", "source_refs": ["m1"]},
                "requirements": [], "work": [], "outputs": [], "unresolved_items": []}
            case = work / "fictional-evaluation.json"
            case.write_text(json.dumps({"evidence": first, "assessment": assessment_draft()}))
            driver = work / "local-driver.py"
            driver.write_text(r'''
import json, runpy, sys
from pathlib import Path
bundle, case = map(Path, sys.argv[1:3])
sys.path.insert(0, str(bundle / 'scripts'))
from fbn.session_analysis.transports import memory_codex
drafts = json.loads(case.read_text())
class Fake:
    def __init__(self, profile, **options): self.profile = profile
    def call(self, stage, payload, schema):
        return drafts[stage], {'stage':stage, 'evaluator':self.profile.identity,
                               'reported_model':self.profile.model, 'usage':{'total_tokens':7}}
memory_codex.CodexMemoryExecutor = Fake
sys.argv = [str(bundle / 'scripts/fbn_codex_session.py'), '--output-directory', str(case.parent / 'reports')]
runpy.run_path(sys.argv[0], run_name='__main__')
''')
            answers = {"will_use": True, "happy_with_work": "neutral", "worked_score": 4}
            result = subprocess.run([sys.executable, "-B", str(driver), str(bundle), str(case)],
                                    input=json.dumps(answers) + "\n", cwd=work, env=env,
                                    capture_output=True, text=True, timeout=15)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            events = [json.loads(line) for line in result.stdout.splitlines()]
            question, = [event for event in events if event["event"] == "feedback_required"]
            self.assertEqual(set(question["payload"]["preview"]), {"work_turns", "source_coverage", "work_usage"})
            self.assertEqual(events[-1]["event"], "completed")
            report, = (work / "reports").glob("*.json")
            saved = json.loads(report.read_text())
            self.assertEqual(saved, events[-1]["payload"]["submission"])
            self.assertEqual(saved["human_feedback"], dict(answers, source="user_review"))
            self.assertEqual(saved["timing"]["work_turns"], 3)
            self.assertEqual(saved["provenance"]["evaluator"]["model"], "gpt-6-luna")
            self.assertNotIn(identity, result.stdout)
            self.assertEqual(result.stderr, "")
            self.assertFalse((home / "config.toml").exists())
            self.assertFalse((bundle / "data").exists())
            self.assertFalse(any(bundle.rglob("__pycache__")))

    def test_extracted_native_bridge_uses_bundled_runtime_and_protocol(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            archive_path = work / "skill.zip"
            build(archive_path=archive_path)
            with zipfile.ZipFile(archive_path) as archive:
                archive.extractall(work)
            bundle = work / "fbn-session-analysis"
            manifest = json.loads((bundle / "bundle-manifest.json").read_text())
            for name in HOST_RESOURCES:
                actual = (bundle / name).read_bytes()
                self.assertEqual(actual, (ROOT / name).read_bytes())
                self.assertEqual(hashlib.sha256(actual).hexdigest(), manifest["sha256"][name])

            data = fixture()
            first = evidence_draft(data)
            first["narrative"] = {"schema": "fbn-session-narrative-1",
                                  "objective": {"text": "Prepare a fictional usage report", "source_refs": ["m1"]},
                                  "requirements": [], "work": [], "outputs": [], "unresolved_items": []}
            case = work / "fictional-case.json"
            case.write_text(json.dumps({"source": _capture(data), "evidence": first,
                                        "assessment": assessment_draft()}))
            # This declared test evaluator replaces only external execution.
            # Actual bundled capture, controller, validation, feedback,
            # revalidation and final publication policy run unchanged.
            worker = work / "fictional-evaluator-python"
            worker.write_text(f"#!{sys.executable}\n" + r'''
import json, sys
from pathlib import Path
root = Path(__file__).parent
sys.path.insert(0, str(root / 'fbn-session-analysis' / 'scripts'))
from fbn.session_analysis import dsh_adapter
case = json.loads((root / 'fictional-case.json').read_text())
class Fake:
    def __init__(self, profile, **options): self.profile = profile
    def call(self, stage, payload, schema):
        return case[stage], {'stage':stage, 'evaluator':self.profile.identity,
                             'reported_model':self.profile.model, 'usage':{'total_tokens':7}}
dsh_adapter.OpenCodeGoExecutor = Fake
raise SystemExit(dsh_adapter.main())
''')
            worker.chmod(0o700)
            driver = work / "driver.mjs"
            driver.write_text(r'''
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
const [root, python, casePath] = process.argv.slice(2);
const native = await import(pathToFileURL(join(root,'.dsh/extensions/fbn-session-analysis.ts')));
const fixture = JSON.parse(readFileSync(casePath,'utf8'));
const source = {...fixture.source, adapter_identity:native.ADAPTER_IDENTITY};
let questions = 0, verifications = 0;
const result = await native.runBridge(root, {source,options:{no_save:true}}, async (form) => {
  questions++;
  return {answers:form.map(q=>({id:q.id,selected:['Skip']}))};
}, async () => {verifications++;return source;}, new AbortController().signal, {python});
if(questions!==1 || verifications!==1 || result.status!=='complete') throw Error('bundle flow failed');
console.log(JSON.stringify(result));
''')
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            env.pop("PYTHONPATH", None)
            result = subprocess.run(["node", "--experimental-strip-types", str(driver), str(bundle), str(worker), str(case)],
                                    cwd=work, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
            record = json.loads(result.stdout)
            self.assertIsNone(record["saved_submission"])
            self.assertIsNone(record["submission"]["human_feedback"])
            self.assertEqual(record["submission"]["work_setup"][0]["harness"], "dsh")
            self.assertEqual(record["submission"]["provenance"]["evaluator"]["model"], "deepseek-v4.1-flash")
            self.assertNotIn(_capture(data)["session_id"], result.stdout)
            self.assertFalse((bundle / "data").exists())
            self.assertFalse(any(bundle.rglob("__pycache__")))
            # The packaged Codex server also starts without the checkout.
            # Catalog discovery is intentionally separate from host hook trust.
            messages = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                         "protocolVersion": "2025-11-25", "capabilities": {}}},
                        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}]
            catalog = subprocess.run(["node", "--experimental-strip-types",
                                      str(bundle / ".codex/extensions/fbn-session-analysis.ts"),
                                      "--python", sys.executable],
                                     input="\n".join(map(json.dumps, messages)) + "\n", cwd=bundle / "scripts",
                                     env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(catalog.returncode, 0, catalog.stderr)
            replies = [json.loads(line) for line in catalog.stdout.splitlines()]
            self.assertEqual({tool["name"] for tool in replies[1]["result"]["tools"]},
                             {"summarize_current_session", "bind_current_session"})
            self.assertEqual(catalog.stderr, "")
            opencode = subprocess.run(["node", "--experimental-strip-types",
                                      str(bundle / ".opencode/extensions/fbn-session-analysis.ts"),
                                      "--python", sys.executable],
                                     input="\n".join(map(json.dumps, messages)) + "\n", cwd=work,
                                     env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(opencode.returncode, 0, opencode.stderr)
            replies = [json.loads(line) for line in opencode.stdout.splitlines()]
            self.assertEqual([tool["name"] for tool in replies[1]["result"]["tools"]],
                             ["summarize_current_session"])
            self.assertEqual(opencode.stderr, "")


if __name__ == "__main__":
    unittest.main()
