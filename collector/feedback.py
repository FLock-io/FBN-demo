"""Compatibility alias; edit fbn.feedback instead."""
import importlib
import sys

_module = importlib.import_module("fbn.feedback")
sys.modules[__name__] = _module
