import json
import shutil
import subprocess

import pytest

from auto11 import flatpak_support
from auto11.flash import FlashOptions
from auto11.flash_linux import FlashError, parse_lsblk, validate_device
from auto11.iso_build import IsoBuildOptions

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


def _iso_options(**overrides) -> IsoBuildOptions:
    defaults = dict(
        iso_path="/home/user/Downloads/Win11_auto11.iso",
        destination="/home/user/Downloads/Win11_auto11_modified.iso",
        unattend_xml="<unattend><local-user>alice</local-user></unattend>",
        owner_uid=1000,
        owner_gid=1000,
    )
    defaults.update(overrides)
    return IsoBuildOptions(**defaults)


def test_generate_iso_script_contains_pipeline():
    script = flatpak_support.generate_iso_script(_iso_options())
    assert script.startswith("#!/usr/bin/env bash")
    assert 'ISO="/home/user/Downloads/Win11_auto11.iso"' in script
    assert 'DEST="/home/user/Downloads/Win11_auto11_modified.iso"' in script
    assert "MKISOFS=" in script
    assert "-eltorito-alt-boot" in script
    assert "-eltorito-platform efi" in script
    assert "-udf" in script
    assert "-iname efisys.bin" in script
    assert "wimlib-imagex split" in script
    assert "ln -s \"$SRC_ENTRY\"" in script
    assert "-iso-level 3 -udf" in script
    assert "xorriso" not in script
    assert "-no-emul-toc" not in script
    # No -l: CDBOOT searches for \BOOTMGR case-sensitively in plain ISO9660.
    assert "-joliet-long -l" not in script
    assert 'find "$ISO_MNT" -iname etfsboot.com' in script
    assert "NEEDED=$((ISO_SIZE + 2147483648))" in script
    assert "df -B1 --output=avail" in script
    assert "<local-user>alice</local-user>" in script
    assert 'chown "$UID_:$GID_"' in script
    assert "PROGRESS 620 1000" in script
    assert "start_progress" in script
    assert "stop_progress" in script
    assert flatpak_support.HEREDOC_MARKER in script


def test_generate_iso_script_rejects_reserved_marker():
    with pytest.raises(flatpak_support.FlatpakFlashError):
        flatpak_support.generate_iso_script(
            _iso_options(unattend_xml="x\nAUTO11_UNATTEND_EOF\ny")
        )


def test_generated_host_scripts_pass_bash_syntax_check(tmp_path):
    if shutil.which("bash") is None:
        pytest.skip("bash not available")
    scripts = [
        flatpak_support.generate_flash_script(_options()),
        flatpak_support.generate_iso_script(_iso_options()),
    ]
    for index, script in enumerate(scripts):
        path = tmp_path / f"script-{index}.sh"
        path.write_text(script, encoding="utf-8")
        result = subprocess.run(
            ["bash", "-n", str(path)], capture_output=True, text=True
        )
        assert result.returncode == 0, result.stderr


def _fake_iso_tree(root):
    """Create a small fake ISO tree: boot files plus a tiny install.wim."""
    (root / "boot").mkdir(parents=True)
    (root / "boot" / "etfsboot.com").write_bytes(b"b" * 4096)
    (root / "setup.exe").write_bytes(b"s" * 1024)
    sources = root / "sources"
    sources.mkdir()
    (sources / "boot.wim").write_bytes(b"w" * 2048)
    (sources / "install.wim").write_bytes(b"i" * 8192)
    (root / "autounattend.xml").write_text("<xml/>", encoding="utf-8")


