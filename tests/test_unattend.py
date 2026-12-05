import xml.etree.ElementTree as ET

import pytest

from auto11.unattend import (
    APP_PRESETS,
    GENERIC_PRO_KEY,
    WINGET_ID,
    UnattendOptions,
    build_unattend_xml,
)

NS = {"u": "urn:schemas-microsoft-com:unattend"}


def build(**overrides) -> str:
    defaults = dict(password="s3cret")
    defaults.update(overrides)
    options = UnattendOptions(**defaults)
    return build_unattend_xml(options)


def test_xml_is_well_formed_and_expected_fields_present():
    xml = build()
    root = ET.fromstring(xml)
    oobe = root.find(
        ".//u:component[@name='Microsoft-Windows-Shell-Setup']/u:OOBE", NS
    )
    assert oobe is not None
    assert oobe.findtext("u:HideOnlineAccountScreens", namespaces=NS) == "true"
    assert oobe.findtext("u:HideEULAPage", namespaces=NS) == "true"
    assert oobe.findtext("u:HideOEMRegistrationScreen", namespaces=NS) == "true"


def test_local_account_created_with_admin_group():
    xml = build(username="alice")
    root = ET.fromstring(xml)
    account = root.find(".//u:LocalAccount", NS)
    assert account is not None
    assert account.findtext("u:Name", namespaces=NS) == "alice"
    assert account.findtext("u:Group", namespaces=NS) == "Administrators"
    assert account.findtext(".//u:Value", namespaces=NS) == "s3cret"


def test_bypass_checks_toggle():
    root_with = ET.fromstring(build())
    paths = [c.text for c in root_with.findall(".//u:Path", NS)]
    assert any("BypassTPMCheck" in p for p in paths)
    assert any("BypassSecureBootCheck" in p for p in paths)
    assert any("BypassRAMCheck" in p for p in paths)
    assert any("MoSetup" in p for p in paths)

    root_without = ET.fromstring(
        build(bypass_hardware_checks=False, remove_bloat=False)
    )
    assert root_without.findall(".//u:Path", NS) == []


def test_product_key_optional():
    assert GENERIC_PRO_KEY in build()
    assert "<Key>" not in build(product_key="")


def test_privacy_toggle_changes_protectyourpc():
    root = ET.fromstring(build())
    oobe = root.find(
        ".//u:component[@name='Microsoft-Windows-Shell-Setup']/u:OOBE", NS
    )
    assert oobe.findtext("u:ProtectYourPC", namespaces=NS) == "3"
    permissive = ET.fromstring(build(skip_privacy_questions=False))
    oobe2 = permissive.find(
        ".//u:component[@name='Microsoft-Windows-Shell-Setup']/u:OOBE", NS
    )
    assert oobe2.findtext("u:ProtectYourPC", namespaces=NS) == "1"


def test_special_chars_escaped():
    xml = build(username='a<b>&c', password='p"w')
    root = ET.fromstring(xml)
    account = root.find(".//u:LocalAccount", NS)
    assert account.findtext("u:Name", namespaces=NS) == "a<b>&c"
    assert account.findtext(".//u:Value", namespaces=NS) == 'p"w'


def test_winget_apps_become_first_logon_commands_in_oobe_component():
    apps = ("Valve.Steam", "7zip.7zip")
    root = ET.fromstring(build(winget_apps=apps, remove_bloat=False))
    shell_setup = root.find(
        ".//u:settings[@pass='oobeSystem']/u:component[@name='Microsoft-Windows-Shell-Setup']",
        NS,
    )
    assert shell_setup is not None
    block = shell_setup.find("u:FirstLogonCommands", NS)
    assert block is not None
    commands = block.findall("u:SynchronousCommand", NS)
    assert [c.findtext("u:Order", namespaces=NS) for c in commands] == ["1", "2"]
    assert (
        commands[0].findtext("u:CommandLine", namespaces=NS)
        == "winget install --id Valve.Steam --exact --silent --accept-package-agreements "
        "--accept-source-agreements --disable-interactivity"
    )
    assert commands[1].findtext("u:Description", namespaces=NS) == "Install 7zip"


def test_no_apps_means_no_first_logon_commands():
    # Without bloat removal and with no preset, there is nothing at first logon.
    assert (
        ET.fromstring(build(remove_bloat=False)).find(".//u:FirstLogonCommands", NS)
        is None
    )
    assert (
        ET.fromstring(build(remove_bloat=False, winget_apps=())).find(
            ".//u:FirstLogonCommands", NS
        )
        is None
    )
    # With bloat removal (default) there is exactly the re-run command.
    block = ET.fromstring(build()).find(".//u:FirstLogonCommands", NS)
    assert block is not None
    commands = block.findall("u:SynchronousCommand", NS)
    assert len(commands) == 1
    assert "BloatRemoval.ps1" in commands[0].findtext("u:CommandLine", namespaces=NS)


