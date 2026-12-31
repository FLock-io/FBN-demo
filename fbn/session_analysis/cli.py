"""One invocation captures and analyses a session without default detailed writes."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys


def _emit(value):
    print(json.dumps(value, default=str, allow_nan=False), flush=True)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        _emit({"status": "failed", "error_code": "invalid_arguments"})
        raise SystemExit(2)


def main(argv=None):
    parser = _Parser(description=__doc__)
    parser.add_argument("--mode", choices=("batch", "in-session"), default="batch")
    parser.add_argument("--session-file", type=Path, action="append", default=[])
    parser.add_argument("--sessions-dir", type=Path)
    parser.add_argument("--session-list", type=Path, help="JSON array of explicitly selected saved session paths")
    parser.add_argument("--source-harness", choices=("codex", "opencode", "pi", "dsh", "claude-code", "antigravity"), default="codex",
                        help="Format of the selected source. Antigravity, OpenCode and DeepSeek Harness files require batch mode. "
                             "pi session files and Claude Code logs support batch and in-session modes.")
    parser.add_argument("--harness", help="Assert the evaluator selected for the source (codex, antigravity or opencode-go).")
    parser.add_argument("--config", type=Path)
    parser.add_argument("--cutoff-at", help="Explicit current-session cutoff captured before invoking the skill")
    saves = parser.add_mutually_exclusive_group()
    saves.add_argument("--save-submission", type=Path, nargs="?", const=True, metavar="FILE",
                       help="Save restricted JSON (default on); omit FILE to use the dated default folder.")
    saves.add_argument("--no-save-submission", action="store_const", const=False, dest="save_submission",
                       help="Return the restricted preview without saving a submission.")
    parser.add_argument("--submission-root", type=Path, help="Override the default data/local root for automatic submission files.")
    parser.add_argument("--session-name", help="Optional short session label used only in the local JSON filename.")
    parser.add_argument("--save-private-archive", type=Path)
    parser.add_argument("--resume-archive", type=Path)
    parser.add_argument("--feedback-stdin", action="store_true", help="Keep this invocation active while the harness collects the three answers")
    parser.add_argument("--feedback-json", help="Explicit structured answers, or null for an explicit skip")
    parser.add_argument("--attempts", type=int, choices=(1, 2, 3), default=2)
    parser.add_argument("--operation", choices=("run", "prepare", "validate", "report", "feedback"), default="run")
    parser.add_argument("--submission-file", type=Path)
    parser.add_argument("--upload", action="store_true",
                        help="Batch: upload each saved restricted submission to the configured FBN service "
                             "(explicit consent for this run; the saved upload mode is not used in batch mode).")
    args = parser.parse_args(argv)
    try:
        from .config import resolve_profile
        from .output_policy import OutputPolicy, atomic_write_json, default_submission_directory
        from .submission import attach_feedback, validate_submission
        from .input import InputError
        from .upload import after_feedback, after_save
        profile = resolve_profile(args.harness, args.config, source_harness=args.source_harness)
        save_submission = profile.default_save_submission if args.save_submission is None else args.save_submission is not False
        submission_path = args.save_submission if isinstance(args.save_submission, Path) else None
        if args.operation in {"validate", "report", "feedback"}:
            if not args.submission_file:
                raise ValueError("submission_required")
            record = json.loads(args.submission_file.read_bytes())
            validate_submission(record)
            if args.operation == "feedback":
                if args.feedback_json is None:
                    raise ValueError("feedback_required")
                record = attach_feedback(record, json.loads(args.feedback_json))
                upload = None
                if save_submission:
                    saved = atomic_write_json(submission_path or args.submission_file, record, validator=validate_submission)
                    upload = after_feedback(record, path=saved)
                _emit({"status": "complete", "valid": True, "submission": record, "upload": upload})
                return 0
            _emit({"status": "complete", "valid": True, "submission": record})
            return 0
        sources = list(args.session_file)
        if args.sessions_dir:
            if args.source_harness == "dsh":
                sources.extend(sorted(args.sessions_dir.rglob("*.zip")))
            elif args.source_harness == "antigravity":
                sources.extend(sorted(args.sessions_dir.rglob("transcript.jsonl")))
            else:
                sources.extend(sorted(args.sessions_dir.rglob("*.jsonl")))
                sources.extend(sorted(args.sessions_dir.rglob("*.json")))
        if args.session_list:
            selected = json.loads(args.session_list.read_bytes())
            if not isinstance(selected, list) or any(not isinstance(item, str) for item in selected):
                raise ValueError("invalid_session_list")
            sources.extend(Path(item).expanduser() for item in selected)
        sources = list(dict.fromkeys(path.resolve() for path in sources))
        if not sources:
            raise ValueError("source_required")
        if args.source_harness in {"opencode", "dsh", "antigravity"} and (args.mode != "batch" or args.cutoff_at is not None):
            _emit({"status": "failed", "error_code": args.source_harness + "_export_requires_batch"})
            return 1
        if args.mode == "in-session" and (len(sources) != 1 or not args.cutoff_at):
            raise ValueError("explicit_session_and_cutoff_required")
        if args.feedback_stdin and args.feedback_json is not None:
            raise ValueError("ambiguous_feedback")
        if args.upload and (args.mode != "batch" or not save_submission):
            # In-session runs ask through the host; an upload always needs a saved file.
            raise InputError("upload_requires_saved_batch_submission", "failed")
        if args.operation == "prepare":
            # Configuration-only restricted preview; never write outgoing packets.
            _emit({"status": "complete", "operation": "prepare", "selected_count": len(sources),
                   "mode": args.mode, "source_harness": args.source_harness, "harness": profile.harness, "model": profile.model,
                   "reasoning_effort": profile.reasoning_effort, "network_requests_performed": 0,
                   "save_submission": save_submission,
                   "submission_directory": str(default_submission_directory(args.submission_root)) if save_submission and submission_path is None else None,
                   "save_private_archive": bool(args.save_private_archive)})
            return 0
        from .input import SessionInput
        from .workflow import run_session_analysis

        def prompt(preview, questions):
            if args.feedback_json is not None:
                return json.loads(args.feedback_json)
            _emit({"status": "feedback_required", "submission": preview, "questions": questions})
            line = sys.stdin.readline()
            if not line:
                from .workflow import FeedbackPending
                raise FeedbackPending()
            return json.loads(line)

        callback = prompt if args.mode == "in-session" and (args.feedback_stdin or args.feedback_json is not None) else None
        results = []
        upload_stopped = None
        for index, source in enumerate(sources, 1):
            def destination(value, name):
                if value is None or len(sources) == 1:
                    return value
                if value.exists() and not value.is_dir():
                    raise ValueError("batch_destination_requires_directory")
                return value / (name + "-%s.json" % index)
            policy = OutputPolicy(save_submission=save_submission,
                                  submission_path=destination(submission_path, "submission"),
                                  save_private_archive=args.save_private_archive is not None,
                                  private_archive_path=destination(args.save_private_archive, "private-session-archive"),
                                  submission_root=args.submission_root, session_name=args.session_name)
            source_input = SessionInput(session_file=source, mode=args.mode, cutoff_at=args.cutoff_at,
                                        resume_archive=args.resume_archive, source_harness=args.source_harness)
            result = run_session_analysis(source_input, profile, policy, feedback_prompt=callback, attempts=args.attempts)
            if result.status == "complete":
                if upload_stopped is not None:
                    result.upload = {"mode": "unset", "status": "not_attempted", "reason": upload_stopped}
                else:
                    result.upload = after_save(result.as_dict(), interactive=args.mode == "in-session",
                                               explicit=args.upload)
                    if result.upload["status"] in {"unauthorized", "setup_incomplete", "rate_limited"}:
                        upload_stopped = result.upload["status"]
            data = asdict(result)
            results.append(data)
            _emit(data)
        return 0 if all(item["status"] == "complete" for item in results) else 1
    except KeyboardInterrupt:
        _emit({"status": "deferred", "error_code": "cancelled"})
        return 130
    except Exception as error:
        code = getattr(error, "code", None) or getattr(error, "error_code", None)
        allowed = {"profile_unavailable", "unsupported_harness", "invalid_config", "unsupported_codex_runtime",
                   "model_unavailable", "evaluator_source_mismatch", "unsupported_execution_profile",
                   "upload_requires_saved_batch_submission"}
        _emit({"status": "failed", "error_code": code if code in allowed else "invalid_request"})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
