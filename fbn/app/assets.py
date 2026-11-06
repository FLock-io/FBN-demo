"""Allowlisted browser routes shared by local serving and the hosted build."""
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "web"
FILES = {
    "/index.html": "task-analytics/index.html",
    "/analytics-results.js": "task-analytics/analytics-results.js",
    "/analytics-results.css": "task-analytics/analytics-results.css",
    "/style.css": "shared/style.css",
    "/modes.js": "shared/modes.js",
    "/modes.css": "shared/modes.css",
    "/workflow.html": "shared/workflow/index.html",
    "/workflow.css": "shared/workflow/workflow.css",
    "/hosted.js": "shared/hosted.js",
    "/redirect.js": "shared/redirect.js",
    "/plugin.html": "shared/redirect.html",
    "/task-analytics.html": "shared/redirect.html",
    "/task-analytics/index.html": "shared/redirect.html",
    "/observatory/index.html": "dashboard/index.html",
    "/dashboard/dashboard.js": "dashboard/dashboard.js",
    "/dashboard/dashboard.css": "dashboard/dashboard.css",
    "/observatory/assets/consolidated.js": "dashboard/dashboard.js",
    "/observatory/assets/consolidated.css": "dashboard/dashboard.css",
    "/observatory/assets/dashboard.js": "shared/redirect.js",
}
for name in ("index.html", "panel.html", "review.js", "review.css", "browser.js", "standalone.js"):
    FILES["/batch-review/" + name] = "task-summary/" + name
for name in ("task-analytics.js", "task-analytics.css", "session-analysis.js", "model-breakdown.js", "saved-results.js"):
    FILES["/task-analytics/" + name] = "task-analytics/" + name
for name in ("01-task-atlas", "02-interaction-lens", "03-value-frontier", "04-comparison-lab",
             "05-plugin-companion", "06-community-experience"):
    FILES["/observatory/" + name + ".html"] = "shared/redirect.html"


def asset_path(url):
    """Resolve public files by exact address; private paths are never exposed."""
    relative = FILES.get("/index.html" if url == "/" else url)
    if relative is None:
        return None
    target = (WEB / relative).resolve()
    if not target.is_relative_to(WEB) or not target.is_file():
        return None
    return target


def public_assets():
    for url in FILES:
        path = asset_path(url)
        if path is None:
            raise ValueError("Missing browser asset: " + url)
        yield url, path
