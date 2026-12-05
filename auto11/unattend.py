"""Generate an autounattend.xml for a clean, unattended Windows 11 install."""

from __future__ import annotations

import re
from dataclasses import dataclass
from xml.sax.saxutils import escape

from .windows_apps import ONEDRIVE_APPX_ID, ONEDRIVE_ID, split_selection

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


# Built-in Windows apps removed during setup, mirroring the default bloat
# list used by Winhance / UnattendedWinstall (https://github.com/memstechtips).
# Note: this includes Microsoft Store, Camera, Paint, Photos and Sound
# Recorder — that is the "Winhance default" depth the user opted into.
BLOAT_PACKAGES: tuple[str, ...] = (
    "Microsoft.Microsoft3DViewer",
    "Microsoft.MixedReality.Portal",
    "Microsoft.BingSearch",
    "Microsoft.BingNews",
    "Microsoft.BingWeather",
    "Microsoft.WindowsCamera",
    "Clipchamp.Clipchamp",
    "Microsoft.WindowsAlarms",
    "Microsoft.549981C3F5F10",
    "Microsoft.GetHelp",
    "Microsoft.Windows.DevHome",
    "MicrosoftCorporationII.MicrosoftFamily",
    "microsoft.windowscommunicationsapps",
    "Microsoft.SkypeApp",
    "MSTeams",
    "Microsoft.WindowsFeedbackHub",
    "Microsoft.WindowsMaps",
    "Microsoft.MicrosoftOfficeHub",
    "Microsoft.OutlookForWindows",
    "Microsoft.MSPaint",
    "Microsoft.Paint",
    "Microsoft.Windows.Photos",
    "Microsoft.People",
    "Microsoft.PowerAutomateDesktop",
    "MicrosoftCorporationII.QuickAssist",
    "Microsoft.MicrosoftSolitaireCollection",
    "Microsoft.GamingApp",
    "Microsoft.XboxApp",
    "Microsoft.XboxIdentityProvider",
    "Microsoft.XboxGameOverlay",
    "Microsoft.Xbox.TCUI",
    "Microsoft.XboxGamingOverlay",
    "Microsoft.WindowsStore",
    "Microsoft.ZuneMusic",
    "Microsoft.ZuneVideo",
    "Microsoft.WindowsSoundRecorder",
    "Microsoft.MicrosoftStickyNotes",
    "Microsoft.Getstarted",
    "Microsoft.Todos",
    "Microsoft.YourPhone",
    "Microsoft.Copilot",
    "Microsoft.Windows.Ai.Copilot.Provider",
    "Microsoft.Copilot_8wekyb3d8bbwe",
    "Microsoft.Office.OneNote",
)

# Legacy capabilities (matched as name prefixes, like Winhance does).
BLOAT_CAPABILITIES: tuple[str, ...] = (
    "Microsoft.Windows.PowerShell.ISE",
    "App.Support.QuickAssist",
    "App.StepsRecorder",
    "Microsoft.Windows.WordPad",
    "Microsoft.Windows.MSPaint",
)

BLOAT_FEATURES: tuple[str, ...] = ("Recall",)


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
    remove_bloat: bool = True
    # Flat list of built-in ids to remove; None = the full Winhance default.
    bloat_selection: tuple[str, ...] | None = None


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


def _ps_list(items: tuple[str, ...], indent: str = "    ") -> str:
    return "\n".join(f"{indent}'{item}'" for item in items)


