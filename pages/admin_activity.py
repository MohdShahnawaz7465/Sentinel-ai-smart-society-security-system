"""Society Manager activity and audit-log page.

Project destination:
    pages/admin_activity.py
"""

import csv
from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk

from database.society_session import get_current_society
from database.society_admin_account_db import get_society_admin
from database.admin_activity_db import (
    get_admin_activity_by_id,
    admin_activity_counts,
    delete_admin_activities_before,
    delete_admin_activity,
    get_admin_action_types,
    get_admin_activities,
)
from ui.theme import COLORS, apply_button_consistency, frame_style


DEFAULT_ACTIONS = [
    "ALL",
    "LOGIN",
    "LOGOUT",
    "ACCOUNT_CREATED",
    "PROFILE_UPDATE",
    "PASSWORD_CHANGE",
]

RESULT_OPTIONS = [
    "ALL",
    "SUCCESS",
    "FAILED",
    "DENIED",
    "CANCELLED",
    "INFO",
]

RESULT_COLOURS = {
    "SUCCESS": COLORS["success"],
    "FAILED": COLORS["danger"],
    "DENIED": COLORS["warning"],
    "CANCELLED": COLORS["text_disabled"],
    "INFO": COLORS["primary"],
}

ACTION_ICONS = {
    "LOGIN": "🔐",
    "LOGOUT": "🚪",
    "ACCOUNT_CREATED": "👤",
    "PROFILE_UPDATE": "✏️",
    "PASSWORD_CHANGE": "🔑",
    "DELETE": "🗑",
    "EXPORT": "📤",
}


def _session_value(session, key, index=None, default=None):
    """Read a value from either a dict session or a tuple session."""
    if isinstance(session, dict):
        return session.get(key, default)
    if index is not None and isinstance(session, (tuple, list)):
        if 0 <= index < len(session):
            return session[index]
    return default


def _valid_admin_session(session):
    if not session:
        return False

    admin_id = _session_value(session, "id", 0)
    # Confirmed Society Manager session tuple:
    # (id, full_name, username, email, phone, role, account_status)
    role = str(
        _session_value(session, "role", 5, "SOCIETY_MANAGER") or ""
    ).upper()
    status = str(
        _session_value(session, "account_status", 6, "ACTIVE") or ""
    ).upper()

    valid_roles = {
        "SOCIETY_MANAGER",
        "SOCIETY_ADMIN",
        "ADMIN",
        "MANAGER",
    }
    return bool(admin_id) and role in valid_roles and status == "ACTIVE"


def _display_action(value):
    return str(value or "UNKNOWN").replace("_", " ").title()


def _action_icon(action):
    action = str(action or "").upper()
    if action in ACTION_ICONS:
        return ACTION_ICONS[action]
    for key, icon in ACTION_ICONS.items():
        if key in action:
            return icon
    return "📋"


