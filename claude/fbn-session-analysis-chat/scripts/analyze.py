#!/usr/bin/env python3
"""Validate an in-context assessment; publish only the restricted FBN record."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
from uuid import UUID, uuid4

# Bundles keep canonical modules beside this script; source uses the checkout.
CHECKOUT = Path(__file__).resolve().parents[3]
if not (Path(__file__).resolve().parent / "fbn").is_dir() and (CHECKOUT / "fbn").is_dir():
    sys.path.insert(0, str(CHECKOUT))

from fbn.session_analysis.analysis.contracts import ASSESSMENT_SCHEMA, ContractError, unknown_claim, validate
from fbn.session_analysis.analysis.reduce import reduce_assessment, validate_extraction
from fbn.session_analysis.analysis.storage import fingerprint
from fbn.session_analysis import upload_cli
from fbn.session_analysis.input import InputError, capture_claude_code_session, normalize_memory
from fbn.session_analysis.narrative import SUMMARY_EVIDENCE_SCHEMA, validate_narrative
from fbn.session_analysis.output_policy import OutputPolicy, OutputPolicyError, save_submission_record
from fbn.session_analysis.submission import SubmissionError, attach_feedback, build_submission, validate_submission
from fbn.session_analysis.upload import after_save, apply_decision
from fbn.session_analysis.workflow import QUESTIONS
from fbn.shared.portable import use_utf8_streams

SURFACES = ("claude-chat", "claude-cowork", "claude-code")
MAX_INPUT_BYTES = 2 * 1024 * 1024
# Claude Code keeps about 30,000 characters of one command's output.
PAGE_CHARS = 24000
SHOWN_CHARS = {"user": 4000, "assistant": 1200}
CONNECT_QUESTION = {
    "field": "connect",
    "question": "Connect your FBN account to upload this summary?",
    "detail": ("This computer isn't connected to an FBN account, or its key no longer works. The FBN site opens in "
               "your browser, where you sign in and approve. The report is saved either way."),
    "answers": [{"value": "login", "label": "Connect in the browser"},
                {"value": "later", "label": "Not now"}],
}


class ChatInputError(ValueError):
    """Only fixed error codes may reach the conversation."""


def _fields(value, fields, code):
    if type(value) is not dict or set(value) != set(fields):
        raise ChatInputError(code)


def visible_context(payload):
    """Normalize supplied visible dialogue, without claiming a native export."""
    _fields(payload, ("surface", "messages", "narrative_evidence", "assessment"), "invalid_envelope")
    surface, rows = payload["surface"], payload["messages"]
    if surface not in SURFACES or type(rows) is not list or not 2 <= len(rows) <= 4000:
        raise ChatInputError("visible_conversation_required")
    messages = []
    for index, row in enumerate(rows, 1):
        _fields(row, ("role", "text"), "invalid_visible_message")
        if row["role"] not in ("user", "assistant") or type(row["text"]) is not str or not row["text"].strip():
            raise ChatInputError("invalid_visible_message")
        messages.append({"ref": "m%d" % index, "message_key": "visible-%d" % index,
                         "role": row["role"], "text": row["text"], "timestamp": None,
                         "kind": "visible_dialogue", "origin": row["role"] + "_message", "attachments": []})
    if messages[0]["role"] != "user" or not any(row["role"] == "assistant" for row in messages):
        raise ChatInputError("no_prior_assistant_work")
    summary = {
        "schema": "fbn-session-summary-1", "summary_id": "visible-" + uuid4().hex, "revision": 1,
        "scope": {"type": "session", "task_segmentation": "not_performed"},
        # Final means this supplied snapshot is frozen, not that the native session ended.
        "capture": {"state": "final", "source": "model_visible_context", "source_pending_line": False},
        "session": {"final_status": None, "interval_complete": None, "started_at": None,
                    "ended_at": None, "elapsed_minutes": None},
        "conversation": {"mode": "detailed", "messages": messages, "tool_events": [],
                         "coverage": {"status": "partial"}, "classification_method": "model-visible-context"},
        "configuration": {"harness": {"name": surface, "provider": "anthropic"},
                          "model": "unknown", "reasoning_effort": "unknown", "permission": []},
        "usage": {"resources": {}, "resource_coverage": {"status": "partial"},
                  "turns": None, "user_followups": None, "tool_calls": None},
    }
    normalized = normalize_memory(summary, fingerprint(payload["messages"]))
    normalized["data_origin"] = "model_visible_context"
    normalized["packet"]["tool_coverage"] = {"total_events": None, "selected_events": 0, "omitted_events": None}
    normalized["packet_sha256"] = fingerprint(normalized["packet"])
    return normalized


def _page(messages, start):
    """Show as many messages as one command's output holds; long texts are shortened."""
    rows, size = [], 0
    for message in messages[start:]:
        text, limit = message["text"], SHOWN_CHARS[message["role"]]
        row = {"ref": message["ref"], "role": message["role"], "text": text[:limit]}
        if len(text) > limit:
            row["omitted_characters"] = len(text) - limit
        size += len(json.dumps(row, ensure_ascii=False))
        if rows and size > PAGE_CHARS:
            break
        rows.append(row)
    return rows


