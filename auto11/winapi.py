"""Windows-only helpers: admin elevation and removable-drive enumeration."""

from __future__ import annotations

import ctypes
import os
import sys
from dataclasses import dataclass

DRIVE_REMOVABLE = 2
GB = 1024**3


class WindowsOnlyError(RuntimeError):
    pass


def _windll():
    if os.name != "nt":
        raise WindowsOnlyError("This operation requires Windows")
    return ctypes.windll


@dataclass
class UsbDrive:
    letter: str
    label: str
    total_bytes: int


def is_admin() -> bool:
    try:
        return bool(_windll().shell32.IsUserAnAdmin())
    except WindowsOnlyError:
        return False
    except OSError:
        return False


def request_elevation() -> None:
    """Relaunch the current process with admin rights (Windows only)."""
    if os.name != "nt":
        raise WindowsOnlyError("Elevation requires Windows")
    params = " ".join(f'"{arg}"' for arg in sys.argv)
    ctypes.windll.shell32.ShellExecuteW(
        None, "runas", sys.executable, params, None, 1
    )


def list_removable_drives() -> list[UsbDrive]:
    """Return all removable volumes (USB sticks) with label and size."""
    dll = _windll()
    drives: list[UsbDrive] = []
    bitmask = dll.kernel32.GetLogicalDrives()
    for index in range(26):
        if not (bitmask >> index) & 1:
            continue
        letter = chr(ord("A") + index)
        root = f"{letter}:\\"
        if dll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(root)) != DRIVE_REMOVABLE:
            continue

        name_buffer = ctypes.create_unicode_buffer(261)
        dll.kernel32.GetVolumeInformationW(
            ctypes.c_wchar_p(root), name_buffer, 261, None, None, None, None, 0
        )

        free = ctypes.c_ulonglong(0)
        total = ctypes.c_ulonglong(0)
        if not dll.kernel32.GetDiskFreeSpaceExW(
            ctypes.c_wchar_p(root),
            ctypes.byref(ctypes.c_ulonglong(0)),
            ctypes.byref(total),
            ctypes.byref(free),
        ):
            continue

        drives.append(
            UsbDrive(
                letter=letter,
                label=name_buffer.value or "NO LABEL",
                total_bytes=total.value,
            )
        )
    return drives


def describe_drive(drive: UsbDrive) -> str:
    return f"{drive.letter}: [{drive.label}] {drive.total_bytes / GB:.1f} GB"
