"""Compatibility launcher for the reorganized FBN workspace."""
import runpy
import sys
from pathlib import Path

target = Path(__file__).resolve().parents[2]/"skills/fbn-task-summary/scripts/fbn_batch_summary.py"
sys.path.insert(0, str(target.parent))
if __name__ == "__main__":
    runpy.run_path(str(target), run_name="__main__")
