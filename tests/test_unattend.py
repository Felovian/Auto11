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

    root_without = ET.fromstring(build(bypass_hardware_checks=False))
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
    root = ET.fromstring(build(winget_apps=apps))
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
    root = ET.fromstring(build())
    assert root.find(".//u:FirstLogonCommands", NS) is None
    assert ET.fromstring(build(winget_apps=())).find(".//u:FirstLogonCommands", NS) is None


def test_invalid_winget_app_id_raises():
    with pytest.raises(ValueError):
        build(winget_apps=("bad id; rm -rf",))


def test_all_preset_app_ids_are_valid_winget_ids():
    for apps in APP_PRESETS.values():
        for app_id in apps:
            assert WINGET_ID.match(app_id), app_id
