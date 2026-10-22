#!/usr/bin/env python3
"""Standalone entry point; all runtime imports are bundled beside this file."""
import sys
from fbn.summaries.cli import main

if __name__ == "__main__":
    sys.exit(main())