def session(freeze=None, after=None, message=None):
    """Show the running Claude Code session's own dialogue, frozen before this request."""
    try:
        normalized = capture_claude_code_session(frozen_before=freeze)
    except InputError as error:
        if error.code == "credential_shaped_content":
            raise
        # The log format can change in any release; the visible conversation still works.
        return {"status": "unavailable", "error_code": error.code, "fallback": "model_visible_context"}
    messages = normalized["packet"]["messages"]
    refs = [row["ref"] for row in messages]
    chosen = message or after
    if chosen is not None and chosen not in refs:
        raise ChatInputError("unknown_message_reference")
    result = {"status": "ready", "source_mode": "claude_code_log",
              "session_freeze": normalized["summary"]["capture"]["frozen_before"],
              "work_setup": normalized["summary"]["configuration"]["configurations"], "message_count": len(messages)}
    if message is not None:
        text = messages[refs.index(message)]["text"]
        row = {"ref": message, "text": text[:PAGE_CHARS]}
        if len(text) > PAGE_CHARS:
            row["omitted_characters"] = len(text) - PAGE_CHARS
        return dict(result, messages=[row], next_after=None)
    start = 0 if after is None else refs.index(after) + 1
    rows = _page(messages, start)
    return dict(result, messages=rows, next_after=rows[-1]["ref"] if start + len(rows) < len(messages) else None)


def frozen_session(payload):
    """Read the same frozen messages again; nothing from the log passes through the draft."""
    _fields(payload, ("surface", "session_freeze", "narrative_evidence", "assessment"), "invalid_envelope")
    if payload["surface"] != "claude-code" or type(payload["session_freeze"]) is not str:
        raise ChatInputError("invalid_envelope")
    return capture_claude_code_session(frozen_before=payload["session_freeze"])


def _source_mode(record):
    # Only a log records work turns; visible context leaves them unknown.
    return "model_visible_context" if record["timing"]["work_turns"] is None else "claude_code_log"


def preview(payload):
    from_log = type(payload) is dict and "session_freeze" in payload
    normalized = frozen_session(payload) if from_log else visible_context(payload)
    first = payload["narrative_evidence"]
    validate(first, SUMMARY_EVIDENCE_SCHEMA)
    validate_narrative(first["narrative"], normalized)
    extracted = validate_extraction(normalized, {key: value for key, value in first.items() if key != "narrative"})
    analysis = reduce_assessment(normalized, extracted, payload["assessment"], [])
    if not from_log:
        analysis["quality"]["attachment_references"] = None
    profile = {"harness": payload["surface"], "model": "unknown", "reasoning_effort": "unknown"}
    submission = build_submission(normalized["summary"], analysis, profile, [])
    # The two reasoning stages are not independently metered provider requests.
    submission["provenance"]["model_requests"] = None
    validate_submission(submission)
    return {"status": "feedback_pending", "source_mode": _source_mode(submission),
            "submission": submission, "questions": deepcopy(list(QUESTIONS)), "saved_submission": None}


