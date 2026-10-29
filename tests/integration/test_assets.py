"""Preserve browser routes when source files are organized by screen."""
import unittest

from fbn.app.assets import asset_path, public_assets
from scripts.build_hosted import OUTPUT, build


class AssetTests(unittest.TestCase):
    def test_local_and_hosted_assets_share_all_existing_routes(self):
        build()
        assets = dict(public_assets())
        self.assertGreater(len(assets), 20)
        self.assertFalse(any("previews.js" in url or "community.js" in url for url in assets))
        self.assertEqual(asset_path("/"), assets["/index.html"])
        for url, source in assets.items():
            target = OUTPUT/url.lstrip("/")
            self.assertTrue(target.is_file(), url)
            if source.suffix != ".html":
                self.assertEqual(target.read_bytes(), source.read_bytes(), url)
        for page in ("/workflow.html", "/plugin.html", "/batch-review/index.html", "/task-analytics.html", "/observatory/index.html", "/analytics-results.js", "/analytics-results.css"):
            self.assertIsNotNone(asset_path(page))

    def test_source_paths_private_files_and_traversal_are_not_public(self):
        for url in ("/web/task-analytics/index.html", "/data/local/fbn.sqlite3",
                    "/observatory/../../README.md", "/observatory/../shared/style.css",
                    "/enrichment/index.html", "/unknown.js"):
            self.assertIsNone(asset_path(url), url)
