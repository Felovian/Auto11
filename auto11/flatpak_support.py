"""Flatpak support: run the privileged flash / ISO-build steps on the host.

A Flatpak sandbox cannot mount filesystems or write block devices, so inside
Flatpak the GUI generates a self-contained script (standard host tools:
parted, mkfs.vfat, wimlib-imagex, mkisofs) and executes it with:

    flatpak-spawn --host pkexec bash <script>

which shows the usual polkit admin prompt on the host.
"""

from __future__ import annotations

import os
import subprocess
import time
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from .flash import FlashOptions, LogCallback
    from .iso_build import IsoBuildOptions

IN_FLATPAK = os.path.exists("/.flatpak-info")

HEREDOC_MARKER = "AUTO11_UNATTEND_EOF"

ProgressCallback = Callable[[float, float], None]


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

# Progress poller: runs in the background, watches a directory grow and
# reports PROGRESS <permille> 1000 lines that the GUI parses into the bar.
POLLER=""
start_progress() {{
  local LO="$1" HI="$2" WATCH="$3" EXPECT="$4"
  (
    while true; do
      CUR=$(du -sb "$WATCH" 2>/dev/null | cut -f1)
      [ -z "$CUR" ] && CUR=0
      if [ "$EXPECT" -le 0 ]; then PCT=$LO; else PCT=$(( LO + (HI - LO) * CUR / EXPECT )); fi
      [ "$PCT" -gt "$HI" ] && PCT=$HI
      [ "$PCT" -lt "$LO" ] && PCT=$LO
      echo "PROGRESS $PCT 1000"
      sleep 2
    done
  ) &
  POLLER=$!
}}
stop_progress() {{
  if [ -n "$POLLER" ]; then
    kill "$POLLER" 2>/dev/null || true
    wait "$POLLER" 2>/dev/null || true
    POLLER=""
  fi
}}
trap 'stop_progress; umount "$USB_MNT" 2>/dev/null || true; umount "$ISO_MNT" 2>/dev/null || true; rmdir "$USB_MNT" "$ISO_MNT" 2>/dev/null || true' EXIT

# Progress poller: runs in the background, watches a directory grow and
# reports PROGRESS <permille> 1000 lines that the GUI parses into the bar.
POLLER=""
start_progress() {{
  local LO="$1" HI="$2" WATCH="$3" EXPECT="$4"
  (
    while true; do
      CUR=$(du -sb "$WATCH" 2>/dev/null | cut -f1)
      [ -z "$CUR" ] && CUR=0
      if [ "$EXPECT" -le 0 ]; then PCT=$LO; else PCT=$(( LO + (HI - LO) * CUR / EXPECT )); fi
      [ "$PCT" -gt "$HI" ] && PCT=$HI
      [ "$PCT" -lt "$LO" ] && PCT=$LO
      echo "PROGRESS $PCT 1000"
      sleep 2
    done
  ) &
  POLLER=$!
}}
stop_progress() {{
  if [ -n "$POLLER" ]; then
    kill "$POLLER" 2>/dev/null || true
    wait "$POLLER" 2>/dev/null || true
    POLLER=""
  fi
}}

echo "Unmounting anything mounted from $DEV..."
umount "$DEV"?* 2>/dev/null || true
umount "$DEV"p?* 2>/dev/null || true

echo "Erasing $DEV and creating a single FAT32 partition..."
wipefs -a "$DEV"
parted -s "$DEV" mklabel gpt mkpart AUTO11 fat32 1MiB 100% set 1 esp on
mkfs.vfat -F32 -n AUTO11 "$PART"

USB_MNT="$(mktemp -d /tmp/auto11-usb.XXXXXX)"
ISO_MNT="$(mktemp -d /tmp/auto11-iso.XXXXXX)"
trap 'stop_progress; umount "$USB_MNT" 2>/dev/null || true; umount "$ISO_MNT" 2>/dev/null || true; rmdir "$USB_MNT" "$ISO_MNT" 2>/dev/null || true' EXIT

echo "Mounting USB partition and ISO..."
mount "$PART" "$USB_MNT"
mount -o loop,ro "$ISO" "$ISO_MNT"

