"""Run the Antigravity acceptance suite with fictional data and local mock services."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from fbn.session_analysis.upload_config import save_settings
from tests.antigravity_acceptance.guards.sitecustomize import network_guard
from tests.antigravity_acceptance.isolation import child_environment

ROOT = Path(__file__).resolve().parents[2]
GROUPS = {
    "install": ("test_antigravity_install",),
    "session": ("test_antigravity_capture", "test_antigravity_live", "test_gemini_transport"),
    "submission": ("test_antigravity_submission", "test_antigravity_batch", "test_submission"),
    "upload": ("test_upload",),
}


def browser_checks():
    """Node also exits zero on a skip or a file containing no tests."""
    result = subprocess.run(["node", "--test", "--test-reporter=tap", "tests/task_summary/restricted_review.test.cjs"],
                            cwd=ROOT, text=True, stdout=subprocess.PIPE)
    print(result.stdout, end="")
    counts = {key: int(value) for key, value in re.findall(r"^# (\w+) (\d+)$", result.stdout, re.M)}
    total = counts.get("tests", 0)
    if (result.returncode or not total or counts.get("pass") != total
            or any(counts.get(key) != 0 for key in ("fail", "cancelled", "skipped", "todo"))
            or not re.search(r"^ok \d+ - Antigravity ", result.stdout, re.M)):
        sys.exit("Browser checks failed, were skipped or did not exercise Antigravity.")
    return total


def run_checks(verbose):
    loader = unittest.TestLoader()
    groups = {name: loader.loadTestsFromNames(["tests.session_analysis." + module for module in modules])
              for name, modules in GROUPS.items()}
    groups["install"].addTests(loader.loadTestsFromName("tests.integration.test_install_session_skill"))
    groups["acceptance"] = loader.discover(str(Path(__file__).parent), top_level_dir=str(ROOT))
    totals = {}
    passed = True
    for name, suite in groups.items():
        if not suite.countTestCases():
            sys.exit(f"No tests found for {name}")
        print(f"\nAntigravity · {name}", flush=True)
        result = unittest.TextTestRunner(stream=sys.stdout, verbosity=2 if verbose else 1).run(suite)
        totals[name] = result.testsRun
        if not result.wasSuccessful() or result.skipped:
            passed = False
    print("\nAntigravity · browser report compatibility", flush=True)
    browser = browser_checks()
    if not passed:
        sys.exit("Antigravity acceptance failed. Check the groups above for errors or skips.")
    acceptance = totals.pop("acceptance")
    print(f"\nPassed {acceptance} acceptance checks, {sum(totals.values())} component checks "
          f"and {browser} browser reviewer checks. Upload tests used local mocks.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-v", "--verbose", action="store_true", help="show each Python test name")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="fbn-antigravity-check-") as folder:
        with patch.dict(os.environ, child_environment(folder), clear=True):
            save_settings(mode="never")
            sys.addaudithook(network_guard())
            run_checks(args.verbose)


if __name__ == "__main__":
    main()
