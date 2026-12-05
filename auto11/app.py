"""Auto11 GUI built with CustomTkinter."""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import threading
import traceback
from tkinter import PhotoImage, filedialog, messagebox

import customtkinter as ctk

from . import flash, flatpak_support, iso_build, iso_downloader
from .app_catalog import APP_CATALOG, all_apps, describe_selection
from .windows_apps import DEFAULT_SELECTION, GROUPS
from .windows_apps import describe_selection as describe_bloat_selection
from .unattend import APP_PRESETS, UnattendOptions, build_unattend_xml

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

APP_TITLE = "Auto11 — clean Windows 11 USB"
WINDOW_SIZE = "720x700"
ASSETS_DIR = os.path.join(os.path.dirname(__file__), "assets")
ISO_OUTPUT_NAME = "Win11_auto11_modified.iso"

PRESET_DESCRIPTIONS = {
    "Minimal": "No extra apps — clean, stock Windows 11.",
    "Gaming": "Steam, Discord, Epic Games Launcher, GOG Galaxy, MSI Afterburner",
    "Student": "LibreOffice, 7-Zip, VLC, Zoom, SumatraPDF, Obsidian",
    "Creative": "GIMP, Krita, Inkscape, Blender, Audacity, OBS Studio, DaVinci Resolve",
}
CUSTOM_PRESET = "Custom"

# (Windows locale, keyboard layout identifier) per friendly name — used for
# the WinPE/setup language, the installed system, and the Shift+F10 prompt.
LOCALE_PRESETS = {
    "English (US)": ("en-US", "0409:00000409"),
    "English (UK)": ("en-GB", "0809:00000809"),
    "Portuguese (Portugal)": ("pt-PT", "0816:00000816"),
    "Brazilian (ABNT)": ("pt-BR", "0416:00000416"),
    "Spanish": ("es-ES", "0c0a:0000040a"),
    "French": ("fr-FR", "040c:0000040c"),
    "German": ("de-DE", "0407:00000407"),
    "Dutch": ("nl-NL", "0413:00000413"),
}


