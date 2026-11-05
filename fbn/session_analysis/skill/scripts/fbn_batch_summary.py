#!/usr/bin/env python3
"""Run the summary helper from this checkout or an extracted portable bundle."""
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here if (here / "fbn").is_dir() else here.parents[3]))
from fbn.session_analysis.summary.batch import main

if __name__ == "__main__":
    sys.exit(main())
