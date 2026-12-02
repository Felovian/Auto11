"""Generate an autounattend.xml for a clean, unattended Windows 11 install."""

from __future__ import annotations

import re
from dataclasses import dataclass
from xml.sax.saxutils import escape

PRO = "31bf3856ad364e35"
WCM = "http://schemas.microsoft.com/WMIConfig/2002/State"

# Generic installer keys (activate nothing, but pre-select the edition).
GENERIC_PRO_KEY = "VK7JG-NPHTM-C97JM-9MPGT-3V66T"

WINGET_ID = re.compile(r"^[A-Za-z0-9.]+$")

# winget package ids installed after first login for each preset.
APP_PRESETS: dict[str, tuple[str, ...]] = {
    "Minimal": (),
    "Gaming": (
        "Valve.Steam",
        "Discord.Discord",
        "EpicGames.EpicGamesLauncher",
        "GOG.Galaxy",
        "Guru3D.Afterburner",
    ),
    "Student": (
        "TheDocumentFoundation.LibreOffice",
        "7zip.7zip",
        "VideoLAN.VLC",
        "Zoom.Zoom",
        "SumatraPDF.SumatraPDF",
        "Obsidian.Obsidian",
    ),
    "Creative": (
        "GIMP.GIMP",
        "KDE.Krita",
        "Inkscape.Inkscape",
        "BlenderFoundation.Blender",
        "Audacity.Audacity",
        "OBSProject.OBSStudio",
        "BlackmagicDesign.DaVinciResolve",
    ),
}


@dataclass
class UnattendOptions:
    username: str = "user"
    password: str = ""
    display_name: str = "User"
    bypass_hardware_checks: bool = True
    skip_privacy_questions: bool = True
    hide_wireless_setup: bool = False
    locale: str = "en-US"
    keyboard_layout: str = "0409:00000409"
    product_key: str = GENERIC_PRO_KEY
    winget_apps: tuple[str, ...] = ()


BYPASS_COMMANDS = [
    ("BypassTPMCheck", r"HKLM\SYSTEM\Setup\LabConfig"),
    ("BypassSecureBootCheck", r"HKLM\SYSTEM\Setup\LabConfig"),
    ("BypassRAMCheck", r"HKLM\SYSTEM\Setup\LabConfig"),
    (
        "AllowUpgradesWithUnsupportedTPMOrCPU",
        r"HKLM\SYSTEM\Setup\MoSetup",
    ),
]


def _locale_block(tag: str, options: UnattendOptions) -> str:
    layout = options.keyboard_layout
    return f"""        <{tag}>
          <SetupUILanguage>
            <UILanguage>{escape(options.locale)}</UILanguage>
          </SetupUILanguage>
          <InputLocale>{escape(layout)}</InputLocale>
          <SystemLocale>{escape(options.locale)}</SystemLocale>
          <UILanguage>{escape(options.locale)}</UILanguage>
          <UserLocale>{escape(options.locale)}</UserLocale>
        </{tag}>"""


def _bypass_block() -> str:
    lines = ["      <RunSynchronous>"]
    for order, (value, key) in enumerate(BYPASS_COMMANDS, start=1):
        lines.append(
            f"""        <RunSynchronousCommand wcm:action="add">
          <Order>{order}</Order>
          <Path>reg add {key} /v {value} /t REG_DWORD /d 1 /f</Path>
        </RunSynchronousCommand>"""
        )
    lines.append("      </RunSynchronous>")
    return "\n".join(lines)


def _product_key_block(options: UnattendOptions) -> str:
    if not options.product_key:
        return ""
    return f"""      <ProductKey>
        <Key>{escape(options.product_key)}</Key>
        <WillShowUI>OnError</WillShowUI>
      </ProductKey>"""


def _first_logon_block(apps: tuple[str, ...]) -> str:
    if not apps:
        return ""
    lines = ["      <FirstLogonCommands>"]
    for order, app_id in enumerate(apps, start=1):
        if not WINGET_ID.match(app_id):
            raise ValueError(f"Invalid winget app id: {app_id!r}")
        command = (
            f"winget install --id {app_id} --exact --silent "
            "--accept-package-agreements --accept-source-agreements --disable-interactivity"
        )
        lines.append(
            f'''        <SynchronousCommand wcm:action="add">
          <Order>{order}</Order>
          <CommandLine>{escape(command)}</CommandLine>
          <Description>Install {escape(app_id.split(".")[-1])}</Description>
        </SynchronousCommand>'''
        )
    lines.append("      </FirstLogonCommands>")
    return "\n".join(lines)


def build_unattend_xml(options: UnattendOptions) -> str:
    key_block = _product_key_block(options)
    bypass_block = _bypass_block() if options.bypass_hardware_checks else ""
    first_logon_block = _first_logon_block(options.winget_apps)
    protect = "3" if options.skip_privacy_questions else "1"
    username = escape(options.username)
    password = escape(options.password)
    display = escape(options.display_name)

    return f"""<?xml version="1.0" encoding="utf-8"?>
<unattend xmlns="urn:schemas-microsoft-com:unattend" xmlns:wcm="{WCM}">
  <settings pass="windowsPE">
    <component name="Microsoft-Windows-International-Core-WinPE" processorArchitecture="amd64" publicKeyToken="{PRO}" language="neutral" versionScope="nonSxS">
{_locale_block("International-Core-WinPE", options)}
    </component>
    <component name="Microsoft-Windows-Setup" processorArchitecture="amd64" publicKeyToken="{PRO}" language="neutral" versionScope="nonSxS">
{bypass_block}
      <UserData>
        <AcceptEula>true</AcceptEula>
{key_block}
      </UserData>
    </component>
  </settings>
  <settings pass="oobeSystem">
    <component name="Microsoft-Windows-International-Core" processorArchitecture="amd64" publicKeyToken="{PRO}" language="neutral" versionScope="nonSxS">
      <InputLocale>{escape(options.keyboard_layout)}</InputLocale>
      <SystemLocale>{escape(options.locale)}</SystemLocale>
      <UILanguage>{escape(options.locale)}</UILanguage>
      <UserLocale>{escape(options.locale)}</UserLocale>
    </component>
    <component name="Microsoft-Windows-Shell-Setup" processorArchitecture="amd64" publicKeyToken="{PRO}" language="neutral" versionScope="nonSxS">
      <OOBE>
        <HideEULAPage>true</HideEULAPage>
        <HideOEMRegistrationScreen>true</HideOEMRegistrationScreen>
        <HideOnlineAccountScreens>true</HideOnlineAccountScreens>
        <HideWirelessSetupInOOBE>{str(options.hide_wireless_setup).lower()}</HideWirelessSetupInOOBE>
        <ProtectYourPC>{protect}</ProtectYourPC>
      </OOBE>
      <UserAccounts>
        <LocalAccounts>
          <LocalAccount wcm:action="add">
            <Name>{username}</Name>
            <Group>Administrators</Group>
            <DisplayName>{display}</DisplayName>
            <Description>Created by Auto11</Description>
            <Password>
              <Value>{password}</Value>
              <PlainText>true</PlainText>
            </Password>
          </LocalAccount>
        </LocalAccounts>
      </UserAccounts>
{first_logon_block}
    </component>
  </settings>
</unattend>
"""
