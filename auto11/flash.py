"""Platform dispatcher for drive enumeration and USB flashing."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable

GB = 1024**3

LogCallback = Callable[[str], None]
ProgressCallback = Callable[[float, float], None]


class PlatformError(RuntimeError):
    pass


@dataclass
class UsbDrive:
    name: str
    label: str
    total_bytes: int


@dataclass
class FlashOptions:
    drive_name: str
    iso_path: str
    unattend_xml: str


def _is_windows() -> bool:
    return os.name == "nt"


def is_supported() -> bool:
    return os.name in ("nt", "posix")


def list_drives() -> list[UsbDrive]:
    if _is_windows():
        from . import winapi

        return winapi.list_removable_drives()
    if os.name == "posix":
        from . import flash_linux

        return flash_linux.list_usb_drives()
    raise PlatformError(f"Unsupported platform: {os.name}")


def describe_drive(drive: UsbDrive) -> str:
    return f"{drive.name} [{drive.label}] {drive.total_bytes / GB:.1f} GB"


def flash(options: FlashOptions, log: LogCallback, progress: ProgressCallback) -> None:
    if _is_windows():
        from . import flash_windows

        flash_windows.flash(options, log, progress)
    elif os.name == "posix":
        from . import flash_linux

        flash_linux.flash(options, log, progress)
    else:
        raise PlatformError(f"Unsupported platform: {os.name}")


def validate_flash_target(drive_name: str, total_bytes: int | None = None) -> None:
    if _is_windows():
        from . import flash_windows

        flash_windows.validate_drive(drive_name, total_bytes)
    elif os.name == "posix":
        from . import flash_linux

        flash_linux.validate_device(drive_name)
    else:
        raise PlatformError(f"Unsupported platform: {os.name}")
