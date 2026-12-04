"""Run the installed DSH native services in an isolated fictional test profile.

Use --live-evaluator only when maintained source is stable. Otherwise the
evaluator boundary is explicitly replaced with a controlled fixture executor.
No active Desktop process or normal host profile is changed.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from uuid import uuid4

from tests.session_analysis.test_dsh_skill import _capture
from tests.task_analytics.test_pipeline import fixture


ROOT = Path(__file__).resolve().parents[2]
CLI = Path("/Applications/DeepSeek Harness.app/Contents/Resources/runtime/cli/bin/dsh")
ANCHOR = "/Applications/DeepSeek Harness.app/Contents/Resources/app.asar/dsh/package.json"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-evaluator", action="store_true")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--cli", type=Path, default=CLI)
    args = parser.parse_args(argv)
    if not 0 < args.timeout <= 3600:
        parser.error("timeout must be between 1 and 3600 seconds")
    if not args.cli.is_file():
        raise SystemExit("Installed DSH CLI not found")
    with tempfile.TemporaryDirectory(prefix="fbn-dsh-native-smoke-") as directory:
        work = Path(directory)
        home, output = work / "home", work / "reports"
        output.mkdir()
        denied_output = work / "read-only-reports"
        denied_output.mkdir(mode=0o500)
        trace = work / "fixture-call-trace.jsonl"
        trace.write_text("")
        data = fixture()
        rows = _capture(data)["snapshot"]["events"]
        for row in rows:
            if row["type"] == "request/header":
                row["data"]["reason"] = "initial"
            if row["type"] == "user/message":
                row["data"]["id"] = "fictional-user-" + uuid4().hex
            if row["type"] == "assistant/message":
                row["data"]["message"]["id"] = "fictional-assistant-" + uuid4().hex
        fixture_path = work / "fictional-seed.json"
        fixture_path.write_text(json.dumps(rows))
        python = sys.executable
        if not args.live_evaluator:
            wrapper = work / "fixture-python"
            wrapper.write_text(f"#!{sys.executable}\nimport sys\nsys.path.insert(0,{str(ROOT)!r})\n"
                               "import os,json\n"
                               f"trace={str(trace)!r}\n"
                               "def record(value):\n"
                               " with open(trace,'a') as stream: stream.write(json.dumps(value)+'\\n')\n"
                               "record({'event':'started','pid':os.getpid()})\n"
                               "from fbn.session_analysis import dsh_adapter\n"
                               "from fbn.session_analysis.config import resolve_profile\n"
                               "from tests.session_analysis.test_workflow import FakeExecutor\n"
                               "from tests.task_analytics.test_pipeline import fixture\n"
                               "class Controlled(FakeExecutor):\n"
                               " def call(self,stage,payload,schema):\n"
                               "  record({'event':'model_call','stage':stage});return super().call(stage,payload,schema)\n"
                               "def controlled(profile,**kwargs):\n"
                               " worker=Controlled(fixture());worker.profile=profile;return worker\n"
                               "dsh_adapter.OpenCodeGoExecutor=controlled\n"
                               "raise SystemExit(dsh_adapter.main())\n")
            wrapper.chmod(0o700)
            python = str(wrapper)
        plugin = ROOT / ".dsh/extensions/fbn-session-analysis.ts"
        driver = ROOT / "tests/session_analysis/fixtures/dsh_native_smoke_driver.mjs"
        patch = [
            {"id": "sdk-jsonrpc-server", "disabled": True},
            {"id": "schedule", "disabled": True},
            {"id": "session-telemetry-otel", "disabled": True},
            {"insert": [
                {"id": "fbn-native-command", "name": str(plugin), "config": {"checkout": str(ROOT), "python": python}},
                {"id": "fbn-native-smoke-driver", "name": str(driver), "config": {
                    "runtimeAnchor": ANCHOR, "fixture": str(fixture_path), "workspace": str(work),
                    "outputDirectory": str(output), "privateMarker": data["conversation"]["messages"][0]["text"],
                    "deniedOutputDirectory": str(denied_output), "fixtureTrace": str(trace),
                    "cases": ["save"] if args.live_evaluator else ["permission", "answered", "skip", "dismiss", "save", "concurrent", "cancel", "shutdown"],
                }},
            ]},
        ]
        patch_path = work / "native-test.patch.yml"
        patch_path.write_text(json.dumps(patch))
        env = os.environ.copy()
        env["DSH_HOME"] = str(home)
        process = subprocess.Popen([str(args.cli), "--profile", "fbn-native-smoke", "--from-default-profile", "sdk",
                                    "--patch", str(patch_path)], cwd=str(work), env=env,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        captured = {"stdout": bytearray(), "stderr": bytearray()}

        def drain(stream, key):
            while True:
                chunk = stream.read(65536)
                if not chunk:
                    break
                captured[key].extend(chunk)
                if len(captured[key]) > 1024 * 1024:
                    process.kill()
                    break

        readers = [threading.Thread(target=drain, args=(process.stdout, "stdout"), daemon=True),
                   threading.Thread(target=drain, args=(process.stderr, "stderr"), daemon=True)]
        for reader in readers:
            reader.start()
        try:
            try:
                exit_code = process.wait(timeout=args.timeout)
            except subprocess.TimeoutExpired:
                exit_code = None
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=10)
            process.stdin.close()
            for reader in readers:
                reader.join(timeout=10)
        for line in captured["stdout"].splitlines():
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict) and "native_smoke" in record:
                print(json.dumps(dict(record, evaluator="live" if args.live_evaluator else "fixture")))
                return 0 if exit_code == 0 and record["native_smoke"] == "passed" else 1
        print(json.dumps({"native_smoke": "startup_failed" if exit_code is not None else "timed_out",
                          "exit_code": exit_code, "stderr_bytes": len(captured["stderr"])}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
