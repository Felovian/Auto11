"""Catalog of built-in Windows programs that can be removed during setup.

Shown in the "Choose Windows apps to remove" dialog, Winhance-style: three
groups (Windows Apps, Legacy Capabilities, Optional Features), each entry a
(display name, removal id) pair. The ids are Appx package names, Windows
capability names and optional feature names respectively — the same set the
Winhance / UnattendedWinstall default removal list uses
(https://github.com/memstechtips/Winhance).
"""

from __future__ import annotations

# (display name, Appx package name)
WINDOWS_APPS: tuple[tuple[str, str], ...] = (
    ("3D Viewer", "Microsoft.Microsoft3DViewer"),
    ("Mixed Reality Portal", "Microsoft.MixedReality.Portal"),
    ("Bing Search", "Microsoft.BingSearch"),
    ("Microsoft News", "Microsoft.BingNews"),
    ("MSN Weather", "Microsoft.BingWeather"),
    ("Camera", "Microsoft.WindowsCamera"),
    ("Clipchamp", "Clipchamp.Clipchamp"),
    ("Alarms & Clock", "Microsoft.WindowsAlarms"),
    ("Cortana", "Microsoft.549981C3F5F10"),
    ("Get Help", "Microsoft.GetHelp"),
    ("Dev Home", "Microsoft.Windows.DevHome"),
    ("Microsoft Family Safety", "MicrosoftCorporationII.MicrosoftFamily"),
    ("Mail and Calendar", "microsoft.windowscommunicationsapps"),
    ("Skype", "Microsoft.SkypeApp"),
    ("Microsoft Teams", "MSTeams"),
    ("Feedback Hub", "Microsoft.WindowsFeedbackHub"),
    ("Maps", "Microsoft.WindowsMaps"),
    ("Microsoft 365 (Office Hub)", "Microsoft.MicrosoftOfficeHub"),
    ("Outlook for Windows", "Microsoft.OutlookForWindows"),
    ("Paint 3D", "Microsoft.MSPaint"),
    ("Paint", "Microsoft.Paint"),
    ("Photos", "Microsoft.Windows.Photos"),
    ("People", "Microsoft.People"),
    ("Power Automate", "Microsoft.PowerAutomateDesktop"),
    ("Quick Assist", "MicrosoftCorporationII.QuickAssist"),
    ("Solitaire Collection", "Microsoft.MicrosoftSolitaireCollection"),
    ("Xbox Console Companion", "Microsoft.GamingApp"),
    ("Xbox App (legacy)", "Microsoft.XboxApp"),
    ("Xbox Identity Provider", "Microsoft.XboxIdentityProvider"),
    ("Xbox Game Bar Plugin", "Microsoft.XboxGameOverlay"),
    ("Xbox Live In-Game Experience", "Microsoft.Xbox.TCUI"),
    ("Xbox Game Bar", "Microsoft.XboxGamingOverlay"),
    ("Microsoft Store", "Microsoft.WindowsStore"),
    ("Media Player", "Microsoft.ZuneMusic"),
    ("Movies & TV", "Microsoft.ZuneVideo"),
    ("Sound Recorder", "Microsoft.WindowsSoundRecorder"),
    ("Sticky Notes", "Microsoft.MicrosoftStickyNotes"),
    ("Tips", "Microsoft.Getstarted"),
    ("To Do", "Microsoft.Todos"),
    ("Phone Link", "Microsoft.YourPhone"),
    ("Copilot", "Microsoft.Copilot"),
    ("Copilot Provider", "Microsoft.Windows.Ai.Copilot.Provider"),
    ("Copilot (legacy package)", "Microsoft.Copilot_8wekyb3d8bbwe"),
    ("OneNote", "Microsoft.Office.OneNote"),
    # OneDrive is not a plain Appx package — the desktop client installs
    # per-user/system via OneDriveSetup.exe. The removal script handles this
    # id specially (dedicated uninstaller + cleanup section).
    ("OneDrive", "OneDrive"),
)

# (display name, Windows capability name)
WINDOWS_CAPABILITIES: tuple[tuple[str, str], ...] = (
    ("PowerShell ISE", "Microsoft.Windows.PowerShell.ISE"),
    ("Quick Assist (legacy)", "App.Support.QuickAssist"),
    ("Steps Recorder", "App.StepsRecorder"),
    ("WordPad", "Microsoft.Windows.WordPad"),
    ("Paint (legacy component)", "Microsoft.Windows.MSPaint"),
)

# (display name, optional feature name)
WINDOWS_FEATURES: tuple[tuple[str, str], ...] = (
    ("Recall (AI)", "Recall"),
)

# Ids removed when the user has not customized the selection: the full
# catalog (BLOAT_PACKAGES plus OneDrive, capabilities and features).
DEFAULT_SELECTION: tuple[str, ...] = tuple(
    app_id for _name, app_id in WINDOWS_APPS
) + tuple(cap_id for _name, cap_id in WINDOWS_CAPABILITIES) + tuple(
    feat_id for _name, feat_id in WINDOWS_FEATURES
)

ONEDRIVE_ID = "OneDrive"
# The Appx sync component that ships alongside the desktop client.
ONEDRIVE_APPX_ID = "Microsoft.OneDriveSync"

GROUPS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    ("Windows Apps", WINDOWS_APPS),
    ("Legacy Capabilities", WINDOWS_CAPABILITIES),
    ("Optional Features", WINDOWS_FEATURES),
)


def display_name(removal_id: str) -> str:
    """Display name for a removal id, falling back to the id itself."""
    for _group, entries in GROUPS:
        for name, entry_id in entries:
            if entry_id == removal_id:
                return name
    return removal_id


def split_selection(
    selection: tuple[str, ...] | None,
) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    """Split a flat selection into (packages, capabilities, features).

    ``None`` means "the defaults": every entry in the catalog.
    """
    if selection is None:
        return (
            tuple(app_id for _name, app_id in WINDOWS_APPS),
            tuple(cap_id for _name, cap_id in WINDOWS_CAPABILITIES),
            tuple(feat_id for _name, feat_id in WINDOWS_FEATURES),
        )
    chosen = set(selection)
    return (
        tuple(app_id for _name, app_id in WINDOWS_APPS if app_id in chosen),
        tuple(cap_id for _name, cap_id in WINDOWS_CAPABILITIES if cap_id in chosen),
        tuple(feat_id for _name, feat_id in WINDOWS_FEATURES if feat_id in chosen),
    )


def describe_selection(selection: tuple[str, ...] | None) -> str:
    """One-line summary for the GUI label."""
    packages, capabilities, features = split_selection(selection)
    total = len(packages) + len(capabilities) + len(features)
    if total == 0:
        return "Nothing selected — Windows apps stay installed."
    return (
        f"{total} built-in item(s) will be removed "
        f"({len(packages)} apps, {len(capabilities)} capabilities, "
        f"{len(features)} features)"
    )
