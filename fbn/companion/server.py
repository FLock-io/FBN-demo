"""Loopback browser interface and JSON routes for the local companion."""
import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .engine import redacted_export, window
from .dashboard import dashboard_data
from .assets import asset_path
from .batch_review import ReviewService, PAGE


def make_server(engine, port=8775, host="127.0.0.1"):
    if host != "127.0.0.1":
        raise ValueError("The personal dashboard must bind to 127.0.0.1.")

    reviews = ReviewService()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # Requests can contain private local task IDs; keep logs quiet.

        def send(self, data, code=200, mime="application/json", download=False):
            body = json.dumps(data).encode() if mime == "application/json" else data
            self.send_response(code)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            if download:
                self.send_header("Content-Disposition", 'attachment; filename="fbn-summary.json"')
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def allowed_host(self):
            return self.headers.get("Host") in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}

        def query(self):
            uri = urlparse(self.path)
            values = {k: v[-1] for k, v in parse_qs(uri.query).items()}
            opts = {k: values[k] for k in ("mode", "start", "end", "project") if k in values}
            return uri.path, opts

        def do_GET(self):
            if not self.allowed_host():
                return self.send({"error": "Invalid local host."}, 403)
            path, opts = self.query()
            try:
                if path.startswith('/api/batch-review/'):
                    return self.send(reviews.get(self.path.replace('/api/batch-review/', '/api/', 1)))
                if path.startswith('/batch-review/'):
                    name = path[len('/batch-review/'):]
                    if name not in {'panel.html', 'review.js', 'review.css', 'browser.js'}:
                        return self.send({'error': 'Not found'}, 404)
                    target = PAGE.parent / name
                    return self.send(target.read_bytes(), mime=mimetypes.guess_type(target)[0])
                if path == "/api/status":
                    return self.send(engine.status())
                if path == "/api/health":
                    return self.send({"ok": True})
                if path.startswith("/api/"):
                    data = engine.dataset(**opts)
                    if path == "/api/data":
                        return self.send(data)
                    if path == "/api/observatory":
                        return self.send(dashboard_data(data))
                    if path == "/api/sessions":
                        return self.send(data["sessions"])
                    if path == "/api/summary":
                        return self.send(data["metrics"])
                    if path == "/api/export":
                        return self.send(redacted_export(data), download=True)
                    if path.startswith("/api/sessions/"):
                        session = next((s for s in data["sessions"] if s["id"] == path.split("/")[-1]), None)
                        return self.send(session or {"error": "Session not found."}, 200 if session else 404)
                    return self.send({"error": "Route not found."}, 404)
                target = asset_path(path)
                if target is None:
                    return self.send({"error": "Page not found."}, 404)
                return self.send(target.read_bytes(), mime=mimetypes.guess_type(target)[0] or "application/octet-stream")
            except ValueError as e:
                self.send({"error": str(e)}, 400)
            except Exception:
                self.send({"error": "Local read failed. Refresh or restart the companion."}, 500)

        def write_route(self):
            origin = self.headers.get("Origin")
            expected = "http://" + (self.headers.get("Host") or "")
            if not self.allowed_host() or origin and origin != expected or self.headers.get("Sec-Fetch-Site") == "cross-site":
                return self.send({"error": "Use the local dashboard origin."}, 403)
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                return self.send({"error": "Use JSON for local writes."}, 415)
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= 65536:
                    raise ValueError("Invalid request size.")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("Request must be an object.")
                mode = body.pop("mode", "actual")
                if mode not in {"actual", "synthetic"}:
                    raise ValueError("Unknown data mode.")
                path = urlparse(self.path).path
                if path.startswith('/api/batch-review/'):
                    if self.headers.get('X-Review-Token') != reviews.token:
                        return self.send({'error': 'Reload the session review page.'}, 403)
                    return self.send(reviews.post(path.replace('/api/batch-review/', '/api/', 1), body))
                if path == "/api/refresh":
                    window(engine.days, body.get("start"), body.get("end"))
                    if not engine.refreshing:
                        threading.Thread(target=engine.refresh, kwargs={"start": body.get("start"), "end": body.get("end")}, daemon=True).start()
                    return self.send({"refreshing": True}, 202)
                if path.startswith("/api/tasks/") and path.endswith("/feedback"):
                    return self.send(engine.save_feedback(path.split("/")[3], body, mode))
                if path == "/api/split":
                    engine.split(body.get("session_id"), body.get("turn_id"), mode, body.get("remove", False))
                elif path == "/api/link":
                    engine.link(body.get("member_id"), body.get("target_id"), mode)
                elif path == "/api/label":
                    engine.label(body.get("event_id"), body.get("intent"), mode)
                else:
                    return self.send({"error": "Route not found."}, 404)
                return self.send({"ok": True})
            except (ValueError, KeyError, TypeError) as e:
                self.send({"error": str(e)}, 400)
            except Exception:
                self.send({"error": "Local save failed. Your source records were not changed."}, 500)

        do_POST = write_route
        do_PUT = write_route

    return ThreadingHTTPServer((host, port), Handler)
