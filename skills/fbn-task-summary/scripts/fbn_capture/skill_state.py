"""Generated compatibility alias; edit fbn source and rebuild."""
import importlib
import sys

_module = importlib.import_module("fbn.summaries.state")
sys.modules[__name__] = _module