def _onedrive_removal_block() -> str:
    """PowerShell for OneDrive, which is not a plain Appx package.

    Mirrors UnattendedWinstall's OneDriveRemoval.ps1: uninstall via the
    registry UninstallString (HKLM system-wide install, HKCU per-user
    install), fall back to the OneDriveSetup.exe /uninstall entry points,
    then clean up registry keys, AppData, shortcuts, scheduled tasks and
    system files. User files in %USERPROFILE%\\OneDrive are preserved.
    """
    return r"""Write-Log 'Removing OneDrive (desktop client)...'
Stop-Process -Name 'OneDrive' -Force -ErrorAction SilentlyContinue
$oneDriveUninstallKeys = @(
    'HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\OneDriveSetup.exe',
    'HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\OneDriveSetup.exe'
)
foreach ($oneDriveKey in $oneDriveUninstallKeys) {
    $oneDriveQuery = reg.exe query $oneDriveKey /v UninstallString 2>$null
    if ($LASTEXITCODE -eq 0 -and $oneDriveQuery) {
        $oneDriveLine = $oneDriveQuery | Where-Object { $_ -match 'UninstallString' } | Select-Object -First 1
        if ($oneDriveLine -match 'REG_SZ\s+(.+)') {
            $oneDriveCommand = $matches[1].Trim()
            Write-Log "OneDrive uninstaller: $oneDriveCommand"
            if ($oneDriveCommand -match '^"([^"]+)"(.*)') {
                $oneDriveProc = Start-Process -FilePath $matches[1] -ArgumentList $matches[2].Trim() -WindowStyle Hidden -PassThru
                # Never wait forever: if the uninstaller stalls (hidden dialog),
                # kill it after 3 minutes and move on to the cleanup steps.
                $null = $oneDriveProc.WaitForExit(180000)
                if (-not $oneDriveProc.HasExited) {
                    Write-Log 'OneDrive uninstaller timed out; killing it'
                    Stop-Process -Id $oneDriveProc.Id -Force -ErrorAction SilentlyContinue
                }
            } else {
                cmd.exe /c $oneDriveCommand 2>&1 | Out-Null
            }
            Stop-Process -Name 'OneDrive' -Force -ErrorAction SilentlyContinue
        }
    }
}
foreach ($oneDriveSetup in @(
    "$env:SystemRoot\System32\OneDriveSetup.exe",
    "$env:SystemRoot\SysWOW64\OneDriveSetup.exe",
    "$env:LOCALAPPDATA\Microsoft\OneDrive\OneDriveSetup.exe"
)) {
    if (Test-Path $oneDriveSetup) {
        Write-Log "Running OneDrive uninstaller: $oneDriveSetup /uninstall"
        $oneDriveProc = Start-Process -FilePath $oneDriveSetup -ArgumentList '/uninstall' -WindowStyle Hidden -PassThru
        $null = $oneDriveProc.WaitForExit(180000)
        if (-not $oneDriveProc.HasExited) {
            Write-Log 'OneDrive uninstaller timed out; killing it'
            Stop-Process -Id $oneDriveProc.Id -Force -ErrorAction SilentlyContinue
        }
    }
}
Stop-Process -Name 'OneDrive' -Force -ErrorAction SilentlyContinue
foreach ($oneDriveRegKey in @(
    'HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\OneDriveSetup.exe',
    'HKCU\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\OneDriveSetup.exe',
    'HKLM\SOFTWARE\Microsoft\OneDrive',
    'HKLM\SOFTWARE\WOW6432Node\Microsoft\OneDrive',
    'HKCU\SOFTWARE\Microsoft\OneDrive'
)) {
    reg.exe delete $oneDriveRegKey /f 2>&1 | Out-Null
}
foreach ($oneDrivePath in @(
    "$env:LOCALAPPDATA\Microsoft\OneDrive",
    "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\OneDrive.lnk",
    'C:\ProgramData\Microsoft\Windows\Start Menu\Programs\OneDrive.lnk',
    'C:\Windows\System32\OneDriveSetup.exe',
    'C:\Windows\SysWOW64\OneDriveSetup.exe',
    'C:\Program Files\Microsoft OneDrive',
    'C:\ProgramData\Microsoft OneDrive'
)) {
    if (Test-Path $oneDrivePath) {
        Remove-Item $oneDrivePath -Recurse -Force -ErrorAction SilentlyContinue
        Write-Log "Removed: $oneDrivePath"
    }
}
Get-ScheduledTask -TaskName 'OneDrive*' -ErrorAction SilentlyContinue |
    Unregister-ScheduledTask -Confirm:$false -ErrorAction SilentlyContinue
Write-Log 'OneDrive removal finished.'
"""