class AdminActivityPage(ctk.CTkFrame):
    """Searchable Society Manager audit-history screen."""

    def __init__(self, parent, admin_session, back_callback=None):
        super().__init__(parent, fg_color="transparent")

        self.parent_frame = parent
        self.admin_session = admin_session
        self.activity_society_id = get_current_society()
        self.back_callback = back_callback
        self.loaded_activities = []

        if not _valid_admin_session(admin_session):
            self._show_access_denied()
            return

        self._build_page()
        self.load_activities()
        apply_button_consistency(self)

    # =====================================================
    # PAGE LAYOUT
    # =====================================================

    def _show_access_denied(self):
        panel = ctk.CTkFrame(self, **frame_style("card"))
        panel.pack(expand=True, padx=40, pady=40)

        ctk.CTkLabel(
            panel,
            text="🔒 Access Denied",
            font=("Segoe UI", 28, "bold"),
        ).pack(padx=50, pady=(40, 12))

        ctk.CTkLabel(
            panel,
            text="A valid active Society Manager session is required.",
            font=("Segoe UI", 15),
        ).pack(padx=50, pady=(0, 30))

        if self.back_callback:
            ctk.CTkButton(
                panel,
                text="← Go Back",
                width=180,
                command=self.back_callback,
            ).pack(pady=(0, 40))

    def _build_page(self):
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)

        self._build_header()
        self._build_statistics()
        self._build_filters()
        self._build_action_bar()

        self.activity_container = ctk.CTkScrollableFrame(
            self,
            corner_radius=16,
        )
        self.activity_container.grid(
            row=4,
            column=0,
            sticky="nsew",
            padx=24,
            pady=(0, 20),
        )
        self.activity_container.grid_columnconfigure(0, weight=1)

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(20, 12))
        header.grid_columnconfigure(1, weight=1)

        if self.back_callback:
            ctk.CTkButton(
                header,
                text="← Back",
                width=100,
                height=38,
                command=self.back_callback,
            ).grid(row=0, column=0, rowspan=2, padx=(0, 18))

        ctk.CTkLabel(
            header,
            text="🛡 Society Manager Activity",
            font=("Segoe UI", 28, "bold"),
            anchor="w",
        ).grid(row=0, column=1, sticky="w")

        manager_name = _session_value(
            self.admin_session,
            "full_name",
            1,
            "Society Manager",
        )
        ctk.CTkLabel(
            header,
            text=f"Secure audit history • Signed in as {manager_name}",
            font=("Segoe UI", 14),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).grid(row=1, column=1, sticky="w", pady=(3, 0))

        ctk.CTkButton(
            header,
            text="↻ Refresh",
            width=110,
            height=38,
            command=self.load_activities,
        ).grid(row=0, column=2, rowspan=2, padx=(12, 0))

    def _build_statistics(self):
        stats = ctk.CTkFrame(self, fg_color="transparent")
        stats.grid(row=1, column=0, sticky="ew", padx=24, pady=(0, 12))

        for column in range(6):
            stats.grid_columnconfigure(column, weight=1)

        definitions = [
            ("ALL", "Total", "📋", "#2563EB"),
            ("TODAY", "Today", "📅", "#7C3AED"),
            ("LOGIN", "Logins", "🔐", "#0891B2"),
            ("SUCCESS", "Successful", "✅", "#16A34A"),
            ("FAILED", "Failed", "❌", "#DC2626"),
            ("DENIED", "Denied", "⛔", "#EA580C"),
        ]

        self.stat_value_labels = {}

        for column, (key, title, icon, colour) in enumerate(definitions):
            card = ctk.CTkFrame(stats, **frame_style("card"))
            card.grid(
                row=0,
                column=column,
                sticky="ew",
                padx=(0 if column == 0 else 5, 0 if column == 5 else 5),
            )

            ctk.CTkLabel(
                card,
                text=f"{icon} {title}",
                font=("Segoe UI", 13, "bold"),
                text_color=colour,
            ).pack(pady=(12, 3))

            value_label = ctk.CTkLabel(
                card,
                text="0",
                font=("Segoe UI", 23, "bold"),
            )
            value_label.pack(pady=(0, 12))
            self.stat_value_labels[key] = value_label

    def _build_filters(self):
        filters = ctk.CTkFrame(self, **frame_style("card"))
        filters.grid(row=2, column=0, sticky="ew", padx=24, pady=(0, 10))

        for column in range(6):
            filters.grid_columnconfigure(column, weight=1)

        ctk.CTkLabel(filters, text="Search", anchor="w").grid(
            row=0, column=0, sticky="ew", padx=(14, 6), pady=(12, 3)
        )
        ctk.CTkLabel(filters, text="Action", anchor="w").grid(
            row=0, column=1, sticky="ew", padx=6, pady=(12, 3)
        )
        ctk.CTkLabel(filters, text="Result", anchor="w").grid(
            row=0, column=2, sticky="ew", padx=6, pady=(12, 3)
        )
        ctk.CTkLabel(filters, text="From (YYYY-MM-DD)", anchor="w").grid(
            row=0, column=3, sticky="ew", padx=6, pady=(12, 3)
        )
        ctk.CTkLabel(filters, text="To (YYYY-MM-DD)", anchor="w").grid(
            row=0, column=4, sticky="ew", padx=6, pady=(12, 3)
        )

        self.search_entry = ctk.CTkEntry(
            filters,
            placeholder_text="Manager, action, details...",
        )
        self.search_entry.grid(
            row=1, column=0, sticky="ew", padx=(14, 6), pady=(0, 14)
        )
        self.search_entry.bind("<Return>", lambda _event: self.load_activities())

        actions = list(DEFAULT_ACTIONS)
        try:
            for action in get_admin_action_types():
                if action not in actions:
                    actions.append(action)
        except Exception as error:
            print("Admin action list error:", error)

        self.action_menu = ctk.CTkOptionMenu(filters, values=actions)
        self.action_menu.set("ALL")
        self.action_menu.grid(
            row=1, column=1, sticky="ew", padx=6, pady=(0, 14)
        )

        self.result_menu = ctk.CTkOptionMenu(filters, values=RESULT_OPTIONS)
        self.result_menu.set("ALL")
        self.result_menu.grid(
            row=1, column=2, sticky="ew", padx=6, pady=(0, 14)
        )

        self.date_from_entry = ctk.CTkEntry(filters, placeholder_text="2026-01-01")
        self.date_from_entry.grid(
            row=1, column=3, sticky="ew", padx=6, pady=(0, 14)
        )

        self.date_to_entry = ctk.CTkEntry(filters, placeholder_text="2026-12-31")
        self.date_to_entry.grid(
            row=1, column=4, sticky="ew", padx=6, pady=(0, 14)
        )

        ctk.CTkButton(
            filters,
            text="Apply Filters",
            command=self.load_activities,
        ).grid(row=1, column=5, sticky="ew", padx=(6, 14), pady=(0, 14))

    def _build_action_bar(self):
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=3, column=0, sticky="ew", padx=24, pady=(0, 10))
        bar.grid_columnconfigure(0, weight=1)

        self.result_summary = ctk.CTkLabel(
            bar,
            text="0 records",
            font=("Segoe UI", 13, "bold"),
            anchor="w",
        )
        self.result_summary.grid(row=0, column=0, sticky="w")

        ctk.CTkButton(
            bar,
            text="Clear Filters",
            width=120,
            fg_color="#4B5563",
            hover_color="#374151",
            command=self.clear_filters,
        ).grid(row=0, column=1, padx=5)

        ctk.CTkButton(
            bar,
            text="📤 Export CSV",
            width=130,
            command=self.export_csv,
        ).grid(row=0, column=2, padx=5)

        ctk.CTkButton(
            bar,
            text="🧹 Retention Cleanup",
            width=155,
            fg_color="#B45309",
            hover_color="#92400E",
            command=self.open_retention_dialog,
        ).grid(row=0, column=3, padx=(5, 0))

    # =====================================================
    # DATA LOADING
    # =====================================================

    def _filter_values(self):
        return {
            "keyword": self.search_entry.get().strip(),
            "action_type": self.action_menu.get(),
            "result": self.result_menu.get(),
            "date_from": self.date_from_entry.get().strip() or None,
            "date_to": self.date_to_entry.get().strip() or None,
        }

    def _require_manager_access(self):
        if self.activity_society_id is None or self.activity_society_id != get_current_society():
            raise PermissionError("Reopen activity history from the selected society Manager portal.")
        profile = get_society_admin(_session_value(self.admin_session, "id", 0))
        if not profile or str(profile[5]).upper() != "SOCIETY_MANAGER" or str(profile[6]).upper() != "ACTIVE":
            raise PermissionError("An active Manager in the selected society is required.")
        return profile

    def load_activities(self):
        if not hasattr(self, "activity_container"):
            return

        for widget in self.activity_container.winfo_children():
            widget.destroy()

        try:
            self._require_manager_access()
            counts = admin_activity_counts()
            for key, label in self.stat_value_labels.items():
                label.configure(text=str(counts.get(key, 0)))

            self.loaded_activities = get_admin_activities(
                **self._filter_values(),
                limit=500,
            )
        except Exception as error:
            self.loaded_activities = []
            for label in self.stat_value_labels.values():
                label.configure(text="0")
            messagebox.showerror(
                "Activity History Error",
                f"Unable to load Manager activity.\n\n{error}",
            )

        count = len(self.loaded_activities)
        suffix = "record" if count == 1 else "records"
        self.result_summary.configure(text=f"Showing {count} {suffix}")

        if not self.loaded_activities:
            self._show_empty_state()
            return

        for activity in self.loaded_activities:
            self._create_activity_card(activity)

    def _show_empty_state(self):
        ctk.CTkLabel(
            self.activity_container,
            text=(
                "📋\n\nNo Manager activity records match the selected filters.\n"
                "Login, profile, password, and management actions will appear here."
            ),
            font=("Segoe UI", 16),
            justify="center",
        ).grid(row=0, column=0, pady=70)

    def _create_activity_card(self, activity):
        (
            activity_id,
            admin_id,
            admin_name,
            action_type,
            action_details,
            target_type,
            target_id,
            result,
            event_time,
        ) = activity

        result = str(result or "INFO").upper()
        result_colour = RESULT_COLOURS.get(result, COLORS["primary"])

        card = ctk.CTkFrame(
            self.activity_container,
            corner_radius=13,
            border_width=1,
        )
        card.pack(fill="x", padx=8, pady=6)
        card.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(
            card,
            text=_action_icon(action_type),
            width=54,
            font=("Segoe UI Emoji", 27),
        ).grid(row=0, column=0, rowspan=3, padx=(12, 4), pady=12)

        ctk.CTkLabel(
            card,
            text=_display_action(action_type),
            font=("Segoe UI", 16, "bold"),
            anchor="w",
        ).grid(row=0, column=1, sticky="ew", padx=8, pady=(12, 2))

        ctk.CTkLabel(
            card,
            text=result,
            width=95,
            height=28,
            corner_radius=8,
            fg_color=result_colour,
            text_color="white",
            font=("Segoe UI", 12, "bold"),
        ).grid(row=0, column=2, padx=8, pady=(12, 2))

        ctk.CTkLabel(
            card,
            text=str(event_time or "-"),
            font=("Segoe UI", 12),
            text_color=COLORS["text_muted"],
        ).grid(row=0, column=3, padx=(5, 14), pady=(12, 2))

        details = str(action_details or "No additional details recorded.")
        ctk.CTkLabel(
            card,
            text=details,
            font=("Segoe UI", 13),
            anchor="w",
            justify="left",
            wraplength=720,
        ).grid(row=1, column=1, columnspan=3, sticky="ew", padx=8, pady=3)

        target = str(target_type or "-")
        if target_id is not None:
            target += f" #{target_id}"

        ctk.CTkLabel(
            card,
            text=f"Manager: {admin_name or '-'}  •  Target: {target}",
            font=("Segoe UI", 12),
            text_color=COLORS["text_muted"],
            anchor="w",
        ).grid(row=2, column=1, sticky="ew", padx=8, pady=(2, 12))

        buttons = ctk.CTkFrame(card, fg_color="transparent")
        buttons.grid(row=2, column=2, columnspan=2, sticky="e", padx=12, pady=(2, 10))

        ctk.CTkButton(
            buttons,
            text="View Details",
            width=105,
            height=30,
            command=lambda item=activity: self.show_activity_details(item),
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            buttons,
            text="Delete",
            width=75,
            height=30,
            fg_color="#DC2626",
            hover_color="#B91C1C",
            command=lambda aid=activity_id: self.remove_activity(aid),
        ).pack(side="left", padx=4)

    # =====================================================
    # FILTER ACTIONS
    # =====================================================

    def clear_filters(self):
        self.search_entry.delete(0, "end")
        self.action_menu.set("ALL")
        self.result_menu.set("ALL")
        self.date_from_entry.delete(0, "end")
        self.date_to_entry.delete(0, "end")
        self.load_activities()

    # =====================================================
    # DETAIL WINDOW
    # =====================================================

    def show_activity_details(self, activity):
        try:
            self._require_manager_access()
            activity = get_admin_activity_by_id(activity[0])
            if not activity:
                raise PermissionError("The activity record is unavailable in this society.")
        except Exception as error:
            messagebox.showerror("Activity Details", str(error))
            return
        (
            activity_id,
            admin_id,
            admin_name,
            action_type,
            action_details,
            target_type,
            target_id,
            result,
            event_time,
        ) = activity

        window = ctk.CTkToplevel(self)
        window.title("Manager Activity Details")
        window.geometry("620x560")
        window.resizable(False, False)
        window.transient(self.winfo_toplevel())
        window.grab_set()

        ctk.CTkLabel(
            window,
            text=f"{_action_icon(action_type)} Activity Details",
            font=("Segoe UI", 24, "bold"),
        ).pack(pady=(24, 16))

        panel = ctk.CTkFrame(window, **frame_style("card"))
        panel.pack(fill="both", expand=True, padx=24, pady=(0, 18))
        panel.grid_columnconfigure(1, weight=1)

        rows = [
            ("Activity ID", activity_id),
            ("Manager ID", admin_id),
            ("Manager", admin_name or "-"),
            ("Action", _display_action(action_type)),
            ("Result", str(result or "INFO").upper()),
            ("Target Type", target_type or "-"),
            ("Target ID", target_id if target_id is not None else "-"),
            ("Event Time", event_time or "-"),
        ]

        for index, (label, value) in enumerate(rows):
            ctk.CTkLabel(
                panel,
                text=label,
                width=130,
                anchor="w",
                font=("Segoe UI", 13, "bold"),
            ).grid(row=index, column=0, sticky="nw", padx=(18, 8), pady=7)
            ctk.CTkLabel(
                panel,
                text=str(value),
                anchor="w",
                justify="left",
            ).grid(row=index, column=1, sticky="ew", padx=(8, 18), pady=7)

        ctk.CTkLabel(
            panel,
            text="Details",
            anchor="nw",
            font=("Segoe UI", 13, "bold"),
        ).grid(row=len(rows), column=0, sticky="nw", padx=(18, 8), pady=7)
        ctk.CTkLabel(
            panel,
            text=action_details or "No additional details recorded.",
            anchor="nw",
            justify="left",
            wraplength=390,
        ).grid(row=len(rows), column=1, sticky="ew", padx=(8, 18), pady=7)

        ctk.CTkButton(
            window,
            text="Close",
            width=140,
            command=window.destroy,
        ).pack(pady=(0, 22))

    # =====================================================
    # EXPORT
    # =====================================================

    def export_csv(self):
        if not self.loaded_activities:
            messagebox.showwarning(
                "Nothing to Export",
                "There are no currently displayed activity records.",
            )
            return

        try:
            self._require_manager_access()
        except Exception as error:
            messagebox.showerror("Export Failed", str(error))
            return

        default_name = datetime.now().strftime(
            "manager_activity_%Y%m%d_%H%M%S.csv"
        )
        path = filedialog.asksaveasfilename(
            title="Export Manager Activity",
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not path:
            return

        try:
            self._require_manager_access()
            self.loaded_activities = get_admin_activities(**self._filter_values(), limit=500)
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file)
                writer.writerow([
                    "Activity ID",
                    "Manager ID",
                    "Manager Name",
                    "Action Type",
                    "Action Details",
                    "Target Type",
                    "Target ID",
                    "Result",
                    "Event Time",
                ])
                writer.writerows(self.loaded_activities)

            messagebox.showinfo(
                "Export Complete",
                f"{len(self.loaded_activities)} activity record(s) exported successfully.",
            )
        except Exception as error:
            messagebox.showerror("Export Failed", str(error))

    # =====================================================
    # CONTROLLED DELETION
    # =====================================================

    def remove_activity(self, activity_id):
        confirmed = messagebox.askyesno(
            "Delete Audit Record",
            (
                "Delete this Manager activity record?\n\n"
                "This audit-history action cannot be undone."
            ),
        )
        if not confirmed:
            return

        try:
            self._require_manager_access()
            deleted = delete_admin_activity(activity_id)
            if deleted:
                messagebox.showinfo("Activity Deleted", "The record was deleted.")
            else:
                messagebox.showwarning(
                    "Record Not Found",
                    "The activity record no longer exists.",
                )
            self.load_activities()
        except Exception as error:
            messagebox.showerror("Delete Failed", str(error))

    def open_retention_dialog(self):
        try:
            self._require_manager_access()
        except Exception as error:
            messagebox.showerror("Audit Log Retention", str(error))
            return
        window = ctk.CTkToplevel(self)
        window.title("Audit Log Retention")
        window.geometry("480x330")
        window.resizable(False, False)
        window.transient(self.winfo_toplevel())
        window.grab_set()

        ctk.CTkLabel(
            window,
            text="🧹 Audit Log Retention",
            font=("Segoe UI", 23, "bold"),
        ).pack(pady=(25, 8))

        ctk.CTkLabel(
            window,
            text=(
                "Delete audit records strictly older than the cutoff date.\n"
                "Recent records and records on the cutoff date are preserved."
            ),
            justify="center",
            wraplength=410,
        ).pack(pady=(0, 18))

        cutoff_entry = ctk.CTkEntry(
            window,
            width=300,
            height=42,
            placeholder_text="Cutoff date: YYYY-MM-DD",
        )
        cutoff_entry.pack(pady=8)

        def perform_cleanup():
            cutoff = cutoff_entry.get().strip()
            try:
                datetime.strptime(cutoff, "%Y-%m-%d")
            except ValueError:
                messagebox.showwarning(
                    "Invalid Date",
                    "Enter the cutoff date in YYYY-MM-DD format.",
                    parent=window,
                )
                return

            confirmed = messagebox.askyesno(
                "Confirm Retention Cleanup",
                (
                    f"Permanently delete every Manager activity record "
                    f"older than {cutoff}?"
                ),
                parent=window,
            )
            if not confirmed:
                return

            try:
                self._require_manager_access()
                deleted = delete_admin_activities_before(cutoff)
                window.destroy()
                messagebox.showinfo(
                    "Cleanup Complete",
                    f"{deleted} old audit record(s) deleted.",
                )
                self.load_activities()
            except Exception as error:
                messagebox.showerror("Cleanup Failed", str(error), parent=window)

        button_row = ctk.CTkFrame(window, fg_color="transparent")
        button_row.pack(pady=20)

        ctk.CTkButton(
            button_row,
            text="Cancel",
            width=120,
            fg_color="#4B5563",
            hover_color="#374151",
            command=window.destroy,
        ).pack(side="left", padx=6)

        ctk.CTkButton(
            button_row,
            text="Delete Old Records",
            width=155,
            fg_color="#DC2626",
            hover_color="#B91C1C",
            command=perform_cleanup,
        ).pack(side="left", padx=6)


def show_admin_activity(parent, admin_session, back_callback=None):
    """Clear the parent and display Society Manager audit history."""
    for widget in parent.winfo_children():
        widget.destroy()

    page = AdminActivityPage(
        parent,
        admin_session,
        back_callback=back_callback,
    )
    page.pack(fill="both", expand=True)
    return page


# Compatibility names for future Manager portal modules.
show_society_admin_activity = show_admin_activity
show_admin_activity_logs = show_admin_activity
SocietyAdminActivityPage = AdminActivityPage
