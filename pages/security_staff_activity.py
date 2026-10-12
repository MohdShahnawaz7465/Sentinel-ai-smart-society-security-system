"""Administrator Security Staff activity/audit history page.

Project destination:
    pages/security_staff_activity.py
"""

import csv
from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES

from database.security_staff_activity_db import (
    delete_activities_before,
    delete_security_staff_activity,
    get_security_staff_action_types,
    get_security_staff_activities,
    security_staff_activity_counts,
)
from database.security_staff_db import get_all_security_staff


RESULT_OPTIONS = ("ALL", "SUCCESS", "FAILED", "DENIED", "CANCELLED", "INFO")
PATROL_ACTIONS = (
    "PATROL_OPEN",
    "PATROL_START",
    "PATROL_CHECKPOINT",
    "PATROL_COMPLETE",
)
DEFAULT_ACTION_OPTIONS = (
    "ALL",
    "PATROL",
    "COMMUNICATION",
    "LOGIN",
    "LOGOUT",
    "QR_SCAN",
    "VISITOR_VERIFY",
    "FACE_RECOGNITION",
    "ENTRY",
    "EXIT",
    "ALERT_REVIEW",
    "ALERT_RESOLVE",
    "INCIDENT_REPORT",
    "SHIFT_CHECK_IN",
    "SHIFT_CHECK_OUT",
    "PATROL_OPEN",
    "PATROL_START",
    "PATROL_CHECKPOINT",
    "PATROL_COMPLETE",
)


