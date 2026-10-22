"""Compatibility alias; edit fbn.companion.server instead."""
import importlib
import sys

_module = importlib.import_module("fbn.companion.server")
sys.modules[__name__] = _module
