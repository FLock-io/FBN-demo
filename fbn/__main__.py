import argparse
import json
import sys
import threading
from pathlib import Path

def main():
    if len(sys.argv) > 1 and sys.argv[1] == "session-analysis":
        from fbn.session_analysis.cli import main as combined_main
        raise SystemExit(combined_main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "upload":
        from fbn.session_analysis.upload_cli import main as upload_main
        raise SystemExit(upload_main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "login":
        from fbn.session_analysis.upload_cli import main as upload_main
        raise SystemExit(upload_main(sys.argv[1:]))
    if len(sys.argv) > 1 and sys.argv[1] == "analytics":
        from fbn.session_analysis.analysis.cli import main as analytics_main
        raise SystemExit(analytics_main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "batch-summary":
        from fbn.session_analysis.summary.batch import main as batch_main
        raise SystemExit(batch_main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] == "task-summary":
        from fbn.session_analysis.summary.cli import main as summary_main
        raise SystemExit(summary_main(sys.argv[2:], default_output=Path(__file__).resolve().parents[1]/"data/local/task-summaries"))
    from fbn.dashboard.captured_tasks import Engine
    from fbn.app.server import make_server
    parser = argparse.ArgumentParser(description="FBN local Codex usage companion")
    parser.add_argument("command", choices=("serve", "import"), nargs="?", default="serve")
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--port", type=int, default=8775)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--local-dir", type=Path, default=Path(__file__).resolve().parents[1]/"data/local")
    parser.add_argument("--codex-home", type=Path)
    parser.add_argument("--helper", type=Path)
    parser.add_argument("--interval", type=int, default=60, help="Local refresh interval in seconds (0 disables automatic refresh)")
    args = parser.parse_args()
    if not 1 <= args.days <= 365 or args.interval < 0 or args.interval and args.interval < 15:
        parser.error("Days must be 1–365; interval must be 0 or at least 15 seconds.")
    engine = Engine(args.local_dir, args.codex_home, args.helper, args.days)
    if args.command == "import":
        engine.refresh()
        data = engine.dataset()
        print(json.dumps({"sessions": len(data["sessions"]), "tokens": data["metrics"]["token_total"],
                          "sources": {k: v["status"] for k,v in data["status"]["sources"].items()}}))
        return
    server = make_server(engine, args.port, args.host)
    stop = threading.Event()

    def refresh_loop():
        engine.refresh()
        while args.interval and not stop.wait(args.interval):
            engine.refresh()

    threading.Thread(target=refresh_loop, daemon=True).start()
    print(f"FBN companion: http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.server_close()


if __name__ == "__main__":
    main()
