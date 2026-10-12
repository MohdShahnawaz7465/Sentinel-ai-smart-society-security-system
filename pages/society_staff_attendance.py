"""Manager page for Society Staff physical entry and exit history.

Project destination:
    pages/society_staff_attendance.py
"""

from datetime import datetime
from tkinter import messagebox

import customtkinter as ctk

from database.society_staff_entry_db import (
    get_all_society_staff_visits,
    get_staff_currently_inside,
    society_staff_visit_counts,
)
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


BACKGROUND = COLORS["app_bg"]
SURFACE = COLORS["surface"]
SURFACE_ALT = COLORS["surface_alt"]
BORDER = COLORS["border"]
TEXT = COLORS["text"]
MUTED = COLORS["text_muted"]
BLUE = COLORS["primary"]
GREEN = COLORS["success"]
ORANGE = "#EA580C"
PURPLE = COLORS["manager"]
RED = COLORS["danger"]

GROUP_OPTIONS = {
    "All Staff": "ALL",
    "Security Staff": "SECURITY",
    "Service Staff": "SERVICE_STAFF",
}

STATUS_OPTIONS = {
    "All Visits": "ALL",
    "Currently Inside": "INSIDE",
    "Exited": "EXITED",
}


def _manager_details(session):
    if isinstance(session, dict):
        return {
            "id": session.get("admin_id") or session.get("id"),
            "name": (
                session.get("full_name")
                or session.get("name")
                or "Society Manager"
            ),
            "role": str(session.get("role") or "SOCIETY_MANAGER").upper(),
        }

    if isinstance(session, (tuple, list)) and len(session) >= 2:
        return {
            "id": session[0],
            "name": session[1] or "Society Manager",
            "role": str(
                session[5] if len(session) > 5 else "SOCIETY_MANAGER"
            ).upper(),
        }

    return {
        "id": None,
        "name": "Society Manager",
        "role": "",
    }


def _group_label(value):
    if value == "SECURITY":
        return "Security Staff"
    if value == "SERVICE_STAFF":
        return "Service Staff"
    return str(value or "Unknown Staff").replace("_", " ").title()


def _format_time(value):
    if not value:
        return "—"

    try:
        parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        return parsed.strftime("%d %b %Y, %I:%M:%S %p")
    except (TypeError, ValueError):
        return str(value)


def _duration(entry_time, exit_time):
    if not entry_time:
        return "—"

    try:
        start = datetime.strptime(entry_time, "%Y-%m-%d %H:%M:%S")
        end = (
            datetime.strptime(exit_time, "%Y-%m-%d %H:%M:%S")
            if exit_time
            else datetime.now()
        )
        seconds = max(0, int((end - start).total_seconds()))
        hours, remainder = divmod(seconds, 3600)
        minutes, _seconds = divmod(remainder, 60)

        if hours:
            return f"{hours}h {minutes}m"
        return f"{minutes}m"
    except (TypeError, ValueError):
        return "—"