def _bloat_removal_script(
    packages: tuple[str, ...] | None = None,
    capabilities: tuple[str, ...] | None = None,
    features: tuple[str, ...] | None = None,
) -> str:
    if packages is None or capabilities is None or features is None:
        default_pkgs, default_caps, default_feats = split_selection(None)
        if packages is None:
            packages = default_pkgs
        if capabilities is None:
            capabilities = default_caps
        if features is None:
            features = default_feats
    """PowerShell that removes the Winhance-style default bloat list.

    Idempotent and non-fatal: every step continues past errors and logs to
    C:\\ProgramData\\Auto11\\Logs\\BloatRemoval.log so problems can be
    diagnosed from the installed machine. Runs as SYSTEM during specialize
    and again at first logon (catches apps the Store installs later).

    ``packages`` may contain the special "OneDrive" id, which is not an Appx
    package — it triggers the dedicated OneDrive uninstaller section and adds
    the OneDriveSync Appx package to the sweep.
    """
    onedrive_selected = ONEDRIVE_ID in packages
    appx_packages = tuple(p for p in packages if p != ONEDRIVE_ID)
    if onedrive_selected:
        appx_packages = appx_packages + (ONEDRIVE_APPX_ID,)
    onedrive_block = _onedrive_removal_block() if onedrive_selected else ""
    if onedrive_block:
        onedrive_block = "\n" + onedrive_block.rstrip() + "\n"
    return f"""$ErrorActionPreference = 'SilentlyContinue'

$LogDir = 'C:\\ProgramData\\Auto11\\Logs'
New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
$LogFile = Join-Path $LogDir 'BloatRemoval.log'

function Write-Log([string]$Message) {{
    "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') - $Message" | Out-File -FilePath $LogFile -Append
    Write-Output $Message
}}

Write-Log '=== Auto11 bloat removal (Winhance-style default list) ==='

$packages = @(
{_ps_list(appx_packages)}
)

Write-Log 'Removing provisioned packages...'
Get-AppxProvisionedPackage -Online |
    Where-Object {{ $_.DisplayName -in $packages }} |
    ForEach-Object {{
        Write-Log "Provisioned: $($_.DisplayName)"
        Remove-AppxProvisionedPackage -Online -PackageName $_.PackageName | Out-Null
    }}

Write-Log 'Removing installed packages for all users...'
Get-AppxPackage -AllUsers |
    Where-Object {{ $_.Name -in $packages }} |
    Select-Object -Unique Name, PackageFullName |
    ForEach-Object {{
        Write-Log "Package: $($_.Name)"
        Remove-AppxPackage -Package $_.PackageFullName -AllUsers | Out-Null
    }}

$capabilities = @(
{_ps_list(capabilities)}
)

Write-Log 'Removing legacy capabilities...'
$allCapabilities = Get-WindowsCapability -Online
foreach ($capability in $capabilities) {{
    $allCapabilities |
        Where-Object {{ $_.Name -like "$capability*" -and $_.State -eq 'Installed' }} |
        ForEach-Object {{
            Write-Log "Capability: $($_.Name)"
            Remove-WindowsCapability -Online -Name $_.Name | Out-Null
        }}
}}

$features = @(
{_ps_list(features)}
)

Write-Log 'Disabling optional features...'
foreach ($feature in $features) {{
    $info = Get-WindowsOptionalFeature -Online -FeatureName $feature
    if ($info -and $info.State -eq 'Enabled') {{
        Write-Log "Feature: $feature"
        Disable-WindowsOptionalFeature -Online -FeatureName $feature -NoRestart | Out-Null
    }}
}}

{onedrive_block}
Write-Log 'Bloat removal finished.'
# One-shot: remove the scheduled task so future logons are untouched (apps
# the user reinstalls later stay installed).
schtasks /delete /tn 'Auto11-BloatRemoval' /f 2>$null
"""


def _extract_script() -> str:
    return """param(
    [xml] $Document
);

$scriptsDir = 'C:\\ProgramData\\Auto11\\Scripts\\';
foreach( $file in $Document.unattend.Extensions.File ) {
    $path = [System.Environment]::ExpandEnvironmentVariables( $file.GetAttribute( 'path' ) );
    if( $path.StartsWith( $scriptsDir ) ) {
        mkdir -Path $scriptsDir -ErrorAction 'SilentlyContinue';
    }
    $encoding = [System.Text.Encoding]::UTF8;
    [System.IO.File]::WriteAllBytes( $path, ( $encoding.GetPreamble() + $encoding.GetBytes( $file.InnerText.Trim() ) ) );
}
"""


