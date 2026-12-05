"""Curated catalog of apps installable via winget, shown in the "Choose apps"
dialog.

Based on the external-app catalog from Winhance
(https://github.com/memstechtips/Winhance) — same categories, same winget ids.
Runtimes and dependency packages are omitted; only end-user apps are listed.
"""

from __future__ import annotations

from collections import OrderedDict

# category -> ((display name, winget id), ...)
APP_CATALOG: "OrderedDict[str, tuple[tuple[str, str], ...]]" = OrderedDict(
    [
        ("Browsers", (
            ("Thorium", "Alex313031.Thorium"),
            ("Mercury", "Alex313031.Mercury"),
            ("Mozilla Firefox", "Mozilla.Firefox"),
            ("Google Chrome", "Google.Chrome"),
            ("Google Chrome", "Google.Chrome.EXE"),
            ("Brave", "Brave.Brave"),
            ("Opera", "Opera.Opera"),
            ("Opera GX", "Opera.OperaGX"),
            ("Arc Browser", "TheBrowserCompany.Arc"),
            ("Tor Browser", "TorProject.TorBrowser"),
            ("Vivaldi", "Vivaldi.Vivaldi"),
            ("Waterfox", "Waterfox.Waterfox"),
            ("Mullvad Browser", "MullvadVPN.MullvadBrowser"),
            ("Pale Moon Browser", "MoonchildProductions.PaleMoon"),
            ("Maxthon", "Maxthon.Maxthon"),
            ("Ablaze Floorp", "Ablaze.Floorp"),
            ("DuckDuckGo", "DuckDuckGo.DesktopBrowser"),
            ("LibreWolf", "LibreWolf.LibreWolf"),
            ("Helium", "ImputNet.Helium"),
        )),
        ("Compression", (
            ("7-Zip", "7zip.7zip"),
            ("WinRAR archiver", "RARLab.WinRAR"),
            ("PeaZip", "Giorgiotani.Peazip"),
            ("NanaZip", "M2Team.NanaZip"),
        )),
        ("CustomizationUtilities", (
            ("Nilesoft Shell", "Nilesoft.Shell"),
            ("StartAllBack (Win 11)", "StartIsBack.StartAllBack"),
            ("StartIsBack++ (Win 10)", "StartIsBack.StartIsBack"),
            ("Windhawk", "RamenSoftware.Windhawk"),
            ("Lively Wallpaper", "rocksdanister.LivelyWallpaper"),
            ("Sucrose Wallpaper Engine", "Taiizor.SucroseWallpaperEngine"),
            ("Rainmeter", "Rainmeter.Rainmeter"),
            ("ExplorerPatcher", "valinet.ExplorerPatcher"),
            ("John's Background Switcher", "johnsadventures.JohnsBackgroundSwitcher"),
            ("Microsoft PowerToys", "Microsoft.PowerToys"),
            ("Nexus", "WinStep.Nexus"),
            ("AutoHotkey v2", "AutoHotkey.AutoHotkey"),
        )),
        ("DevelopmentApps", (
            ("Python 3.13", "Python.Python.3.13"),
            ("PowerShell", "Microsoft.PowerShell"),
            ("WinSCP", "WinSCP.WinSCP"),
            ("PuTTY", "PuTTY.PuTTY"),
            ("WinMerge", "WinMerge.WinMerge"),
            ("Eclipse IDE for Java", "EclipseFoundation.Eclipse.Java"),
            ("Microsoft Visual Studio Code", "Microsoft.VisualStudioCode"),
            ("Git", "Git.Git"),
            ("GitHub Desktop", "GitHub.GitHubDesktop"),
            ("Meld", "Meld.Meld"),
        )),
        ("DocumentViewers", (
            ("LibreOffice", "TheDocumentFoundation.LibreOffice"),
            ("ONLYOFFICE Desktop Editors", "ONLYOFFICE.DesktopEditors"),
            ("PDFgear", "PDFgear.PDFgear"),
            ("SumatraPDF", "SumatraPDF.SumatraPDF"),
            ("OpenOffice", "Apache.OpenOffice"),
            ("Evernote", "Evernote.Evernote"),
            ("CherryTree", "Giuspen.Cherrytree"),
            ("Okular", "KDE.Okular"),
            ("Okular", "KDE.Okular.AppX"),
            ("PDF24 Creator", "geeksoftwareGmbH.PDF24Creator"),
            ("Microsoft 365", "Microsoft.Office"),
        )),
        ("FileDiskManagement", (
            ("WinDirStat", "WinDirStat.WinDirStat"),
            ("WizTree", "AntibodySoftware.WizTree"),
            ("TreeSize Free", "JAMSoftware.TreeSize.Free"),
            ("Everything", "voidtools.Everything"),
            ("TeraCopy", "CodeSector.TeraCopy"),
            ("File Converter", "AdrienAllard.FileConverter"),
            ("Crystal Disk Info", "CrystalDewWorld.CrystalDiskInfo"),
            ("Bulk Rename Utility", "TGRMNSoftware.BulkRenameUtility"),
            ("IObit Unlocker", "IObit.IObitUnlocker"),
            ("SanDisk Dashboard", "SanDisk.Dashboard"),
            ("Rufus", "Rufus.Rufus"),
            ("Advanced Renamer", "HulubuluSoftware.AdvancedRenamer"),
            ("Ventoy", "Ventoy.Ventoy"),
        )),
        ("Gaming", (
            ("Steam", "Valve.Steam"),
            ("Epic Games Launcher", "EpicGames.EpicGamesLauncher"),
            ("GOG GALAXY", "GOG.Galaxy"),
            ("Battle.net", "Blizzard.BattleNet"),
            ("EA app", "ElectronicArts.EADesktop"),
            ("Rockstar Games Launcher", "RockstarGames.Launcher"),
            ("Ubisoft Connect", "Ubisoft.Connect"),
            ("Playnite", "Playnite.Playnite"),
            ("MSI Afterburner", "Guru3D.Afterburner"),
        )),
        ("Imaging", (
            ("IrfanView64", "IrfanSkiljan.IrfanView"),
            ("Krita", "KDE.Krita"),
            ("Blender", "BlenderFoundation.Blender"),
            ("Paint.NET", "dotPDN.PaintDotNet"),
            ("GIMP", "GIMP.GIMP.3"),
            ("XnViewMP", "XnSoft.XnViewMP"),
            ("XnView", "XnSoft.XnView.Classic"),
            ("Inkscape", "Inkscape.Inkscape"),
            ("Greenshot", "Greenshot.Greenshot"),
            ("ShareX", "ShareX.ShareX"),
            ("Flameshot", "Flameshot.Flameshot"),
            ("FastStone Image Viewer", "FastStone.Viewer"),
            ("ImageGlass", "DuongDieuPhap.ImageGlass"),
        )),
        ("MessagingEmailCalendar", (
            ("Telegram Desktop", "Telegram.TelegramDesktop"),
            ("Zoom Workplace", "Zoom.Zoom"),
            ("Discord", "Discord.Discord"),
            ("Pidgin", "Pidgin.Pidgin"),
            ("Mozilla Thunderbird", "Mozilla.Thunderbird"),
            ("eM Client", "eMClient.eMClient"),
            ("Proton Mail", "Proton.ProtonMail"),
            ("Trillian", "CeruleanStudios.Trillian"),
            ("Element", "Element.Element"),
        )),
        ("Multimedia", (
            ("VLC media player", "VideoLAN.VLC"),
            ("iTunes", "Apple.iTunes"),
            ("AIMP", "AIMP.AIMP"),
            ("foobar2000", "PeterPawlowski.foobar2000"),
            ("Audacity", "Audacity.Audacity"),
            ("GOM Player", "GOMLab.GOMPlayer"),
            ("Spotify", "Spotify.Spotify"),
            ("Plex Media Server", "Plex.PlexMediaServer"),
            ("Plex", "Plex.Plex"),
            ("Plezy", "edde746.Plezy"),
            ("MediaMonkey", "VentisMedia.MediaMonkey.5"),
            ("HandBrake", "HandBrake.HandBrake"),
            ("OBS Studio", "OBSProject.OBSStudio"),
            ("CapCut", "ByteDance.CapCut"),
            ("PotPlayer64", "Daum.PotPlayer"),
            ("kdenlive", "KDE.Kdenlive"),
            ("MediaInfo", "MediaArea.MediaInfo.GUI"),
            ("SMPlayer", "SMPlayer.SMPlayer"),
            ("Shotcut", "Meltytech.Shotcut"),
            ("LosslessCut", "ch.LosslessCut"),
            ("FxSound", "FxSound.FxSound"),
            ("Volume2", "irzyxa.Volume2Portable"),
        )),
        ("OnlineStorageBackup", (
            ("Google Drive", "Google.GoogleDrive"),
            ("Dropbox", "Dropbox.Dropbox"),
            ("SugarSync", "IPVanish.SugarSync"),
            ("Nextcloud", "Nextcloud.NextcloudDesktop"),
            ("Proton Drive", "Proton.ProtonDrive"),
        )),
        ("OpticalDiscTools", (
            ("ImgBurn", "LIGHTNINGUK.ImgBurn"),
            ("AnyBurn", "PowerSoftware.AnyBurn"),
            ("MakeMKV", "GuinpinSoft.MakeMKV"),
        )),
        ("OtherUtilities", (
            ("CCleaner", "Piriform.CCleaner"),
            ("Snappy Driver Installer Origin", "GlennDelahoy.SnappyDriverInstallerOrigin"),
            ("Wise Disk Cleaner", "WiseCleaner.WiseDiskCleaner"),
            ("Wise Registry Cleaner", "WiseCleaner.WiseRegistryCleaner"),
            ("UniGetUI", "Devolutions.UniGetUI"),
            ("UniGetUI", "MartiCliment.UniGetUI"),
            ("qBittorrent", "qBittorrent.qBittorrent"),
            ("Internet Download Manager", "Tonec.InternetDownloadManager"),
            ("OpenRGB", "OpenRGB.OpenRGB"),
            ("FanControl", "Rem0o.FanControl"),
            ("OpenAudible", "OpenAudible.OpenAudible"),
            ("NAPS2", "Cyanfish.NAPS2"),
            ("IObit Uninstaller", "IObit.Uninstaller"),
            ("Revo Uninstaller", "RevoUninstaller.RevoUninstaller"),
            ("Oracle VirtualBox", "Oracle.VirtualBox"),
        )),
        ("PrivacySecurity", (
            ("Malwarebytes", "Malwarebytes.Malwarebytes"),
            ("Malwarebytes AdwCleaner", "Malwarebytes.AdwCleaner"),
            ("Windows Firewall Control", "BiniSoft.WindowsFirewallControl"),
            ("OnionShare", "OnionShare.OnionShare"),
            ("Proton VPN", "Proton.ProtonVPN"),
        )),
        ("RemoteAccess", (
            ("AnyDesk", "AnyDesk.AnyDesk"),
            ("TeamViewer", "TeamViewer.TeamViewer"),
            ("UltraViewer", "DucFabulous.UltraViewer"),
            ("RealVNC Server", "RealVNC.VNCServer"),
            ("RealVNC Viewer", "RealVNC.VNCViewer"),
            ("Chrome Remote Desktop", "Google.ChromeRemoteDesktopHost"),
            ("Parsec", "Parsec.Parsec"),
            ("Parsec Virtual Display Driver", "Parsec.ParsecVDD"),
            ("Parsec Virtual USB Driver", "Parsec.ParsecVUD"),
            ("Deskflow", "Deskflow.Deskflow"),
        )),
    ],
)


def all_apps() -> list[tuple[str, str, str]]:
    """(category, display name, winget id) for every app in the catalog."""
    return [
        (category, name, app_id)
        for category, apps in APP_CATALOG.items()
        for name, app_id in apps
    ]


def search_apps(query: str) -> list[tuple[str, str, str]]:
    """Apps whose name, id or category contains the query (case-insensitive)."""
    needle = query.strip().lower()
    if not needle:
        return all_apps()
    return [
        entry
        for entry in all_apps()
        if any(needle in part.lower() for part in entry)
    ]



def describe_selection(apps: tuple[str, ...]) -> str:
    """Human-readable summary for a custom winget selection."""
    if not apps:
        return "No extra apps selected — clean, stock Windows 11."
    names = {app_id: name for _cat, name, app_id in all_apps()}
    picked = [names.get(app_id, app_id) for app_id in apps]
    shown = ", ".join(picked[:6]) + (f" and {len(picked) - 6} more" if len(picked) > 6 else "")
    return f"{len(picked)} app(s) chosen: {shown}"
