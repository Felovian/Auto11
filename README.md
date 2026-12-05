# Auto11

![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20Linux-blue)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![GUI](https://img.shields.io/badge/GUI-CustomTkinter-4A90D9)
![Flatpak](https://img.shields.io/badge/Flatpak-ready-654FF0?logo=flatpak&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)

Flash a USB stick with the newest **Windows 11** ISO — unbloated out of the box.

Auto11 is a small GUI app for **Windows and Linux** that:

1. Fetches the **latest official Windows 11 ISO** directly from Microsoft's own download servers
   (the same ones the Media Creation Tool uses — no third-party ISO sources).
2. Formats your USB stick as **FAT32** and copies the boot files.
3. Splits `install.wim` into `.swm` chunks with `wimlib` so it fits the FAT32 4 GB limit
   (Windows setup consumes `.swm` natively).
4. Drops a generated **`autounattend.xml`** onto the stick so the installer is unattended and
   clean by default:
   - Skips the Microsoft-account requirement (creates a local account instead)
   - Bypasses TPM / Secure Boot / RAM hardware checks
   - Hides the EULA, OEM registration and online-account OOBE screens
   - Declines optional data-sharing settings during OOBE
   - **Removes Windows bloat apps** during setup (toggle, on by default) using the same
     default removal list as [Winhance](https://github.com/memstechtips/Winhance) /
     [UnattendedWinstall](https://github.com/memstechtips/UnattendedWinstall): 43 Appx
     packages (Bing apps, Copilot, Teams, Skype, Xbox suite, Solitaire, Phone Link,
     Dev Home, Clipchamp, OneNote, Microsoft Store, Camera, Paint, Photos, ...), 5 legacy
     capabilities and the Recall feature
   - Uses a generic installer product key so no key is required to install
   - Optionally installs an app preset after first login via winget: **Minimal**
     (nothing), **Gaming**, **Student** or **Creative**
5. Can also save the modified image as a **bootable ISO** (`Win11_auto11_modified.iso`,
   BIOS + UEFI) — handy for VMs or for burning/flashing later (Linux only).

Windows itself stays stock apart from the removed bloat apps — Auto11 does **not** modify
image components. The removal runs as a **background SYSTEM scheduled task** so it never
blocks or slows down Windows Setup, then runs once more at
first logon; it logs everything to `C:\ProgramData\Auto11\Logs\BloatRemoval.log` on the
installed PC. Note that the Winhance default list includes the **Microsoft Store**, Camera,
Paint and Photos — untick the switch in Auto11 if you would rather keep those.

> **USB stick size:** the current ISO is ~8.4 GB, so use a **16 GB or larger** stick.
> On Linux any size works (no 32 GB cap); on Windows the stick must be 16–32 GB because
> Windows cannot format larger sticks as FAT32.

## Quick start (Flatpak — recommended on Linux)

```bash
flatpak install --user -y flathub org.freedesktop.Platform//26.08 org.freedesktop.Sdk//26.08
flatpak-builder --user --install --force-clean build-dir com.felovian.Auto11.yml
flatpak run com.felovian.Auto11
```

The first build compiles the bundled Tcl/Tk 9.0.2 and `_tkinter` (the 26.08 runtime ships
neither) plus the pinned Python dependencies, so it takes several minutes. Rebuilds are
cache hits and finish in seconds.

You also need the flash tools on the **host** (CachyOS/Arch):

```bash
sudo pacman -S --needed wimlib dosfstools parted util-linux cdrtools
```

### How it works inside the sandbox

The GUI runs unprivileged; when you hit *Flash*, it generates a self-contained flash script
and runs it **on the host** via `flatpak-spawn --host pkexec bash <script>` — you get the
normal polkit admin prompt, and the script uses the host's `parted`, `mkfs.vfat`,
`wimlib-imagex` and `tar`. The ISO is downloaded to `~/Downloads/Win11_auto11.iso` and
reused on later runs.

### Permissions the app asks for, and why

| Permission | Reason |
| --- | --- |
| `--share=network` | Resolve the ISO link and download from Microsoft |
| `--device=all` | See USB block devices (`lsblk` device listing) |
| `--filesystem=home` | Read/write the ISO, cache the generated flash script |
| `--socket=x11` | The Tk 9 GUI has no native Wayland support; it renders via XWayland |
| `--talk-name=org.freedesktop.Flatpak` | `flatpak-spawn --host` for the privileged flash step |

The manifest is Flathub-compliant: every dependency is a pinned, sha256-hashed source
module and the build runs offline.

## Apps after setup

Pick a preset in the **Apps after setup** dropdown in the Auto11 window before flashing,
or click **Choose apps…** to hand-pick from a searchable catalog of 160 apps in 15
categories (Browsers, Multimedia, Compression, Gaming, Imaging, Privacy/Security, Remote
Access, ...) — the same catalog and winget ids [Winhance](https://github.com/memstechtips/Winhance)
offers for its External Apps section. Your selection sets the preset dropdown to
**Custom**; picking a preset again replaces the custom selection.

The preset writes `FirstLogonCommands` into `autounattend.xml`, so the target PC installs
your chosen apps automatically the first time you log in — nothing is pre-baked into the
ISO, and the apps come from winget's official package sources:

| Preset | Apps (via winget) |
| --- | --- |
| **Minimal** | none — clean, stock Windows 11 |
| **Gaming** | Steam, Discord, Epic Games Launcher, GOG Galaxy, MSI Afterburner |
| **Student** | LibreOffice, 7-Zip, VLC, Zoom, SumatraPDF, Obsidian |
| **Creative** | GIMP, Krita, Inkscape, Blender, Audacity, OBS Studio, DaVinci Resolve |
| **Custom** | whatever you picked with **Choose apps…** |

The target PC needs **internet access at first login** for the winget installs. Each app
installs independently — a failed or missing package never blocks the setup or the other
apps, and Windows is fully usable either way.

## Windows bloat removal

With the **Remove Windows bloat apps** switch on (default), the answer file embeds a
PowerShell script — carried inside the `autounattend.xml` and extracted during setup, the
same proven mechanism [UnattendedWinstall](https://github.com/memstechtips/UnattendedWinstall)
uses. To keep Windows Setup's progress bar moving, the script is **not** run synchronously
during setup (running dozens of Appx removals there can stall the "Installing …%" screen
for a very long time). Instead, during the specialize pass Auto11 registers a one-shot
**scheduled task running as SYSTEM** and fires it immediately: the removal happens in the
background while setup finishes, with full elevation, and runs once more at first logon
to catch apps the Store re-installs. After its run the task deletes itself, so apps you
reinstall later stay installed.

By default it removes the full Winhance-style list: 44 Appx packages plus **OneDrive**
(dedicated uninstaller + cleanup, like Winhance/UnattendedWinstall's OneDriveRemoval —
your files in `%USERPROFILE%\OneDrive` are preserved), the WordPad / Quick Assist /
Steps Recorder / PowerShell ISE / legacy Paint capabilities, and Recall.
Click **Choose…** next to the switch to hand-pick exactly which built-in Windows apps,
legacy capabilities and optional features get removed — the same searchable checkbox
layout as Winhance's "Windows Apps & Features" section, pre-checked with the defaults.
Untick the switch entirely to keep Windows stock.

- Kept by default: Calculator, Notepad, Terminal, Snipping Tool, Edge, winget / App Installer
- Everything the removal does is logged to `C:\ProgramData\Auto11\Logs\BloatRemoval.log`
- Removed apps can be reinstalled later from
  [Winhance](https://github.com/memstechtips/Winhance)'s Feature Restoration or the Store
  (if you kept it — the Winhance default list removes it)

## Save a modified ISO

The **Save modified ISO** button builds `~/Downloads/Win11_auto11_modified.iso` — the same
modified image that goes on the USB stick (original files, `install.wim` split into `.swm`
chunks when needed, `autounattend.xml` at the root), repacked into a bootable ISO with
El Torito entries for both BIOS and UEFI.

- No USB stick needed — useful for VMs, burning to DVD, or flashing later with Rufus/Ventoy
- Needs roughly **ISO size + 2 GB of free disk space** in `~/Downloads` (~10 GB for the
  ~8.4 GB Windows ISO) and takes a few minutes — the staging step symlinks the unchanged
  files instead of copying them
- Requires `mkisofs` (cdrtools) and `wimlib` on the host (Linux only for now)
- Windows setup treats it exactly like the original ISO, but unattended

## Linux (CachyOS / Arch) without Flatpak

```bash
sudo pacman -S --needed python python-pip tk wimlib dosfstools parted util-linux cdrtools
python -m pip install -r requirements.txt
sudo -E python main.py        # the app asks for pkexec elevation if you forget
```

On Linux the whole stick is supported — `mkfs.vfat` handles drives larger than 32 GB, and
`install.wim` is still split to fit FAT32's 4 GB file limit.

## Windows

Requirements: Windows 10/11, a USB stick of **16–32 GB**, admin rights (requested on start).

```powershell
python -m pip install -r requirements.txt
python main.py
```

Build a standalone `.exe`:

```powershell
python -m pip install pyinstaller
pyinstaller --noconsole --name Auto11 main.py
```

## Development

```bash
python -m pip install -r requirements.txt
python -m pytest tests/
```

The test suite covers the unattend XML generation, the Microsoft ISO flow (against a fake
session) and the Linux flash pipeline (including the Flatpak host-script generation).
Platform-specific code is imported lazily, so the whole suite runs on any OS.

### Project layout

```
main.py                     entry point / elevation bootstrap
auto11/app.py               CustomTkinter GUI
auto11/iso_downloader.py    Microsoft download API client (Fido-style handshake)
auto11/app_catalog.py       Searchable app catalog for the "Choose apps…" picker (Winhance-based)
auto11/unattend.py          autounattend.xml generation
auto11/flash.py             shared types + platform dispatch
auto11/flash_windows.py     Windows flashing (robocopy + wimlib)
auto11/flash_linux.py       Linux flashing (lsblk/parted/mkfs.vfat + wimlib)
auto11/iso_build.py         Modified-ISO building (mkisofs + UDF, El Torito BIOS + UEFI)
auto11/iso_build_linux.py   Modified-ISO building, local root backend
auto11/flatpak_support.py   Flatpak sandbox handling (host-side flash/ISO scripts)
com.felovian.Auto11.yml     Flatpak manifest (pinned, offline build)
```

## Notes

- Live progress: the status line shows a percentage during downloads, USB flashing and ISO
  building (file-copy bytes, `wimlib` split growth and the growing ISO file are all tracked).
- **Details** toggle (next to the progress bar) reveals a full live log of every command and
  milestone; **Copy log** puts it on the clipboard for bug reports, and it opens automatically
  whenever an error occurs.
- ISO download links from Microsoft expire after ~24 hours; Auto11 always resolves a fresh link.
- If you flash an Auto11-built ISO with **Rufus** instead, leave every checkbox in
  "Customize Your Windows Experience" unticked — Rufus would write its own `autounattend.xml`
  and may override the Auto11 settings (the same pitfall other unattend projects warn about).
- Windows licensing/activation is unaffected: an ISO install with a generic key still requires
  a valid license to activate.

## License

[MIT](LICENSE)
