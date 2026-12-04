"""Conservative identification of earlier model-orchestrated FBN control turns."""
import json
from pathlib import PurePosixPath
import re
import shlex


_DIRECT_SKILL = re.compile(
    r"^(?:(?:please|can you|could you)\s+)?(?:(?:use|run|invoke|call)\s+(?:the\s+)?)?"
    r"[@$]?fbn[-_. ]session[-_. ]analysis(?:[-_. ]dsh)?(?:\s+skill)?(?:\s|[.!?]|$)", re.I)
_SUMMARY_REQUEST = re.compile(
    r"(?:please\s+)?(?:summari[sz]e|analy[sz]e)\s+(?:this|the current)\s+"
    r"(?:chat|conversation|session)(?:\s+(?:with|using)\s+FBN)?[.!?]?", re.I)


def _invokes_helper(command):
    """Match an executed Python module command, not echoes or quoted examples."""
    if not isinstance(command, str) or len(command) > 65536:
        return False
    try:
        parser = shlex.shlex(command, posix=True, punctuation_chars=";&|")
        parser.whitespace_split = True
        parser.commenters = "#"
        tokens = list(parser)
    except ValueError:
        return False
    segments, current = [], []
    for token in tokens:
        if token and all(char in ";&|" for char in token):
            segments.append(current)
            current = []
        else:
            current.append(token)
    segments.append(current)
    for segment in segments:
        while segment and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", segment[0], re.S):
            segment = segment[1:]
        if segment and segment[0] == "env":
            segment = segment[1:]
            while segment and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", segment[0], re.S):
                segment = segment[1:]
        if not segment or not re.fullmatch(r"python(?:3(?:\.[0-9]+)?)?", PurePosixPath(segment[0]).name):
            continue
        index = 1
        while index < len(segment) and re.fullmatch(r"-[BuIEsS]+", segment[index]):
            index += 1
        if (segment[index:index + 2] == ["-m", "fbn.session_analysis.dsh_skill"]
                and index + 2 < len(segment) and segment[index + 2] in {"inspect", "run"}):
            return True
    return False


def is_fbn_control_turn(events):
    """Require both an explicit summary request and an actual helper execution.

    Ordinary work discussing or testing the helper remains eligible. Native FBN
    commands and their question events occur outside turns and need no rewrite.
    """
    requested = executed = False
    for event in events:
        data = event.get("data", {})
        if not isinstance(data, dict):
            continue
        origin = data.get("source")
        if (event.get("type") == "user/message" and isinstance(origin, dict)
                and origin.get("kind") == "user" and isinstance(data.get("content"), list)):
            text = "\n".join(block.get("text", "") for block in data.get("content", [])
                             if isinstance(block, dict) and block.get("type") == "text"
                             and isinstance(block.get("text"), str)).strip()
            requested |= bool(_DIRECT_SKILL.match(text) or _SUMMARY_REQUEST.fullmatch(text))
        if event.get("type") == "tool/call" and str(data.get("name", "")).lower() in {"bash", "shell"}:
            try:
                arguments = json.loads(data.get("arguments", ""))
            except (ValueError, TypeError):
                continue
            if isinstance(arguments, dict):
                executed |= _invokes_helper(arguments.get("command"))
    return requested and executed
