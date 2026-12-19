#!/usr/bin/env python3
"""Run the dashboard from a source checkout."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))
from tms_dashboard.ui.run import main

if __name__ == "__main__":
    main()