def _specialize_block() -> str:
    return f"""  <settings pass="specialize">
    <component name="Microsoft-Windows-Deployment" processorArchitecture="amd64" publicKeyToken="{PRO}" language="neutral" versionScope="nonSxS">
      <RunSynchronous>
        <RunSynchronousCommand wcm:action="add">
          <Order>1</Order>
          <Description>Extract Auto11 scripts embedded in this answer file</Description>
          <Path>powershell.exe -NoProfile -WindowStyle Hidden -Command "$xml = [xml]::new(); $xml.Load('C:\\Windows\\Panther\\unattend.xml'); $sb = [scriptblock]::Create( $xml.unattend.Extensions.ExtractScript ); Invoke-Command -ScriptBlock $sb -ArgumentList $xml;"</Path>
        </RunSynchronousCommand>
        <RunSynchronousCommand wcm:action="add">
          <Order>2</Order>
          <Description>Register Auto11 bloat removal as a SYSTEM task (does not block setup)</Description>
          <Path>schtasks /create /f /tn "Auto11-BloatRemoval" /tr "powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File C:\\ProgramData\\Auto11\\Scripts\\BloatRemoval.ps1" /sc onlogon /ru SYSTEM /rl HIGHEST</Path>
        </RunSynchronousCommand>
        <RunSynchronousCommand wcm:action="add">
          <Order>3</Order>
          <Description>Start Auto11 bloat removal in the background</Description>
          <Path>schtasks /run /tn "Auto11-BloatRemoval"</Path>
        </RunSynchronousCommand>
      </RunSynchronous>
    </component>
  </settings>"""


def _extensions_block(script: str) -> str:
    if "]]" ">" in script:
        raise ValueError("Bloat removal script must not contain CDATA terminator ']]>'")
    return f"""  <Extensions xmlns="urn:auto11:unattend">
    <ExtractScript>
{_extract_script().rstrip()}
    </ExtractScript>
    <File path="C:\\ProgramData\\Auto11\\Scripts\\BloatRemoval.ps1"><![CDATA[
{script.rstrip()}
]]></File>
  </Extensions>"""


def _first_logon_block(
    apps: tuple[str, ...], rerun_bloat: bool = False
) -> str:
    commands: list[tuple[str, str]] = []  # (command, description)
    if rerun_bloat:
        commands.append(
            (
                'powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass '
                '-File "C:\\ProgramData\\Auto11\\Scripts\\BloatRemoval.ps1"',
                "Re-run Auto11 bloat removal (catches apps installed at first logon)",
            )
        )
    for app_id in apps:
        if not WINGET_ID.match(app_id):
            raise ValueError(f"Invalid winget app id: {app_id!r}")
        commands.append(
            (
                f"winget install --id {app_id} --exact --silent "
                "--accept-package-agreements --accept-source-agreements --disable-interactivity",
                f"Install {app_id.split('.')[-1]}",
            )
        )
    if not commands:
        return ""
    lines = ["      <FirstLogonCommands>"]
    for order, (command, description) in enumerate(commands, start=1):
        lines.append(
            f'''        <SynchronousCommand wcm:action="add">
          <Order>{order}</Order>
          <CommandLine>{escape(command)}</CommandLine>
          <Description>{escape(description)}</Description>
        </SynchronousCommand>'''
        )
    lines.append("      </FirstLogonCommands>")
    return "\n".join(lines)


def build_unattend_xml(options: UnattendOptions) -> str:
    key_block = _product_key_block(options)
    bypass_block = _bypass_block() if options.bypass_hardware_checks else ""
    first_logon_block = _first_logon_block(
        options.winget_apps, rerun_bloat=options.remove_bloat
    )
    specialize_block = _specialize_block() if options.remove_bloat else ""
    extensions_block = ""
    if options.remove_bloat:
        packages, capabilities, features = split_selection(options.bloat_selection)
        extensions_block = _extensions_block(
            _bloat_removal_script(packages, capabilities, features)
        )
    extensions_block = f"\n{extensions_block}" if extensions_block else ""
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
{specialize_block}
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
  </settings>{extensions_block}
</unattend>
"""