# Expected bytes on the stick: everything except the install image, plus the
# install image itself (copied or split). The poller maps du growth onto
# 10%..85% of the whole flash operation.
CONTENT=$(du -sb --exclude='install.wim' --exclude='install.esd' --exclude='autounattend.xml' "$ISO_MNT" | cut -f1)
WIM_SIZE=0
if [ -f "$ISO_MNT/sources/install.wim" ]; then WIM_SIZE=$(stat -c %s "$ISO_MNT/sources/install.wim"); fi
if [ -f "$ISO_MNT/sources/install.esd" ]; then WIM_SIZE=$(stat -c %s "$ISO_MNT/sources/install.esd"); fi
EXPECT=$((CONTENT + WIM_SIZE))
start_progress 100 850 "$USB_MNT" "$EXPECT"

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
    WIM_LOG=$(mktemp /tmp/auto11-wim.XXXXXX)
    if ! wimlib-imagex split "$WIM" "$USB_MNT/sources/$(basename "${{WIM%.*}}").swm" 3800 >"$WIM_LOG" 2>&1; then
      cat "$WIM_LOG"
      rm -f "$WIM_LOG"
      exit 8
    fi
    tail -1 "$WIM_LOG"
    rm -f "$WIM_LOG"
  else
    echo "Copying install image ($((SIZE / 1024 / 1024)) MiB)..."
    cp "$WIM" "$USB_MNT/sources/"
  fi
fi

stop_progress
echo "PROGRESS 900 1000"

cat > "$USB_MNT/autounattend.xml" <<'{HEREDOC_MARKER}'
{unattend}
{HEREDOC_MARKER}
echo "Wrote $USB_MNT/autounattend.xml"

echo "Syncing and unmounting..."
sync
echo "PROGRESS 1000 1000"
echo "DONE"
"""


def _script_cache_path(name: str) -> str:
    cache_root = os.path.join(os.path.expanduser("~"), ".cache", "auto11")
    os.makedirs(cache_root, exist_ok=True)
    return os.path.join(cache_root, f"{name}-{int(time.time())}.sh")


def script_cache_path() -> str:
    return _script_cache_path("flash")


def _run_script(
    script: str,
    name: str,
    log: "LogCallback",
    progress: ProgressCallback | None = None,
) -> None:
    script_path = _script_cache_path(name)
    with open(script_path, "w", encoding="utf-8") as handle:
        handle.write(script)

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
        line = line.rstrip()
        if progress is not None and line.startswith("PROGRESS "):
            parts = line.split()
            if len(parts) >= 3:
                try:
                    progress(float(parts[1]), float(parts[2]))
                    continue
                except ValueError:
                    pass
        log(line)
    process.wait()
    if process.returncode == 126:
        raise FlatpakFlashError("Admin authorization was cancelled")
    if process.returncode != 0:
        raise FlatpakFlashError(
            f"Host {name} script failed (exit {process.returncode}); see the log above"
        )
    os.remove(script_path)


def run_flash_script(
    options: "FlashOptions",
    log: "LogCallback",
    progress: ProgressCallback | None = None,
) -> None:
    from . import flash_linux

    flash_linux.validate_device(options.drive_name)
    _run_script(generate_flash_script(options), "flash", log, progress)


def generate_iso_script(options: "IsoBuildOptions") -> str:
    """Render the host-side script that builds the bootable modified ISO."""
    iso_path = options.iso_path
    destination = options.destination
    unattend = options.unattend_xml
    if HEREDOC_MARKER in unattend:
        raise FlatpakFlashError("Unattend XML contains the reserved heredoc marker")
    uid = "" if options.owner_uid is None else str(options.owner_uid)
    gid = "" if options.owner_gid is None else str(options.owner_gid)

    return f"""#!/usr/bin/env bash
# Auto11 ISO build script (generated; runs as root on the host)
set -euo pipefail

ISO="{iso_path}"
DEST="{destination}"
VOL="AUTO11_WIN11"
UID_="{uid}"
GID_="{gid}"

for tool in mount umount stat du ln wimlib-imagex; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    echo "ERROR: required tool '$tool' not found on the host (Arch/CachyOS: sudo pacman -S cdrtools wimlib)"
    exit 3
  fi