class Auto11App(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()
        self.title(APP_TITLE)
        self.geometry(WINDOW_SIZE)
        self.minsize(680, 640)

        self._events: queue.Queue = queue.Queue()
        self._busy = False
        self._iso_path: str | None = None
        self._languages: list[iso_downloader.Sku] = []

        self._build_iso_section()
        self._build_usb_section()
        self._build_options_section()
        self._build_apps_section()
        self._build_status_section()
        self.after(100, self._poll_events)
        self.refresh_drives()

    def _section(self, **kwargs) -> ctk.CTkFrame:
        frame = ctk.CTkFrame(self, corner_radius=8)
        frame.pack(fill="x", padx=16, pady=(10, 0), **kwargs)
        return frame

    def _toggle_appearance(self) -> None:
        mode = "dark" if self._dark_mode.get() else "light"
        ctk.set_appearance_mode(mode)
        if hasattr(self, "_logo_label"):
            self._logo_label.configure(image=self._logo_images[mode])

    def _easter_egg(self, _event=None) -> None:
        messagebox.showinfo(
            APP_TITLE,
            "You found the easter egg! \U0001F512\n\n"
            "Auto11 was built with Vibe — Mistral's coding agent.",
        )

    def _build_iso_section(self) -> None:
        frame = self._section()
        header = ctk.CTkFrame(frame, fg_color="transparent")
        header.pack(fill="x", padx=12, pady=(10, 4))
        ctk.CTkLabel(header, text="Windows ISO", font=ctk.CTkFont(size=15, weight="bold")).pack(side="left")
        self._dark_mode = ctk.CTkSwitch(header, text="Dark mode", command=self._toggle_appearance)
        self._dark_mode.select()
        self._dark_mode.pack(side="right")

        row = ctk.CTkFrame(frame, fg_color="transparent")
        row.pack(fill="x", padx=12)
        self._language_combo = ctk.CTkComboBox(row, width=220, state="readonly", values=["(fetch languages first)"])
        self._language_combo.pack(side="left", padx=(0, 8))
        ctk.CTkButton(row, text="Fetch latest", width=110, command=self._fetch_languages).pack(side="left")
        ctk.CTkButton(row, text="Use ISO file...", width=130, command=self._pick_iso).pack(side="right")

        self._iso_label = ctk.CTkLabel(
            frame, text="No ISO selected — 'Fetch latest' downloads it during flashing.",
            anchor="w", justify="left",
        )
        self._iso_label.pack(fill="x", padx=12, pady=(6, 10))

    def _build_usb_section(self) -> None:
        frame = self._section()
        ctk.CTkLabel(frame, text="USB stick (everything on it will be erased)", font=ctk.CTkFont(size=15, weight="bold")).pack(
            anchor="w", padx=12, pady=(10, 4)
        )
        row = ctk.CTkFrame(frame, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(0, 10))
        self._drive_combo = ctk.CTkComboBox(row, state="readonly")
        self._drive_combo.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkButton(row, text="Refresh", width=90, command=self.refresh_drives).pack(side="right")

    def _build_options_section(self) -> None:
        frame = self._section()
        ctk.CTkLabel(frame, text="Install options", font=ctk.CTkFont(size=15, weight="bold")).pack(
            anchor="w", padx=12, pady=(10, 4)
        )

        self._bypass_checks = ctk.CTkSwitch(
            frame, text="Bypass TPM / Secure Boot / RAM checks", onvalue=True, offvalue=False
        )
        self._bypass_checks.select()
        self._bypass_checks.pack(anchor="w", padx=12, pady=2)

        self._skip_privacy = ctk.CTkSwitch(
            frame, text="Decline optional data sharing during OOBE", onvalue=True, offvalue=False
        )
        self._skip_privacy.select()
        self._skip_privacy.pack(anchor="w", padx=12, pady=2)

        self._remove_bloat = ctk.CTkSwitch(
            frame, text="Remove Windows bloat apps (Winhance-style)", onvalue=True, offvalue=False
        )
        self._remove_bloat.select()
        self._remove_bloat.pack(anchor="w", padx=12, pady=2)

        self._bloat_selection: tuple[str, ...] | None = None
        bloat_row = ctk.CTkFrame(frame, fg_color="transparent")
        bloat_row.pack(fill="x", padx=12, pady=(0, 2))
        self._bloat_label = ctk.CTkLabel(
            bloat_row, text=describe_bloat_selection(None), anchor="w", wraplength=420
        )
        self._bloat_label.pack(side="left", padx=(24, 8), fill="x", expand=True)
        self._choose_bloat_button = ctk.CTkButton(
            bloat_row, text="Choose…", width=110, command=self._choose_bloat
        )
        self._choose_bloat_button.pack(side="right")

        creds = ctk.CTkFrame(frame, fg_color="transparent")
        creds.pack(fill="x", padx=12, pady=(4, 2))
        ctk.CTkLabel(creds, text="Local account:", width=110, anchor="w").grid(row=0, column=0)
        self._username = ctk.CTkEntry(creds, placeholder_text="username", width=150)
        self._username.grid(row=0, column=1, padx=(0, 12))
        ctk.CTkLabel(creds, text="Password:", width=70, anchor="e").grid(row=0, column=2)
        self._password = ctk.CTkEntry(creds, placeholder_text="(optional)", width=150, show="\u2022")
        self._password.grid(row=0, column=3)

        key_row = ctk.CTkFrame(frame, fg_color="transparent")
        key_row.pack(fill="x", padx=12, pady=(2, 10))
        ctk.CTkLabel(key_row, text="Product key:", width=110, anchor="w").grid(row=0, column=0)
        self._product_key = ctk.CTkEntry(key_row, width=300, placeholder_text="generic Pro key used by default")
        self._product_key.grid(row=0, column=1)

        kb_row = ctk.CTkFrame(frame, fg_color="transparent")
        kb_row.pack(fill="x", padx=12, pady=(2, 10))
        ctk.CTkLabel(kb_row, text="Keyboard:", width=110, anchor="w").grid(row=0, column=0)
        self._keyboard_preset = ctk.CTkOptionMenu(
            kb_row, values=list(LOCALE_PRESETS), width=220
        )
        self._keyboard_preset.set("English (US)")
        self._keyboard_preset.grid(row=0, column=1, sticky="w")

    def _build_apps_section(self) -> None:
        frame = self._section()
        ctk.CTkLabel(frame, text="Apps after setup", font=ctk.CTkFont(size=15, weight="bold")).pack(
            anchor="w", padx=12, pady=(10, 4)
        )

        self._custom_apps: tuple[str, ...] = ()

        row = ctk.CTkFrame(frame, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(0, 2))
        ctk.CTkLabel(row, text="Preset:", width=110, anchor="w").pack(side="left")
        self._app_preset = ctk.CTkOptionMenu(
            row,
            values=[*APP_PRESETS, CUSTOM_PRESET],
            command=self._on_preset_change,
            width=160,
        )
        self._app_preset.set("Minimal")
        self._app_preset.pack(side="left", padx=(0, 8))

        self._choose_apps_button = ctk.CTkButton(
            row, text="Choose apps…", width=130, command=self._choose_apps
        )
        self._choose_apps_button.pack(side="left")

        self._apps_label = ctk.CTkLabel(
            frame, text=PRESET_DESCRIPTIONS["Minimal"], anchor="w", justify="left", wraplength=620
        )
        self._apps_label.pack(fill="x", padx=12, pady=(0, 10))

    def _on_preset_change(self, preset: str) -> None:
        if preset != CUSTOM_PRESET:
            # Picking a preset replaces any custom selection.
            self._custom_apps = ()
            self._apps_label.configure(text=PRESET_DESCRIPTIONS.get(preset, ""))
        else:
            self._apps_label.configure(text=describe_selection(self._custom_apps))

    def _effective_apps(self) -> tuple[str, ...]:
        if self._app_preset.get() == CUSTOM_PRESET:
            return self._custom_apps
        return APP_PRESETS.get(self._app_preset.get(), ())

    def _choose_apps(self) -> None:
        """Open the pick-your-own-apps dialog (Winhance-style catalog)."""
        dialog = ctk.CTkToplevel(self)
        dialog.title("Choose apps to install after setup")
        dialog.geometry("560x640")
        dialog.transient(self)

        current = set(self._effective_apps())
        checks: dict[str, ctk.CTkCheckBox] = {}

        top = ctk.CTkFrame(dialog, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(12, 4))
        count_label = ctk.CTkLabel(top, text="", anchor="w")

        search_var = ctk.StringVar()
        search_entry = ctk.CTkEntry(
            top, placeholder_text="Search apps…", textvariable=search_var, width=280
        )
        search_entry.pack(side="left")
        count_label.pack(side="left", padx=12)

        body = ctk.CTkScrollableFrame(dialog, width=520, height=460)
        body.pack(fill="both", expand=True, padx=12, pady=4)
        category_frames: list[tuple[str, ctk.CTkFrame]] = []

        for category, apps in APP_CATALOG.items():
            section = ctk.CTkFrame(body, fg_color="transparent")
            ctk.CTkLabel(
                section, text=category, font=ctk.CTkFont(size=13, weight="bold")
            ).pack(anchor="w", pady=(8, 2))
            for name, app_id in apps:
                box = ctk.CTkCheckBox(
                    section,
                    text=f"{name}  ({app_id})",
                    command=lambda: _update_count(),
                )
                if app_id in current:
                    box.select()
                box.pack(anchor="w", padx=(16, 0), pady=1)
                checks[app_id] = box
            section.pack(fill="x")
            category_frames.append((category, section))

        def _update_count() -> None:
            selected = sum(1 for box in checks.values() if box.get())
            count_label.configure(text=f"{selected} selected")

        def _apply_filter(*_args) -> None:
            needle = search_var.get().strip().lower()
            for category, section in category_frames:
                visible = 0
                for child in section.winfo_children():
                    if not isinstance(child, ctk.CTkCheckBox):
                        continue
                    match = (
                        not needle
                        or needle in child.cget("text").lower()
                        or needle in category.lower()
                    )
                    child.pack() if match else child.pack_forget()
                    visible += 1 if match else 0
                section.pack(fill="x") if visible else section.pack_forget()

        search_var.trace_add("write", _apply_filter)

        buttons = ctk.CTkFrame(dialog, fg_color="transparent")
        buttons.pack(fill="x", padx=12, pady=(4, 12))

        def _save() -> None:
            self._custom_apps = tuple(
                app_id for app_id, box in checks.items() if box.get()
            )
            self._app_preset.set(CUSTOM_PRESET)
            self._apps_label.configure(text=describe_selection(self._custom_apps))
            dialog.destroy()

        ctk.CTkButton(
            buttons, text="Clear all", width=110, fg_color="gray30",
            command=lambda: [box.deselect() for box in checks.values()] + [_update_count()],
        ).pack(side="left")
        ctk.CTkButton(
            buttons, text="Cancel", width=110, fg_color="gray30", command=dialog.destroy
        ).pack(side="right")
        ctk.CTkButton(buttons, text="Save selection", width=160, command=_save).pack(
            side="right", padx=8
        )
        _update_count()

    def _choose_bloat(self) -> None:
        """Pick which built-in Windows apps/features get removed (Winhance-style)."""
        dialog = ctk.CTkToplevel(self)
        dialog.title("Choose Windows apps to remove")
        dialog.geometry("600x640")
        dialog.transient(self)

        current = set(
            self._bloat_selection
            if self._bloat_selection is not None
            else DEFAULT_SELECTION
        )
        checks: dict[str, ctk.CTkCheckBox] = {}

        top = ctk.CTkFrame(dialog, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(12, 4))
        count_label = ctk.CTkLabel(top, text="", anchor="w")

        search_var = ctk.StringVar()
        ctk.CTkEntry(
            top, placeholder_text="Search apps…", textvariable=search_var, width=280
        ).pack(side="left")
        count_label.pack(side="left", padx=12)

        body = ctk.CTkScrollableFrame(dialog, width=560, height=460)
        body.pack(fill="both", expand=True, padx=12, pady=4)
        section_frames: list[tuple[str, ctk.CTkFrame]] = []

        for group_name, entries in GROUPS:
            section = ctk.CTkFrame(body, fg_color="transparent")
            ctk.CTkLabel(
                section, text=group_name, font=ctk.CTkFont(size=13, weight="bold")
            ).pack(anchor="w", pady=(8, 2))
            for name, removal_id in entries:
                box = ctk.CTkCheckBox(
                    section,
                    text=f"{name}  ({removal_id})",
                    command=lambda: _update_count(),
                )
                if removal_id in current:
                    box.select()
                box.pack(anchor="w", padx=(16, 0), pady=1)
                checks[removal_id] = box
            section.pack(fill="x")
            section_frames.append((group_name, section))

        def _update_count() -> None:
            selected = sum(1 for box in checks.values() if box.get())
            count_label.configure(text=f"{selected} selected")

        def _apply_filter(*_args) -> None:
            needle = search_var.get().strip().lower()
            for group_name, section in section_frames:
                visible = 0
                for child in section.winfo_children():
                    if not isinstance(child, ctk.CTkCheckBox):
                        continue
                    match = (
                        not needle
                        or needle in child.cget("text").lower()
                        or needle in group_name.lower()
                    )
                    child.pack() if match else child.pack_forget()
                    visible += 1 if match else 0
                section.pack(fill="x") if visible else section.pack_forget()

        search_var.trace_add("write", _apply_filter)

        buttons = ctk.CTkFrame(dialog, fg_color="transparent")
        buttons.pack(fill="x", padx=12, pady=(4, 12))

        def _save() -> None:
            self._bloat_selection = tuple(
                removal_id for removal_id, box in checks.items() if box.get()
            )
            self._bloat_label.configure(
                text=describe_bloat_selection(self._bloat_selection)
            )
            dialog.destroy()

        ctk.CTkButton(
            buttons, text="Clear all", width=110, fg_color="gray30",
            command=lambda: [box.deselect() for box in checks.values()] + [_update_count()],
        ).pack(side="left")
        ctk.CTkButton(
            buttons, text="Cancel", width=110, fg_color="gray30", command=dialog.destroy
        ).pack(side="right")
        ctk.CTkButton(buttons, text="Save selection", width=160, command=_save).pack(
            side="right", padx=8
        )
        _update_count()

    def _build_status_section(self) -> None:
        # Reserve the action buttons at the bottom edge first so they stay
        # visible when the language row grows the window content.
        self._flash_button = ctk.CTkButton(
            self, text="Flash USB stick", height=44, font=ctk.CTkFont(size=16, weight="bold"),
            command=self._start_flash,
        )
        self._flash_button.pack(side="bottom", fill="x", padx=16, pady=(10, 16))
        self._iso_button = ctk.CTkButton(
            self, text="Save modified ISO (bootable, Linux)", height=32,
            command=self._start_iso_build,
        )
        self._iso_button.pack(side="bottom", fill="x", padx=16)

        frame = ctk.CTkFrame(self, corner_radius=8)
        frame.pack(fill="both", expand=True, padx=16, pady=(10, 0))

        progress_row = ctk.CTkFrame(frame, fg_color="transparent")
        progress_row.pack(fill="x", padx=12, pady=(10, 4))
        self._progress = ctk.CTkProgressBar(progress_row)
        self._progress.pack(side="left", fill="x", expand=True)
        self._progress.set(0)

        self._details_switch = ctk.CTkSwitch(
            progress_row, text="Details", command=self._toggle_details, width=90
        )
        self._details_switch.pack(side="right", padx=(10, 0))
        self._copy_log_button = ctk.CTkButton(
            progress_row, text="Copy log", width=80, height=24,
            command=self._copy_log,
        )
        self._copy_log_button.pack(side="right", padx=(0, 10))

        self._status = ctk.CTkLabel(frame, text="Ready.", anchor="w")
        self._status.pack(fill="x", padx=12)

        self._log = ctk.CTkTextbox(frame, height=180, state="disabled")
        # Hidden until "Details" is switched on; everything is still logged
        # in the background so "Copy log" always has the full history.
        self._last_logged_progress = 0.0

    def _toggle_details(self) -> None:
        if self._details_switch.get():
            self._log.pack(fill="both", expand=True, padx=12, pady=(6, 10))
        else:
            self._log.pack_forget()

    def _append_log(self, message: str) -> None:
        self._log.configure(state="normal")
        self._log.insert("end", message + "\n")
        self._log.see("end")
        self._log.configure(state="disabled")

    def _open_folder(self, path: str) -> None:
        """Open a folder in the host's file manager."""
        try:
            if flatpak_support.IN_FLATPAK:
                subprocess.Popen(
                    ["flatpak-spawn", "--host", "xdg-open", path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            else:
                subprocess.Popen(
                    ["xdg-open", path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
        except OSError:
            pass

    def _copy_log(self) -> None:
        text = self._log.get("1.0", "end").strip()
        self.clipboard_clear()
        self.clipboard_append(text)
        self.update()
        self._status.configure(
            text="Log copied to clipboard \u2014 paste it in the chat for debugging."
        )
        messagebox.showinfo(
            APP_TITLE,
            f"Copied {len(text.splitlines())} log lines to the clipboard.",
        )

        self._logo_images = {}
        for mode in ("dark", "light"):
            path = os.path.join(ASSETS_DIR, f"vibe_cat_{mode}.png")
            if os.path.isfile(path):
                self._logo_images[mode] = PhotoImage(file=path)
        if self._logo_images:
            self._logo_label = ctk.CTkLabel(frame, image=self._logo_images["dark"], text="")
            self._logo_label.configure(cursor="hand2")
            self._logo_label.place(relx=1.0, rely=1.0, anchor="se", x=-16, y=-12)
            self._logo_label.bind("<Button-1>", self._easter_egg)

    def _log_line(self, message: str) -> None:
        self._events.put(("log", message))

    def _set_status(self, message: str) -> None:
        self._events.put(("status", message))

    def _poll_events(self) -> None:
        try:
            while True:
                kind, payload = self._events.get_nowait()
                if kind == "log":
                    self._append_log(payload)
                elif kind == "status":
                    self._status.configure(text=payload)
                elif kind == "progress":
                    done, total = payload
                    fraction = 1.0 if not total else done / total
                    self._progress.set(fraction)
                    # Log milestones at every 10% so the details view shows
                    # where a long operation is (or was) when something fails.
                    if fraction - self._last_logged_progress >= 0.1 or fraction >= 1.0:
                        self._last_logged_progress = fraction
                        self._append_log(f"[progress] {fraction:.0%}")
                elif kind == "languages":
                    self._languages_done(payload)
                elif kind == "done":
                    self._set_busy(False)
                    self._progress.set(1.0)
                    self._status.configure(text="USB stick is ready.")
                    messagebox.showinfo(APP_TITLE, "USB stick is ready!")
                elif kind == "iso_done":
                    self._set_busy(False)
                    self._progress.set(1.0)
                    self._status.configure(text="Modified ISO created.")
                    messagebox.showinfo(
                        APP_TITLE,
                        "Modified ISO created:\n"
                        f"{payload}\n\n"
                        "It is in your Downloads folder "
                        "(~/Downloads/Win11_auto11_modified.iso).",
                    )
                    if messagebox.askyesno(
                        APP_TITLE, "Open the Downloads folder now?"
                    ):
                        self._open_folder(os.path.dirname(payload))
                elif kind == "error":
                    self._set_busy(False)
                    self._progress.set(0)
                    self._set_status(f"Error: {payload}")
                    # Reveal the details log so the error context is visible
                    # and easy to copy for debugging.
                    if not self._details_switch.get():
                        self._details_switch.select()
                        self._toggle_details()
                    self._append_log(f"[error] {payload}")
                    messagebox.showerror(APP_TITLE, payload)
        except queue.Empty:
            pass
        self.after(100, self._poll_events)

    def refresh_drives(self) -> None:
        try:
            drives = flash.list_drives()
        except flash.PlatformError:
            drives = []
        self._drives = drives
        values = [flash.describe_drive(drive) for drive in drives]
        self._drive_combo.configure(values=values or ["No removable drives found"])
        if values:
            self._drive_combo.set(values[0])
        else:
            self._drive_combo.set("No removable drives found")

    def _pick_iso(self) -> None:
        path = filedialog.askopenfilename(
            title="Select a Windows ISO",
            filetypes=[("ISO images", "*.iso"), ("All files", "*.*")],
        )
        if path:
            self._iso_path = path
            self._iso_label.configure(text=f"Using ISO: {path}")

    def _fetch_languages(self) -> None:
        if self._busy:
            return
        self._set_status("Querying Microsoft for the latest release...")
        threading.Thread(target=self._fetch_languages_worker, daemon=True).start()

    def _fetch_languages_worker(self) -> None:
        try:
            client = iso_downloader.IsoClient()
            _, languages = client.fetch_languages()
            self._events.put(("languages", languages))
            self._set_status("Languages fetched. Latest release found.")
        except Exception as exc:
            self._events.put(("error", str(exc)))

    def _languages_done(self, languages: list[iso_downloader.Sku]) -> None:
        self._languages = languages
        names = [sku.localized_language for sku in languages]
        self._language_combo.configure(values=names)
        self._language_combo.set(names[0])

    def _selected_drive(self) -> flash.UsbDrive | None:
        if not self._drives:
            return None
        selected = self._drive_combo.get()
        for drive in self._drives:
            if flash.describe_drive(drive) == selected:
                return drive
        return None

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self._flash_button.configure(state=state)
        self._iso_button.configure(state=state)

    def _unattend_options(self) -> UnattendOptions:
        locale, keyboard_layout = LOCALE_PRESETS.get(
            self._keyboard_preset.get(), ("en-US", "0409:00000409")
        )
        return UnattendOptions(
            username=(self._username.get().strip() or "user"),
            password=self._password.get(),
            display_name=self._username.get().strip().title() or "User",
            locale=locale,
            keyboard_layout=keyboard_layout,
            bypass_hardware_checks=bool(self._bypass_checks.get()),
            skip_privacy_questions=bool(self._skip_privacy.get()),
            product_key=self._product_key.get().strip(),
            winget_apps=self._effective_apps(),
            remove_bloat=bool(self._remove_bloat.get()),
            bloat_selection=self._bloat_selection,
        )

    def _ensure_iso_path(self) -> str:
        if not self._iso_path:
            self._iso_path = os.path.join(os.path.expanduser("~"), "Downloads", "Win11_auto11.iso")
            self._iso_label.configure(text=f"ISO will be downloaded to: {self._iso_path}")
        return self._iso_path

    def _start_flash(self) -> None:
        if self._busy:
            self._set_status("A flash operation is already running.")
            return
        try:
            self._begin_flash()
        except Exception:
            traceback.print_exc()
            messagebox.showerror(APP_TITLE, "Could not start the flash:\n\n" + traceback.format_exc())

    def _begin_flash(self) -> None:
        drive = self._selected_drive()
        if drive is None:
            messagebox.showwarning(APP_TITLE, "Insert a USB stick and press Refresh.")
            return
        iso_path = self._ensure_iso_path()

        if not messagebox.askyesno(
            APP_TITLE,
            f"This will ERASE everything on {flash.describe_drive(drive)} and write a "
            "Windows 11 installer to it.\n\nContinue?",
        ):
            return

        options = self._unattend_options()

        self._set_busy(True)
        self._progress.set(0)
        self._last_logged_progress = 0.0
        self._set_status("Working...")
        threading.Thread(
            target=self._flash_worker,
            args=(drive, options),
            daemon=True,
        ).start()

    def _start_iso_build(self) -> None:
        if self._busy:
            self._set_status("A flash operation is already running.")
            return
        try:
            self._begin_iso_build()
        except Exception:
            traceback.print_exc()
            messagebox.showerror(APP_TITLE, "Could not start the ISO build:\n\n" + traceback.format_exc())

    def _begin_iso_build(self) -> None:
        if os.name == "nt":
            messagebox.showinfo(
                APP_TITLE,
                "Saving a modified ISO is currently supported on Linux only.",
            )
            return
        iso_path = self._ensure_iso_path()
        destination = os.path.join(os.path.expanduser("~"), "Downloads", ISO_OUTPUT_NAME)

        # Fail fast with exact numbers before asking for admin rights.
        needed_text = "~18 GB"
        if os.path.isfile(iso_path):
            try:
                needed = iso_build.required_free_bytes(iso_path)
                free = shutil.disk_usage(os.path.dirname(destination)).free
                needed_text = f"~{needed / GB:.0f} GB"
                if free < needed:
                    messagebox.showerror(
                        APP_TITLE,
                        f"Not enough free space in {os.path.dirname(destination)}:\n\n"
                        f"Need ~{needed / GB:.0f} GB (the split install image plus the "
                        f"resulting ISO), but only {free / GB:.0f} GB is free.\n\n"
                        "Free up space on that disk and try again. Deleting the downloaded "
                        f"source ISO ({iso_path}) does not help — the build needs it as input; "
                        "remove other large files instead.",
                    )
                    return
            except OSError:
                pass  # the host script re-checks once the ISO is downloaded

        if not messagebox.askyesno(
            APP_TITLE,
            f"This builds {destination}: the latest Windows 11 image with the Auto11 "
            "unattend modifications baked in, bootable in BIOS and UEFI.\n\n"
            f"It needs {needed_text} of free disk space and can take several minutes.\n\nContinue?",
        ):
            return

        options = iso_build.IsoBuildOptions(
            iso_path=iso_path,
            destination=destination,
            unattend_xml=build_unattend_xml(self._unattend_options()),
        )

        self._set_busy(True)
        self._progress.set(0)
        self._last_logged_progress = 0.0
        self._set_status("Working...")
        threading.Thread(target=self._iso_worker, args=(options,), daemon=True).start()

    def _iso_worker(self, options: iso_build.IsoBuildOptions) -> None:
        def progress(done: float, total: float) -> None:
            self._events.put(("progress", (done, total)))
            if total:
                self._events.put(("status", f"Building modified ISO... {done / total:.0%}"))

        try:
            if not os.path.isfile(options.iso_path):
                self._download_iso(options.iso_path)
            self._set_status("Building modified ISO...")
            if flatpak_support.IN_FLATPAK:
                flatpak_support.run_iso_script(options, log=self._log_line, progress=progress)
            else:
                iso_build.build(options, log=self._log_line, progress=progress)
            self._events.put(("iso_done", options.destination))
        except Exception as exc:
            traceback.print_exc()
            self._events.put(("error", f"{type(exc).__name__}: {exc}"))

    def _flash_worker(self, drive: flash.UsbDrive, options: UnattendOptions) -> None:
        flash_options = flash.FlashOptions(
            drive_name=drive.name,
            iso_path=self._iso_path,
            unattend_xml=build_unattend_xml(options),
        )

        def progress(done: float, total: float) -> None:
            self._events.put(("progress", (done, total)))
            if total:
                self._events.put(("status", f"Flashing USB stick... {done / total:.0%}"))

        try:
            if not os.path.isfile(flash_options.iso_path):
                self._download_iso(flash_options.iso_path)
            self._set_status("Flashing USB stick...")
            if flatpak_support.IN_FLATPAK:
                flatpak_support.run_flash_script(
                    flash_options, log=self._log_line, progress=progress
                )
            else:
                flash.flash(flash_options, log=self._log_line, progress=progress)
            self._events.put(("done", None))
        except Exception as exc:
            traceback.print_exc()
            self._events.put(("error", f"{type(exc).__name__}: {exc}"))

    def _download_iso(self, destination: str) -> None:
        client = iso_downloader.IsoClient()
        self._set_status("Resolving latest Windows 11 ISO...")
        url = client.get_latest_iso_url()
        self._log_line(f"Download URL: {url}")
        self._set_status("Downloading ISO (this can take a while)...")

        def progress(done: float, total: float) -> None:
            self._events.put(("progress", (done, total)))
            if total:
                self._set_status(f"Downloading ISO... {done / GB:.1f} / {total / GB:.1f} GB")

        client.download(url, destination, progress=progress)


GB = 1024**3


def run() -> None:
    app = Auto11App()
    app.mainloop()