def test_invalid_winget_app_id_raises():
    with pytest.raises(ValueError):
        build(winget_apps=("bad id; rm -rf",))


def test_all_preset_app_ids_are_valid_winget_ids():
    for apps in APP_PRESETS.values():
        for app_id in apps:
            assert WINGET_ID.match(app_id), app_id


# --- Winhance-style bloat removal -------------------------------------------

BLOAT_NS = {"a11": "urn:auto11:unattend"}


def test_bloat_removal_enabled_by_default():
    xml = build()
    root = ET.fromstring(xml)
    extensions = root.find("a11:Extensions", BLOAT_NS)
    assert extensions is not None
    file_el = extensions.find("a11:File", BLOAT_NS)
    assert file_el is not None
    assert file_el.get("path") == r"C:\ProgramData\Auto11\Scripts\BloatRemoval.ps1"
    assert "Microsoft.WindowsStore" in file_el.text
    assert "Microsoft.GamingApp" in file_el.text
    assert "Remove-AppxProvisionedPackage" in file_el.text
    assert "Recall" in file_el.text
    # Specialize pass extracts and runs the script.
    paths = [c.text for c in root.findall(".//u:Path", NS)]
    assert any("Panther\\unattend.xml" in p for p in paths)
    assert any("BloatRemoval.ps1" in p for p in paths)
    # Specialize registers and fires a background SYSTEM task (never blocks
    # setup synchronously).
    assert any('schtasks /create /f /tn "Auto11-BloatRemoval"' in p for p in paths)
    assert any('/ru SYSTEM' in p and '/rl HIGHEST' in p for p in paths)
    assert any("schtasks /run /tn \"Auto11-BloatRemoval\"" in p for p in paths)
    # First logon re-runs the removal before winget installs.
    descriptions = [c.findtext("u:Description", namespaces=NS)
                    for c in root.findall(".//u:SynchronousCommand", NS)]
    assert any("bloat" in d for d in descriptions if d)


def test_bloat_removal_runs_as_background_scheduled_task():
    """The specialize phase must not run the removal synchronously (it would
    block Windows Setup at 'Installing ...%'); it only registers and fires a
    SYSTEM scheduled task."""
    root = ET.fromstring(build())
    specialize_paths = [c.text or "" for c in
                        root.findall(".//u:settings[@pass='specialize']//u:Path", NS)]
    run_commands = [p for p in specialize_paths
                    if "BloatRemoval.ps1" in p and "schtasks" not in p]
    assert not run_commands, (
        "BloatRemoval.ps1 must not be executed synchronously during specialize"
    )


def test_bloat_removal_task_deletes_itself():
    from auto11.unattend import _bloat_removal_script

    script = _bloat_removal_script()
    assert "schtasks /delete /tn 'Auto11-BloatRemoval' /f" in script
    # The OneDrive uninstaller must never hang setup: capped wait + kill.
    assert "WaitForExit(180000)" in script
    assert "Stop-Process -Id $oneDriveProc.Id -Force" in script
    assert "-Wait | Out-Null" not in script


def test_bloat_removal_disabled_leaves_stock_windows():
    xml = build(remove_bloat=False)
    root = ET.fromstring(xml)
    assert root.find("a11:Extensions", BLOAT_NS) is None
    assert root.find(".//u:settings[@pass='specialize']", NS) is None
    assert "Microsoft.WindowsStore" not in xml


def test_bloat_removal_script_is_cdata_safe_and_complete():
    from auto11.unattend import (
        BLOAT_CAPABILITIES,
        BLOAT_FEATURES,
        BLOAT_PACKAGES,
        _bloat_removal_script,
    )

    script = _bloat_removal_script()
    assert "]]>" not in script
    for package in BLOAT_PACKAGES:
        assert f"'{package}'" in script
    for capability in BLOAT_CAPABILITIES:
        assert f"'{capability}'" in script
    for feature in BLOAT_FEATURES:
        assert f"'{feature}'" in script


def test_extract_script_renders_single_braces():
    from auto11.unattend import _extract_script

    script = _extract_script()
    assert "{{" not in script and "}}" not in script
    assert "foreach( $file in $Document.unattend.Extensions.File ) {" in script
