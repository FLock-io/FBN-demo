#!/usr/bin/env python3
"""Manage FBN summary uploads from a checkout or extracted bundle."""
import sys
from pathlib import Path

sys.dont_write_bytecode = True
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here if (here / "fbn").is_dir() else here.parents[3]))
from fbn.session_analysis.upload_cli import main

if __name__ == "__main__":
    sys.exit(main())
