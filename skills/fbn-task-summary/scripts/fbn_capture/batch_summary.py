"""Generated compatibility alias; edit fbn source and rebuild."""
import importlib
import sys

_module = importlib.import_module("fbn.summaries.batch")
sys.modules[__name__] = _module

if __name__ == "__main__":
    raise SystemExit(_module.main())
