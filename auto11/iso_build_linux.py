"""Linux backend: build the bootable modified ISO (runs as root).

Requires: xorriso, wimlib (Arch/CachyOS: sudo pacman -S xorriso wimlib).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time

from .flash import LogCallback, ProgressCallback
from .flash_linux import (
    FlashError,
    _run,
    copy_iso_contents,
    dismount_iso,
    mount_iso,
    write_unattend,
)
from .iso_build import (
    BIOS_BOOT_IMAGE,
    EFI_BOOT_IMAGE,
    ISO_VOLUME_LABEL,
    IsoBuildOptions,
    ensure_free_space,
    find_boot_image,
    resolve_owner,
    xorriso_argv,
)

PERCENT = re.compile(r"([\d.]+)\s*%")


def _check_tools() -> None:
    if shutil.which("xorriso") is None:
        raise FlashError("xorriso not found; install it with: sudo pacman -S xorriso")
    if shutil.which("wimlib-imagex") is None:
        raise FlashError("wimlib-imagex not found; install it with: sudo pacman -S wimlib")


def _run_xorriso_progress(
    command: list[str],
    log: LogCallback,
    progress: ProgressCallback,
    low: float,
    high: float,
) -> None:
    """Run xorriso, streaming its "NN.NN% done" updates into the progress bar.

    Falls back gracefully: if xorriso never prints percentages the bar simply
    holds at ``low`` until the command finishes.
    """
    log(f"> {' '.join(command)}")
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    assert process.stdout is not None
    buffer = ""

    def handle(line: str) -> None:
        match = PERCENT.search(line)
        if match:
            try:
                fraction = min(float(match.group(1)) / 100.0, 1.0)
            except ValueError:
                fraction = None
            if fraction is not None:
                progress(low + (high - low) * fraction, 1.0)
                return
        log(f"  {line}")

    while True:
        char = process.stdout.read(1)
        if not char:
            break
        if char in "\r\n":
            line = buffer.strip()
            buffer = ""
            if line:
                handle(line)
        else:
            buffer += char
    if buffer.strip():
        handle(buffer.strip())
    process.wait()
    if process.returncode != 0:
        raise FlashError(f"Command failed (exit {process.returncode}): {' '.join(command)}")


def build(options: IsoBuildOptions, log: LogCallback, progress: ProgressCallback) -> None:
    _check_tools()
    progress(0.0, 1.0)

    destination = os.path.abspath(options.destination)
    destination_dir = os.path.dirname(destination)
    os.makedirs(destination_dir, exist_ok=True)
    ensure_free_space(destination, options.iso_path)

    staging = os.path.join(destination_dir, f".auto11-iso-{int(time.time())}")
    os.makedirs(staging)
    log(f"Staging modified image in {staging}...")

    iso_mount = None
    try:
        iso_mount = mount_iso(options.iso_path, log)
        log("Copying modified image contents...")
        copy_iso_contents(
            iso_mount,
            staging,
            log,
            progress=lambda done, total: progress(
                0.05 + 0.55 * (done / total) if total else 0.05, 1.0
            ),
        )
    finally:
        if iso_mount:
            dismount_iso(iso_mount, log)
    progress(0.62, 1.0)

    unattend_path = write_unattend(staging, options.unattend_xml)
    log(f"Wrote {unattend_path}")
    progress(0.65, 1.0)

    bios_image = find_boot_image(staging, "boot", "etfsboot.com")
    efi_image = find_boot_image(staging, "efi", "efisys.bin")
    if not bios_image or not efi_image:
        raise FlashError(
            "Boot images (etfsboot.com / efisys.bin) not found in the source ISO"
        )

    log("Creating bootable ISO with xorriso (this can take a while)...")
    _run_xorriso_progress(
        xorriso_argv(staging, destination, ISO_VOLUME_LABEL, bios_image, efi_image),
        log,
        progress,
        0.65,
        0.95,
    )
    progress(0.97, 1.0)

    uid, gid = resolve_owner()
    try:
        os.chown(destination, uid, gid)
    except (OSError, LookupError):
        pass

    shutil.rmtree(staging, ignore_errors=True)
    progress(1.0, 1.0)
    log(f"Done! Modified ISO saved to {destination}")
    log("Boot it in a VM, burn it, or flash it with Auto11 later.")
