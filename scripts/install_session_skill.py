#!/usr/bin/env python3
"""Install or inspect one FBN local skill without changing another app.

Glossary: a skill is a folder with SKILL.md; a shortcut is a symbolic link.
The app-specific installation folder is selected by harness and scope.
This local helper never changes model, upload, credentials or host settings.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fbn.session_analysis.skill.scripts import install_antigravity

# The source directory, user-wide link and project-only link are independent
# of the invoking agent's guesses about skill discovery.
ROUTES = {
    "codex": ("fbn/session_analysis/skill", ".agents/skills/fbn-session-analysis",
              ".agents/skills/fbn-session-analysis", "fbn-session-analysis"),
    "opencode": (".opencode/skills/fbn-session-analysis-opencode",
                 ".config/opencode/skills/fbn-session-analysis-opencode",
                 ".opencode/skills/fbn-session-analysis-opencode", "fbn-session-analysis-opencode"),
    "dsh": (".dsh/skills/fbn-session-analysis-dsh", ".dsh/skills/fbn-session-analysis-dsh",
            ".dsh/skills/fbn-session-analysis-dsh", "fbn-session-analysis-dsh"),
}


def _parent_in_scope(base, parent):
    # Permit an alias for the selected root, but no redirects below it.
    # Non-strict resolve can leave a looping symlink unchanged on Python 3.13.
    relative = parent.relative_to(base)
    folder = base
    for part in relative.parts:
        folder = folder / part
        if folder.is_symlink():
            return False
    return parent.resolve() == base.resolve() / relative


def _same_link(link, source):
    return link.is_symlink() and link.resolve() == source.resolve()


def _known_fbn_link(link, relative):
    if not link.is_symlink():
        return False
    # Refuse to repoint a symlink to an unrelated location, even with the
    # override flag. A stale FBN checkout can be replaced after confirmation.
    target = link.resolve()
    return tuple(target.parts[-len(Path(relative).parts):]) == Path(relative).parts


def _status(link, source):
    if _same_link(link, source) or (link == source and (link / "SKILL.md").is_file()):
        return "installed"
    if link.is_symlink():
        return "different_shortcut"
    return "conflict" if link.exists() else "not_installed"


def _antigravity(args):
    """This app needs a rendered skill with absolute launchers, not a shortcut."""
    options = {"workspace": args.project, "global_install": args.scope == "user"}
    info = {"harness": args.harness, "scope": args.scope, "skill": install_antigravity.SKILL_NAME,
            "source": str(Path(install_antigravity.__file__).parent / "fbn_antigravity_session.py")}
    try:
        target = install_antigravity.installation_target(**options)
        info["installation_folder"] = str(target)
        expected = install_antigravity.skill_content()
        if args.action == "install" and not (target.exists() or target.is_symlink()):
            install_antigravity.install(**options)
    except ValueError as error:
        return dict(info, status=str(error))
    if not target.exists() and not target.is_symlink():
        return dict(info, status="not_installed" if args.action != "install" else "installation_failed")
    skill = target / "SKILL.md"
    conflict = "remove_conflict" if args.action == "remove" else "conflict"
    if target.is_symlink() or not target.is_dir() or skill.is_symlink() or not skill.is_file():
        return dict(info, status=conflict, reason="unexpected_skill_path")
    if any(entry != skill for entry in target.iterdir()):
        return dict(info, status=conflict, reason="unexpected_skill_files")
    if skill.stat().st_size != len(expected) or skill.read_bytes() != expected:
        return dict(info, status=conflict, reason="different_checkout_or_edited_skill")
    if args.action == "remove":
        skill.unlink()
        target.rmdir()
        return dict(info, status="removed")
    return dict(info, status="installed")


def run(args):
    if args.harness == "antigravity":
        if args.scope == "user" and args.project:
            return {"status": "unexpected_project", "harness": args.harness}
        if args.scope == "project" and not args.project:
            return {"status": "project_directory_required", "harness": args.harness}
        return _antigravity(args)
    relative, user_path, project_path, skill = ROUTES[args.harness]
    source = ROOT / relative
    if not (source / "SKILL.md").is_file():
        return {"status": "source_missing", "harness": args.harness}
    if args.scope == "project":
        if not args.project or not args.project.is_absolute() or not args.project.is_dir():
            return {"status": "project_directory_required", "harness": args.harness}
        base = args.project.resolve()
        link = base / project_path
    else:
        if args.project:
            return {"status": "unexpected_project", "harness": args.harness}
        base = Path.home()
        link = base / user_path
        if args.harness == "opencode" and os.environ.get("XDG_CONFIG_HOME"):
            base = Path(os.environ["XDG_CONFIG_HOME"]).expanduser().absolute()
            link = base / "opencode/skills/fbn-session-analysis-opencode"
        elif args.harness == "dsh" and "DSH_HOME" in os.environ:
            base = Path(os.environ["DSH_HOME"])
            if not base.is_absolute():
                return {"status": "invalid_dsh_home", "harness": args.harness}
            link = base / "skills" / skill
    if not _parent_in_scope(base, link.parent):
        return {"status": "installation_folder_outside_scope", "harness": args.harness}
    info = {"harness": args.harness, "scope": args.scope, "skill": skill,
            "installation_folder": str(link), "source": str(source),
            "status": _status(link, source)}
    if args.harness == "codex":
        info["shared_discovery"] = "OpenCode may also discover this Codex skill; OpenCode must use its dedicated skill."
    elif args.harness == "opencode":
        # Report only existence of the shared Codex skill; never change it.
        info["shared_codex_skill_present"] = any(
            candidate.exists() or candidate.is_symlink()
            for candidate in (Path.home()/".agents/skills/fbn-session-analysis",
                              base/".agents/skills/fbn-session-analysis")
        )
        info["shared_discovery"] = "Use fbn-session-analysis-opencode only. The Codex shortcut is left unchanged."
    if args.action == "inspect":
        return info
    if args.action == "remove":
        if info["status"] == "not_installed":
            return info
        if not _same_link(link, source):
            return dict(info, status="remove_conflict")
        link.unlink()
        return dict(info, status="removed")
    if info["status"] == "installed":
        return info
    if info["status"] != "not_installed":
        if not args.replace_link or not _known_fbn_link(link, relative):
            return dict(info, status="confirmation_required" if _known_fbn_link(link, relative) else "conflict")
        # Replace only the approved app-specific stale symlink atomically.
        previous = link.readlink()
        temporary = link.with_name(".fbn-install-" + uuid.uuid4().hex)
        try:
            temporary.symlink_to(source, target_is_directory=True)
            if not link.is_symlink() or link.readlink() != previous:
                return dict(info, status="conflict")
            os.replace(temporary, link)
        finally:
            if temporary.is_symlink():
                temporary.unlink()
    else:
        link.parent.mkdir(parents=True, exist_ok=True)
        # symlink_to fails instead of overwriting if destination appeared.
        link.symlink_to(source, target_is_directory=True)
    return dict(info, status=_status(link, source))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("inspect", "install", "remove"))
    parser.add_argument("--harness", choices=sorted([*ROUTES, "antigravity"]), required=True)
    parser.add_argument("--scope", choices=("user", "project"), required=True)
    parser.add_argument("--project", type=Path)
    parser.add_argument("--replace-link", action="store_true",
                        help="Replace a stale FBN shortcut for this app only, after user confirmation.")
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except (OSError, RuntimeError):
        result = {"status": "installation_failed", "harness": args.harness}
    print(json.dumps(result, indent=2))
    return 0 if result["status"] in {"installed", "not_installed", "removed"} else 1


if __name__ == "__main__":
    sys.exit(main())
