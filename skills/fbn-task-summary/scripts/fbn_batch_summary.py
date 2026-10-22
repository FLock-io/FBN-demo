#!/usr/bin/env python3
"""Standalone offline batch entry point; runtime imports live beside this script."""
import sys
from fbn.summaries.batch import main

if __name__ == "__main__":
    sys.exit(main())
