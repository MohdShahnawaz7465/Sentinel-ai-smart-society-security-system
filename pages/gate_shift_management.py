"""Administrator gate and security-staff shift management page.

Project destination:
    pages/gate_shift_management.py
"""

from datetime import datetime
from tkinter import messagebox

import customtkinter as ctk

from database.gate_shift_db import (
    add_security_gate,
    assign_security_staff_shift,
    check_in_security_staff,
    check_out_security_staff,
    delete_security_gate,
    delete_shift_assignment,
    gate_shift_counts,
    get_active_security_gates,
    get_security_gates,
    get_security_staff_shifts,
    get_shift_assignment_by_id,
    update_security_gate,
    update_security_gate_status,
    update_shift_assignment,
    update_shift_status,
)
from database.security_staff_db import get_all_security_staff
from database.society_admin_account_db import (
    safe_log_current_admin_activity,
)
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


SHIFT_TIMES = {
    "Morning": ("06:00", "14:00"),
    "Evening": ("14:00", "22:00"),
    "Night": ("22:00", "06:00"),
    "General": ("09:00", "17:00"),
}

STATUS_COLORS = {
    "ASSIGNED": COLORS["primary"],
    "ON_DUTY": COLORS["success"],
    "COMPLETED": "#475569",
    "CANCELLED": COLORS["danger"],
    "ABSENT": COLORS["warning"],
    "ACTIVE": COLORS["success"],
    "INACTIVE": COLORS["text_disabled"],
}