done
MKISOFS="$(command -v mkisofs || command -v genisoimage || true)"
if [ -z "$MKISOFS" ]; then
  echo "ERROR: mkisofs not found on the host (Arch/CachyOS: sudo pacman -S cdrtools)"
  exit 3
fi

if [ ! -f "$ISO" ]; then
  echo "ERROR: ISO $ISO does not exist on the host"
  exit 4
fi

DEST_DIR="$(dirname "$DEST")"
mkdir -p "$DEST_DIR"
AVAIL=$(df -B1 --output=avail "$DEST_DIR" | tail -1)
ISO_SIZE=$(stat -c %s "$ISO")
NEEDED=$((ISO_SIZE + 2147483648))
if [ "$AVAIL" -lt "$NEEDED" ]; then
  echo "ERROR: not enough free space in $DEST_DIR: need ~$((NEEDED / 1024 / 1024 / 1024)) GB, have $((AVAIL / 1024 / 1024 / 1024)) GB"
  exit 5
fi

# Progress pollers: background helpers that watch a path grow and report
# PROGRESS <permille> 1000 lines that the GUI parses into the bar.
POLLER=""
start_progress() {{
  local LO="$1" HI="$2" WATCH="$3" EXPECT="$4"
  (
    while true; do
      CUR=$(du -sb "$WATCH" 2>/dev/null | cut -f1)
      [ -z "$CUR" ] && CUR=0
      if [ "$EXPECT" -le 0 ]; then PCT=$LO; else PCT=$(( LO + (HI - LO) * CUR / EXPECT )); fi
      [ "$PCT" -gt "$HI" ] && PCT=$HI
      [ "$PCT" -lt "$LO" ] && PCT=$LO
      echo "PROGRESS $PCT 1000"
      sleep 2
    done
  ) &
  POLLER=$!
}}
start_progress_file() {{
  local LO="$1" HI="$2" WATCH="$3" EXPECT="$4"
  (
    while true; do
      CUR=$(stat -c %s "$WATCH" 2>/dev/null || echo 0)
      [ -z "$CUR" ] && CUR=0
      if [ "$EXPECT" -le 0 ]; then PCT=$LO; else PCT=$(( LO + (HI - LO) * CUR / EXPECT )); fi
      [ "$PCT" -gt "$HI" ] && PCT=$HI
      [ "$PCT" -lt "$LO" ] && PCT=$LO
      echo "PROGRESS $PCT 1000"
      sleep 2
    done
  ) &
  POLLER=$!
}}
stop_progress() {{
  if [ -n "$POLLER" ]; then
    kill "$POLLER" 2>/dev/null || true
    wait "$POLLER" 2>/dev/null || true
    POLLER=""
  fi
}}

STAGING=$(mktemp -d "$DEST_DIR/.auto11-iso-XXXXXX")
ISO_MNT=$(mktemp -d /tmp/auto11-iso.XXXXXX)
trap 'stop_progress; umount "$ISO_MNT" 2>/dev/null || true; rmdir "$ISO_MNT" 2>/dev/null || true; rm -rf "$STAGING"' EXIT

echo "Mounting source ISO..."
mount -o loop,ro "$ISO" "$ISO_MNT"

# Disk-friendly staging: symlink everything except the install image, so the
# only real data written before mkisofs runs is the split .swm chunks. This
# roughly halves the peak disk usage compared to a full staging copy.
WIM_SIZE=0
if [ -f "$ISO_MNT/sources/install.wim" ]; then WIM_SIZE=$(stat -c %s "$ISO_MNT/sources/install.wim"); fi
if [ -f "$ISO_MNT/sources/install.esd" ]; then WIM_SIZE=$(stat -c %s "$ISO_MNT/sources/install.esd"); fi

