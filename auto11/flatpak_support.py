"""Flatpak support: run the privileged flash step on the host.

A Flatpak sandbox cannot mount filesystems or write block devices, so inside
Flatpak the GUI generates a self-contained flash script (standard host tools:
parted, mkfs.vfat, wimlib-imagex) and executes it with:

    flatpak-spawn --host pkexec bash <script>

which shows the usual polkit admin prompt on the host.
"""

from __future__ import annotations

import os
import subprocess
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .flash import FlashOptions, LogCallback

IN_FLATPAK = os.path.exists("/.flatpak-info")

HEREDOC_MARKER = "AUTO11_UNATTEND_EOF"


class FlatpakFlashError(RuntimeError):
    pass


def _partition_for(device: str) -> str:
    if device and device[-1].isdigit():
        return device + "p1"
    return device + "1"


def generate_flash_script(options: "FlashOptions") -> str:
    """Render the host-side flash script for the given target and ISO."""
    device = options.drive_name
    iso_path = options.iso_path
    partition = _partition_for(device)
    unattend = options.unattend_xml
    if HEREDOC_MARKER in unattend:
        raise FlatpakFlashError("Unattend XML contains the reserved heredoc marker")

    return f"""#!/usr/bin/env bash
# Auto11 flash script (generated; runs as root on the host)
set -euo pipefail

DEV="{device}"
ISO="{iso_path}"
PART="{partition}"

for tool in mount umount wipefs parted mkfs.vfat tar; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "ERROR: required tool '$tool' not found on the host (Arch/CachyOS: sudo pacman -S dosfstools parted util-linux)"
    exit 3
  fi
done
if ! command -v wimlib-imagex >/dev/null 2>&1; then
  echo "ERROR: wimlib-imagex not found on the host (Arch/CachyOS: sudo pacman -S wimlib)"
  exit 3
fi

if [ ! -e "$DEV" ]; then
  echo "ERROR: device $DEV does not exist"
  exit 4
fi
if [ ! -f "$ISO" ]; then
  echo "ERROR: ISO $ISO does not exist on the host"
  exit 4
fi

echo "Unmounting anything mounted from $DEV..."
umount "$DEV"?* 2>/dev/null || true
umount "$DEV"p?* 2>/dev/null || true

echo "Erasing $DEV and creating a single FAT32 partition..."
wipefs -a "$DEV"
parted -s "$DEV" mklabel gpt mkpart AUTO11 fat32 1MiB 100% set 1 esp on
mkfs.vfat -F32 -n AUTO11 "$PART"

USB_MNT="$(mktemp -d /tmp/auto11-usb.XXXXXX)"
ISO_MNT="$(mktemp -d /tmp/auto11-iso.XXXXXX)"
trap 'umount "$USB_MNT" 2>/dev/null || true; umount "$ISO_MNT" 2>/dev/null || true; rmdir "$USB_MNT" "$ISO_MNT" 2>/dev/null || true' EXIT

echo "Mounting USB partition and ISO..."
mount "$PART" "$USB_MNT"
mount -o loop,ro "$ISO" "$ISO_MNT"

echo "Copying boot files (excluding the oversized install image)..."
tar -C "$ISO_MNT" \\
    --exclude='./sources/install.wim' \\
    --exclude='./sources/install.esd' \\
    --exclude='./autounattend.xml' \\
    -cf - . | tar -C "$USB_MNT" --no-same-owner -xf -

WIM=""
if [ -f "$ISO_MNT/sources/install.wim" ]; then WIM="$ISO_MNT/sources/install.wim"; fi
if [ -f "$ISO_MNT/sources/install.esd" ]; then WIM="$ISO_MNT/sources/install.esd"; fi
if [ -n "$WIM" ]; then
  SIZE=$(stat -c %s "$WIM")
  LIMIT=$((3800 * 1024 * 1024))
  if [ "$SIZE" -gt "$LIMIT" ]; then
    echo "install image is $((SIZE / 1024 / 1024)) MiB; splitting into .swm chunks..."
    wimlib-imagex split "$WIM" "$USB_MNT/sources/$(basename "${{WIM%.*}}").swm" 3800
  else
    echo "Copying install image ($((SIZE / 1024 / 1024)) MiB)..."
    cp "$WIM" "$USB_MNT/sources/"
  fi
fi

cat > "$USB_MNT/autounattend.xml" <<'{HEREDOC_MARKER}'
{unattend}
{HEREDOC_MARKER}
echo "Wrote $USB_MNT/autounattend.xml"

echo "Syncing and unmounting..."
sync
echo "DONE"
"""


def script_cache_path() -> str:
    cache_root = os.path.join(os.path.expanduser("~"), ".cache", "auto11")
    os.makedirs(cache_root, exist_ok=True)
    return os.path.join(cache_root, f"flash-{int(time.time())}.sh")


def run_flash_script(options: "FlashOptions", log: "LogCallback") -> None:
    from . import flash_linux

    flash_linux.validate_device(options.drive_name)

    script_path = script_cache_path()
    with open(script_path, "w", encoding="utf-8") as handle:
        handle.write(generate_flash_script(options))

    command = ["flatpak-spawn", "--host", "pkexec", "bash", script_path]
    log(f"> {' '.join(command)}")
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    )
    assert process.stdout is not None
    for line in process.stdout:
        log(line.rstrip())
    process.wait()
    if process.returncode == 126:
        raise FlatpakFlashError("Admin authorization was cancelled")
    if process.returncode != 0:
        raise FlatpakFlashError(
            f"Host flash script failed (exit {process.returncode}); see the log above"
        )
    os.remove(script_path)
