"""Compatibility alias; edit fbn.companion.dashboard instead."""
import importlib
import sys

_module = importlib.import_module("fbn.companion.dashboard")
sys.modules[__name__] = _module
