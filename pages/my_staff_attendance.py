"""Personal Society Staff attendance page.

Project destination:
    pages/my_staff_attendance.py

The logged-in worker can only query attendance belonging to their own
staff_group and staff_id session pair.
"""

from datetime import datetime
from tkinter import messagebox

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES

from database.society_staff_entry_db import (
    get_active_staff_visit,
    get_staff_visit_history,
    normalise_staff_group,
    society_staff_visit_counts,
)


BACKGROUND = COLORS["app_bg"]
SURFACE = COLORS["surface"]
SURFACE_ALT = COLORS["surface_alt"]
BORDER = COLORS["border"]
TEXT = COLORS["text"]
MUTED = COLORS["text_muted"]
BLUE = COLORS["primary"]
GREEN = COLORS["success"]
ORANGE = COLORS["warning_hover"]
PURPLE = COLORS["resident"]


def _normalise_session(session):
    if isinstance(session, dict):
        staff_id = session.get("staff_id") or session.get("id")
        staff_group = session.get("staff_group")
        original_role = str(session.get("original_role") or "").upper()
        staff_type = session.get("staff_type") or "Society Staff"

        if not staff_group:
            if original_role in {"SECURITY", "GUARD"}:
                staff_group = "SECURITY"
            elif original_role in {"SERVICE_STAFF", "SERVICE"}:
                staff_group = "SERVICE_STAFF"

        return {
            "staff_id": staff_id,
            "staff_group": staff_group,
            "name": session.get("name") or "Society Staff",
            "staff_type": staff_type,
            "phone": session.get("phone") or "",
        }

    if isinstance(session, (tuple, list)) and len(session) >= 2:
        return {
            "staff_id": session[0],
            "staff_group": "SECURITY",
            "name": session[1] or "Security Staff",
            "staff_type": "Security Staff",
            "phone": session[2] if len(session) > 2 else "",
        }

    return {
        "staff_id": None,
        "staff_group": None,
        "name": "Society Staff",
        "staff_type": "Society Staff",
        "phone": "",
    }


def _format_time(value):
    if not value:
        return "—"

    try:
        parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        return parsed.strftime("%d %b %Y, %I:%M:%S %p")
    except (TypeError, ValueError):
        return str(value)