mkdir -p "$STAGING/sources"
echo "Linking unchanged files from the source ISO (no copies)..."
shopt -s nullglob
for ENTRY in "$ISO_MNT"/* "$ISO_MNT"/.[!.]*; do
  NAME=$(basename "$ENTRY")
  if [ "$NAME" = "autounattend.xml" ]; then continue; fi
  if [ "$NAME" = "sources" ] && [ -d "$ENTRY" ]; then
    for SRC_ENTRY in "$ISO_MNT"/sources/*; do
      SRC_NAME=$(basename "$SRC_ENTRY")
      case "$SRC_NAME" in install.wim|install.esd) continue ;; esac
      ln -s "$SRC_ENTRY" "$STAGING/sources/$SRC_NAME"
    done
  else
    ln -s "$ENTRY" "$STAGING/$NAME"
  fi
done
shopt -u nullglob

# The install image is the bulk of the work; du growth of the staging tree
# (the .swm chunks) maps onto 10%..60%.
start_progress 100 600 "$STAGING" "$WIM_SIZE"
WIM=""
if [ -f "$ISO_MNT/sources/install.wim" ]; then WIM="$ISO_MNT/sources/install.wim"; fi
if [ -f "$ISO_MNT/sources/install.esd" ]; then WIM="$ISO_MNT/sources/install.esd"; fi
if [ -n "$WIM" ]; then
  SIZE=$(stat -c %s "$WIM")
  LIMIT=$((3800 * 1024 * 1024))
  if [ "$SIZE" -gt "$LIMIT" ]; then
    echo "install image is $((SIZE / 1024 / 1024)) MiB; splitting into .swm chunks..."
    WIM_LOG=$(mktemp /tmp/auto11-wim.XXXXXX)
    if ! wimlib-imagex split "$WIM" "$STAGING/sources/$(basename "${{WIM%.*}}").swm" 3800 >"$WIM_LOG" 2>&1; then
      cat "$WIM_LOG"
      rm -f "$WIM_LOG"
      exit 8
    fi
    tail -1 "$WIM_LOG"
    rm -f "$WIM_LOG"
  else
    echo "Copying install image ($((SIZE / 1024 / 1024)) MiB)..."
    cp "$WIM" "$STAGING/sources/"
  fi
fi
stop_progress
echo "PROGRESS 620 1000"

cat > "$STAGING/autounattend.xml" <<'{HEREDOC_MARKER}'
{unattend}
{HEREDOC_MARKER}
echo "Wrote $STAGING/autounattend.xml"
echo "PROGRESS 650 1000"

# Boot images live in the mounted ISO; the staging tree only has symlinks.
BIOS_IMG="$(find "$ISO_MNT" -iname etfsboot.com -print -quit)"
EFI_IMG="$(find "$ISO_MNT" -iname efisys.bin -print -quit)"
if [ -z "$BIOS_IMG" ] || [ -z "$EFI_IMG" ]; then
  echo "ERROR: boot images (etfsboot.com / efisys.bin) not found in the source ISO"
  exit 6
fi
BIOS_REL="${{BIOS_IMG#"$ISO_MNT"/}}"
EFI_REL="${{EFI_IMG#"$ISO_MNT"/}}"

echo "Creating bootable ISO with mkisofs (this can take a while)..."
# mkisofs follows the staging symlinks (-f) while the ISO stays mounted.
# -udf is essential: Windows' boot code (CDBOOT) and UEFI firmware both need
# the UDF structures Microsoft's ISOs carry.
# The destination file grows as mkisofs writes; poll it across 65%..95%.
start_progress_file 650 950 "$DEST" "$ISO_SIZE"
"$MKISOFS" -no-emul-boot -b "$BIOS_REL" -boot-load-seg 0 -boot-load-size 8 \\
  -eltorito-alt-boot -eltorito-platform efi -no-emul-boot -b "$EFI_REL" \\
  -iso-level 3 -udf -r -J -joliet-long -D -f \\
  -V "$VOL" -o "$DEST" "$STAGING"
stop_progress
echo "PROGRESS 970 1000"

if [ -n "$UID_" ]; then
  chown "$UID_:$GID_" "$DEST" 2>/dev/null || true
fi

echo "PROGRESS 1000 1000"
echo "DONE"
"""


def run_iso_script(
    options: "IsoBuildOptions",
    log: "LogCallback",
    progress: ProgressCallback | None = None,
) -> None:
    # The host script runs as root; without an explicit owner the resulting
    # ISO would belong to root instead of the user who clicked the button.
    if options.owner_uid is None or options.owner_gid is None:
        from .iso_build import resolve_owner

        uid, gid = resolve_owner()
        if options.owner_uid is None:
            options.owner_uid = uid
        if options.owner_gid is None:
            options.owner_gid = gid
    _run_script(generate_iso_script(options), "iso", log, progress)