class SecurityStaffActivityPage(ctk.CTkFrame):
    """Searchable administrator view of immutable guard activity records."""

    def __init__(self, parent, back_callback=None):
        super().__init__(parent, fg_color="transparent")

        self.back_callback = back_callback
        self.staff_display_to_id = {"ALL STAFF": None}
        self.current_records = []
        self.search_job = None

        self._build_header()
        self._build_statistics()
        self._build_filters()
        self._build_activity_container()
        self.refresh_page()

    # =====================================================
    # HEADER
    # =====================================================

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent",
                     corner_radius=SIZES["corner"],
                 )
        header.pack(fill="x", padx=25, pady=(20, 8))

        heading_group = ctk.CTkFrame(header, fg_color="transparent",
                            corner_radius=SIZES["corner"],
                        )
        heading_group.pack(side="left")

        ctk.CTkLabel(
            heading_group,
            text="📜 Security Staff Activity Logs",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")

        ctk.CTkLabel(
            heading_group,
            text="Administrator audit history for guard and gate operations",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(3, 0))

        if self.back_callback is not None:
            ctk.CTkButton(
                header,
                text="← Back",
                width=95,
                height=SIZES["button_height"],
                fg_color=COLORS["card_hover"],
                hover_color=COLORS["border"],
                command=self.go_back,
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
            ).pack(side="right", padx=5)

        ctk.CTkButton(
            header,
            text="↻ Refresh",
            width=105,
            height=SIZES["button_height"],
            command=self.refresh_page,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right", padx=5)

    # =====================================================
    # STATISTICS
    # =====================================================

    def _build_statistics(self):
        statistics = ctk.CTkFrame(self, fg_color="transparent",
                         corner_radius=SIZES["corner"],
                     )
        statistics.pack(fill="x", padx=18, pady=4)

        self.total_label = self._stat_card(
            statistics,
            "Total Activities",
            "0",
            COLORS["primary"],
        )
        self.today_label = self._stat_card(
            statistics,
            "Today",
            "0",
            COLORS["resident"],
        )
        self.success_label = self._stat_card(
            statistics,
            "Successful",
            "0",
            COLORS["success"],
        )
        self.failed_label = self._stat_card(
            statistics,
            "Failed",
            "0",
            COLORS["warning"],
        )
        self.denied_label = self._stat_card(
            statistics,
            "Denied",
            "0",
            COLORS["danger"],
        )
        self.communication_label = self._stat_card(
            statistics,
            "Communication",
            "0",
            COLORS["primary"],
        )

    def _stat_card(self, parent, title, value, color):
        card = ctk.CTkFrame(parent, corner_radius=12,
                   fg_color=COLORS["surface"],
               )
        card.pack(side="left", fill="x", expand=True, padx=6, pady=5)

        ctk.CTkLabel(
            card,
            text=title,
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
        ).pack(pady=(9, 1))

        value_label = ctk.CTkLabel(
            card,
            text=value,
            font=FONTS["section_title"],
            text_color=color,
        )
        value_label.pack(pady=(0, 9))
        return value_label

    # =====================================================
    # FILTERS AND ACTION BAR
    # =====================================================

    def _build_filters(self):
        panel = ctk.CTkFrame(self, corner_radius=13,
                    fg_color=COLORS["surface"],
                )
        panel.pack(fill="x", padx=25, pady=8)

        first_row = ctk.CTkFrame(panel, fg_color="transparent",
                        corner_radius=SIZES["corner"],
                    )
        first_row.pack(fill="x", padx=12, pady=(11, 5))

        self.search_entry = ctk.CTkEntry(
            first_row,
            width=290,
            height=38,
            placeholder_text="Search staff, action, gate or details",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.search_entry.pack(side="left", padx=4)
        self.search_entry.bind("<Return>", lambda _event: self.load_activities())
        self.search_entry.bind("<KeyRelease>", self._schedule_search)

        self.staff_menu = ctk.CTkOptionMenu(
            first_row,
            values=["ALL STAFF"],
            width=205,
            height=38,
            command=lambda _value: self.load_activities(),
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        )
        self.staff_menu.set("ALL STAFF")
        self.staff_menu.pack(side="left", padx=4)

        self.action_menu = ctk.CTkOptionMenu(
            first_row,
            values=list(DEFAULT_ACTION_OPTIONS),
            width=175,
            height=38,
            command=lambda _value: self.load_activities(),
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        )
        self.action_menu.set("ALL")
        self.action_menu.pack(side="left", padx=4)

        self.result_menu = ctk.CTkOptionMenu(
            first_row,
            values=list(RESULT_OPTIONS),
            width=145,
            height=38,
            command=lambda _value: self.load_activities(),
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        )
        self.result_menu.set("ALL")
        self.result_menu.pack(side="left", padx=4)

        second_row = ctk.CTkFrame(panel, fg_color="transparent",
                         corner_radius=SIZES["corner"],
                     )
        second_row.pack(fill="x", padx=12, pady=(5, 11))

        ctk.CTkLabel(
            second_row,
            text="Date From:",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(side="left", padx=(4, 3))

        self.date_from_entry = ctk.CTkEntry(
            second_row,
            width=125,
            height=36,
            placeholder_text="YYYY-MM-DD",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.date_from_entry.pack(side="left", padx=(0, 7))

        ctk.CTkLabel(
            second_row,
            text="Date To:",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(side="left", padx=(4, 3))

        self.date_to_entry = ctk.CTkEntry(
            second_row,
            width=125,
            height=36,
            placeholder_text="YYYY-MM-DD",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.date_to_entry.pack(side="left", padx=(0, 7))

        ctk.CTkButton(
            second_row,
            text="Apply",
            width=75,
            height=SIZES["button_height"],
            command=self.load_activities,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            second_row,
            text="Clear Filters",
            width=105,
            height=SIZES["button_height"],
            fg_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=self.clear_filters,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            second_row,
            text="Export CSV",
            width=105,
            height=SIZES["button_height"],
            fg_color=COLORS["success"],
            hover_color=COLORS["success"],
            command=self.export_csv,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right", padx=4)

        ctk.CTkButton(
            second_row,
            text="Retention Cleanup",
            width=130,
            height=SIZES["button_height"],
            fg_color=COLORS["warning"],
            hover_color=COLORS["warning_hover"],
            command=self.open_retention_cleanup,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right", padx=4)

    def _build_activity_container(self):
        heading = ctk.CTkFrame(self, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        heading.pack(fill="x", padx=30, pady=(5, 0))

        ctk.CTkLabel(
            heading,
            text="Activity History",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(side="left")

        self.result_count_label = ctk.CTkLabel(
            heading,
            text="0 record(s)",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        )
        self.result_count_label.pack(side="right")

        self.activity_frame = ctk.CTkScrollableFrame(self,
                                  fg_color=COLORS["surface_alt"],
                                  corner_radius=SIZES["corner"],
                                  border_width=1,
                                  border_color=COLORS["border_soft"],
                              )
        self.activity_frame.pack(
            fill="both",
            expand=True,
            padx=25,
            pady=(6, 20),
        )

    # =====================================================
    # FILTER HELPERS
    # =====================================================

    def _schedule_search(self, _event=None):
        if self.search_job:
            try:
                self.after_cancel(self.search_job)
            except Exception:
                pass

        self.search_job = self.after(350, self.load_activities)

    @staticmethod
    def _validate_date(date_value):
        if not date_value:
            return True

        try:
            datetime.strptime(date_value, "%Y-%m-%d")
            return True
        except ValueError:
            return False

    def clear_filters(self):
        self.search_entry.delete(0, "end")
        self.date_from_entry.delete(0, "end")
        self.date_to_entry.delete(0, "end")
        self.staff_menu.set("ALL STAFF")
        self.action_menu.set("ALL")
        self.result_menu.set("ALL")
        self.load_activities()

    def _selected_staff_id(self):
        return self.staff_display_to_id.get(self.staff_menu.get())

    # =====================================================
    # DATA LOADING
    # =====================================================

    def refresh_page(self):
        self.load_staff_options()
        self.load_action_options()
        self.update_statistics()
        self.load_activities()

    def load_staff_options(self):
        selected = self.staff_menu.get()
        self.staff_display_to_id = {"ALL STAFF": None}

        try:
            staff_records = get_all_security_staff(status="ALL")
        except Exception as error:
            print("Activity page staff list error:", error)
            staff_records = []

        for staff in staff_records:
            display = f"#{staff[0]} - {staff[1]}"
            self.staff_display_to_id[display] = staff[0]

        values = list(self.staff_display_to_id.keys())
        self.staff_menu.configure(values=values)
        self.staff_menu.set(selected if selected in values else "ALL STAFF")

    def load_action_options(self):
        selected = self.action_menu.get()

        try:
            stored_actions = get_security_staff_action_types()
        except Exception as error:
            print("Activity action list error:", error)
            stored_actions = []

        values = ["ALL"]
        for action in list(DEFAULT_ACTION_OPTIONS[1:]) + stored_actions:
            if action and action not in values:
                values.append(action)

        self.action_menu.configure(values=values)
        self.action_menu.set(selected if selected in values else "ALL")

    def update_statistics(self):
        try:
            counts = security_staff_activity_counts()
        except Exception as error:
            messagebox.showerror("Statistics Error", str(error))
            return

        self.total_label.configure(text=str(counts["ALL"]))
        self.today_label.configure(text=str(counts["TODAY"]))
        self.success_label.configure(text=str(counts["SUCCESS"]))
        self.failed_label.configure(text=str(counts["FAILED"]))
        self.denied_label.configure(text=str(counts["DENIED"]))
        self.communication_label.configure(
            text=str(counts.get("COMMUNICATION", 0))
        )

    def load_activities(self):
        self.search_job = None

        date_from = self.date_from_entry.get().strip()
        date_to = self.date_to_entry.get().strip()

        if not self._validate_date(date_from) or not self._validate_date(date_to):
            messagebox.showwarning(
                "Invalid Date",
                "Enter filter dates in YYYY-MM-DD format.",
            )
            return

        if date_from and date_to and date_from > date_to:
            messagebox.showwarning(
                "Invalid Date Range",
                "Date From cannot be later than Date To.",
            )
            return

        for widget in self.activity_frame.winfo_children():
            widget.destroy()

        try:
            selected_action = self.action_menu.get()

            # PATROL is a convenient activity-group filter. The database
            # stores the individual PATROL_* action codes, so load the
            # matching records together and filter them here.
            database_action = (
                "ALL"
                if selected_action == "PATROL"
                else selected_action
            )

            self.current_records = get_security_staff_activities(
                staff_id=self._selected_staff_id(),
                action_type=database_action,
                result=self.result_menu.get(),
                keyword=self.search_entry.get().strip(),
                date_from=date_from or None,
                date_to=date_to or None,
                limit=500,
            )

            if selected_action == "PATROL":
                self.current_records = [
                    activity
                    for activity in self.current_records
                    if str(activity[3] or "").upper()
                    in PATROL_ACTIONS
                ]
        except Exception as error:
            messagebox.showerror("Database Error", str(error))
            self.current_records = []
            return

        self.result_count_label.configure(
            text=f"{len(self.current_records)} record(s)"
        )

        if not self.current_records:
            ctk.CTkLabel(
                self.activity_frame,
                text=(
                    "No Security Staff activities match the selected filters.\n"
                    "Activity will appear after guards use the Security Portal."
                ),
                font=FONTS["body"],
                justify="center",
                text_color=COLORS["text_muted"],
            ).pack(pady=65)
            return

        for activity in self.current_records:
            self._create_activity_card(activity)

    # =====================================================
    # ACTIVITY CARDS
    # =====================================================

    @staticmethod
    def _result_color(result):
        colors = {
            "SUCCESS": COLORS["success"],
            "FAILED": COLORS["warning"],
            "DENIED": COLORS["danger"],
            "CANCELLED": COLORS["text_muted"],
            "INFO": COLORS["primary"],
        }
        return colors.get(str(result or "").upper(), COLORS["text_muted"])

    @staticmethod
    def _action_icon(action):
        icons = {
            "LOGIN": "🔑",
            "LOGOUT": "🚪",
            "QR_SCAN": "▣",
            "VISITOR_VERIFY": "✅",
            "FACE_RECOGNITION": "🎥",
            "ENTRY": "➡",
            "EXIT": "⬅",
            "ALERT_REVIEW": "👁",
            "ALERT_RESOLVE": "🛡",
            "INCIDENT_REPORT": "🚨",
            "SHIFT_CHECK_IN": "🟢",
            "SHIFT_CHECK_OUT": "🔴",
            "PATROL_OPEN": "🚶",
            "PATROL_START": "▶",
            "PATROL_CHECKPOINT": "📍",
            "PATROL_COMPLETE": "🏁",
            "ANNOUNCEMENT_READ": "📢",
            "ANNOUNCEMENTS_READ": "📬",
            "MEETING_INVITATION_READ": "📅",
            "MEETING_RESPONSE": "✅",
        }
        return icons.get(str(action or "").upper(), "📌")

    @staticmethod
    def _action_label(action):
        """Convert stored audit action codes into readable UI labels."""
        labels = {
            "LOGIN": "Staff Login",
            "LOGOUT": "Staff Logout",
            "QR_SCAN": "Guest QR Scan",
            "VISITOR_VERIFY": "Visitor Verification",
            "FACE_RECOGNITION": "Face Recognition Started",
            "ENTRY": "Person Entry",
            "EXIT": "Person Exit",
            "ALERT_REVIEW": "Security Alert Reviewed",
            "ALERT_RESOLVE": "Security Alert Resolved",
            "INCIDENT_REPORT": "Incident Reported",
            "SHIFT_CHECK_IN": "Duty Check-In",
            "SHIFT_CHECK_OUT": "Duty Check-Out",
            "PATROL_OPEN": "My Patrols Opened",
            "PATROL_START": "Patrol Started",
            "PATROL_CHECKPOINT": "Patrol Checkpoint Completed",
            "PATROL_COMPLETE": "Patrol Completed",
            "ANNOUNCEMENT_READ": "Announcement Read",
            "ANNOUNCEMENTS_READ": "Announcements Marked Read",
            "MEETING_INVITATION_READ": "Meeting Invitation Viewed",
            "MEETING_RESPONSE": "Meeting Response",
        }
        normalized = str(action or "").upper()
        return labels.get(normalized, normalized.replace("_", " ").title() or "Activity")

    def _create_activity_card(self, activity):
        (
            activity_id,
            staff_id,
            staff_name,
            action_type,
            action_details,
            gate,
            target_type,
            target_id,
            result,
            event_time,
        ) = activity

        card = ctk.CTkFrame(self.activity_frame, corner_radius=11,
                   fg_color=COLORS["surface"],
               )
        card.pack(fill="x", padx=7, pady=5)

        icon_frame = ctk.CTkFrame(
            card,
            width=58,
            height=58,
            corner_radius=29,
            fg_color=COLORS["surface_alt"],
        )
        icon_frame.pack(side="left", padx=(12, 8), pady=12)
        icon_frame.pack_propagate(False)

        ctk.CTkLabel(
            icon_frame,
            text=self._action_icon(action_type),
            font=("Segoe UI Emoji", 22),
            text_color=COLORS["text"],
        ).pack(fill="both", expand=True)

        information = ctk.CTkFrame(card, fg_color="transparent",
                          corner_radius=SIZES["corner"],
                      )
        information.pack(side="left", fill="both", expand=True, pady=10)

        heading = ctk.CTkFrame(information, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        heading.pack(fill="x")

        ctk.CTkLabel(
            heading,
            text=(
                f"{staff_name or 'System'}  •  "
                f"{self._action_label(action_type)}"
            ),
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(side="left")

        ctk.CTkLabel(
            heading,
            text=str(result or "INFO").upper(),
            font=FONTS["body_bold"],
            text_color=self._result_color(result),
        ).pack(side="left", padx=12)

        target_text = "-"
        if target_type or target_id is not None:
            target_text = f"{target_type or 'Target'} #{target_id or '-'}"

        ctk.CTkLabel(
            information,
            text=(
                f"{action_details or 'No additional details'}\n"
                f"Gate: {gate or '-'}  |  Target: {target_text}\n"
                f"Staff ID: {staff_id or '-'}  |  {event_time or '-'}"
            ),
            font=FONTS["body"],
            justify="left",
            anchor="w",
            wraplength=680,
            text_color=COLORS["text"],
        ).pack(anchor="w", pady=(4, 0))

        buttons = ctk.CTkFrame(card, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        buttons.pack(side="right", padx=10, pady=10)

        ctk.CTkButton(
            buttons,
            text="Details",
            width=82,
            height=SIZES["button_height"],
            command=lambda record=activity: self.show_activity_details(record),
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(pady=3)

        ctk.CTkButton(
            buttons,
            text="Delete",
            width=82,
            height=SIZES["button_height"],
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            command=lambda aid=activity_id: self.remove_activity(aid),
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(pady=3)

    def show_activity_details(self, activity):
        (
            activity_id,
            staff_id,
            staff_name,
            action_type,
            action_details,
            gate,
            target_type,
            target_id,
            result,
            event_time,
        ) = activity

        window = ctk.CTkToplevel(self,
                     fg_color=COLORS["app_bg"],
                 )
        window.title(f"Activity #{activity_id}")
        window.geometry("560x520")
        window.resizable(False, False)
        window.transient(self.winfo_toplevel())
        window.grab_set()
        window.after(100, window.lift)

        ctk.CTkLabel(
            window,
            text=f"{self._action_icon(action_type)} Activity Details",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=(22, 14))

        card = ctk.CTkFrame(window, corner_radius=14,
                   fg_color=COLORS["surface"],
               )
        card.pack(fill="both", expand=True, padx=30, pady=(0, 18))

        detail_rows = (
            ("Activity ID", activity_id),
            ("Staff", staff_name or "System"),
            ("Staff ID", staff_id or "-"),
            ("Action", self._action_label(action_type)),
            ("Result", result or "-"),
            ("Gate", gate or "-"),
            ("Target Type", target_type or "-"),
            ("Target ID", target_id if target_id is not None else "-"),
            ("Time", event_time or "-"),
            ("Details", action_details or "No additional details"),
        )

        for label, value in detail_rows:
            row = ctk.CTkFrame(card, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
            row.pack(fill="x", padx=18, pady=5)

            ctk.CTkLabel(
                row,
                text=f"{label}:",
                width=115,
                anchor="w",
                font=FONTS["body_bold"],
                text_color=COLORS["text"],
            ).pack(side="left")

            ctk.CTkLabel(
                row,
                text=str(value),
                anchor="w",
                justify="left",
                wraplength=330,
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(side="left", fill="x", expand=True)

        ctk.CTkButton(
            window,
            text="Close",
            width=180,
            command=window.destroy,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(pady=(0, 20))

    # =====================================================
    # DELETE AND RETENTION
    # =====================================================

    def remove_activity(self, activity_id):
        confirmed = messagebox.askyesno(
            "Delete Audit Record",
            (
                f"Permanently delete activity #{activity_id}?\n\n"
                "Audit deletion cannot be undone."
            ),
            icon="warning",
        )

        if not confirmed:
            return

        try:
            deleted = delete_security_staff_activity(activity_id)
            if deleted:
                messagebox.showinfo("Activity Deleted", "Audit record deleted.")
            else:
                messagebox.showwarning("Not Found", "Audit record was not found.")

            self.refresh_page()
        except Exception as error:
            messagebox.showerror("Delete Failed", str(error))

    def open_retention_cleanup(self):
        window = ctk.CTkToplevel(self,
                     fg_color=COLORS["app_bg"],
                 )
        window.title("Activity Log Retention Cleanup")
        window.geometry("470x330")
        window.resizable(False, False)
        window.transient(self.winfo_toplevel())
        window.grab_set()
        window.after(100, window.lift)

        ctk.CTkLabel(
            window,
            text="🧹 Retention Cleanup",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=(24, 8))

        ctk.CTkLabel(
            window,
            text=(
                "Permanently delete activity records older than a cutoff date.\n"
                "Use YYYY-MM-DD format."
            ),
            justify="center",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(pady=(0, 15))

        cutoff_entry = ctk.CTkEntry(
            window,
            width=290,
            height=42,
            placeholder_text="Cutoff date: YYYY-MM-DD",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        cutoff_entry.pack(pady=8)

        def cleanup():
            cutoff = cutoff_entry.get().strip()

            if not self._validate_date(cutoff) or not cutoff:
                messagebox.showwarning(
                    "Invalid Date",
                    "Enter a valid cutoff date in YYYY-MM-DD format.",
                    parent=window,
                )
                return

            confirmed = messagebox.askyesno(
                "Confirm Retention Cleanup",
                f"Delete every activity record before {cutoff}?",
                icon="warning",
                parent=window,
            )

            if not confirmed:
                return

            try:
                deleted = delete_activities_before(cutoff)
                messagebox.showinfo(
                    "Cleanup Complete",
                    f"{deleted} old activity record(s) deleted.",
                    parent=window,
                )
                window.destroy()
                self.refresh_page()
            except Exception as error:
                messagebox.showerror("Cleanup Failed", str(error), parent=window)

        ctk.CTkButton(
            window,
            text="Delete Old Records",
            width=180,
            height=SIZES["button_height"],
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            command=cleanup,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(pady=10)

    # =====================================================
    # EXPORT
    # =====================================================

    def export_csv(self):
        if not self.current_records:
            messagebox.showwarning(
                "Nothing to Export",
                "No activity records match the current filters.",
            )
            return

        default_name = (
            "security_staff_activity_"
            f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        )

        path = filedialog.asksaveasfilename(
            title="Export Security Staff Activity",
            defaultextension=".csv",
            initialfile=default_name,
            filetypes=(("CSV Files", "*.csv"), ("All Files", "*.*")),
        )

        if not path:
            return

        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as csv_file:
                writer = csv.writer(csv_file)
                writer.writerow((
                    "Activity ID",
                    "Staff ID",
                    "Staff Name",
                    "Action",
                    "Details",
                    "Gate",
                    "Target Type",
                    "Target ID",
                    "Result",
                    "Event Time",
                ))
                writer.writerows(self.current_records)

            messagebox.showinfo(
                "Export Complete",
                f"{len(self.current_records)} activity record(s) exported.\n\n{path}",
            )
        except Exception as error:
            messagebox.showerror("Export Failed", str(error))

    # =====================================================
    # NAVIGATION
    # =====================================================

    def go_back(self):
        if callable(self.back_callback):
            self.back_callback()


def show_security_staff_activity(parent, back_callback=None):
    """Clear the supplied frame and display Security Staff audit history."""
    for widget in parent.winfo_children():
        widget.destroy()

    page = SecurityStaffActivityPage(
        parent,
        back_callback=back_callback,
    )
    page.pack(fill="both", expand=True)
    return page


# Compatibility aliases.
show_security_staff_activity_page = show_security_staff_activity
show_staff_activity_logs = show_security_staff_activity
