"""Linux backend: enumerate USB sticks and flash a Windows ISO (CachyOS/Arch tested).

Requires root (the app re-launches itself via pkexec) and these system tools:
  sudo pacman -S --needed wimlib dosfstools parted util-linux
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time

from .flash import FlashOptions, LogCallback, ProgressCallback, PlatformError, UsbDrive

MOUNT_ROOT = "/tmp/auto11"


class FlashError(RuntimeError):
    pass


def _run(command: list[str], log: LogCallback, check: bool = True) -> subprocess.CompletedProcess:
    log(f"> {' '.join(command)}")
    result = subprocess.run(command, capture_output=True, text=True, errors="replace")
    output = (result.stdout or "") + (result.stderr or "")
    for line in output.splitlines():
        line = line.strip()
        if line:
            log(f"  {line}")
    if check and result.returncode != 0:
        raise FlashError(f"Command failed (exit {result.returncode}): {' '.join(command)}")
    return result


def parse_lsblk(payload: str) -> list[UsbDrive]:
    data = json.loads(payload)
    drives: list[UsbDrive] = []
    for device in data.get("blockdevices", []):
        if not device.get("rm") or device.get("type") != "disk":
            continue
        if device.get("tran") not in (None, "usb"):
            continue
        size = str(device.get("size", "0"))
        total = int(size) if size.isdigit() else 0
        drives.append(
            UsbDrive(
                name=f"/dev/{device['name']}",
                label=device.get("label") or "NO LABEL",
                total_bytes=total,
            )
        )
    return drives


def list_usb_drives() -> list[UsbDrive]:
    result = subprocess.run(
        ["lsblk", "--json", "--bytes", "-o", "NAME,SIZE,LABEL,RM,TRAN,TYPE"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise FlashError("lsblk failed; is util-linux installed?")
    return parse_lsblk(result.stdout)


def validate_device(device: str) -> None:
    if not re.fullmatch(r"/dev/[a-z0-9]+", device):
        raise FlashError(f"Invalid block device: {device!r}")
    if device.endswith(tuple("0123456789")):
        raise FlashError(f"{device} looks like a partition, not a whole disk")
    if not os.path.exists(device):
        raise FlashError(f"Block device {device} does not exist")


def ensure_root() -> None:
    """Re-exec via pkexec when not running as root."""
    from .flatpak_support import IN_FLATPAK

    if IN_FLATPAK:
        return
    if os.geteuid() == 0:
        return
    env_prefix = ["env"]
    for var in ("DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS"):
        value = os.environ.get(var)
        if value:
            env_prefix.append(f"{var}={value}")
    script = os.path.abspath(sys.argv[0]) if sys.argv[0] else os.path.join(os.getcwd(), "main.py")
    command = ["pkexec", *env_prefix, sys.executable, script]
    try:
        os.execvp("pkexec", command)
    except OSError as exc:
        raise PlatformError(f"Could not elevate with pkexec ({exc}); run with 'sudo -E python3 main.py'") from exc


def _first_partition(device: str) -> str:
    base = os.path.basename(device)
    if re.search(r"\d$", base):
        return device + "p1"
    return device + "1"


def _unmount_all(device: str, log: LogCallback) -> None:
    _run(["umount", f"{device}?*"], log, check=False)
    _run(["umount", f"{device}p?*"], log, check=False)


def format_device(device: str, log: LogCallback) -> str:
    partition = _first_partition(device)
    log(f"Erasing {device} and creating a single FAT32 partition...")
    _run(["wipefs", "-a", device], log)
    _run(["parted", "-s", device, "mklabel", "gpt",
          "mkpart", "AUTO11", "fat32", "1MiB", "100%",
          "set", "1", "esp", "on"], log)
    _run(["mkfs.fat", "-F32", "-n", "AUTO11", partition], log)
    return partition


def mount_iso(iso_path: str, log: LogCallback) -> str:
    iso_mount = os.path.join(MOUNT_ROOT, "iso")
    os.makedirs(iso_mount, exist_ok=True)
    _run(["mount", "-o", "loop,ro", iso_path, iso_mount], log)
    return iso_mount


def dismount_iso(iso_mount: str, log: LogCallback) -> None:
    _run(["umount", iso_mount], log, check=False)


def _copy_file_progress(
    source: str,
    target: str,
    done: float,
    total: float,
    progress,
) -> tuple[float, float]:
    """Copy in 4 MiB chunks, reporting byte progress along the way."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(source, "rb") as src, open(target, "wb") as dst:
        while True:
            chunk = src.read(4 * 1024 * 1024)
            if not chunk:
                break
            dst.write(chunk)
            done += len(chunk)
            if progress is not None and total:
                progress(done, total)
    shutil.copystat(source, target)
    return done, total


def _swm_bytes(directory: str) -> int:
    total = 0
    try:
        for name in os.listdir(directory):
            if name.endswith(".swm"):
                total += os.path.getsize(os.path.join(directory, name))
    except OSError:
        pass
    return total


