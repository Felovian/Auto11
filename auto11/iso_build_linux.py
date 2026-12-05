"""Linux backend: build the bootable modified ISO (runs as root).

Requires: mkisofs (cdrtools) or genisoimage, and wimlib
(Arch/CachyOS: sudo pacman -S cdrtools wimlib).

Disk-friendly staging: instead of copying the whole ISO, the staging tree
contains *symlinks* into the mounted source ISO; only the split .swm chunks
and the generated autounattend.xml are real files. mkisofs follows the
symlinks (-f), so peak disk usage is roughly the output ISO size plus the
split chunks instead of double the ISO.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time

from .flash import LogCallback, ProgressCallback
from .flash_linux import (
    FlashError,
    _copy_file_progress,
    _split_wim_progress,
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
    mkisofs_argv,
    resolve_owner,
)

WIM_LIMIT = 3800 * 1024 * 1024


def _check_tools() -> None:
    if shutil.which("mkisofs") is None and shutil.which("genisoimage") is None:
        raise FlashError(
            "mkisofs not found; install it with: sudo pacman -S cdrtools"
        )
    if shutil.which("wimlib-imagex") is None:
        raise FlashError("wimlib-imagex not found; install it with: sudo pacman -S wimlib")


def _link(source: str, target: str) -> None:
    os.symlink(source, target)


def stage_overlay(iso_mount: str, staging: str, log: LogCallback) -> None:
    """Populate the staging tree with symlinks to everything in the mounted
    ISO except autounattend.xml and the install image."""
    log("Linking unchanged files from the source ISO (no copies)...")
    for entry in sorted(os.listdir(iso_mount)):
        if entry == "autounattend.xml":
            continue
        source = os.path.join(iso_mount, entry)
        target = os.path.join(staging, entry)
        if entry == "sources" and os.path.isdir(source):
            os.makedirs(target, exist_ok=True)
            for name in sorted(os.listdir(source)):
                if name in ("install.wim", "install.esd"):
                    continue
                _link(os.path.join(source, name), os.path.join(target, name))
        else:
            _link(source, target)


def install_image_bytes(
    iso_mount: str,
    staging: str,
    log: LogCallback,
    progress,
) -> None:
    """Copy or split the install image into the staging tree with progress."""
    imagex = shutil.which("wimlib-imagex")
    sources = os.path.join(iso_mount, "sources")
    wim_name = next(
        (name for name in ("install.wim", "install.esd")
         if os.path.isfile(os.path.join(sources, name))),
        None,
    )
    if not wim_name:
        return
    if imagex is None:
        raise FlashError("wimlib-imagex not found; install it with: sudo pacman -S wimlib")

    source = os.path.join(sources, wim_name)
    size = os.path.getsize(source)
    done = 0.0
    if size <= WIM_LIMIT:
        log(f"Copying {wim_name} ({size / 1024**3:.2f} GB)...")
        done, _total = _copy_file_progress(
            source, os.path.join(staging, "sources", wim_name), 0.0, float(size), progress
        )
    else:
        log(f"{wim_name} is {size / 1024**3:.2f} GB; splitting for FAT32...")
        done, _total = _split_wim_progress(
            imagex,
            source,
            os.path.join(staging, "sources", wim_name[:-4] + ".swm"),
            size,
            0.0,
            float(size),
            log,
            progress,
        )
    if progress is not None:
        progress(done, done)


def _run_mkisofs_progress(
    command: list[str],
    log: LogCallback,
    progress: ProgressCallback,
    low: float,
    high: float,
    destination: str,
    expected_bytes: int,
) -> None:
    """Run mkisofs, reporting progress from the size of the output file.

    mkisofs/genisoimage do not print percentages, but the destination file
    grows steadily, so poll it every 0.5 s while the process runs. Progress
    falls back gracefully: if the file never grows the bar simply holds at
    ``low`` until the command finishes.
    """
    log(f"> {' '.join(command)}")
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    span = high - low
    while process.poll() is None:
        try:
            size = os.path.getsize(destination)
        except OSError:
            size = 0
        if expected_bytes > 0 and span > 0:
            fraction = min(size / expected_bytes, 1.0)
            progress(low + span * fraction, 1.0)
        time.sleep(0.5)
    assert process.stdout is not None
    for line in process.stdout:
        line = line.strip()
        if line:
            log(f"  {line}")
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
    os.makedirs(os.path.join(staging, "sources"), exist_ok=True)
    log(f"Staging modified image in {staging}...")

    iso_mount = None
    try:
        iso_mount = mount_iso(options.iso_path, log)

        stage_overlay(iso_mount, staging, log)

        # The install image is the bulk of the work: 5%..60%.
        size = 0
        sources = os.path.join(iso_mount, "sources")
        for name in ("install.wim", "install.esd"):
            if os.path.isfile(os.path.join(sources, name)):
                size = os.path.getsize(os.path.join(sources, name))
                break
        total = float(size) or 1.0
        install_image_bytes(
            iso_mount,
            staging,
            log,
            progress=lambda done, _total: progress(0.05 + 0.55 * (done / total), 1.0),
        )
        progress(0.62, 1.0)

        unattend_path = write_unattend(staging, options.unattend_xml)
        log(f"Wrote {unattend_path}")
        progress(0.65, 1.0)

        # Boot images are found in the mounted ISO (real files); the staging
        # tree only holds symlinks, which os.walk does not descend into.
        bios_image = find_boot_image(iso_mount, "boot", "etfsboot.com")
        efi_image = find_boot_image(iso_mount, "efi", "efisys.bin")
        if not bios_image or not efi_image:
            raise FlashError(
                "Boot images (etfsboot.com / efisys.bin) not found in the source ISO"
            )

        tool = shutil.which("mkisofs") or shutil.which("genisoimage")
        if tool is None:
            raise FlashError(
                "mkisofs not found; install it with: sudo pacman -S cdrtools"
            )
        log("Creating bootable ISO with mkisofs (this can take a while)...")
        _run_mkisofs_progress(
            mkisofs_argv(
                tool, staging, destination, ISO_VOLUME_LABEL, bios_image, efi_image
            ),
            log,
            progress,
            0.65,
            0.95,
            destination,
            os.path.getsize(options.iso_path),
        )
    finally:
        if iso_mount:
            dismount_iso(iso_mount, log)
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
