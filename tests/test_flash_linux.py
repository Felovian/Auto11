import json

import pytest

from auto11 import flatpak_support
from auto11.flash import FlashOptions
from auto11.flash_linux import FlashError, parse_lsblk, validate_device

LSBLK_JSON = json.dumps(
    {
        "blockdevices": [
            {
                "name": "sdb",
                "size": "32026659840",
                "label": "STICK",
                "rm": True,
                "tran": "usb",
                "type": "disk",
            },
            {
                "name": "sda",
                "size": "1000204886016",
                "label": "INTERNAL",
                "rm": False,
                "tran": "sata",
                "type": "disk",
            },
            {
                "name": "sdc",
                "size": "16008645120",
                "label": "CARD",
                "rm": True,
                "tran": "usb",
                "type": "disk",
            },
            {
                "name": "sdd",
                "size": None,
                "label": None,
                "rm": True,
                "tran": "usb",
                "type": "part",
            },
        ]
    }
)


def test_parse_lsblk_returns_only_removable_usb_disks():
    drives = parse_lsblk(LSBLK_JSON)
    assert [drive.name for drive in drives] == ["/dev/sdb", "/dev/sdc"]
    assert drives[0].label == "STICK"
    assert drives[0].total_bytes == 32026659840


def test_parse_lsblk_handles_missing_size_and_label():
    drives = parse_lsblk('{"blockdevices": [{"name": "sde", "rm": true, "tran": "usb", "type": "disk"}]}')
    assert drives[0].label == "NO LABEL"
    assert drives[0].total_bytes == 0


def test_validate_device(monkeypatch):
    monkeypatch.setattr(
        "auto11.flash_linux.os.path.exists", lambda path: path == "/dev/sdz"
    )
    assert validate_device("/dev/sdz") is None
    with pytest.raises(FlashError):
        validate_device("/dev/sdb1")
    with pytest.raises(FlashError):
        validate_device("sdb")
    with pytest.raises(FlashError):
        validate_device("/dev/sdb")


def test_partition_naming():
    assert flatpak_support._partition_for("/dev/sdb") == "/dev/sdb1"
    assert flatpak_support._partition_for("/dev/nvme0n1") == "/dev/nvme0n1p1"


def _options(**overrides) -> FlashOptions:
    defaults = dict(
        drive_name="/dev/sdb",
        iso_path="/home/user/Downloads/Win11.iso",
        unattend_xml="<unattend><local-user>alice</local-user></unattend>",
    )
    defaults.update(overrides)
    return FlashOptions(**defaults)


def test_generate_flash_script_contains_pipeline():
    script = flatpak_support.generate_flash_script(_options())
    assert script.startswith("#!/usr/bin/env bash")
    assert 'DEV="/dev/sdb"' in script
    assert 'PART="/dev/sdb1"' in script
    assert "mkfs.vfat -F32 -n AUTO11" in script
    assert "parted -s \"$DEV\" mklabel gpt" in script
    assert "wimlib-imagex split" in script
    assert "${WIM%.*}" in script
    assert "--exclude='./sources/install.wim'" in script
    assert "<local-user>alice</local-user>" in script
    assert flatpak_support.HEREDOC_MARKER in script


def test_generate_flash_script_rejects_reserved_marker():
    with pytest.raises(flatpak_support.FlatpakFlashError):
        flatpak_support.generate_flash_script(
            _options(unattend_xml="x\nAUTO11_UNATTEND_EOF\ny")
        )