class GateShiftManagement(ctk.CTkFrame):
    """Complete administrator page for gates, rosters and duty attendance."""

    def __init__(self, parent, back_callback=None):
        super().__init__(parent, fg_color="transparent")
        self.parent_frame = parent
        self.back_callback = back_callback
        self.editing_shift_id = None
        self.editing_gate_id = None
        self.staff_map = {}
        self.gate_map = {}
        self.current_view = "Shift Schedule"

        self._build_header()
        self._build_statistics()
        self._build_navigation()
        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.pack(fill="both", expand=True, padx=22, pady=(0, 18))
        self.show_shift_schedule()
        apply_button_consistency(self)

    # =====================================================
    # PAGE SHELL
    # =====================================================

    def _build_header(self):
        header = ctk.CTkFrame(self, **frame_style("card"))
        header.pack(fill="x", padx=22, pady=(20, 12))

        text = ctk.CTkFrame(header, fg_color="transparent")
        text.pack(side="left", fill="x", expand=True, padx=20, pady=15)
        ctk.CTkLabel(
            text,
            text="🛡 Gate & Guard Shift Management",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            text,
            text="Assign guards, manage society gates and track duty attendance",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(3, 0))

        ctk.CTkButton(
            header, text="↻ Refresh", width=105, command=self.refresh_page
        ).pack(side="right", padx=(5, 20), pady=18)

        if self.back_callback:
            ctk.CTkButton(
                header,
                text="← Back",
                width=95,
                fg_color=COLORS["surface_alt"],
                hover_color=COLORS["card_hover"],
                command=self.back_callback,
            ).pack(side="right", padx=5, pady=18)

    def _build_statistics(self):
        self.stats_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.stats_frame.pack(fill="x", padx=22, pady=(0, 12))
        self.stat_labels = {}

        cards = (
            ("GATES", "Total Gates", "🚪"),
            ("ACTIVE_GATES", "Active Gates", "✅"),
            ("TODAY", "Today's Shifts", "📅"),
            ("ON_DUTY", "On Duty", "🟢"),
            ("COMPLETED", "Completed", "✓"),
            ("ABSENT", "Absent", "⚠"),
        )
        for index, (key, label, icon) in enumerate(cards):
            self.stats_frame.grid_columnconfigure(index, weight=1)
            card = ctk.CTkFrame(self.stats_frame, **frame_style("card"))
            card.grid(row=0, column=index, sticky="ew", padx=4)
            ctk.CTkLabel(card, text=f"{icon} {label}", font=("Segoe UI", 12)).pack(
                pady=(10, 1)
            )
            value = ctk.CTkLabel(card, text="0", font=("Segoe UI", 22, "bold"))
            value.pack(pady=(0, 9))
            self.stat_labels[key] = value
        self.refresh_statistics()

    def _build_navigation(self):
        self.view_switch = ctk.CTkSegmentedButton(
            self,
            values=["Shift Schedule", "Manage Gates"],
            command=self.change_view,
            height=38,
        )
        self.view_switch.set("Shift Schedule")
        self.view_switch.pack(pady=(0, 14))

    def change_view(self, value):
        self.current_view = value
        if value == "Manage Gates":
            self.show_gate_management()
        else:
            self.show_shift_schedule()

    def clear_content(self):
        for widget in self.content.winfo_children():
            widget.destroy()

    def refresh_statistics(self):
        try:
            counts = gate_shift_counts()
            for key, label in self.stat_labels.items():
                label.configure(text=str(counts.get(key, 0)))
        except Exception as error:
            print("Gate/shift statistics error:", error)

    def refresh_page(self):
        self.refresh_statistics()
        if self.current_view == "Manage Gates":
            self.show_gate_management()
        else:
            self.show_shift_schedule()

    # =====================================================
    # SHIFT SCHEDULE
    # =====================================================

    def show_shift_schedule(self):
        self.current_view = "Shift Schedule"
        self.clear_content()

        body = ctk.CTkFrame(self.content, fg_color="transparent")
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(0, weight=0, minsize=360)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        self.shift_form = ctk.CTkScrollableFrame(
            body, width=340, label_text="Assign / Edit Guard Shift"
        )
        self.shift_form.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self._build_shift_form()

        right = ctk.CTkFrame(body)
        right.grid(row=0, column=1, sticky="nsew")
        self._build_shift_filters(right)
        self.shift_list = ctk.CTkScrollableFrame(right)
        self.shift_list.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.load_shifts()

    def _field_label(self, parent, text):
        ctk.CTkLabel(parent, text=text, font=("Segoe UI", 13, "bold")).pack(
            anchor="w", padx=12, pady=(8, 2)
        )

    def _build_shift_form(self):
        active_staff = get_all_security_staff(status="ACTIVE")
        active_gates = get_active_security_gates()

        self.staff_map = {f"#{row[0]} - {row[1]}": row[0] for row in active_staff}
        self.gate_map = {f"#{row[0]} - {row[1]}": row[0] for row in active_gates}

        self._field_label(self.shift_form, "Security Guard *")
        staff_values = list(self.staff_map) or ["No active staff available"]
        self.staff_menu = ctk.CTkOptionMenu(self.shift_form, values=staff_values)
        self.staff_menu.pack(fill="x", padx=12)

        self._field_label(self.shift_form, "Gate *")
        gate_values = list(self.gate_map) or ["No active gates available"]
        self.gate_menu = ctk.CTkOptionMenu(self.shift_form, values=gate_values)
        self.gate_menu.pack(fill="x", padx=12)

        self._field_label(self.shift_form, "Shift *")
        self.shift_name_menu = ctk.CTkOptionMenu(
            self.shift_form,
            values=list(SHIFT_TIMES),
            command=self.apply_default_shift_time,
        )
        self.shift_name_menu.set("Morning")
        self.shift_name_menu.pack(fill="x", padx=12)

        self._field_label(self.shift_form, "Duty Date (YYYY-MM-DD) *")
        self.duty_date_entry = ctk.CTkEntry(self.shift_form)
        self.duty_date_entry.insert(0, datetime.now().strftime("%Y-%m-%d"))
        self.duty_date_entry.pack(fill="x", padx=12)

        time_row = ctk.CTkFrame(self.shift_form, fg_color="transparent")
        time_row.pack(fill="x", padx=8)
        for column in (0, 1):
            time_row.grid_columnconfigure(column, weight=1)
        ctk.CTkLabel(time_row, text="Start (HH:MM)").grid(
            row=0, column=0, sticky="w", padx=4, pady=(9, 2)
        )
        ctk.CTkLabel(time_row, text="End (HH:MM)").grid(
            row=0, column=1, sticky="w", padx=4, pady=(9, 2)
        )
        self.start_time_entry = ctk.CTkEntry(time_row)
        self.start_time_entry.grid(row=1, column=0, sticky="ew", padx=4)
        self.end_time_entry = ctk.CTkEntry(time_row)
        self.end_time_entry.grid(row=1, column=1, sticky="ew", padx=4)

        self._field_label(self.shift_form, "Status")
        self.shift_status_menu = ctk.CTkOptionMenu(
            self.shift_form,
            values=["ASSIGNED", "ON_DUTY", "COMPLETED", "CANCELLED", "ABSENT"],
        )
        self.shift_status_menu.set("ASSIGNED")
        self.shift_status_menu.pack(fill="x", padx=12)

        self._field_label(self.shift_form, "Assigned By")
        self.assigned_by_entry = ctk.CTkEntry(self.shift_form)
        self.assigned_by_entry.insert(0, "Administrator")
        self.assigned_by_entry.pack(fill="x", padx=12)

        self._field_label(self.shift_form, "Notes")
        self.shift_notes = ctk.CTkTextbox(self.shift_form, height=75)
        self.shift_notes.pack(fill="x", padx=12)

        buttons = ctk.CTkFrame(self.shift_form, fg_color="transparent")
        buttons.pack(fill="x", padx=8, pady=16)
        self.save_shift_button = ctk.CTkButton(
            buttons, text="Assign Shift", command=self.save_shift
        )
        self.save_shift_button.pack(side="left", fill="x", expand=True, padx=4)
        ctk.CTkButton(
            buttons,
            text="Clear",
            width=80,
            fg_color="#64748B",
            command=self.reset_shift_form,
        ).pack(side="left", padx=4)
        self.apply_default_shift_time("Morning")

    def apply_default_shift_time(self, shift_name):
        start, end = SHIFT_TIMES.get(shift_name, ("09:00", "17:00"))
        for entry, value in ((self.start_time_entry, start), (self.end_time_entry, end)):
            entry.delete(0, "end")
            entry.insert(0, value)

    def _build_shift_filters(self, parent):
        filters = ctk.CTkFrame(parent, fg_color="transparent")
        filters.pack(fill="x", padx=12, pady=12)
        self.shift_search = ctk.CTkEntry(
            filters, width=210, placeholder_text="Search guard, gate, shift..."
        )
        self.shift_search.pack(side="left", padx=(0, 6))
        self.shift_search.bind("<Return>", lambda _event: self.load_shifts())

        self.shift_date_filter = ctk.CTkEntry(
            filters, width=130, placeholder_text="YYYY-MM-DD"
        )
        self.shift_date_filter.pack(side="left", padx=6)

        self.shift_filter_menu = ctk.CTkOptionMenu(
            filters,
            width=125,
            values=["ALL", "ASSIGNED", "ON_DUTY", "COMPLETED", "ABSENT", "CANCELLED"],
            command=lambda _value: self.load_shifts(),
        )
        self.shift_filter_menu.set("ALL")
        self.shift_filter_menu.pack(side="left", padx=6)
        ctk.CTkButton(filters, text="Apply", width=75, command=self.load_shifts).pack(
            side="left", padx=6
        )
        ctk.CTkButton(
            filters, text="Today", width=75, command=self.filter_today
        ).pack(side="left", padx=6)

    def filter_today(self):
        self.shift_date_filter.delete(0, "end")
        self.shift_date_filter.insert(0, datetime.now().strftime("%Y-%m-%d"))
        self.load_shifts()

    def save_shift(self):
        staff_id = self.staff_map.get(self.staff_menu.get())
        gate_id = self.gate_map.get(self.gate_menu.get())
        if not staff_id or not gate_id:
            messagebox.showwarning(
                "Missing Records", "Create an active guard and active gate first."
            )
            return

        values = {
            "gate_id": gate_id,
            "shift_name": self.shift_name_menu.get(),
            "duty_date": self.duty_date_entry.get().strip(),
            "start_time": self.start_time_entry.get().strip(),
            "end_time": self.end_time_entry.get().strip(),
            "assigned_by": self.assigned_by_entry.get().strip() or "Administrator",
            "notes": self.shift_notes.get("1.0", "end").strip(),
        }
        try:
            datetime.strptime(values["duty_date"], "%Y-%m-%d")
            datetime.strptime(values["start_time"], "%H:%M")
            datetime.strptime(values["end_time"], "%H:%M")

            if self.editing_shift_id:
                changed = update_shift_assignment(
                    self.editing_shift_id,
                    status=self.shift_status_menu.get(),
                    **values,
                )
                message = "Shift assignment updated." if changed else "No shift was updated."
                if changed:
                    safe_log_current_admin_activity(
                        "SHIFT_UPDATED",
                        f"Updated shift assignment #{self.editing_shift_id}.",
                        target_type="SECURITY_STAFF_SHIFT",
                        target_id=self.editing_shift_id,
                    )
            else:
                assignment_id = assign_security_staff_shift(
                    staff_id=staff_id, **values
                )
                message = f"Shift #{assignment_id} assigned successfully."
                safe_log_current_admin_activity(
                    "SHIFT_ASSIGNED",
                    f"Assigned shift #{assignment_id} to security staff #{staff_id}.",
                    target_type="SECURITY_STAFF_SHIFT",
                    target_id=assignment_id,
                )

            messagebox.showinfo("Shift Saved", message)
            self.reset_shift_form()
            self.load_shifts()
            self.refresh_statistics()
        except Exception as error:
            messagebox.showerror("Unable to Save Shift", str(error))

    def reset_shift_form(self):
        self.editing_shift_id = None
        self.save_shift_button.configure(text="Assign Shift")
        if self.staff_map:
            self.staff_menu.configure(state="normal")
            self.staff_menu.set(next(iter(self.staff_map)))
        self.shift_name_menu.set("Morning")
        self.shift_status_menu.set("ASSIGNED")
        self.duty_date_entry.delete(0, "end")
        self.duty_date_entry.insert(0, datetime.now().strftime("%Y-%m-%d"))
        self.assigned_by_entry.delete(0, "end")
        self.assigned_by_entry.insert(0, "Administrator")
        self.shift_notes.delete("1.0", "end")
        self.apply_default_shift_time("Morning")

    def edit_shift(self, assignment_id):
        row = get_shift_assignment_by_id(assignment_id)
        if not row:
            messagebox.showerror("Not Found", "Shift assignment was not found.")
            return
        self.editing_shift_id = assignment_id

        staff_label = next((key for key, value in self.staff_map.items() if value == row[1]), None)
        gate_label = next((key for key, value in self.gate_map.items() if value == row[3]), None)
        if not staff_label:
            staff_label = f"#{row[1]} - {row[2]}"
            self.staff_map[staff_label] = row[1]
            self.staff_menu.configure(values=list(self.staff_map))
        if not gate_label:
            gate_label = f"#{row[3]} - {row[4]}"
            self.gate_map[gate_label] = row[3]
            self.gate_menu.configure(values=list(self.gate_map))

        self.staff_menu.set(staff_label)
        self.staff_menu.configure(state="disabled")
        self.gate_menu.set(gate_label)
        self.shift_name_menu.set(row[5])
        for entry, value in (
            (self.duty_date_entry, row[6]),
            (self.start_time_entry, row[7]),
            (self.end_time_entry, row[8]),
            (self.assigned_by_entry, row[10] or "Administrator"),
        ):
            entry.delete(0, "end")
            entry.insert(0, value)
        self.shift_status_menu.set(row[9])
        self.shift_notes.delete("1.0", "end")
        self.shift_notes.insert("1.0", row[11] or "")
        self.save_shift_button.configure(text="Update Shift")

    def load_shifts(self):
        for widget in self.shift_list.winfo_children():
            widget.destroy()
        duty_date = self.shift_date_filter.get().strip() or None
        try:
            rows = get_security_staff_shifts(
                duty_date=duty_date,
                status=self.shift_filter_menu.get(),
                keyword=self.shift_search.get().strip(),
            )
        except Exception as error:
            messagebox.showerror("Shift Load Failed", str(error))
            return

        if not rows:
            ctk.CTkLabel(
                self.shift_list,
                text="No shift assignments match these filters.",
                font=("Segoe UI", 15),
            ).pack(pady=55)
            return

        for row in rows:
            self._create_shift_card(row)

    def _create_shift_card(self, row):
        assignment_id, staff_id, staff_name, gate_id, gate_name = row[:5]
        shift_name, duty_date, start_time, end_time, status = row[5:10]
        assigned_by, notes, check_in, check_out = row[10:14]

        card = ctk.CTkFrame(self.shift_list, **frame_style("card"))
        card.pack(fill="x", padx=7, pady=6)
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(12, 3))
        ctk.CTkLabel(
            top,
            text=f"🛡 {staff_name}   •   {gate_name}",
            font=("Segoe UI", 16, "bold"),
        ).pack(side="left")
        ctk.CTkLabel(
            top,
            text=status,
            fg_color=STATUS_COLORS.get(status, "#475569"),
            corner_radius=7,
            font=("Segoe UI", 11, "bold"),
            padx=9,
            pady=3,
        ).pack(side="right")

        details = (
            f"📅 {duty_date}   ⏰ {start_time}–{end_time}   Shift: {shift_name}\n"
            f"Check-in: {check_in or '-'}   |   Check-out: {check_out or '-'}\n"
            f"Assigned by: {assigned_by or '-'}"
        )
        if notes:
            details += f"\nNotes: {notes}"
        ctk.CTkLabel(
            card, text=details, justify="left", anchor="w", font=("Segoe UI", 12)
        ).pack(fill="x", padx=14, pady=(2, 7))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(fill="x", padx=10, pady=(0, 11))
        ctk.CTkButton(
            actions, text="Edit", width=62,
            command=lambda aid=assignment_id: self.edit_shift(aid),
        ).pack(side="left", padx=3)

        if not check_in and status not in ("CANCELLED", "COMPLETED", "ABSENT"):
            ctk.CTkButton(
                actions, text="Check In", width=78, fg_color="#16A34A",
                command=lambda aid=assignment_id: self.check_in(aid),
            ).pack(side="left", padx=3)
        if check_in and not check_out and status != "CANCELLED":
            ctk.CTkButton(
                actions, text="Check Out", width=82, fg_color="#0F766E",
                command=lambda aid=assignment_id: self.check_out(aid),
            ).pack(side="left", padx=3)
        if status == "ASSIGNED":
            ctk.CTkButton(
                actions, text="Absent", width=68, fg_color="#D97706",
                command=lambda aid=assignment_id: self.set_shift_status(aid, "ABSENT"),
            ).pack(side="left", padx=3)
            ctk.CTkButton(
                actions, text="Cancel", width=68, fg_color="#B91C1C",
                command=lambda aid=assignment_id: self.set_shift_status(aid, "CANCELLED"),
            ).pack(side="left", padx=3)
        ctk.CTkButton(
            actions, text="Delete", width=68, fg_color="#7F1D1D",
            command=lambda aid=assignment_id: self.remove_shift(aid),
        ).pack(side="right", padx=3)

    def check_in(self, assignment_id):
        try:
            status, value = check_in_security_staff(assignment_id)
            messages = {
                "CHECKED_IN": f"Guard checked in at {value}.",
                "ALREADY_CHECKED_IN": f"Guard already checked in at {value}.",
                "CANCELLED": "A cancelled shift cannot be checked in.",
                "NOT_FOUND": "Shift assignment was not found.",
            }
            messagebox.showinfo("Duty Check-In", messages.get(status, status))
            self.load_shifts()
            self.refresh_statistics()
        except Exception as error:
            messagebox.showerror("Check-In Failed", str(error))

    def check_out(self, assignment_id):
        try:
            status, value = check_out_security_staff(assignment_id)
            messages = {
                "CHECKED_OUT": f"Guard checked out at {value}.",
                "ALREADY_CHECKED_OUT": f"Guard already checked out at {value}.",
                "NOT_CHECKED_IN": "The guard must check in first.",
                "NOT_FOUND": "Shift assignment was not found.",
            }
            messagebox.showinfo("Duty Check-Out", messages.get(status, status))
            self.load_shifts()
            self.refresh_statistics()
        except Exception as error:
            messagebox.showerror("Check-Out Failed", str(error))

    def set_shift_status(self, assignment_id, status):
        if not messagebox.askyesno("Confirm Status", f"Mark this shift as {status}?"):
            return
        try:
            changed = update_shift_status(assignment_id, status)
            if changed:
                safe_log_current_admin_activity(
                    "SHIFT_STATUS_UPDATED",
                    f"Changed shift #{assignment_id} status to {status}.",
                    target_type="SECURITY_STAFF_SHIFT",
                    target_id=assignment_id,
                )
            self.load_shifts()
            self.refresh_statistics()
        except Exception as error:
            messagebox.showerror("Status Update Failed", str(error))

    def remove_shift(self, assignment_id):
        if not messagebox.askyesno(
            "Delete Shift", "Permanently delete this shift assignment?"
        ):
            return
        try:
            deleted = delete_shift_assignment(assignment_id)
            if deleted:
                safe_log_current_admin_activity(
                    "SHIFT_DELETED",
                    f"Deleted shift assignment #{assignment_id}.",
                    target_type="SECURITY_STAFF_SHIFT",
                    target_id=assignment_id,
                )
            if self.editing_shift_id == assignment_id:
                self.reset_shift_form()
            self.load_shifts()
            self.refresh_statistics()
        except Exception as error:
            messagebox.showerror("Delete Failed", str(error))

    # =====================================================
    # GATE MANAGEMENT
    # =====================================================

    def show_gate_management(self):
        self.current_view = "Manage Gates"
        self.clear_content()
        body = ctk.CTkFrame(self.content, fg_color="transparent")
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(0, weight=0, minsize=355)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        form = ctk.CTkFrame(body, width=340, **frame_style("card"))
        form.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        ctk.CTkLabel(form, text="Add / Edit Security Gate", font=("Segoe UI", 18, "bold")).pack(
            pady=(18, 8)
        )
        self._field_label(form, "Gate Name *")
        self.gate_name_entry = ctk.CTkEntry(form, placeholder_text="Example: North Gate")
        self.gate_name_entry.pack(fill="x", padx=15)
        self._field_label(form, "Location")
        self.gate_location_entry = ctk.CTkEntry(form, placeholder_text="Gate location")
        self.gate_location_entry.pack(fill="x", padx=15)
        self._field_label(form, "Description")
        self.gate_description = ctk.CTkTextbox(form, height=105)
        self.gate_description.pack(fill="x", padx=15)
        self._field_label(form, "Status")
        self.gate_status_menu = ctk.CTkOptionMenu(form, values=["ACTIVE", "INACTIVE"])
        self.gate_status_menu.set("ACTIVE")
        self.gate_status_menu.pack(fill="x", padx=15)
        buttons = ctk.CTkFrame(form, fg_color="transparent")
        buttons.pack(fill="x", padx=11, pady=20)
        self.save_gate_button = ctk.CTkButton(buttons, text="Add Gate", command=self.save_gate)
        self.save_gate_button.pack(side="left", fill="x", expand=True, padx=4)
        ctk.CTkButton(
            buttons, text="Clear", width=78, fg_color="#64748B", command=self.reset_gate_form
        ).pack(side="left", padx=4)

        right = ctk.CTkFrame(body)
        right.grid(row=0, column=1, sticky="nsew")
        filters = ctk.CTkFrame(right, fg_color="transparent")
        filters.pack(fill="x", padx=12, pady=12)
        self.gate_search = ctk.CTkEntry(filters, width=260, placeholder_text="Search gates...")
        self.gate_search.pack(side="left", padx=(0, 8))
        self.gate_search.bind("<Return>", lambda _event: self.load_gates())
        self.gate_filter = ctk.CTkOptionMenu(
            filters, values=["ALL", "ACTIVE", "INACTIVE"],
            command=lambda _value: self.load_gates(),
        )
        self.gate_filter.set("ALL")
        self.gate_filter.pack(side="left", padx=5)
        ctk.CTkButton(filters, text="Search", width=85, command=self.load_gates).pack(
            side="left", padx=5
        )
        self.gate_list = ctk.CTkScrollableFrame(right)
        self.gate_list.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.load_gates()

    def save_gate(self):
        name = self.gate_name_entry.get().strip()
        if not name:
            messagebox.showwarning("Missing Name", "Gate name is required.")
            return
        try:
            values = (
                name,
                self.gate_location_entry.get().strip(),
                self.gate_description.get("1.0", "end").strip(),
                self.gate_status_menu.get(),
            )
            if self.editing_gate_id:
                changed = update_security_gate(self.editing_gate_id, *values)
                message = "Gate updated successfully." if changed else "No gate was updated."
                if changed:
                    safe_log_current_admin_activity(
                        "GATE_UPDATED",
                        f"Updated security gate {name}.",
                        target_type="SECURITY_GATE",
                        target_id=self.editing_gate_id,
                    )
            else:
                gate_id = add_security_gate(*values)
                message = f"Gate #{gate_id} added successfully."
                safe_log_current_admin_activity(
                    "GATE_CREATED",
                    f"Created security gate {name}.",
                    target_type="SECURITY_GATE",
                    target_id=gate_id,
                )
            messagebox.showinfo("Gate Saved", message)
            self.reset_gate_form()
            self.load_gates()
            self.refresh_statistics()
        except Exception as error:
            messagebox.showerror("Unable to Save Gate", str(error))

    def reset_gate_form(self):
        self.editing_gate_id = None
        self.save_gate_button.configure(text="Add Gate")
        self.gate_name_entry.delete(0, "end")
        self.gate_location_entry.delete(0, "end")
        self.gate_description.delete("1.0", "end")
        self.gate_status_menu.set("ACTIVE")

    def edit_gate(self, row):
        self.editing_gate_id = row[0]
        for entry, value in (
            (self.gate_name_entry, row[1]),
            (self.gate_location_entry, row[2] or ""),
        ):
            entry.delete(0, "end")
            entry.insert(0, value)
        self.gate_description.delete("1.0", "end")
        self.gate_description.insert("1.0", row[3] or "")
        self.gate_status_menu.set(str(row[4] or "ACTIVE").upper())
        self.save_gate_button.configure(text="Update Gate")

    def load_gates(self):
        for widget in self.gate_list.winfo_children():
            widget.destroy()
        try:
            rows = get_security_gates(
                status=self.gate_filter.get(), keyword=self.gate_search.get().strip()
            )
        except Exception as error:
            messagebox.showerror("Gate Load Failed", str(error))
            return
        if not rows:
            ctk.CTkLabel(self.gate_list, text="No gates found.", font=("Segoe UI", 15)).pack(
                pady=55
            )
            return
        for row in rows:
            card = ctk.CTkFrame(self.gate_list, **frame_style("card"))
            card.pack(fill="x", padx=7, pady=6)
            info = ctk.CTkFrame(card, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=14, pady=12)
            ctk.CTkLabel(
                info, text=f"🚪 {row[1]}", font=("Segoe UI", 16, "bold")
            ).pack(anchor="w")
            ctk.CTkLabel(
                info,
                text=f"Location: {row[2] or '-'}\n{row[3] or 'No description'}\nCreated: {row[5] or '-'}",
                justify="left", anchor="w", font=("Segoe UI", 12),
            ).pack(anchor="w", pady=(4, 0))
            actions = ctk.CTkFrame(card, fg_color="transparent")
            actions.pack(side="right", padx=10, pady=10)
            ctk.CTkLabel(
                actions, text=row[4], fg_color=STATUS_COLORS.get(row[4], "#64748B"),
                corner_radius=7, padx=8, pady=3,
            ).pack(pady=(0, 6))
            ctk.CTkButton(
                actions, text="Edit", width=90, command=lambda gate=row: self.edit_gate(gate)
            ).pack(pady=3)
            next_status = "INACTIVE" if row[4] == "ACTIVE" else "ACTIVE"
            ctk.CTkButton(
                actions,
                text="Deactivate" if next_status == "INACTIVE" else "Activate",
                width=90,
                fg_color="#D97706" if next_status == "INACTIVE" else "#16A34A",
                command=lambda gid=row[0], state=next_status: self.set_gate_status(gid, state),
            ).pack(pady=3)
            ctk.CTkButton(
                actions, text="Delete", width=90, fg_color="#B91C1C",
                command=lambda gid=row[0], name=row[1]: self.remove_gate(gid, name),
            ).pack(pady=3)

    def set_gate_status(self, gate_id, status):
        try:
            changed = update_security_gate_status(gate_id, status)
            if changed:
                safe_log_current_admin_activity(
                    "GATE_STATUS_UPDATED",
                    f"Changed gate #{gate_id} status to {status}.",
                    target_type="SECURITY_GATE",
                    target_id=gate_id,
                )
            self.load_gates()
            self.refresh_statistics()
        except Exception as error:
            messagebox.showerror("Gate Status Failed", str(error))

    def remove_gate(self, gate_id, gate_name):
        if not messagebox.askyesno(
            "Delete Gate", f"Delete '{gate_name}'?\n\nA gate with shift history cannot be deleted."
        ):
            return
        try:
            deleted = delete_security_gate(gate_id)
            if deleted:
                safe_log_current_admin_activity(
                    "GATE_DELETED",
                    f"Deleted security gate {gate_name}.",
                    target_type="SECURITY_GATE",
                    target_id=gate_id,
                )
            if self.editing_gate_id == gate_id:
                self.reset_gate_form()
            self.load_gates()
            self.refresh_statistics()
        except Exception as error:
            messagebox.showerror(
                "Delete Failed",
                "This gate may already be used by a shift assignment.\n\n" + str(error),
            )


def show_gate_shift_management(parent, back_callback=None):
    """Open the administrator Gate & Shift Management page."""
    for widget in parent.winfo_children():
        widget.destroy()
    page = GateShiftManagement(parent, back_callback=back_callback)
    page.pack(fill="both", expand=True)
    return page


# Compatibility aliases for future menu integrations.
show_gate_shifts = show_gate_shift_management
show_guard_roster = show_gate_shift_management
