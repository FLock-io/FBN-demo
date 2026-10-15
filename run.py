"""Start the local companion from any working directory."""
import sys
sys.dont_write_bytecode = True
from collector.__main__ import main

if __name__ == "__main__":
    main()
