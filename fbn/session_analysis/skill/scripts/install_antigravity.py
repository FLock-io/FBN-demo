#!/usr/bin/env python3
"""Install the Antigravity skill alias from a checkout or portable bundle."""
import argparse
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile

SKILL_NAME = "fbn-session-analysis-antigravity"


def skill_content(scripts=None):
    """Render the same checkout-specific instructions for installation and inspection."""
    scripts = Path(scripts or Path(__file__).resolve().parent).resolve()
    portable = scripts.parent / "references/antigravity.md"
    source = scripts.parents[3] / "integrations/antigravity/skills" / SKILL_NAME / "SKILL.md"
    template = portable if (scripts / "fbn").is_dir() else source
    launcher = scripts / "fbn_antigravity_session.py"
    upload = scripts / "fbn_upload.py"
    if not all(path.is_file() and not path.is_symlink() for path in (template, launcher, upload)):
        raise ValueError("installation_resources_missing")
    content = template.read_text(encoding="utf-8")
    for token, path in (("{{FBN_LAUNCHER}}", launcher), ("{{FBN_UPLOAD}}", upload)):
        if token not in content:
            raise ValueError("installation_template_invalid")
        content = content.replace(token, shlex.quote(str(path)))
    return content.encode("utf-8")


def installation_target(workspace=None, global_install=False):
    if (workspace is None) == (not global_install):
        raise ValueError("installation_scope_required")
    if workspace is not None:
        root = Path(workspace)
        if not root.is_absolute() or not root.is_dir():
            raise ValueError("workspace_directory_required")
        parent = root / ".agents/skills"
    else:
        root = Path.home()
        parent = root / ".gemini/config/skills"
    if parent.resolve() != root.resolve() / parent.relative_to(root):
        raise ValueError("installation_folder_outside_scope")
    return parent / SKILL_NAME


def install(workspace=None, global_install=False, scripts=None):
    """Create a new alias without replacing any existing installation."""
    target = installation_target(workspace, global_install)
    content = skill_content(scripts)
    target.parent.mkdir(parents=True, exist_ok=True)
    # Finish writing before the skill becomes discoverable. A hard link publishes
    # the complete file without overwriting a destination created concurrently.
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".fbn-stage-") as folder:
        staged = Path(folder) / "instructions"
        staged.write_bytes(content)
        try:
            target.mkdir()
        except FileExistsError:
            raise ValueError("skill_already_exists") from None
        try:
            os.link(staged, target / "SKILL.md")
        except OSError:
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
    except (OSError, RuntimeError):
        print(json.dumps({"status": "error", "code": "installation_io_error"}))
        return 1
    print(json.dumps({"status": "installed", "skill_directory": str(target)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
