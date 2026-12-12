#!/usr/bin/env python3
"""Install the Antigravity skill alias from a checkout or portable bundle."""
import argparse
import json
from pathlib import Path
import shlex
import sys

SKILL_NAME = "fbn-session-analysis-antigravity"


def install(workspace=None, global_install=False, scripts=None):
    """Create a new alias without replacing any existing installation."""
    if (workspace is None) == (not global_install):
        raise ValueError("installation_scope_required")
    scripts = Path(scripts or Path(__file__).resolve().parent).resolve()
    portable = scripts.parent / "references/antigravity.md"
    source = scripts.parents[3] / "integrations/antigravity/skills" / SKILL_NAME / "SKILL.md"
    template = portable if (scripts / "fbn").is_dir() else source
    launcher = scripts / "fbn_antigravity_session.py"
    upload = scripts / "fbn_upload.py"
    if not all(path.is_file() for path in (template, launcher, upload)):
        raise ValueError("installation_resources_missing")
    content = template.read_text(encoding="utf-8")
    for token, path in (("{{FBN_LAUNCHER}}", launcher), ("{{FBN_UPLOAD}}", upload)):
        if token not in content:
            raise ValueError("installation_template_invalid")
        content = content.replace(token, shlex.quote(str(path)))
    if workspace is not None:
        root = Path(workspace)
        if not root.is_absolute() or not root.is_dir():
            raise ValueError("workspace_directory_required")
        parent = root / ".agents/skills"
    else:
        parent = Path.home() / ".gemini/config/skills"
    target = parent / SKILL_NAME
    parent.mkdir(parents=True, exist_ok=True)
    try:
        target.mkdir()
    except FileExistsError:
        raise ValueError("skill_already_exists") from None
    try:
        with (target / "SKILL.md").open("x", encoding="utf-8") as handle:
            handle.write(content)
    except BaseException:
        # Only remove the newly owned directory when it is still empty.
        try:
            target.rmdir()
        except OSError:
            pass
        raise
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--workspace", type=Path, help="Existing absolute workspace directory")
    scope.add_argument("--global", dest="global_install", action="store_true",
                       help="Install for all Antigravity workspaces")
    args = parser.parse_args(argv)
    try:
        target = install(args.workspace, args.global_install)
    except ValueError as error:
        print(json.dumps({"status": "error", "code": str(error)}))
        return 1
    except OSError:
        print(json.dumps({"status": "error", "code": "installation_io_error"}))
        return 1
    print(json.dumps({"status": "installed", "skill_directory": str(target)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
