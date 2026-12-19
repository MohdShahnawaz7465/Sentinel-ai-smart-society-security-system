"""Manager-only system settings, database backup and data export page."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from database.society_admin_account_db import log_admin_activity
from database.system_settings_db import (
    BACKUP_DIRECTORY,
    require_settings_manager,
    get_society_backup_directory,
    create_database_backup,
    export_society_data,
    get_backup_history,
    get_system_settings,
    update_system_settings,
)
from database.society_session import get_current_society
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


SETTING_FIELDS = (
    ("society_name", "Society Name", "General", "Sentinel Smart Society"),
    ("society_address", "Society Address", "General", "Full society address"),
    ("manager_contact", "Manager Contact", "Contacts", "Phone number"),
    ("security_contact", "Security Desk Contact", "Contacts", "Phone number"),
    ("emergency_contact", "Emergency Contact", "Contacts", "112"),
    ("main_gate_name", "Primary Gate Name", "Security", "Main Gate"),
    ("recognition_threshold", "Face Recognition Threshold", "AI & Recognition", "55"),
    ("unknown_capture_cooldown", "Unknown Capture Cooldown (seconds)", "AI & Recognition", "30"),
    ("backup_retention_days", "Backup Retention (days)", "Backup", "30"),
)


def _manager_identity(admin_session):
    if isinstance(admin_session, dict):
        return (
            admin_session.get("id") or admin_session.get("admin_id"),
            str(admin_session.get("full_name") or admin_session.get("name") or admin_session.get("username") or "Society Manager"),
        )
    if isinstance(admin_session, (tuple, list)):
        return (
            admin_session[0] if admin_session else None,
            str(admin_session[1] if len(admin_session) > 1 and admin_session[1] else "Society Manager"),
        )
    return None, "Society Manager"


def _human_size(size):
    value = float(size or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"
        value /= 1024


def _open_folder(path):
    folder = str(Path(path).resolve())
    try:
        if os.name == "nt":
            os.startfile(folder)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", folder])
        else:
            subprocess.Popen(["xdg-open", folder])
    except Exception as error:
        messagebox.showerror("Open Folder Failed", str(error))


class SystemSettingsPage(ctk.CTkFrame):
    def __init__(self, parent, admin_session=None, back_callback=None):
        super().__init__(parent, fg_color="transparent")
        self.admin_session = admin_session
        self.settings_society_id = get_current_society()
        self.manager_id, self.manager_name = _manager_identity(admin_session)
        self.back_callback = back_callback
        self.entries = {}
        self.approval_var = ctk.StringVar(value="YES")

        if self.manager_id is None:
            self._access_denied()
            return

        self._build_header()
        self.content = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.content.pack(fill="both", expand=True, padx=20, pady=(0, 20))
        self._build_settings_section()
        self._build_backup_section()
        self._build_history_section()
        self.refresh_page()
        apply_button_consistency(self)

    def _access_denied(self):
        ctk.CTkLabel(self, text="Manager Access Required", font=("Segoe UI", 28, "bold")).pack(pady=(100, 10))
        ctk.CTkLabel(self, text="Only the Society Manager can change system settings or create backups.").pack()

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=24, pady=(18, 12))
        if callable(self.back_callback):
            ctk.CTkButton(header, text="← Back", width=90, command=self.back_callback).pack(side="left", padx=(0, 12))
        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(title_box, text="System Settings & Backup", font=("Segoe UI", 28, "bold")).pack(anchor="w")
        ctk.CTkLabel(
            title_box,
            text="Configure Sentinel AI and create verified, non-destructive backups",
            text_color=COLORS["text_muted"],
        ).pack(anchor="w")
        ctk.CTkButton(header, text="↻ Refresh", width=100, command=self.refresh_page).pack(side="right")

    def _section(self, title, subtitle):
        frame = ctk.CTkFrame(self.content, **frame_style("card"))
        frame.pack(fill="x", padx=5, pady=8)
        ctk.CTkLabel(frame, text=title, font=FONTS["section_title"], text_color=COLORS["text"]).pack(anchor="w", padx=18, pady=(15, 2))
        ctk.CTkLabel(frame, text=subtitle, text_color=COLORS["text_muted"]).pack(anchor="w", padx=18, pady=(0, 12))
        return frame

    def _build_settings_section(self):
        frame = self._section("🏢 Society Configuration", "Changes are stored centrally and recorded in the Manager audit log.")
        grid = ctk.CTkFrame(frame, fg_color="transparent")
        grid.pack(fill="x", padx=14, pady=(0, 12))
        for index, (key, label, category, placeholder) in enumerate(SETTING_FIELDS):
            row, column = divmod(index, 2)
            box = ctk.CTkFrame(grid, fg_color="transparent")
            box.grid(row=row, column=column, sticky="ew", padx=8, pady=6)
            grid.grid_columnconfigure(column, weight=1)
            ctk.CTkLabel(box, text=f"{label}  ·  {category}", font=("Segoe UI", 12, "bold")).pack(anchor="w")
            entry = ctk.CTkEntry(box, height=38, placeholder_text=placeholder)
            entry.pack(fill="x", pady=(4, 0))
            self.entries[key] = entry

        approval_box = ctk.CTkFrame(frame, fg_color="transparent")
        approval_box.pack(fill="x", padx=22, pady=(0, 12))
        ctk.CTkLabel(approval_box, text="Visitor Approval Required", font=("Segoe UI", 12, "bold")).pack(side="left")
        ctk.CTkOptionMenu(approval_box, values=["YES", "NO"], variable=self.approval_var, width=100).pack(side="left", padx=12)
        ctk.CTkButton(
            frame,
            text="Save System Settings",
            height=42,
            fg_color="#0F172A",
            hover_color="#1E293B",
            command=self.save_settings,
        ).pack(anchor="e", padx=22, pady=(0, 18))

    def _build_backup_section(self):
        frame = self._section(
            "🛡 Database Protection",
            "Verified backups: full database for sole legacy use; society-only operational snapshots for multiple societies.",
        )
        actions = ctk.CTkFrame(frame, fg_color="transparent")
        actions.pack(fill="x", padx=18, pady=(0, 18))
        ctk.CTkButton(
            actions,
            text="Create Safe Database Backup",
            height=42,
            fg_color="#059669",
            hover_color="#047857",
            command=self.create_backup,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            actions,
            text="Export Society Data (ZIP/CSV)",
            height=42,
            fg_color="#0F172A",
            hover_color="#1E293B",
            command=self.export_data,
        ).pack(side="left", padx=8)
        ctk.CTkButton(
            actions,
            text="Open Backup Folder",
            height=42,
            fg_color="#475569",
            hover_color="#334155",
            command=self.open_backup_folder,
        ).pack(side="right")
        self.backup_status = ctk.CTkLabel(frame, text="", text_color="#5EEAD4", wraplength=900, justify="left")
        self.backup_status.pack(anchor="w", padx=18, pady=(0, 16))

    def _build_history_section(self):
        frame = self._section("🕘 Backup History", "Every completed backup is verified with SQLite integrity check and SHA-256.")
        self.history_container = ctk.CTkFrame(frame, fg_color="transparent")
        self.history_container.pack(fill="x", padx=14, pady=(0, 16))

    def _require_access(self):
        if self.settings_society_id is None or self.settings_society_id!=get_current_society():
            raise PermissionError('Reopen Settings from the selected society Manager portal.')
        return require_settings_manager(self.manager_id)

    def open_backup_folder(self):
        try:
            self._require_access()
            _open_folder(get_society_backup_directory(self.manager_id))
        except Exception as error:
            messagebox.showerror('Open Folder Failed',str(error))

    def refresh_page(self):
        try:
            self._require_access()
            settings = get_system_settings()
            for key, entry in self.entries.items():
                entry.delete(0, "end")
                entry.insert(0, settings.get(key, {}).get("value", ""))
            self.approval_var.set(settings.get("visitor_approval_required", {}).get("value", "YES").upper())
            self._refresh_history()
        except Exception as error:
            for entry in self.entries.values():entry.delete(0,"end")
            for widget in self.history_container.winfo_children():widget.destroy()
            messagebox.showerror("Settings Error", str(error))

    def save_settings(self):
        values = {key: entry.get().strip() for key, entry in self.entries.items()}
        values["visitor_approval_required"] = self.approval_var.get()
        try:
            self._require_access()
            updated = update_system_settings(values, self.manager_id, self.manager_name)
            self._audit("SYSTEM_SETTINGS_UPDATED", f"Updated {updated} system settings")
            messagebox.showinfo("Settings Saved", f"{updated} system settings were saved successfully.")
            self.refresh_page()
        except Exception as error:
            messagebox.showerror("Save Failed", str(error))

    def create_backup(self):
        if not messagebox.askyesno(
            "Create Database Backup",
            "Create a verified backup now?\n\nSole legacy society: full database backup.\nMultiple societies: operational data snapshot for this society only; account secrets and attachments are not included.",
        ):
            return
        try:
            self._require_access()
            result = create_database_backup(self.manager_id, self.manager_name)
            self._audit("DATABASE_BACKUP_CREATED", f"Created {result['backup_name']}", "DATABASE_BACKUP", result["id"])
            self.backup_status.configure(
                text=(f"Backup completed ({result['backup_kind']}): {result['backup_name']}\n"
                      f"Size: {_human_size(result['file_size'])}  |  Integrity: {result['integrity']}  |  "
                      f"SHA-256: {result['checksum_sha256'][:16]}…")
            )
            self._refresh_history()
            messagebox.showinfo("Backup Complete", f"Verified backup created successfully.\n\n{result['backup_path']}")
        except Exception as error:
            self._audit("DATABASE_BACKUP_FAILED", str(error), result="FAILED")
            messagebox.showerror("Backup Failed", str(error))

    def export_data(self):
        default_name = f"sentinel_data_export_{__import__('datetime').datetime.now():%Y%m%d_%H%M%S}.zip"
        path = filedialog.asksaveasfilename(
            title="Export Society Data",
            defaultextension=".zip",
            initialfile=default_name,
            filetypes=[("ZIP archive", "*.zip")],
        )
        if not path:
            return
        try:
            self._require_access()
            result = export_society_data(self.manager_id, self.manager_name, path)
            self._audit("SOCIETY_DATA_EXPORTED", f"Exported {len(result['tables'])} tables to {Path(path).name}", "DATA_EXPORT")
            messagebox.showinfo(
                "Export Complete",
                f"Exported {len(result['tables'])} tables successfully.\n"
                f"Size: {_human_size(result['file_size'])}\n\n{result['export_path']}",
            )
        except Exception as error:
            self._audit("SOCIETY_DATA_EXPORT_FAILED", str(error), result="FAILED")
            messagebox.showerror("Export Failed", str(error))

    def _refresh_history(self):
        for widget in self.history_container.winfo_children():
            widget.destroy()
        self._require_access()
        history = get_backup_history(20)
        if not history:
            ctk.CTkLabel(self.history_container, text="No database backups have been created yet.").pack(pady=20)
            return
        for item in history:
            row = ctk.CTkFrame(self.history_container, **frame_style("subtle"))
            row.pack(fill="x", pady=4)
            state = "Available" if item["file_exists"] else "File Missing"
            color = "#34D399" if item["file_exists"] else "#F87171"
            ctk.CTkLabel(row, text=item["backup_name"], font=("Segoe UI", 13, "bold")).pack(anchor="w", padx=12, pady=(8, 2))
            ctk.CTkLabel(
                row,
                text=(f"{item['created_time']}  |  {_human_size(item['file_size'])}  |  "
                      f"Created by: {item['created_by_name'] or '-'}  |  {state}"),
                text_color=color,
            ).pack(anchor="w", padx=12, pady=(0, 8))

    def _audit(self, action_type, details, target_type="SYSTEM", target_id=None, result="SUCCESS"):
        try:
            log_admin_activity(
                admin_id=self.manager_id,
                admin_name=self.manager_name,
                action_type=action_type,
                action_details=details,
                target_type=target_type,
                target_id=target_id,
                result=result,
            )
        except Exception as error:
            print("System settings audit log error:", error)


def show_system_settings(parent, admin_session=None, back_callback=None):
    for widget in parent.winfo_children():
        widget.destroy()
    page = SystemSettingsPage(parent, admin_session, back_callback)
    page.pack(fill="both", expand=True)
    return page
