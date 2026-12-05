import pytest

from auto11.iso_build import (
    IsoBuildOptions,
    PlatformError,
    find_boot_image,
    required_free_bytes,
    xorriso_argv,
)


def test_xorriso_argv_builds_eltorito_bios_and_uefi_command():
    argv = xorriso_argv(
        "/tmp/staging",
        "/home/user/Downloads/Win11_auto11_modified.iso",
        "AUTO11_WIN11",
        "boot/etfsboot.com",
        "efi/microsoft/boot/efisys.bin",
    )
    assert argv[:2] == ["xorriso", "-as"]
    assert argv[argv.index("-o") + 1] == "/home/user/Downloads/Win11_auto11_modified.iso"
    assert argv[argv.index("-V") + 1] == "AUTO11_WIN11"
    assert argv[argv.index("-b") + 1] == "boot/etfsboot.com"
    assert argv[argv.index("-e") + 1] == "efi/microsoft/boot/efisys.bin"
    assert "-eltorito-alt-boot" in argv
    assert argv.count("-no-emul-boot") == 2
    assert "-boot-load-size" in argv
    assert argv[-1] == "/tmp/staging"


def test_find_boot_image_returns_tree_relative_path(tmp_path):
    target = tmp_path / "efi" / "microsoft" / "boot"
    target.mkdir(parents=True)
    (target / "efisys.bin").write_bytes(b"x")
    assert (
        find_boot_image(str(tmp_path), "efi", "efisys.bin")
        == "efi/microsoft/boot/efisys.bin"
    )


def test_find_boot_image_is_case_insensitive(tmp_path):
    target = tmp_path / "EFI" / "Microsoft" / "Boot"
    target.mkdir(parents=True)
    (target / "EFISYS.BIN").write_bytes(b"x")
    assert (
        find_boot_image(str(tmp_path), "efi", "efisys.bin")
        == "EFI/Microsoft/Boot/EFISYS.BIN"
    )


def test_find_boot_image_missing(tmp_path):
    assert find_boot_image(str(tmp_path), "boot", "etfsboot.com") is None


def test_required_free_space_is_twice_the_iso_plus_1gb(tmp_path):
    iso = tmp_path / "in.iso"
    iso.write_bytes(b"x" * 100)
    assert required_free_bytes(str(iso)) == 200 + 1024**3


def test_build_rejects_unsupported_platform(monkeypatch):
    from auto11 import iso_build

    monkeypatch.setattr(iso_build.os, "name", "nt")
    options = IsoBuildOptions(iso_path="a", destination="b", unattend_xml="c")
    with pytest.raises(PlatformError):
        iso_build.build(options, lambda message: None, lambda done, total: None)