def _split_wim_progress(
    imagex: str,
    source: str,
    target_swm: str,
    size: int,
    done: float,
    total: float,
    log: LogCallback,
    progress,
) -> tuple[float, float]:
    """Run wimlib split, polling the growing .swm output for progress."""
    output_dir = os.path.dirname(target_swm)
    process = subprocess.Popen(
        [imagex, "split", source, target_swm, "3800"],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    while process.poll() is None:
        if progress is not None and size:
            written = min(_swm_bytes(output_dir), size)
            progress(done + written, total)
        time.sleep(0.5)
    output = process.stdout.read() if process.stdout else ""
    # "Splitting WIM: ... %" updates repeat every few MB; keep only the last
    # one plus everything else (e.g. "Finished splitting" or error text).
    last_update = ""
    for line in (output or "").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("Splitting WIM:"):
            last_update = line
            continue
        log(f"  {line}")
    if last_update:
        log(f"  {last_update}")
    if process.returncode != 0:
        raise FlashError(f"wimlib-imagex split failed (exit {process.returncode})")
    return done + size, total


def _copy_install_wim(
    imagex: str,
    iso_sources: str,
    usb_sources: str,
    wim_name: str,
    log: LogCallback,
    done: float = 0.0,
    total: float = 1.0,
    progress=None,
) -> tuple[float, float]:
    source = os.path.join(iso_sources, wim_name)
    size = os.path.getsize(source)
    if size <= 3800 * 1024 * 1024:
        log(f"Copying {wim_name} ({size / 1024**3:.2f} GB)...")
        return _copy_file_progress(
            source, os.path.join(usb_sources, wim_name), done, total, progress
        )
    log(f"{wim_name} is {size / 1024**3:.2f} GB; splitting for FAT32...")
    return _split_wim_progress(
        imagex,
        source,
        os.path.join(usb_sources, wim_name[:-4] + ".swm"),
        size,
        done,
        total,
        log,
        progress,
    )


def _plan_copy(iso_mount: str) -> list[tuple[str, str, int]]:
    """List every file to copy as (source, relative path, size)."""
    plan: list[tuple[str, str, int]] = []
    for dirpath, _dirnames, filenames in os.walk(iso_mount):
        for name in sorted(filenames):
            if dirpath == iso_mount and name == "autounattend.xml":
                continue
            if dirpath == os.path.join(iso_mount, "sources") and name in (
                "install.wim",
                "install.esd",
            ):
                continue
            source = os.path.join(dirpath, name)
            plan.append((source, os.path.relpath(source, iso_mount), os.path.getsize(source)))
    return plan


def copy_iso_contents(iso_mount: str, usb_mount: str, log: LogCallback, progress=None) -> None:
    """Copy ISO contents (excluding autounattend.xml) to the target tree.

    When ``progress`` is given it receives (bytes_done, bytes_total) covering
    every file including the install image (copy or split).
    """
    usb_sources = os.path.join(usb_mount, "sources")
    os.makedirs(usb_sources, exist_ok=True)
    imagex = shutil.which("wimlib-imagex")
    iso_sources = os.path.join(iso_mount, "sources")

    plan = _plan_copy(iso_mount)
    wim_name = next(
        (name for name in ("install.wim", "install.esd")
         if os.path.isfile(os.path.join(iso_sources, name))),
        None,
    )
    wim_size = (
        os.path.getsize(os.path.join(iso_sources, wim_name)) if wim_name else 0
    )
    total = float(sum(size for _source, _rel, size in plan) + wim_size) or 1.0

    done = 0.0
    for source, relative, size in plan:
        target = os.path.join(usb_mount, relative)
        done, total = _copy_file_progress(source, target, done, total, progress)

    if wim_name:
        if imagex is None:
            raise FlashError(
                "wimlib-imagex not found; install it with: sudo pacman -S wimlib"
            )
        done, total = _copy_install_wim(
            imagex, iso_sources, usb_sources, wim_name, log, done, total, progress
        )
    if progress is not None:
        progress(total, total)


def write_unattend(usb_mount: str, unattend_xml: str) -> str:
    path = os.path.join(usb_mount, "autounattend.xml")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(unattend_xml)
    return path


def flash(options: FlashOptions, log: LogCallback, progress: ProgressCallback) -> None:
    device = options.drive_name
    validate_device(device)
    progress(0.0, 1.0)

    _unmount_all(device, log)
    partition = format_device(device, log)
    progress(0.05, 1.0)
    usb_mount = os.path.join(MOUNT_ROOT, "usb")
    os.makedirs(usb_mount, exist_ok=True)
    _run(["mount", partition, usb_mount], log)

    iso_mount = mount_iso(options.iso_path, log)
    try:
        log("Copying boot files...")
        copy_iso_contents(
            iso_mount,
            usb_mount,
            log,
            progress=lambda done, total: progress(
                0.05 + 0.8 * (done / total) if total else 0.05, 1.0
            ),
        )
    finally:
        dismount_iso(iso_mount, log)
    progress(0.9, 1.0)

    unattend_path = write_unattend(usb_mount, options.unattend_xml)
    log(f"Wrote {unattend_path}")
    _run(["umount", usb_mount], log)
    _run(["sync"], log)
    progress(1.0, 1.0)
    log("Done! Boot your PC from this stick to start a clean install.")
