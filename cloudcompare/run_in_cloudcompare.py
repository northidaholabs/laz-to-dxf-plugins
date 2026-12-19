"""Standalone CloudCompare Python Script Runner entry point.

Run this file directly from CloudCompare -> Plugins -> Python Script Runner
without needing `pip install`.
"""

from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from nil_corridor_dxf_cc.plugin import run_extract_action

if __name__ == "__main__":
    run_extract_action()
