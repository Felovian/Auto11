"""Auto11 entry point: elevate to admin if needed, then start the GUI."""

from __future__ import annotations

import os
import sys


def main() -> None:
    if os.name != "nt":
        print("Auto11 only runs on Windows (the flashing step needs it).")
        raise SystemExit(1)

    from . import winapi

    if not winapi.is_admin():
        winapi.request_elevation()
        raise SystemExit(0)

    from .app import run

    run()


if __name__ == "__main__":
    main()
