"""Compatibility alias; edit fbn.summaries.cli instead."""
import importlib
import sys

_module = importlib.import_module("fbn.summaries.cli")
sys.modules[__name__] = _module

if __name__ == "__main__":
    raise SystemExit(_module.main())
