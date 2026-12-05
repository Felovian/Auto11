"""Build a bootable ISO from the modified Windows 11 image (Linux).

The generated ISO contains the same modifications as the USB stick:
all original ISO files, the install image split into .swm chunks when needed,
and the generated autounattend.xml. The image is written with mkisofs
(cdrtools; genisoimage also works) including UDF structures — Windows' boot
code requires UDF, which xorriso cannot write — and El Torito entries for
both BIOS (boot/etfsboot.com) and UEFI (efi/microsoft/boot/efisys.bin), so
the result boots everywhere the original ISO does.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass
from typing import Callable

from .flash import LogCallback, PlatformError, ProgressCallback

ISO_VOLUME_LABEL = "AUTO11_WIN11"
BIOS_BOOT_IMAGE = "boot/etfsboot.com"
EFI_BOOT_IMAGE = "efi/microsoft/boot/efisys.bin"

LogCallbackT = Callable[[str], None]
ProgressCallbackT = Callable[[float, float], None]


@dataclass
class IsoBuildOptions:
    iso_path: str
    destination: str
    unattend_xml: str
    owner_uid: int | None = None
    owner_gid: int | None = None


def mkisofs_argv(
    tool: str,
    staging_dir: str,
    destination: str,
    volume_label: str,
    bios_image: str,
    efi_image: str,
) -> list[str]:
    """Arguments for mkisofs/genisoimage; boot image paths are relative to the
    source tree root (staging_dir).

    - -udf is essential: Windows' boot code (etfsboot.com/CDBOOT) and UEFI
      firmware both expect the UDF structures found in Microsoft's ISOs, and
      xorriso cannot write them.
    - -f follows the symlinks used by the disk-friendly staging overlay.
    - Deliberately no -l: the BIOS boot code searches the plain ISO9660
      namespace case-sensitively for \\BOOTMGR, so those names must stay
      uppercase. Rock Ridge (-r) and Joliet (-J) keep the exact names for
      everything else.
    - Dual El Torito entries: BIOS via etfsboot.com, UEFI via efisys.bin
      (-eltorito-platform efi), matching Microsoft's own ISO layout.
    """
    return [
        tool,
        "-no-emul-boot", "-b", bios_image, "-boot-load-seg", "0", "-boot-load-size", "8",
        "-eltorito-alt-boot", "-eltorito-platform", "efi", "-no-emul-boot", "-b", efi_image,
        "-iso-level", "3", "-udf", "-r", "-J", "-joliet-long", "-D", "-f",
        "-V", volume_label,
        "-o", destination,
        staging_dir,
    ]


def _resolve_case_insensitive(root: str, relative: str) -> str | None:
    current = root
    for part in relative.split("/"):
        if not os.path.isdir(current):
            return None
        match = next(
            (entry for entry in os.listdir(current) if entry.lower() == part.lower()),
            None,
        )
        if match is None:
            return None
        current = os.path.join(current, match)
    return current


def find_boot_image(staging: str, directory: str, filename: str) -> str | None:
    """Locate a boot image inside the staging tree (case-insensitive, ISO9660
    trees may use any letter case) and return its path relative to the staging
    root, or None."""
    base = _resolve_case_insensitive(staging, directory)
    if base is None:
        return None
    for root, _dirs, files in os.walk(base):
        for name in files:
            if name.lower() == filename.lower():
                relative = os.path.relpath(os.path.join(root, name), staging)
                return relative.replace(os.sep, "/")
    return None


def resolve_owner() -> tuple[int, int]:
    """(uid, gid) of the invoking user, even after a pkexec re-exec as root."""
    if "PKEXEC_UID" in os.environ:
        uid = int(os.environ["PKEXEC_UID"])
    else:
        uid = os.getuid()
    try:
        import pwd

        gid = pwd.getpwuid(uid).pw_gid
    except (ImportError, KeyError):
        gid = os.getgid()
    return uid, gid


def required_free_bytes(iso_path: str) -> int:
    """Space needed on top of the source ISO itself.

    The staging overlay holds symlinks instead of file copies; the real disk
    consumers are the split .swm chunks and the resulting ISO, which together
    are roughly the ISO size. Add a margin for filesystem overhead.
    """
    return os.path.getsize(iso_path) + 2 * 1024**3


def ensure_free_space(destination: str, iso_path: str) -> None:
    destination_dir = os.path.dirname(os.path.abspath(destination)) or "/"
    free = shutil.disk_usage(destination_dir).free
    needed = required_free_bytes(iso_path)
    if free < needed:
        raise PlatformError(
            f"Not enough free space in {destination_dir}: need ~{needed / 1024**3:.0f} GB, "
            f"have {free / 1024**3:.0f} GB"
        )


def build(options: IsoBuildOptions, log: LogCallback, progress: ProgressCallback) -> None:
    if os.name == "posix":
        from . import iso_build_linux

        iso_build_linux.build(options, log, progress)
    else:
        raise PlatformError("Creating a modified ISO is currently supported on Linux only.")
