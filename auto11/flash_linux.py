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


def _copy_install_wim(
    imagex: str,
    iso_sources: str,
    usb_sources: str,
    wim_name: str,
    log: LogCallback,
) -> None:
    source = os.path.join(iso_sources, wim_name)
    size = os.path.getsize(source)
    if size <= 3800 * 1024 * 1024:
        log(f"Copying {wim_name} ({size / 1024**3:.2f} GB)...")
        shutil.copyfile(source, os.path.join(usb_sources, wim_name))
        return
    log(f"{wim_name} is {size / 1024**3:.2f} GB; splitting for FAT32...")
    _run([imagex, "split", source, os.path.join(usb_sources, wim_name[:-4] + ".swm"), "3800"], log)


def copy_iso_contents(iso_mount: str, usb_mount: str, log: LogCallback) -> None:
    usb_sources = os.path.join(usb_mount, "sources")
    os.makedirs(usb_sources, exist_ok=True)
    imagex = shutil.which("wimlib-imagex")
    iso_sources = os.path.join(iso_mount, "sources")
    for entry in sorted(os.listdir(iso_mount)):
        if entry == "autounattend.xml":
            continue
        source = os.path.join(iso_mount, entry)
        target = os.path.join(usb_mount, entry)
        if os.path.isdir(source):
            shutil.copytree(source, target, dirs_exist_ok=True)
        else:
            shutil.copy2(source, target)
    for wim_name in ("install.wim", "install.esd"):
        source = os.path.join(iso_sources, wim_name)
        if os.path.isfile(source):
            if imagex is None:
                raise FlashError(
                    "wimlib-imagex not found; install it with: sudo pacman -S wimlib"
                )
            _copy_install_wim(imagex, iso_sources, usb_sources, wim_name, log)


def write_unattend(usb_mount: str, unattend_xml: str) -> str:
    path = os.path.join(usb_mount, "autounattend.xml")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(unattend_xml)
    return path


def flash(options: FlashOptions, log: LogCallback, progress: ProgressCallback) -> None:
    device = options.drive_name
    validate_device(device)

    _unmount_all(device, log)
    partition = format_device(device, log)
    usb_mount = os.path.join(MOUNT_ROOT, "usb")
    os.makedirs(usb_mount, exist_ok=True)
    _run(["mount", partition, usb_mount], log)

    iso_mount = mount_iso(options.iso_path, log)
    try:
        log("Copying boot files...")
        copy_iso_contents(iso_mount, usb_mount, log)
    finally:
        dismount_iso(iso_mount, log)

    unattend_path = write_unattend(usb_mount, options.unattend_xml)
    log(f"Wrote {unattend_path}")
    _run(["umount", usb_mount], log)
    _run(["sync"], log)
    progress(1.0, 1.0)
    log("Done! Boot your PC from this stick to start a clean install.")
