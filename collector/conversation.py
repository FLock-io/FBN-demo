"""Compatibility alias; edit fbn.capture.conversation instead."""
import importlib
import sys

_module = importlib.import_module("fbn.capture.conversation")
sys.modules[__name__] = _module