def finalize(payload, output_directory=None, no_save=False):
    _fields(payload, ("submission", "feedback"), "invalid_feedback_envelope")
    if type(no_save) is not bool or (no_save and output_directory is not None):
        raise ChatInputError("conflicting_save_options")
    record = validate_submission(payload["submission"])
    evaluator = record["provenance"]["evaluator"]
    if evaluator["harness"] not in SURFACES or record["scope"]["source_coverage"] != "partial":
        raise ChatInputError("visible_context_preview_required")
    # Missing feedback is pending. Only an explicit object can encode answers/skips.
    _fields(payload["feedback"], ("will_use", "happy_with_work", "worked_score"), "feedback_pending")
    record = attach_feedback(record, payload["feedback"])
    if no_save:
        return {"status": "complete", "source_mode": _source_mode(record),
                "submission": record, "saved_submission": None, "upload": _upload(evaluator, None, record)}
    if output_directory is None:
        if evaluator["harness"] == "claude-cowork":
            raise ChatInputError("cowork_output_directory_required")
        # Claude chat offers downloads from /mnt/data. Claude Code runs locally and
        # uses the canonical dated data/local folder of this checkout or bundle.
        root = Path("/mnt/data") if evaluator["harness"] == "claude-chat" else None
        policy = OutputPolicy(submission_root=root, session_name="session")
    else:
        directory = Path(output_directory)
        if not directory.is_absolute() or "\x00" in str(directory):
            raise ChatInputError("absolute_output_directory_required")
        suffix = UUID(record["record_id"]).hex[:12]
        policy = OutputPolicy(submission_path=directory / ("session-" + suffix + ".json"))
    saved = save_submission_record(record, policy)
    return {"status": "complete", "source_mode": _source_mode(record),
            "submission": record, "saved_submission": str(saved), "upload": _upload(evaluator, saved, record)}


def _upload(evaluator, saved, record):
    """Uploads run only in Claude Code, where the person has a terminal for setup.

    Claude chat and Cowork have no terminal for entering the key and may not
    reach the service, so they never upload.
    """
    if evaluator["harness"] != "claude-code":
        return {"mode": "unset", "status": "unsupported_surface"}
    block = after_save({"status": "complete", "submission": record,
                        "saved_submission": str(saved) if saved else None}, interactive=True)
    return _offer_login(block, saved)


def _offer_login(block, path):
    """Make a missing or rejected key a question to ask, like the other upload decisions.

    In auto mode no earlier question names the file, so the block carries it for the retry.
    """
    if block["status"] not in {"setup_incomplete", "unauthorized"}:
        return block
    block = {key: value for key, value in block.items() if key != "hint"}
    return dict(block, question=deepcopy(CONNECT_QUESTION), file=str(path))