def _duration(entry_time, exit_time=None):
    if not entry_time:
        return "—"

    try:
        start = datetime.strptime(entry_time, "%Y-%m-%d %H:%M:%S")
        end = (
            datetime.strptime(exit_time, "%Y-%m-%d %H:%M:%S")
            if exit_time
            else datetime.now()
        )
        total_minutes = max(0, int((end - start).total_seconds() // 60))
        hours, minutes = divmod(total_minutes, 60)

        if hours:
            return f"{hours}h {minutes}m"
        return f"{minutes}m"
    except (TypeError, ValueError):
        return "—"


class MyStaffAttendancePage(ctk.CTkFrame):
    """Show only the authenticated worker's physical attendance."""

    def __init__(self, parent, staff_session, back_callback=None):
        super().__init__(parent, fg_color=BACKGROUND)

        self.parent_frame = parent
        self.session = _normalise_session(staff_session)
        self.back_callback = back_callback
        self.refresh_job = None
        self.summary_labels = {}

        self._build_page()

        if not self._session_is_valid():
            self.after(50, self._deny_access)
            return

        self.load_attendance()

    # =====================================================
    # SESSION SECURITY
    # =====================================================

    def _session_is_valid(self):
        try:
            staff_id = int(self.session["staff_id"])
            staff_group = normalise_staff_group(self.session["staff_group"])
        except (TypeError, ValueError):
            return False

        if staff_id <= 0:
            return False

        self.session["staff_id"] = staff_id
        self.session["staff_group"] = staff_group
        return True

    def _deny_access(self):
        messagebox.showerror(
            "Access Denied",
            "A valid Society Staff login session is required.",
            parent=self.winfo_toplevel(),
        )
        self.go_back()

    # =====================================================
    # LAYOUT
    # =====================================================

    def _build_page(self):
        header = ctk.CTkFrame(self, fg_color="transparent",
                     corner_radius=SIZES["corner"],
                 )
        header.pack(fill="x", padx=24, pady=(20, 10))

        heading = ctk.CTkFrame(header, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        heading.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            heading,
            text="🕒 My Attendance",
            font=FONTS["page_title"],
            text_color=TEXT,
        ).pack(anchor="w")

        ctk.CTkLabel(
            heading,
            text=(
                f"{self.session['name']}  •  "
                f"{self.session['staff_type']}  •  "
                f"Staff ID {self.session['staff_id'] or '—'}"
            ),
            font=FONTS["body"],
            text_color=MUTED,
        ).pack(anchor="w", pady=(3, 0))

        ctk.CTkButton(
            header,
            text="← Back",
            width=110,
            height=SIZES["button_height"],
            fg_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=self.go_back,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right", padx=(10, 0))

        ctk.CTkButton(
            header,
            text="⟳ Refresh",
            width=105,
            height=SIZES["button_height"],
            command=self.load_attendance,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right")

        self._build_current_status()
        self._build_summary()
        self._build_filters()

        self.result_label = ctk.CTkLabel(
            self,
            text="",
            font=FONTS["body_bold"],
            text_color=MUTED,
        )
        self.result_label.pack(fill="x", padx=28, pady=(8, 0), anchor="w")

        self.history_frame = ctk.CTkScrollableFrame(
            self,
            fg_color=SURFACE,
            corner_radius=14,
            border_width=1,
            border_color=BORDER,
        )
        self.history_frame.pack(
            fill="both",
            expand=True,
            padx=24,
            pady=(10, 20),
        )

    def _build_current_status(self):
        self.status_panel = ctk.CTkFrame(
            self,
            fg_color=SURFACE,
            corner_radius=14,
            border_width=1,
            border_color=BORDER,
        )
        self.status_panel.pack(fill="x", padx=24, pady=(4, 8))

        left = ctk.CTkFrame(self.status_panel, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        left.pack(side="left", fill="x", expand=True, padx=18, pady=14)

        ctk.CTkLabel(
            left,
            text="Current Society Status",
            font=FONTS["body_bold"],
            text_color=MUTED,
        ).pack(anchor="w")

        self.current_status_label = ctk.CTkLabel(
            left,
            text="Checking...",
            font=FONTS["section_title"],
            text_color=BLUE,
        )
        self.current_status_label.pack(anchor="w", pady=(3, 0))

        self.current_visit_label = ctk.CTkLabel(
            self.status_panel,
            text="",
            justify="right",
            font=FONTS["body"],
            text_color=MUTED,
        )
        self.current_visit_label.pack(side="right", padx=18, pady=14)

    def _build_summary(self):
        wrapper = ctk.CTkFrame(self, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        wrapper.pack(fill="x", padx=18, pady=(0, 8))
        wrapper.grid_columnconfigure((0, 1, 2), weight=1)

        definitions = (
            ("ALL_VISITS", "Total Visits", "📋", BLUE),
            ("TODAY_ENTRIES", "Today's Entries", "➡", PURPLE),
            ("TODAY_EXITS", "Today's Exits", "⬅", ORANGE),
        )

        for column, definition in enumerate(definitions):
            key, title, icon, color = definition
            card = ctk.CTkFrame(
                wrapper,
                fg_color=SURFACE,
                corner_radius=12,
                border_width=1,
                border_color=BORDER,
            )
            card.grid(
                row=0,
                column=column,
                sticky="nsew",
                padx=6,
                pady=4,
            )

            ctk.CTkLabel(
                card,
                text=f"{icon} {title}",
                font=FONTS["body_bold"],
                text_color=MUTED,
            ).pack(pady=(12, 3))

            value_label = ctk.CTkLabel(
                card,
                text="0",
                font=FONTS["page_title"],
                text_color=color,
            )
            value_label.pack(pady=(0, 12))
            self.summary_labels[key] = value_label

    def _build_filters(self):
        row = ctk.CTkFrame(
            self,
            fg_color=SURFACE,
            corner_radius=12,
            border_width=1,
            border_color=BORDER,
        )
        row.pack(fill="x", padx=24, pady=(2, 4))
        row.grid_columnconfigure(0, weight=1)

        self.status_menu = ctk.CTkOptionMenu(
            row,
            values=["All Visits", "Inside", "Exited"],
            height=38,
            command=lambda _value: self.load_attendance(),
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        )
        self.status_menu.set("All Visits")
        self.status_menu.grid(row=0, column=0, sticky="ew", padx=(12, 6), pady=12)

        self.date_entry = ctk.CTkEntry(
            row,
            width=180,
            height=38,
            placeholder_text="Entry date: YYYY-MM-DD",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.date_entry.grid(row=0, column=1, padx=6, pady=12)
        self.date_entry.bind("<Return>", lambda _event: self.load_attendance())

        ctk.CTkButton(
            row,
            text="Apply",
            width=85,
            height=SIZES["button_height"],
            command=self.load_attendance,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).grid(row=0, column=2, padx=6, pady=12)

        ctk.CTkButton(
            row,
            text="Reset",
            width=85,
            height=SIZES["button_height"],
            fg_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=self.reset_filters,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).grid(row=0, column=3, padx=(6, 12), pady=12)

    # =====================================================
    # DATA
    # =====================================================

    def _filter_date(self):
        value = self.date_entry.get().strip()

        if not value:
            return None

        try:
            datetime.strptime(value, "%Y-%m-%d")
        except ValueError as error:
            raise ValueError("Date must use YYYY-MM-DD format.") from error

        return value

    def reset_filters(self):
        self.status_menu.set("All Visits")
        self.date_entry.delete(0, "end")
        self.load_attendance()

    def load_attendance(self):
        if not self.winfo_exists() or not self._session_is_valid():
            return

        try:
            group = self.session["staff_group"]
            staff_id = self.session["staff_id"]
            counts = society_staff_visit_counts(group, staff_id)
            active_visit = get_active_staff_visit(group, staff_id)
            records = get_staff_visit_history(group, staff_id, limit=1000)

            selected_status = self.status_menu.get()
            selected_date = self._filter_date()

            if selected_status == "Inside":
                records = [
                    row for row in records
                    if str(row["status"] or "").upper() == "INSIDE"
                    and not row["exit_time"]
                ]
            elif selected_status == "Exited":
                records = [
                    row for row in records
                    if str(row["status"] or "").upper() in {"EXITED", "OUT"}
                ]

            if selected_date:
                records = [
                    row for row in records
                    if str(row["entry_time"] or "").startswith(selected_date)
                ]

            self._render_counts(counts)
            self._render_current_status(active_visit)
            self._render_history(records)

        except Exception as error:
            messagebox.showerror(
                "Attendance Error",
                f"Unable to load your attendance.\n\n{error}",
                parent=self.winfo_toplevel(),
            )

        self._schedule_refresh()

    def _render_counts(self, counts):
        for key, label in self.summary_labels.items():
            label.configure(text=str(counts.get(key, 0)))

    def _render_current_status(self, active_visit):
        if active_visit:
            self.current_status_label.configure(
                text="● INSIDE SOCIETY",
                text_color=GREEN,
            )
            self.current_visit_label.configure(
                text=(
                    f"Entered: {_format_time(active_visit['entry_time'])}\n"
                    f"Gate: {active_visit['entry_gate'] or '—'}  •  "
                    f"Duration: {_duration(active_visit['entry_time'])}"
                )
            )
        else:
            self.current_status_label.configure(
                text="● OUTSIDE SOCIETY",
                text_color=ORANGE,
            )
            self.current_visit_label.configure(
                text="No active society visit"
            )

    def _render_history(self, records):
        for widget in self.history_frame.winfo_children():
            widget.destroy()

        self.result_label.configure(
            text=f"Showing {len(records)} personal attendance record(s)"
        )

        if not records:
            ctk.CTkLabel(
                self.history_frame,
                text="No attendance records match the selected filters.",
                font=FONTS["body"],
                text_color=MUTED,
            ).pack(pady=65)
            return

        for record in records:
            self._create_history_card(record)

    def _create_history_card(self, record):
        is_inside = (
            str(record["status"] or "").upper() == "INSIDE"
            and not record["exit_time"]
        )
        status = "INSIDE" if is_inside else "EXITED"
        color = GREEN if is_inside else ORANGE

        card = ctk.CTkFrame(
            self.history_frame,
            fg_color=SURFACE_ALT,
            corner_radius=12,
            border_width=1,
            border_color=BORDER,
        )
        card.pack(fill="x", padx=10, pady=7)

        stripe = ctk.CTkFrame(card, width=7, fg_color=color, corner_radius=4)
        stripe.pack(side="left", fill="y", padx=(0, 10))
        stripe.pack_propagate(False)

        body = ctk.CTkFrame(card, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        body.pack(side="left", fill="both", expand=True, padx=8, pady=12)

        top = ctk.CTkFrame(body, fg_color="transparent",
                  corner_radius=SIZES["corner"],
              )
        top.pack(fill="x")

        ctk.CTkLabel(
            top,
            text=f"Visit #{record['id']}  •  {_format_time(record['entry_time'])}",
            font=FONTS["card_title"],
            text_color=TEXT,
        ).pack(side="left")

        ctk.CTkLabel(
            top,
            text=status,
            font=FONTS["body_bold"],
            text_color=color,
        ).pack(side="right", padx=10)

        ctk.CTkLabel(
            body,
            text=(
                f"Entry Gate: {record['entry_gate'] or '—'}  •  "
                f"Exit Gate: {record['exit_gate'] or '—'}  •  "
                f"Duration: {_duration(record['entry_time'], record['exit_time'])}\n"
                f"Exit Time: {_format_time(record['exit_time'])}"
            ),
            justify="left",
            anchor="w",
            font=FONTS["body"],
            text_color=MUTED,
        ).pack(fill="x", anchor="w", pady=(6, 0))

        confidence = []

        if record["entry_confidence"] is not None:
            confidence.append(
                f"Entry confidence: {record['entry_confidence']:.2f}"
            )

        if record["exit_confidence"] is not None:
            confidence.append(
                f"Exit confidence: {record['exit_confidence']:.2f}"
            )

        if confidence:
            ctk.CTkLabel(
                body,
                text="  •  ".join(confidence),
                font=FONTS["caption"],
                text_color=COLORS["primary"],
            ).pack(anchor="w", pady=(5, 0))

    # =====================================================
    # REFRESH AND NAVIGATION
    # =====================================================

    def _schedule_refresh(self):
        if self.refresh_job is not None:
            try:
                self.after_cancel(self.refresh_job)
            except Exception:
                pass

        if self.winfo_exists():
            self.refresh_job = self.after(5000, self.load_attendance)

    def go_back(self):
        self._cancel_refresh()

        if callable(self.back_callback):
            self.back_callback()
            return

        self.destroy()

    def _cancel_refresh(self):
        if self.refresh_job is not None:
            try:
                self.after_cancel(self.refresh_job)
            except Exception:
                pass
            self.refresh_job = None

    def destroy(self):
        self._cancel_refresh()
        super().destroy()


def show_my_staff_attendance(
    parent,
    staff_session,
    back_callback=None,
):
    """Render personal attendance inside a portal frame or child window."""

    for widget in parent.winfo_children():
        widget.destroy()

    page = MyStaffAttendancePage(
        parent,
        staff_session=staff_session,
        back_callback=back_callback,
    )
    page.pack(fill="both", expand=True)
    return page


# Compatibility names for unified and legacy staff portals.
SocietyStaffMyAttendancePage = MyStaffAttendancePage
show_society_staff_my_attendance = show_my_staff_attendance
show_security_staff_attendance = show_my_staff_attendance

