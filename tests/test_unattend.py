import xml.etree.ElementTree as ET

from auto11.unattend import GENERIC_PRO_KEY, UnattendOptions, build_unattend_xml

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
