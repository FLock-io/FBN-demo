"""Compatibility alias; edit fbn.summaries.task instead."""
import importlib
import sys

_module = importlib.import_module("fbn.summaries.task")
sys.modules[__name__] = _module
