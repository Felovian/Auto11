# Auto11

Automatically flash a USB stick with the newest Windows 11 ISO — unbloated out of the box.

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
   - Uses a generic installer product key so no key is required to install

Everything after setup stays stock — Auto11 does **not** remove or modify components in the
image itself.

## Linux (CachyOS / Arch)

Run from source:

```bash
sudo pacman -S --needed python python-pip tk wimlib dosfstools parted util-linux
python -m pip install -r requirements.txt
sudo -E python main.py        # the app asks for pkexec elevation if you forget
```

On Linux the whole stick is supported (no 32 GB limit — `mkfs.vfat` handles larger drives;
`install.wim` is still split to fit FAT32's 4 GB file limit).

## Flatpak

Build and install locally:

```bash
flatpak install --user -y flathub org.freedesktop.Platform//26.08 org.freedesktop.Sdk//26.08
flatpak-builder --user --install --force-clean build-dir com.felovian.Auto11.yml
flatpak run com.felovian.Auto11
```

All Python dependencies are pinned in the manifest (no network access needed during the
build). The first build compiles bundled Tcl/Tk 9.0.2 and `_tkinter` (the 26.08
runtime ships neither) plus the Python deps, so it takes several minutes.

How it works inside the sandbox: the GUI runs unprivileged; when you hit *Flash*, it generates
a self-contained flash script and runs it **on the host** via
`flatpak-spawn --host pkexec bash <script>` — you get the normal polkit admin prompt, and the
script uses the host's `parted`, `mkfs.vfat`, `wimlib-imagex` and `tar`.

Required host packages (CachyOS/Arch):

```bash
sudo pacman -S --needed wimlib dosfstools parted util-linux
```

Permissions the app asks for and why:

- `--device=all` — see USB block devices (`lsblk` device listing)
- `--filesystem=home` — read/write the ISO and cache the generated flash script
- `--talk-name=org.freedesktop.Flatpak` — `flatpak-spawn --host` for the privileged flash step

For a Flathub submission, the manifest is already compliant: every dependency is a pinned,
hashed source module and the build runs offline.

## Windows

Requirements: Windows 10/11, a USB stick of **8–32 GB**, admin rights (requested on start).

```powershell
python -m pip install -r requirements.txt
python main.py
```

Build a standalone `.exe`:

```powershell
python -m pip install pyinstaller
pyinstaller --noconsole --name Auto11 main.py
```

Sticks larger than 32 GB cannot be formatted FAT32 by Windows and are rejected there for now.

## Notes

- ISO download links from Microsoft expire after ~24 hours; Auto11 always resolves a fresh link.
- Windows licensing/activation is unaffected: an ISO install with a generic key still requires
  a valid license to activate.
