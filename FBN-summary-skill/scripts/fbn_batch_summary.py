#!/usr/bin/env python3
"""Standalone offline batch entry point; runtime imports live beside this script."""
import sys
from fbn_capture.batch_summary import main

if __name__ == "__main__":
    sys.exit(main())
