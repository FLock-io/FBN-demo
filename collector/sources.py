"""Compatibility alias; edit fbn.capture.sources instead."""
import importlib
import sys

_module = importlib.import_module("fbn.capture.sources")
sys.modules[__name__] = _module
