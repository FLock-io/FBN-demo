"""Loopback browser interface and JSON routes for the local companion."""
import json
import mimetypes
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from fbn.dashboard.captured_tasks import redacted_export, window
from fbn.dashboard.projection import dashboard_data
from fbn.dashboard.submissions import dashboard_submissions
from fbn.app.assets import asset_path
from fbn.session_analysis.review import DEFAULT_FOLDER, PAGE, ReviewService
from fbn.session_analysis.service import SessionAnalyticsService, SessionAnalysisService
from fbn.session_analysis.library import SessionLibrary, MAX_TOTAL_UPLOAD_BYTES


def make_server(engine, port=8775, host="127.0.0.1", analytics=None, library=None, session_analysis=None):
    if host != "127.0.0.1":
        raise ValueError("The personal dashboard must bind to 127.0.0.1.")

    reviews = ReviewService(default_folder=engine.local / DEFAULT_FOLDER.name)
    combined = session_analysis or SessionAnalysisService(engine.local)
    if library is None:
        library = getattr(analytics, "library", None) or SessionLibrary(library_root=engine.local / "task-summary-library")
    analytics = analytics or SessionAnalyticsService(local_root=engine.local, library=library)

    def library_path(path):
        """Return the canonical library route for the supported route aliases."""
        for prefix in ("/api/task-library", "/api/task-summary-library", "/api/summaries"):
            if path == prefix or path.startswith(prefix + "/"):
                return path[len(prefix):] or "/"
        return None

    def analytics_path(path):
        """Return the canonical analytics route for either supported prefix."""
        for prefix in ("/api/task-analytics", "/api/session-analytics", "/api/analytics"):
            if path == prefix or path.startswith(prefix + "/"):
                return path[len(prefix):] or "/"
        return None

    def availability_files(body, changing=False):
        """Read only files already registered by the local folder reviewer."""
        key = body.get("batch_id")
        if key is None:
            files = body.get("files")
            # Source locations are trusted only when registered by this server's
            # folder reviewer, not when included in arbitrary upload JSON.
            if isinstance(files, list):
                files = [{key: value for key, value in item.items() if key != "_review_source_folder"}
                         if isinstance(item, dict) else item for item in files]
            return files, files, None
        batch = reviews.batches.get(key) if isinstance(key, str) else None
        if batch is None:
            raise ValueError("Reload the summary folder before changing analytics availability.")
        sources = {name: path for name, path in batch.files.items() if name not in batch.restricted_files}
        if not changing and not sources:
            return [], [], []
        names = body.get("filenames") if changing else list(sources)
        if (not isinstance(names, list) or not names
                or len(sources) > library.MAX_FILES_PER_UPLOAD or len(names) > library.MAX_FILES_PER_UPLOAD):
            raise ValueError("Choose summary filenames from the loaded folder.")
        if any(not isinstance(name, str) or name not in sources for name in names) or len(set(names)) != len(names):
            raise ValueError("Select summaries from the loaded folder that support session analytics.")
        expected = body.get("source_sha256") or {}
        if not isinstance(expected, dict):
            raise ValueError("Summary fingerprints must be an object.")
        selected_names = set(names)
        records = []
        selected = []
        total_bytes = 0
        for name, source in sources.items():
            try:
                if source.stat().st_size > library.MAX_FILE_BYTES:
                    raise ValueError("A summary exceeds the 64 MB limit.")
                raw = batch.read_source(name)
                if len(raw) > library.MAX_FILE_BYTES:
                    raise ValueError("A summary exceeds the 64 MB limit.")
                total_bytes += len(raw)
                if total_bytes > MAX_TOTAL_UPLOAD_BYTES:
                    raise ValueError("The selected summaries exceed the 256 MB limit.")
                content = raw.decode("utf-8")
            except (OSError, UnicodeError) as error:
                raise ValueError("A summary could not be read. Reload the folder.") from error
            item = {"name": source.name, "content": content, "_review_source_folder": str(source.parent)}
            if name in selected_names:
                item["source_sha256"] = expected.get(name)
                selected.append(item)
            records.append(item)
        return selected, records, list(sources)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass  # Requests can contain private local task IDs; keep logs quiet.

        def send(self, data, code=200, mime="application/json", download=False):
            body = json.dumps(data).encode() if mime == "application/json" and not isinstance(data, (bytes, bytearray)) else data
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
                if path == "/api/dashboard/submissions":
                    origin = self.headers.get("Origin")
                    if ((origin and origin != "http://" + self.headers["Host"])
                            or self.headers.get("Sec-Fetch-Site") == "cross-site"):
                        return self.send({"error": "Use the local dashboard origin."}, 403)
                    return self.send(dashboard_submissions(engine.local, summary_folder=library.settings()["default_folder"]))
                if path == "/api/session-analysis/config":
                    return self.send(combined.config())
                if path == "/api/session-analysis/schema":
                    from fbn.session_analysis.submission import SUBMISSION_SCHEMA
                    return self.send(SUBMISSION_SCHEMA)
                if path.startswith("/api/session-analysis/jobs/"):
                    return self.send(combined.get(path.rsplit("/", 1)[-1]))
                if path.startswith('/api/batch-review/'):
                    return self.send(reviews.get(self.path.replace('/api/batch-review/', '/api/', 1)))
                library_route = library_path(path)
                if library_route is not None:
                    if library_route == "/settings":
                        return self.send(library.settings())
                    if library_route in {"/", "/config", "/sessions", "/folder", "/list"}:
                        data = library.list()
                        if library_route == "/config":
                            data = {
                                "folder": data["folder"],
                                "max_file_bytes": library.MAX_FILE_BYTES if hasattr(library, "MAX_FILE_BYTES") else 64 * 1024 * 1024,
                                "max_files_per_upload": library.MAX_FILES_PER_UPLOAD if hasattr(library, "MAX_FILES_PER_UPLOAD") else 500,
                                "supported_schemas": list(library.SUPPORTED_SCHEMAS) if hasattr(library, "SUPPORTED_SCHEMAS") else [],
                                **{key: data[key] for key in ("count", "summary_count", "session_summary_count", "analytics_count")},
                                **analytics.state.status(),
                                **library.settings(),
                            }
                        return self.send(data)
                    if library_route.startswith("/session/"):
                        from urllib.parse import unquote
                        identifier = unquote(library_route.split("/", 2)[2])
                        record = next((item for item in library.list()["sessions"] if item["id"] == identifier), None)
                        return self.send(record or {"error": "Summary not found."}, 200 if record else 404)
                    return self.send({"error": "Route not found."}, 404)
                analytics_route = analytics_path(path)
                if analytics_route is not None:
                    if analytics_route == "/config":
                        return self.send(analytics.config())
                    if analytics_route == "/latest":
                        return self.send(analytics.latest())
                    if analytics_route == "/status":
                        query_values = parse_qs(urlparse(self.path).query)
                        job_id = query_values.get("job_id", [None])[-1]
                        if not job_id:
                            return self.send({"error": "job_id is required"}, 400)
                        return self.send(analytics.get(job_id))
                    if analytics_route.startswith("/jobs/"):
                        return self.send(analytics.get(analytics_route.split("/", 2)[2]))
                    if analytics_route.startswith("/artifacts/"):
                        artifact_parts = analytics_route[len("/artifacts/"):].split("/", 1)
                        if len(artifact_parts) != 2:
                            return self.send({"error": "Route not found."}, 404)
                        job_id, name = artifact_parts
                        target = analytics.artifact(job_id, name)
                        return self.send(target.read_bytes(), mime=mimetypes.guess_type(target.name)[0] or "application/octet-stream")
                    return self.send({"error": "Route not found."}, 404)
                if path.startswith('/batch-review/'):
                    name = path[len('/batch-review/'):]
                    if name not in {'index.html', 'panel.html', 'review.js', 'review.css', 'browser.js', 'standalone.js'}:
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
                path = urlparse(self.path).path
                library_route = library_path(path)
                max_length = (MAX_TOTAL_UPLOAD_BYTES + 8 * 1024 * 1024) if library_route in {"/upload", "/add", "/availability", "/availability/status"} else 65536
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= max_length:
                    raise ValueError("Invalid request size.")
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError("Request must be an object.")
                if path.startswith("/api/session-analysis/"):
                    try:
                        if path == "/api/session-analysis/start":
                            return self.send(combined.start(body), 202)
                        if path == "/api/session-analysis/validate":
                            from fbn.session_analysis.submission import validate_submission
                            validate_submission(body.get("record"))
                            return self.send({"valid": True})
                        if path == "/api/session-analysis/feedback":
                            return self.send(combined.feedback(body.get("record"), body.get("feedback"), body.get("expected_revision")))
                        return self.send({"error_code": "route_unavailable"}, 404)
                    except Exception:
                        return self.send({"error_code": "invalid_session_analysis_request"}, 400)
                mode = body.pop("mode", "actual")
                if mode not in {"actual", "synthetic"}:
                    raise ValueError("Unknown data mode.")
                if path.startswith('/api/batch-review/'):
                    if self.headers.get('X-Review-Token') != reviews.token:
                        return self.send({'error': 'Reload the session review page.'}, 403)
                    return self.send(reviews.post(path.replace('/api/batch-review/', '/api/', 1), body))
                if library_route is not None:
                    if library_route in {"/availability", "/availability/status"}:
                        if body.get("batch_id") is not None and self.headers.get("X-Review-Token") != reviews.token:
                            return self.send({"error": "Reload the session review page."}, 403)
                        with reviews.lock:
                            selected, all_files, batch_names = availability_files(body, changing=library_route == "/availability")
                            if library_route == "/availability":
                                library.set_availability(selected, body.get("enabled"), reviews=body.get("reviews"))
                            elif body.get("batch_id") is not None and not all_files:
                                return self.send({"files": [], "total_count": 0, "eligible_count": 0, "available_count": 0,
                                                  "global_available_count": library.list()["session_summary_count"]})
                            availability = library.availability(all_files)
                            if batch_names is not None:
                                # The library reports one row per input in order. Restore the
                                # folder's unique paths for the reviewer's selection controls.
                                for row, name in zip(availability["files"], batch_names):
                                    row["filename"] = name
                            return self.send(availability)
                    if library_route == "/review":
                        return self.send(library.record_user_review(body))
                    if library_route == "/settings":
                        settings = library.save_settings(body)
                        if settings.get("start_blank"):
                            analytics.invalidate_cache()
                        return self.send(settings)
                    if library_route == "/reset":
                        with reviews.lock:
                            data = library.reset()
                            reviews.batches.clear()
                            reviews.default_key = None
                        # The library mutation has released its lock before
                        # taking the analytics snapshot lock.
                        analytics.invalidate_cache()
                        return self.send(data)
                    if library_route in {"/upload", "/add"}:
                        files = body.get("files")
                        if files is None and "name" in body:
                            files = [{"name": body.get("name"), "content": body.get("content")}]
                        return self.send(library.add(files))
                    if library_route in {"/remove", "/delete", "/remove-session"}:
                        return self.send(library.remove(body.get("id") or body.get("filename")))
                    return self.send({"error": "Route not found."}, 404)
                analytics_route = analytics_path(path)
                if analytics_route is not None:
                    if analytics_route == "/clear":
                        return self.send(analytics.clear())
                    if analytics_route == "/start":
                        operation = body.pop("operation", None)
                        return self.send(analytics.start(operation, body), 202)
                    for operation in ("prepare", "run", "report", "validate"):
                        if analytics_route == "/" + operation:
                            return self.send(analytics.start(operation, body), 202)
                    return self.send({"error": "Route not found."}, 404)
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
