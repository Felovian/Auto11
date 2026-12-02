"""Flash a Windows ISO to a USB stick with an unattended answer file.

Pipeline (Windows only):
  1. Format the stick FAT32 (quick format).
  2. Mount the ISO via PowerShell and robocopy its contents (excluding the
     oversized install.wim/esd) onto the stick.
  3. If install.wim exceeds FAT32's 4 GB file limit, split it into install.swm
     chunks with wimlib (fetched automatically); Windows setup reads .swm natively.
  4. Write autounattend.xml to the stick root and unmount the ISO.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from dataclasses import dataclass
from typing import Callable

import requests

from .iso_downloader import USER_AGENT

GB = 1024**3
FAT32_MAX_VOLUME = 32 * GB
SPLIT_SIZE_MB = 3800

WIMLIB_VERSION = "1.14.4"
WIMLIB_URL = (
    "https://wimlib.net/downloads/"
    f"wimlib-windows-x86_64-bin-{WIMLIB_VERSION}.zip"
)

ROBOCOPY_OK = 7  # exit codes 0-7 mean success; >= 8 is a failure

LogCallback = Callable[[str], None]
ProgressCallback = Callable[[float, float], None]


class FlashError(RuntimeError):
    pass


@dataclass
class FlashOptions:
    drive_letter: str
    iso_path: str
    unattend_xml: str


def _run(command: str, log: LogCallback) -> subprocess.CompletedProcess:
    log(f"> {command}")
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        shell=True,
        encoding="utf-8",
        errors="replace",
    )
    output = (result.stdout or "") + (result.stderr or "")
    for line in output.splitlines():
        line = line.strip()
        if line:
            log(f"  {line}")
    return result


def validate_drive(drive_letter: str, total_bytes: int | None = None) -> None:
    letter = drive_letter.rstrip(":").upper()
    if not re.fullmatch(r"[A-Z]", letter):
        raise FlashError(f"Invalid drive letter: {drive_letter!r}")
    if total_bytes is not None and total_bytes > FAT32_MAX_VOLUME:
        raise FlashError(
            "Sticks larger than 32 GB cannot be formatted FAT32 by Windows; "
            "please use an 8-32 GB stick for now"
        )


def format_drive(drive_letter: str, log: LogCallback) -> None:
    letter = drive_letter.rstrip(":").upper()
    result = _run(
        f"format {letter}: /FS:FAT32 /Q /V:AUTO11 /Y", log
    )
    if result.returncode != 0:
        raise FlashError(f"Formatting {letter}: failed (exit {result.returncode})")


def mount_iso(iso_path: str, log: LogCallback) -> str:
    command = (
        "powershell -NoProfile -Command "
        f"(Mount-DiskImage -ImagePath '{iso_path}' -PassThru | Get-Volume).DriveLetter"
    )
    result = _run(command, log)
    letter = (result.stdout or "").strip()
    if not re.fullmatch(r"[A-Z]", letter):
        raise FlashError("Could not mount the ISO image")
    return letter


def dismount_iso(iso_path: str, log: LogCallback) -> None:
    _run(
        "powershell -NoProfile -Command "
        f"Dismount-DiskImage -ImagePath '{iso_path}'",
        log,
    )


def _ensure_wimlib(log: LogCallback) -> str:
    """Download and unpack wimlib if needed; return the wimlib-imagex path."""
    tools_dir = os.path.join(tempfile.gettempdir(), "auto11-tools")
    imagex = os.path.join(tools_dir, "wimlib-imagex.exe")
    if os.path.isfile(imagex):
        return imagex
    log("Downloading wimlib...")
    os.makedirs(tools_dir, exist_ok=True)
    archive = os.path.join(tools_dir, "wimlib.zip")
    response = requests.get(WIMLIB_URL, headers={"User-Agent": USER_AGENT}, timeout=120)
    response.raise_for_status()
    with open(archive, "wb") as handle:
        handle.write(response.content)
    with zipfile.ZipFile(archive) as bundle:
        for member in bundle.namelist():
            if os.path.basename(member) == "wimlib-imagex.exe":
                with bundle.open(member) as source, open(imagex, "wb") as target:
                    shutil.copyfileobj(source, target)
    os.remove(archive)
    if not os.path.isfile(imagex):
        raise FlashError("wimlib archive did not contain wimlib-imagex.exe")
    return imagex


def _copy_install_wim(
    imagex_path: str,
    iso_letter: str,
    usb_letter: str,
    wim_name: str,
    log: LogCallback,
) -> None:
    source = f"{iso_letter}:\\sources\\{wim_name}"
    target = f"{usb_letter}:\\sources\\{wim_name}"
    size = os.path.getsize(source)
    if size <= SPLIT_SIZE_MB * 1024 * 1024:
        log(f"Copying {wim_name} ({size / GB:.2f} GB)...")
        shutil.copyfile(source, target)
        return
    log(f"{wim_name} is {size / GB:.2f} GB; splitting for FAT32...")
    result = _run(
        f'"{imagex_path}" split "{source}" "{target[:-4]}.swm" {SPLIT_SIZE_MB}',
        log,
    )
    if result.returncode != 0:
        raise FlashError(f"wimlib split failed (exit {result.returncode})")


def copy_iso_contents(
    imagex_path: str | None,
    iso_letter: str,
    usb_letter: str,
    log: LogCallback,
) -> None:
    usb_sources = f"{usb_letter}:\\sources"
    os.makedirs(usb_sources, exist_ok=True)
    result = _run(
        f'robocopy "{iso_letter}:\\" "{usb_letter}:\\" /E /XF install.wim install.esd '
        f"/XF autounattend.xml",
        log,
    )
    if result.returncode >= 8:
        raise FlashError(f"Copying ISO contents failed (robocopy exit {result.returncode})")

    for wim_name in ("install.wim", "install.esd"):
        source = f"{iso_letter}:\\sources\\{wim_name}"
        if os.path.isfile(source):
            if imagex_path is None:
                raise FlashError(f"{wim_name} requires wimlib but it was not prepared")
            _copy_install_wim(imagex_path, iso_letter, usb_letter, wim_name, log)


def write_unattend(usb_letter: str, unattend_xml: str) -> str:
    path = f"{usb_letter}:\\autounattend.xml"
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(unattend_xml)
    return path


def flash(options: FlashOptions, log: LogCallback, progress: ProgressCallback) -> None:
    """Run the full flash pipeline. `progress` reports ISO-independent copy progress."""
    usb_letter = options.drive_letter.rstrip(":").upper()
    validate_drive(usb_letter)

    log("Formatting USB stick (all data will be erased)...")
    format_drive(usb_letter, log)

    iso_letter = mount_iso(options.iso_path, log)
    try:
        log("Copying boot files...")
        imagex_path = None
        for wim_name in ("install.wim", "install.esd"):
            source = f"{iso_letter}:\\sources\\{wim_name}"
            if os.path.isfile(source) and os.path.getsize(source) > SPLIT_SIZE_MB * 1024 * 1024:
                imagex_path = _ensure_wimlib(log)
                break
        copy_iso_contents(imagex_path, iso_letter, usb_letter, log)
    finally:
        dismount_iso(options.iso_path, log)

    unattend_path = write_unattend(usb_letter, options.unattend_xml)
    log(f"Wrote {unattend_path}")
    progress(1.0, 1.0)
    log("Done! Boot your PC from this stick to start a clean install.")
