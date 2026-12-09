#!/usr/bin/env python3
"""qnxbench entry point — run from the repo root, no install needed.

Usage:
  ./qnxbench.py check
  ./qnxbench.py simulate
  ./qnxbench.py run --sdp ~/qnx800
  ./qnxbench.py trace --sdp ~/qnx800
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from qnxbench.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
