"""Compatibility alias; edit fbn.summaries.state instead."""
import importlib
import sys

_module = importlib.import_module("fbn.summaries.state")
sys.modules[__name__] = _module