class SocietyStaffAttendancePage(ctk.CTkFrame):
    """Authenticated Manager view of Society Staff gate attendance."""

    def __init__(self, parent, manager_session, back_callback=None):
        super().__init__(parent, fg_color=BACKGROUND)

        self.parent_frame = parent
        self.manager = _manager_details(manager_session)
        self.back_callback = back_callback
        self.refresh_job = None
        self.search_job = None
        self.current_view = "HISTORY"
        self.summary_values = {}

        self._build_page()
        apply_button_consistency(self)

        if not self._manager_is_valid():
            self.after(50, self._show_access_denied)
            return

        self.load_data()

    # =====================================================
    # ACCESS CONTROL
    # =====================================================

    def _manager_is_valid(self):
        return bool(
            self.manager["id"]
            and self.manager["role"] in {
                "SOCIETY_MANAGER",
                "MANAGER",
                "ADMIN",
            }
        )

    def _show_access_denied(self):
        messagebox.showerror(
            "Access Denied",
            "Only the authenticated Society Manager can view staff attendance.",
            parent=self.winfo_toplevel(),
        )
        self.go_back()

    # =====================================================
    # PAGE LAYOUT
    # =====================================================

    def _build_page(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=24, pady=(20, 10))

        heading = ctk.CTkFrame(header, fg_color="transparent")
        heading.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            heading,
            text="🕒 Society Staff Attendance",
            font=FONTS["page_title"],
            text_color=TEXT,
        ).pack(anchor="w")

        ctk.CTkLabel(
            heading,
            text=(
                "Monitor physical society entry and exit for Security and "
                "Service Staff"
            ),
            font=FONTS["body"],
            text_color=MUTED,
        ).pack(anchor="w", pady=(3, 0))

        ctk.CTkButton(
            header,
            text="← Back to Dashboard",
            width=175,
            height=38,
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["card_hover"],
            command=self.go_back,
        ).pack(side="right", padx=(12, 0))

        ctk.CTkButton(
            header,
            text="⟳ Refresh",
            width=110,
            height=38,
            command=self.load_data,
        ).pack(side="right")

        self._build_summary_cards()
        self._build_view_buttons()
        self._build_filters()

        self.result_summary = ctk.CTkLabel(
            self,
            text="",
            font=("Segoe UI", 12, "bold"),
            text_color=MUTED,
        )
        self.result_summary.pack(fill="x", padx=28, pady=(8, 0), anchor="w")

        self.records_frame = ctk.CTkScrollableFrame(
            self,
            fg_color=SURFACE,
            corner_radius=14,
            border_width=1,
            border_color=BORDER,
        )
        self.records_frame.pack(
            fill="both",
            expand=True,
            padx=24,
            pady=(10, 20),
        )

    def _build_summary_cards(self):
        cards = ctk.CTkFrame(self, fg_color="transparent")
        cards.pack(fill="x", padx=18, pady=(5, 10))
        cards.grid_columnconfigure((0, 1, 2, 3), weight=1)

        definitions = (
            ("ALL_VISITS", "Total Visits", "📋", BLUE),
            ("CURRENTLY_INSIDE", "Currently Inside", "🟢", GREEN),
            ("TODAY_ENTRIES", "Today's Entries", "➡", PURPLE),
            ("TODAY_EXITS", "Today's Exits", "⬅", ORANGE),
        )

        for column, definition in enumerate(definitions):
            key, title, icon, color = definition
            card = ctk.CTkFrame(cards, **frame_style("card"))
            card.grid(
                row=0,
                column=column,
                sticky="nsew",
                padx=6,
                pady=5,
            )

            ctk.CTkLabel(
                card,
                text=f"{icon} {title}",
                font=("Segoe UI", 13, "bold"),
                text_color=MUTED,
            ).pack(pady=(14, 4))

            value = ctk.CTkLabel(
                card,
                text="0",
                font=("Segoe UI", 28, "bold"),
                text_color=color,
            )
            value.pack(pady=(0, 14))
            self.summary_values[key] = value

    def _build_view_buttons(self):
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=(3, 6))

        self.history_button = ctk.CTkButton(
            row,
            text="Complete History",
            width=160,
            height=38,
            command=lambda: self.set_view("HISTORY"),
        )
        self.history_button.pack(side="left", padx=(0, 8))

        self.inside_button = ctk.CTkButton(
            row,
            text="Currently Inside",
            width=160,
            height=38,
            command=lambda: self.set_view("INSIDE"),
        )
        self.inside_button.pack(side="left")

        self._update_view_buttons()

    def _build_filters(self):
        panel = ctk.CTkFrame(self, **frame_style("card"))
        panel.pack(fill="x", padx=24, pady=(3, 4))
        panel.grid_columnconfigure(0, weight=3)
        panel.grid_columnconfigure((1, 2, 3), weight=1)

        self.search_entry = ctk.CTkEntry(
            panel,
            height=40,
            placeholder_text="Search staff name, ID, group or gate",
        )
        self.search_entry.grid(
            row=0,
            column=0,
            sticky="ew",
            padx=(12, 6),
            pady=12,
        )
        self.search_entry.bind("<KeyRelease>", self._schedule_search)

        self.group_menu = ctk.CTkOptionMenu(
            panel,
            values=list(GROUP_OPTIONS),
            height=40,
            command=lambda _value: self.load_data(),
        )
        self.group_menu.set("All Staff")
        self.group_menu.grid(row=0, column=1, sticky="ew", padx=6, pady=12)

        self.status_menu = ctk.CTkOptionMenu(
            panel,
            values=list(STATUS_OPTIONS),
            height=40,
            command=lambda _value: self.load_data(),
        )
        self.status_menu.set("All Visits")
        self.status_menu.grid(row=0, column=2, sticky="ew", padx=6, pady=12)

        self.date_entry = ctk.CTkEntry(
            panel,
            height=40,
            placeholder_text="YYYY-MM-DD",
        )
        self.date_entry.grid(row=0, column=3, sticky="ew", padx=6, pady=12)
        self.date_entry.bind("<Return>", lambda _event: self.load_data())

        ctk.CTkButton(
            panel,
            text="Reset",
            width=85,
            height=40,
            fg_color="#4B5563",
            hover_color="#374151",
            command=self.reset_filters,
        ).grid(row=0, column=4, padx=(6, 12), pady=12)

    # =====================================================
    # FILTER AND VIEW ACTIONS
    # =====================================================

    def _schedule_search(self, _event=None):
        if self.search_job is not None:
            self.after_cancel(self.search_job)
        self.search_job = self.after(350, self.load_data)

    def set_view(self, view_name):
        self.current_view = view_name

        if view_name == "INSIDE":
            self.status_menu.set("Currently Inside")
        else:
            self.status_menu.set("All Visits")

        self._update_view_buttons()
        self.load_data()

    def _update_view_buttons(self):
        history_active = self.current_view == "HISTORY"
        self.history_button.configure(
            fg_color=BLUE if history_active else "#4B5563"
        )
        self.inside_button.configure(
            fg_color=GREEN if not history_active else "#4B5563"
        )

    def reset_filters(self):
        self.search_entry.delete(0, "end")
        self.date_entry.delete(0, "end")
        self.group_menu.set("All Staff")
        self.status_menu.set(
            "Currently Inside"
            if self.current_view == "INSIDE"
            else "All Visits"
        )
        self.load_data()

    def _validated_date(self):
        value = self.date_entry.get().strip()

        if not value:
            return None

        try:
            datetime.strptime(value, "%Y-%m-%d")
        except ValueError as error:
            raise ValueError("Date must use YYYY-MM-DD format.") from error

        return value

    # =====================================================
    # DATA LOADING
    # =====================================================

    def load_data(self):
        if not self.winfo_exists() or not self._manager_is_valid():
            return

        if self.search_job is not None:
            try:
                self.after_cancel(self.search_job)
            except Exception:
                pass
            self.search_job = None

        try:
            counts = society_staff_visit_counts()
            self._update_counts(counts)

            group = GROUP_OPTIONS[self.group_menu.get()]
            status = STATUS_OPTIONS[self.status_menu.get()]
            keyword = self.search_entry.get().strip() or None
            visit_date = self._validated_date()

            if self.current_view == "INSIDE":
                records = get_staff_currently_inside(
                    staff_group=None if group == "ALL" else group,
                    limit=1000,
                )

                if keyword:
                    lowered = keyword.lower()
                    records = [
                        row for row in records
                        if lowered in str(row["staff_name"] or "").lower()
                        or lowered in str(row["staff_id"]).lower()
                        or lowered in str(row["staff_group"] or "").lower()
                        or lowered in str(row["entry_gate"] or "").lower()
                    ]

                if visit_date:
                    records = [
                        row for row in records
                        if str(row["entry_time"] or "").startswith(visit_date)
                    ]
            else:
                records = get_all_society_staff_visits(
                    staff_group=group,
                    visit_status=status,
                    visit_date=visit_date,
                    keyword=keyword,
                    limit=1000,
                )

            self._render_records(records)

        except Exception as error:
            messagebox.showerror(
                "Attendance Error",
                f"Unable to load Society Staff attendance.\n\n{error}",
                parent=self.winfo_toplevel(),
            )

        self._schedule_refresh()

    def _update_counts(self, counts):
        for key, label in self.summary_values.items():
            label.configure(text=str(counts.get(key, 0)))

        inside_count = counts.get("CURRENTLY_INSIDE", 0)
        self.inside_button.configure(
            text=f"Currently Inside ({inside_count})"
        )

    def _schedule_refresh(self):
        if self.refresh_job is not None:
            try:
                self.after_cancel(self.refresh_job)
            except Exception:
                pass

        if self.winfo_exists():
            self.refresh_job = self.after(5000, self.load_data)

    # =====================================================
    # RECORD CARDS
    # =====================================================

    def _render_records(self, records):
        for widget in self.records_frame.winfo_children():
            widget.destroy()

        view_label = (
            "currently inside"
            if self.current_view == "INSIDE"
            else "attendance history"
        )
        self.result_summary.configure(
            text=f"Showing {len(records)} {view_label} record(s)"
        )

        if not records:
            ctk.CTkLabel(
                self.records_frame,
                text=(
                    "No Society Staff attendance records match the "
                    "selected filters."
                ),
                font=("Segoe UI", 15),
                text_color=MUTED,
            ).pack(pady=70)
            return

        for record in records:
            self._create_record_card(record)

    def _create_record_card(self, record):
        is_inside = (
            str(record["status"] or "").upper() == "INSIDE"
            and not record["exit_time"]
        )
        status_color = GREEN if is_inside else ORANGE
        status_text = "INSIDE" if is_inside else "EXITED"

        card = ctk.CTkFrame(self.records_frame, **frame_style("card"))
        card.pack(fill="x", padx=10, pady=7)

        stripe = ctk.CTkFrame(
            card,
            width=7,
            fg_color=status_color,
            corner_radius=5,
        )
        stripe.pack(side="left", fill="y", padx=(0, 10))
        stripe.pack_propagate(False)

        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(side="left", fill="both", expand=True, padx=8, pady=12)

        top = ctk.CTkFrame(body, fg_color="transparent")
        top.pack(fill="x")

        ctk.CTkLabel(
            top,
            text=(
                f"{record['staff_name'] or 'Unknown Staff'}  "
                f"•  {_group_label(record['staff_group'])}  "
                f"•  ID {record['staff_id']}"
            ),
            font=("Segoe UI", 16, "bold"),
            text_color=TEXT,
        ).pack(side="left")

        ctk.CTkLabel(
            top,
            text=status_text,
            font=("Segoe UI", 12, "bold"),
            text_color=status_color,
        ).pack(side="right", padx=10)

        timing = (
            f"Entry: {_format_time(record['entry_time'])}  "
            f"•  Exit: {_format_time(record['exit_time'])}\n"
            f"Entry Gate: {record['entry_gate'] or '—'}  "
            f"•  Exit Gate: {record['exit_gate'] or '—'}  "
            f"•  Duration: {_duration(record['entry_time'], record['exit_time'])}"
        )

        ctk.CTkLabel(
            body,
            text=timing,
            justify="left",
            anchor="w",
            font=("Segoe UI", 12),
            text_color=MUTED,
        ).pack(fill="x", anchor="w", pady=(6, 0))

        confidence_parts = []

        if record["entry_confidence"] is not None:
            confidence_parts.append(
                f"Entry confidence: {record['entry_confidence']:.2f}"
            )

        if record["exit_confidence"] is not None:
            confidence_parts.append(
                f"Exit confidence: {record['exit_confidence']:.2f}"
            )

        if confidence_parts:
            ctk.CTkLabel(
                body,
                text="  •  ".join(confidence_parts),
                font=("Segoe UI", 11),
                text_color="#93C5FD",
            ).pack(anchor="w", pady=(5, 0))

        if record["notes"]:
            ctk.CTkLabel(
                body,
                text=f"Notes: {record['notes']}",
                justify="left",
                anchor="w",
                wraplength=900,
                font=("Segoe UI", 11),
                text_color="#FBBF24",
            ).pack(fill="x", anchor="w", pady=(4, 0))

    # =====================================================
    # NAVIGATION AND CLEANUP
    # =====================================================

    def go_back(self):
        self._cancel_jobs()

        if callable(self.back_callback):
            self.back_callback()
            return

        self.destroy()

    def _cancel_jobs(self):
        for job_name in ("refresh_job", "search_job"):
            job = getattr(self, job_name, None)

            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception:
                    pass
                setattr(self, job_name, None)

    def destroy(self):
        self._cancel_jobs()
        super().destroy()


def show_society_staff_attendance(
    main_frame,
    manager_session,
    back_callback=None,
):
    """Clear the Manager content area and open staff attendance."""

    for widget in main_frame.winfo_children():
        widget.destroy()

    page = SocietyStaffAttendancePage(
        main_frame,
        manager_session=manager_session,
        back_callback=back_callback,
    )
    page.pack(fill="both", expand=True)
    return page


# Compatibility names for alternate Manager navigation modules.
StaffAttendancePage = SocietyStaffAttendancePage
show_staff_attendance = show_society_staff_attendance
show_society_staff_visit_history = show_society_staff_attendance

