#!/usr/bin/env python3
"""Verify app-specific local installation using disposable fictional profiles.

Glossary: discovery means the installed app lists the expected skill. An inspect
run binds a fictional source and performs zero model requests. These are not
live provider/receipt tests. OpenCode's real runtime is covered separately by
scripts/smoke_opencode.py --fixture-evaluator; DSH native extension lifecycle
by tests.session_analysis.dsh_runtime_smoke.
"""
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.session_analysis.test_capture import controls, rollout
from tests.session_analysis.test_dsh_skill import _capture, _ID, _index, _row, _user
from tests.task_analytics.test_pipeline import fixture


def command(args, env, cwd=ROOT):
    result = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise RuntimeError("local_command_failed:" + str(result.returncode) + ":" + result.stdout[:250])
    return json.loads(result.stdout)


def codex_discovery(executable, project, env, expected):
    """Read the skill catalog of a real, unauthenticated isolated Codex app-server."""
    child = subprocess.Popen([executable, "app-server", "--listen", "stdio://"],
                             cwd=project, env=env, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    inbox = queue.Queue()

    def drain():
        for line in child.stdout:
            try:
                inbox.put(json.loads(line))
            except ValueError:
                pass
        inbox.put(None)

    threading.Thread(target=drain, daemon=True).start()

    def send(message):
        child.stdin.write(json.dumps(message) + "\n")
        child.stdin.flush()

    def request(number, method, params):
        send({"id": number, "method": method, "params": params})
        while True:
            message = inbox.get(timeout=20)
            if message is None:
                raise RuntimeError("codex_discovery_disconnected")
            if message.get("id") == number:
                if "result" not in message:
                    raise RuntimeError("codex_discovery_failed")
                return message["result"]

    try:
        request(1, "initialize", {"clientInfo": {"name": "fbn-install-fixture", "version": "1.0.0"}})
        send({"method": "initialized", "params": {}})
        results = request(2, "skills/list", {"cwds": [str(project)], "forceReload": True})
        visible = [skill for group in results["data"] for skill in group.get("skills", [])
                   if skill.get("enabled") and Path(skill.get("path", "")).resolve() == expected.resolve()]
        if len(visible) != 1:
            raise RuntimeError("codex_skill_not_discovered_once")
        return visible[0]["name"]
    finally:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)


def main():
    executable = shutil.which("codex")
    if not executable:
        raise RuntimeError("codex_cli_not_installed")
    with tempfile.TemporaryDirectory(prefix="fbn-install-fixture-") as folder:
        base = Path(folder).resolve()
        home, codex_home, project, config = (base / name for name in ("home", "codex", "project", "config"))
        for path in (home, codex_home, project, config):
            path.mkdir()
        (config / "upload.json").write_text(json.dumps({"version": 1, "mode": "never", "base_url": None}))
        env = {k: v for k, v in os.environ.items() if k in {"PATH", "LANG", "TMPDIR", "USER", "SHELL"}}
        env.update(HOME=str(home), CODEX_HOME=str(codex_home), FBN_CONFIG_DIR=str(config),
                   FBN_BASE_URL="http://127.0.0.1:9", XDG_CONFIG_HOME=str(home / ".config"))
        installer = [sys.executable, str(ROOT / "scripts/install_session_skill.py")]
        installed = {harness: command(installer + ["install", "--harness", harness, "--scope", "user"], env)
                     for harness in ("codex", "opencode", "dsh")}
        assert all(info["status"] == "installed" for info in installed.values())
        codex_skill = Path(installed["codex"]["installation_folder"]).resolve()
        name = codex_discovery(executable, project, env, codex_skill / "SKILL.md")
        # Synthetic session binding through the actual installed launcher.
        sid = "fictional-memory-session"
        path = codex_home / "sessions" / ("rollout-" + sid + ".jsonl")
        path.parent.mkdir(exist_ok=True)
        path.write_text("".join(json.dumps(row) + "\n" for row in rollout() + controls()[:-1]))
        codex_env = dict(env, CODEX_THREAD_ID=sid)
        codex_inspect = command([sys.executable, "-B", str(codex_skill / "scripts/fbn_codex_session.py"), "--inspect"],
                                codex_env, project)
        assert codex_inspect["status"] == "ready" and codex_inspect["evaluator_requests_performed"] == 0
        dsh_root = Path(installed["dsh"]["installation_folder"]).resolve().parents[2]
        dsh_home = home / ".dsh"
        source_dir = dsh_home / "sessions" / "fictional-project" / _ID
        source_dir.mkdir(parents=True)
        rows = _capture(fixture())["snapshot"]["events"]
        rows = _index(rows + [_row("turn/start", {"turn": 4}), _user("Run the installation fixture.")])
        header = {"type": "session", "id": _ID, "version": 4}
        (source_dir / "session.v4.jsonl").write_text("".join(json.dumps(row) + "\n" for row in [header, *rows]))
        dsh_env = dict(env, DSH_HOME=str(dsh_home), DSH_SHELL="1", DSH_SESSION_ID=_ID)
        dsh_inspect = command([sys.executable, "-B", "-m", "fbn.session_analysis.dsh_skill", "inspect", "--preview"],
                              dsh_env, dsh_root)
        assert dsh_inspect["status"] == "ready" and len(dsh_inspect["questions"]) == 3
        # Cross-app uninstall must leave Codex and DSH links untouched.
        command(installer + ["remove", "--harness", "opencode", "--scope", "user"], env)
        assert Path(installed["codex"]["installation_folder"]).is_symlink()
        assert Path(installed["dsh"]["installation_folder"]).is_symlink()
        assert codex_discovery(executable, project, env, codex_skill / "SKILL.md") == name
        print(json.dumps({"status": "passed", "codex": {"native_discovered_name": name, "inspect": codex_inspect["status"],
              "evaluator_requests": 0, "still_discovered_after_opencode_uninstall": True},
              "opencode": {"dedicated_route_installed": True, "removal_kept_other_apps": True},
              "dsh": {"compatibility_link_installed": True, "fixture_inspect": "ready", "evaluator_requests": 0},
              "personal_configuration_changed": False, "live_upload": False}))


if __name__ == "__main__":
    main()
