# Auto11

Automatically flash a USB stick with the newest Windows 11 ISO — unbloated out of the box.

Auto11 is a small Windows GUI app that:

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

## Requirements

- Windows 10/11 (the flashing step needs Windows; `wimlib` and the ISO are fetched automatically)
- A USB stick of **8–32 GB** (everything on it will be erased)
- Admin rights (the app requests them on start)

## Run from source

```powershell
python -m pip install -r requirements.txt
python main.py
```

## Build a standalone .exe

```powershell
python -m pip install pyinstaller
pyinstaller --noconsole --name Auto11 main.py
```

The executable ends up in `dist/Auto11/Auto11.exe`.

## Notes

- ISO download links from Microsoft expire after ~24 hours; Auto11 always resolves a fresh link.
- Sticks larger than 32 GB cannot be formatted FAT32 by Windows and are rejected for now
  (NTFS/UEFI:NTFS dual-partition support is on the roadmap).
- Windows licensing/activation is unaffected: an ISO install with a generic key still requires
  a valid license to activate.
