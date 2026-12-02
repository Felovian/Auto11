"""Auto11 entry point: elevate if needed, then start the GUI."""

from __future__ import annotations

import os
import sys


def main() -> None:
    if os.name == "nt":
        from . import winapi

        if not winapi.is_admin():
            winapi.request_elevation()
            raise SystemExit(0)
    elif os.name == "posix":
        from . import flash_linux

        flash_linux.ensure_root()
    else:
        print("Auto11 only runs on Windows and Linux.")
        raise SystemExit(1)

    from .app import run

    run()


if __name__ == "__main__":
    main()
