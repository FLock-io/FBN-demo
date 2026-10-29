"""Stateless hosted demo: fictional fixtures plus the current browser's edits."""
import json
import tempfile
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fbn.dashboard.captured_tasks import Engine, redacted_export
from fbn.dashboard.projection import dashboard_data

TABLES = {"feedback": ("id", "value"), "boundaries": ("session", "value"),
          "links": ("member", "group_id"), "labels": ("event", "intent")}
JSON_TABLES = {"feedback", "boundaries"}
MAX_BODY = 262144


def exchange(request):
    if not isinstance(request, dict):
        raise ValueError("Use a demo request object.")
    uri = urlparse(request.get("path", ""))
    query = {k: v[-1] for k, v in parse_qs(uri.query).items()}
    body = request.get("body") or {}
    if not isinstance(body, dict):
        raise ValueError("Use a feedback object.")
    if query.get("mode", "synthetic") != "synthetic" or body.get("mode", "synthetic") != "synthetic":
        raise ValueError("The hosted demo supports fictional sessions only. Personal capture stays local.")
    state = request.get("state") or {}
    if not isinstance(state, dict) or set(state) - set(TABLES):
        raise ValueError("Unknown demo state.")
    method = request.get("method", "GET").upper()
    # No shared database, source collection, user home access, or lasting server files.
    with tempfile.TemporaryDirectory(prefix="fbn-demo-") as folder:
        engine = Engine(Path(folder), codex_home=Path(folder)/"no-codex", helper="/no-codexbar")
        engine.salt = "fbn-hosted-fictional-fixture-v1"
        with engine.connect() as db:
            for table, (key_column, value_column) in TABLES.items():
                rows = state.get(table, {})
                if not isinstance(rows, dict) or len(rows) > 1000:
                    raise ValueError("Invalid demo state table.")
                for key, value in rows.items():
                    if not isinstance(key, str) or len(key) > 256:
                        raise ValueError("Invalid demo record ID.")
                    expected = dict if table == "feedback" else list if table == "boundaries" else str
                    if not isinstance(value, expected):
                        raise ValueError("Invalid demo record.")
                    db.execute(f"INSERT INTO {table} ({key_column},{value_column}) VALUES (?,?)",
                               (key, json.dumps(value) if table in JSON_TABLES else value))
        opts = {k: query[k] for k in ("start", "end", "project") if k in query}
        if method == "GET":
            if uri.path == "/api/status":
                result = engine.status()
            elif uri.path == "/api/health":
                result = {"ok": True, "hosted_demo": True}
            elif uri.path in {"/api/data", "/api/observatory", "/api/export", "/api/sessions", "/api/summary"}:
                data = engine.dataset(mode="synthetic", **opts)
                result = dashboard_data(data) if uri.path == "/api/observatory" else redacted_export(data) if uri.path == "/api/export" else data["sessions"] if uri.path == "/api/sessions" else data["metrics"] if uri.path == "/api/summary" else data
            else:
                raise ValueError("Unknown demo route.")
        elif method in {"POST", "PUT"}:
            value = {k: v for k, v in body.items() if k != "mode"}
            if uri.path.startswith("/api/tasks/") and uri.path.endswith("/feedback") and method == "PUT":
                result = engine.save_feedback(uri.path.split("/")[3], value, "synthetic")
            elif uri.path == "/api/split":
                engine.split(value.get("session_id"), value.get("turn_id"), "synthetic", value.get("remove", False))
                result = {"ok": True}
            elif uri.path == "/api/link":
                engine.link(value.get("member_id"), value.get("target_id"), "synthetic")
                result = {"ok": True}
            elif uri.path == "/api/label":
                engine.label(value.get("event_id"), value.get("intent"), "synthetic")
                result = {"ok": True}
            elif uri.path == "/api/refresh":
                result = {"refreshing": False, "hosted_demo": True}
            else:
                raise ValueError("Unknown demo write.")
        else:
            raise ValueError("Unsupported demo method.")
        saved = {}
        with engine.connect() as db:
            for table, (key_column, value_column) in TABLES.items():
                saved[table] = {key: json.loads(value) if table in JSON_TABLES else value
                                for key, value in db.execute(f"SELECT {key_column},{value_column} FROM {table}")}
        return {"data": result, "state": saved}


class handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send_json(self, payload, status=200):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.send_json({"ok": True, "hosted_demo": True, "personal_capture": False})

    def do_POST(self):
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):
            return self.send_json({"error": "Use this demo's own origin."}, 403)
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= MAX_BODY:
                return self.send_json({"error": "Demo request is too large or empty."}, 413)
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.send_json({"error": "Use JSON."}, 415)
            self.send_json(exchange(json.loads(self.rfile.read(length))))
        except (ValueError, KeyError, TypeError) as error:
            self.send_json({"error": str(error)}, 400)
        except Exception:
            self.send_json({"error": "The demo could not process this request. Reset demo edits and retry."}, 500)