def example_envelope():
    """Public fictional syntax example; never a substitute for missing evidence."""
    return {
        "surface": "claude-chat",
        "messages": [{"role": "user", "text": "Write a short greeting."},
                     {"role": "assistant", "text": "Hello and welcome!"}],
        "narrative_evidence": {
            "narrative": {"schema": "fbn-session-narrative-1",
                          "objective": {"text": "Write a greeting.", "source_refs": ["m1"]},
                          "requirements": [], "work": [],
                          "outputs": [{"text": "A greeting was delivered.", "source_refs": ["m2"]}],
                          "unresolved_items": []},
            "evidence": [{"id": "q1", "source_ref": "m1", "quote": "Write a short greeting.",
                          "occurrence": 0, "speaker_context": "own_user_statement"}],
            "events": [], "inspected_user_refs": ["m1"], "unresolved_user_refs": []},
        "assessment": {
            "classification": {"objective": "Write a greeting.", "primary_category": "writing",
                               "secondary_categories": [], "task_type": "greeting", "difficulty": "routine",
                               "multiple_objectives": False, "evidence_ids": ["q1"],
                               "rationale": "One short writing request."},
            "assessment": {key: unknown_claim("no_feedback") for key in ("acceptance", "satisfaction", "task_success")},
            "additional_evidence": [], "event_updates": [], "latest_substantive_output_refs": ["m2"],
            "inspected_message_refs": ["m1", "m2"]},
    }


def _unique_object(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ChatInputError("duplicate_json_field")
        value[key] = item
    return value


def _invalid_constant(_value):
    raise ChatInputError("invalid_json_number")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("contracts", help="Print public schemas and a fictional syntax example.")
    log = commands.add_parser("session", help="Claude Code only: show this session's frozen dialogue from its own log.")
    log.add_argument("--freeze", help="The session_freeze value of the first page.")
    position = log.add_mutually_exclusive_group()
    position.add_argument("--after", metavar="REF", help="Continue after this message.")
    position.add_argument("--message", metavar="REF", help="Show one message in full.")
    commands.add_parser("preview", help="Validate stdin drafts in memory; return restricted preview and questions.")
    finish = commands.add_parser("finalize", help="Attach explicit feedback to the restricted stdin preview.")
    save = finish.add_mutually_exclusive_group()
    save.add_argument("--output-directory")
    save.add_argument("--no-save", action="store_true")
    account = commands.add_parser("account", add_help=False,
                                  help="Claude Code only: login, or upload settings and saved reports (status, mode, pending, send, retry).")
    account.add_argument("arguments", nargs=argparse.REMAINDER)
    decide = commands.add_parser("upload", help="Claude Code only: apply one explicit answer to the upload question.")
    decide.add_argument("--file", required=True)
    decide.add_argument("--field", choices=("share", "upload_mode"), required=True)
    decide.add_argument("--value", required=True)
    decide.add_argument("--fingerprint", required=True)
    args = parser.parse_args(argv)
    use_utf8_streams()
    try:
        if args.command == "account":
            return upload_cli.main(args.arguments)
        if args.command == "upload":
            block = apply_decision(Path(args.file), args.field, args.value, fingerprint=args.fingerprint)
            result = _offer_login(block, args.file)
            print(json.dumps(result, ensure_ascii=False, allow_nan=False))
            return 1 if result["status"] in {"submission_changed", "upload_mode_changed", "invalid_local", "invalid_decision"} else 0
        if args.command == "contracts":
            result = {"narrative_evidence": SUMMARY_EVIDENCE_SCHEMA, "assessment": ASSESSMENT_SCHEMA,
                      "example_envelope": example_envelope()}
        elif args.command == "session":
            result = session(args.freeze, args.after, args.message)
        else:
            raw = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
            if len(raw) > MAX_INPUT_BYTES:
                raise ChatInputError("input_too_large")
            payload = json.loads(raw, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
            result = preview(payload) if args.command == "preview" else finalize(payload, args.output_directory, args.no_save)
        print(json.dumps(result, ensure_ascii=False, allow_nan=False))
        return 0
    except (ChatInputError, InputError, SubmissionError, OutputPolicyError) as error:
        code = str(error)
    except ContractError:
        code = "invalid_assessment_contract"
    except (ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        code = "invalid_input"
    except OSError:
        code = "output_unavailable"
    except Exception:
        code = "analysis_failed"
    print(json.dumps({"status": "deferred" if code == "feedback_pending" else "failed", "error_code": code}))
    return 1


if __name__ == "__main__":
    sys.exit(main())
