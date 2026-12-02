"""Auto11 — clean Windows 11 USB flasher (GUI entry point)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from auto11.__main__ import main

if __name__ == "__main__":
    main()
