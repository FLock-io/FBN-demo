"""One mapping from stable browser URLs to maintained web source files."""
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "web"
FILES = {
    "/index.html": "enrichment/index.html",
    "/app.js": "enrichment/app.js",
    "/analytics-results.js": "enrichment/analytics-results.js",
    "/analytics-results.css": "enrichment/analytics-results.css",
    "/session-review.js": "enrichment/session-review.js",
    "/batch-review/panel.html": "batch-review/panel.html",
    "/batch-review/index.html": "batch-review/index.html",
    "/batch-review/review.js": "batch-review/review.js",
    "/batch-review/review.css": "batch-review/review.css",
    "/batch-review/browser.js": "batch-review/browser.js",
    "/batch-review/standalone.js": "batch-review/standalone.js",
    "/task-analytics/index.html": "task-analytics/index.html",
    "/task-analytics.html": "task-analytics/index.html",
    "/task-analytics/task-analytics.js": "task-analytics/task-analytics.js",
    "/task-analytics/task-analytics.css": "task-analytics/task-analytics.css",

    "/style.css": "shared/style.css",
    "/modes.js": "shared/modes.js",
    "/modes.css": "shared/modes.css",
    "/workflow.html": "workflow/index.html",
    "/workflow.css": "workflow/workflow.css",
    "/plugin.html": "capabilities/index.html",
    "/plugin.js": "capabilities/plugin.js",
    "/plugin.css": "capabilities/plugin.css",
    "/hosted.js": "adapters/hosted.js",
}
EXTENSIONS = {".html", ".css", ".js", ".svg"}


def asset_path(url):
    """Return an allowlisted file, or None; source directories are not public routes."""
    if url == "/":
        url = "/index.html"
    relative = FILES.get(url)
    if relative is None and url.startswith("/observatory/"):
        relative = url.lstrip("/")
    if relative is None:
        return None
    target = (WEB / relative).resolve()
    boundary = (WEB / "observatory").resolve() if url.startswith("/observatory/") else WEB
    if not target.is_relative_to(boundary) or target.suffix not in EXTENSIONS or not target.is_file():
        return None
    return target


def public_assets():
    """Yield the same public paths for local serving and hosted builds."""
    for url in FILES:
        path = asset_path(url)
        if path is None:
            raise ValueError("Missing browser asset: " + url)
        yield url, path
    for path in sorted((WEB / "observatory").rglob("*")):
        if path.is_file() and path.suffix in EXTENSIONS:
            url = "/" + path.relative_to(WEB).as_posix()
            if asset_path(url) is None:
                raise ValueError("Invalid browser asset: " + url)
            yield url, path
