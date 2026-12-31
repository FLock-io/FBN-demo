"""Independent entry point; the original application's dispatcher is not used."""
from pathlib import Path
import argparse
import json

from fbn.session_analysis.transports.codex import CodexJudge
from fbn.session_analysis.transports.openai import OpenAIResponsesJudge
from fbn.session_analysis.analysis.pipeline import load_records, prepare_preview, run_batch, validate_saved
from fbn.session_analysis.analysis.report import render


def main(argv=None):
    parser = argparse.ArgumentParser(description="Independent batch analytics for saved session summaries")
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Run two structured model stages and generate reports")
    run.add_argument("--input-dir", type=Path, required=True)
    run.add_argument("--output-dir", type=Path, required=True)
    run.add_argument("--model", required=True, help="An available model ID from the authenticated Codex runtime")
    run.add_argument("--reasoning", choices=["low", "medium", "high"], default="medium")
    run.add_argument("--provider", choices=["codex", "openai-responses"], default="codex")
    run.add_argument("--api-key-env", default="OPENAI_API_KEY")
    run.add_argument("--workers", type=int, default=2)
    run.add_argument("--attempts", type=int, default=2)
    run.add_argument("--timeout", type=int, default=240)
    run.add_argument("--expect-count", type=int)
    run.add_argument("--limit", type=int)
    run.add_argument("--tool-excerpts", type=int, default=0)
    prepare = commands.add_parser("prepare", help="Write local payload previews without any model or network call")
    prepare.add_argument("--input-dir", type=Path, required=True)
    prepare.add_argument("--output-dir", type=Path, required=True)
    prepare.add_argument("--model", required=True)
    prepare.add_argument("--reasoning", choices=["low", "medium", "high"], default="medium")
    prepare.add_argument("--provider", choices=["codex", "openai-responses"], default="codex")
    prepare.add_argument("--expect-count", type=int)
    prepare.add_argument("--tool-excerpts", type=int, default=0)
    for name in ("report", "validate"):
        command = commands.add_parser(name)
        command.add_argument("--output-dir", type=Path, required=True)
        if name == 'report':
            command.add_argument('--as-of', help='Window endpoint as an ISO timestamp with timezone offset; defaults to now')
            command.add_argument('--timezone', default='Asia/Shanghai', help='Timezone used to display rolling window boundaries; on Windows, any other needs the tzdata package')
    args = parser.parse_args(argv)
    if args.command == "prepare":
        preview = prepare_preview(args.input_dir, args.output_dir, args.model, args.expect_count, args.tool_excerpts,
                                  reasoning=args.reasoning, provider=args.provider)
        print(json.dumps({"sessions": len(preview["sessions"]), "network_requests_performed": 0,
                          "baseline_unchanged": preview["baseline_unchanged"],
                          "preview": str(args.output_dir / "outgoing-preview.json")}))
        return 0
    if args.command == "run":
        if min(args.workers, args.attempts, args.timeout) < 1 or args.limit is not None and args.limit < 1 or args.tool_excerpts < 0:
            parser.error("Counts and timeout must be positive; tool excerpts may be zero")
        try:
            judge = (OpenAIResponsesJudge(args.model, args.reasoning, args.timeout, args.api_key_env)
                     if args.provider == "openai-responses" else CodexJudge(args.model, args.reasoning, args.timeout))
        except ValueError as error:
            parser.error(str(error))
        def progress(entry, done, total):
            print(json.dumps({"completed": done, "total": total, "status": entry["status"],
                              "summary_id": entry.get("summary_id"), "reused": entry.get("reused", False),
                              "error": entry.get("error")}), flush=True)
        manifest, indicators = run_batch(args.input_dir, args.output_dir, judge, args.workers, args.attempts,
                                          args.expect_count, args.limit, args.tool_excerpts, progress)
        print(json.dumps({"sessions": indicators["sessions"], "failed": indicators["failures"],
                          "deferred": indicators["deferred"], "baseline_unchanged": manifest["baseline_unchanged"],
                          "report": str(args.output_dir / "report.html")}))
        return int(bool(indicators["failures"] or indicators["deferred"] or not manifest["baseline_unchanged"]))
    if args.command == "report":
        records, manifest = load_records(args.output_dir)
        try:
            indicators = render(args.output_dir, records, manifest, as_of=args.as_of, timezone=args.timezone)
        except ValueError as error:
            parser.error(str(error))
        print(json.dumps({"sessions": indicators['sessions'], 'activity_as_of': indicators['configuration_activity']['as_of']}))
        return 0
    result = validate_saved(args.output_dir)
    print(json.dumps(result))
    return int(bool(result["errors"] or not result["baseline_unchanged"]))
