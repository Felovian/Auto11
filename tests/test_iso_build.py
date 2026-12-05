import pytest

from auto11.iso_build import (
    IsoBuildOptions,
    PlatformError,
    find_boot_image,
    mkisofs_argv,
    required_free_bytes,
)


def test_mkisofs_argv_builds_eltorito_bios_and_uefi_command():
    argv = mkisofs_argv(
        "mkisofs",
        "/tmp/staging",
        "/home/user/Downloads/Win11_auto11_modified.iso",
        "AUTO11_WIN11",
        "boot/etfsboot.com",
        "efi/microsoft/boot/efisys.bin",
    )
    assert argv[0] == "mkisofs"
    assert argv[argv.index("-o") + 1] == "/home/user/Downloads/Win11_auto11_modified.iso"
    assert argv[argv.index("-V") + 1] == "AUTO11_WIN11"
    # Dual El Torito: BIOS via etfsboot.com, UEFI via efisys.bin.
    assert argv.count("-b") == 2
    assert argv[argv.index("-b") + 1] == "boot/etfsboot.com"
    assert "-eltorito-alt-boot" in argv
    assert "-eltorito-platform" in argv
    assert argv[argv.index("-eltorito-platform") + 1] == "efi"
    assert argv.count("-no-emul-boot") == 2
    assert "-boot-load-seg" in argv
    assert "-boot-load-size" in argv
    # -udf is essential: Windows' boot code (CDBOOT) and UEFI firmware both
    # expect UDF structures, which xorriso cannot write.
    assert "-udf" in argv
    # -f follows the symlink staging overlay.
    assert "-f" in argv
    # No -l: the BIOS boot code (etfsboot/CDBOOT) looks for \BOOTMGR
    # case-sensitively in the plain ISO9660 namespace, so names must be
    # uppercase there. Rock Ridge and Joliet keep the exact names.
    assert "-l" not in argv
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


def test_required_free_space_is_iso_plus_2gb(tmp_path):
    iso = tmp_path / "in.iso"
    iso.write_bytes(b"x" * 100)
    assert required_free_bytes(str(iso)) == 100 + 2 * 1024**3


def test_build_rejects_unsupported_platform(monkeypatch):
    from auto11 import iso_build

    monkeypatch.setattr(iso_build.os, "name", "nt")
    options = IsoBuildOptions(iso_path="a", destination="b", unattend_xml="c")
    with pytest.raises(PlatformError):
        iso_build.build(options, lambda message: None, lambda done, total: None)


def test_stage_overlay_symlinks_everything_except_wim_and_unattend(tmp_path):
    from auto11 import iso_build_linux

    iso_mount = tmp_path / "iso"
    iso_mount.mkdir()
    (iso_mount / "boot").mkdir()
    (iso_mount / "boot" / "etfsboot.com").write_bytes(b"b" * 128)
    (iso_mount / "setup.exe").write_bytes(b"s" * 64)
    sources = iso_mount / "sources"
    sources.mkdir()
    (sources / "boot.wim").write_bytes(b"w" * 32)
    (sources / "install.wim").write_bytes(b"i" * 64)
    (iso_mount / "autounattend.xml").write_text("<x/>", encoding="utf-8")

    staging = tmp_path / "staging"
    staging.mkdir()
    (staging / "sources").mkdir()
    iso_build_linux.stage_overlay(str(iso_mount), str(staging), lambda m: None)

    # Real files: symlinked into staging (top-level dirs wholesale, sources
    # per-file so install.wim can be skipped)
    assert (staging / "setup.exe").is_symlink()
    assert (staging / "boot").is_symlink()
    assert (staging / "sources" / "boot.wim").is_symlink()
    # Excluded from staging
    assert not (staging / "autounattend.xml").exists()
    assert not (staging / "sources" / "install.wim").exists()

    # Boot images are found in the mounted ISO (symlinks are not walked).
    from auto11.iso_build import find_boot_image

    bios = find_boot_image(str(iso_mount), "boot", "etfsboot.com")
    efi = find_boot_image(str(iso_mount), "efi", "efisys.bin")
    assert bios == "boot/etfsboot.com"
    assert efi is None  # our fake tree has no efi dir