def test_copy_iso_contents_reports_monotonic_byte_progress(tmp_path, monkeypatch):
    from auto11 import flash_linux

    # Small wim takes the plain-copy path; stub the tool check (not installed here).
    monkeypatch.setattr(flash_linux.shutil, "which", lambda name: "/usr/bin/wimlib-imagex" if name == "wimlib-imagex" else None)
    copy_iso_contents = flash_linux.copy_iso_contents

    iso_mount = tmp_path / "iso"
    target = tmp_path / "usb"
    _fake_iso_tree(iso_mount)
    reports = []

    copy_iso_contents(str(iso_mount), str(target), lambda m: None, progress=lambda d, t: reports.append((d, t)))

    # All files copied, autounattend.xml excluded, wim copied whole (small).
    assert (target / "setup.exe").read_bytes() == b"s" * 1024
    assert (target / "boot" / "etfsboot.com").exists()
    assert (target / "sources" / "install.wim").read_bytes() == b"i" * 8192
    assert not (target / "autounattend.xml").exists()

    total = 4096 + 1024 + 2048 + 8192
    assert reports, "progress callback was never called"
    assert reports[-1] == (float(total), float(total))
    done_values = [d for d, _t in reports]
    assert done_values == sorted(done_values), "progress went backwards"
    assert all(0 <= d <= t for d, t in reports)


def test_run_script_parses_progress_lines(monkeypatch):
    calls = []

    class FakeProcess:
        returncode = 0

        def __init__(self):
            self.stdout = iter(["hello\n", "PROGRESS 250 1000\n", "PROGRESS bad line\n", "DONE\n"])

        def wait(self):
            return 0

    monkeypatch.setattr(flatpak_support.subprocess, "Popen", lambda *a, **k: FakeProcess())
    monkeypatch.setattr("os.remove", lambda p: None)
    flatpak_support._run_script("#!/bin/sh\necho hi\n", "test", lambda m: None, progress=lambda d, t: calls.append((d, t)))
    assert calls == [(250.0, 1000.0)]


def test_mkisofs_progress_polls_destination_size(monkeypatch):
    from auto11 import iso_build_linux

    calls = []

    class FakeProcess:
        returncode = 0

        def __init__(self):
            self._polls = iter([None, None])
            self.stdout = iter(["mkisofs: done\n"])

        def poll(self):
            try:
                return next(self._polls)
            except StopIteration:
                return 0

        def __iter__(self):
            return iter(self.stdout)

        def wait(self):
            return 0

    fake_process = FakeProcess()
    monkeypatch.setattr(
        iso_build_linux.subprocess, "Popen", lambda *a, **k: fake_process
    )
    sizes = iter([100, 200, 400])
    monkeypatch.setattr(
        iso_build_linux.os.path,
        "getsize",
        lambda _path: next(sizes, 400),
    )
    monkeypatch.setattr(iso_build_linux.time, "sleep", lambda _s: None)

    iso_build_linux._run_mkisofs_progress(
        ["mkisofs"],
        lambda m: calls.append(("log", m)),
        lambda d, t: calls.append(("prog", d, t)),
        0.65,
        0.95,
        "/tmp/out.iso",
        400,
    )
    percents = [entry[1] for entry in calls if entry[0] == "prog" and len(entry) == 3]
    # size 100/400 -> 0.725, size 200/400 -> 0.80 (0.65 + 0.30 * fraction)
    assert percents == [0.725, 0.80]
    assert ("log", "  mkisofs: done") in calls


def test_run_iso_script_fills_in_owner(monkeypatch):
    from auto11.iso_build import IsoBuildOptions

    captured = {}

    def fake_run_script(script, name, log, progress=None):
        captured["script"] = script

    monkeypatch.setattr(flatpak_support, "_run_script", fake_run_script)
    monkeypatch.setattr("auto11.iso_build.resolve_owner", lambda: (1234, 1234))

    options = IsoBuildOptions(iso_path="/tmp/in.iso", destination="/tmp/out.iso", unattend_xml="<x/>")
    flatpak_support.run_iso_script(options, lambda m: None)

    assert options.owner_uid == 1234
    assert options.owner_gid == 1234
    assert 'UID_="1234"' in captured["script"]
    assert 'GID_="1234"' in captured["script"]
