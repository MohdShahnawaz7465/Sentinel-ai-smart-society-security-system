"""Society Manager Emergency/SOS control center."""

import customtkinter as ctk
from tkinter import messagebox, simpledialog

from database.emergency_sos_db import (
    PRIORITIES,
    SOS_STATUSES,
    acknowledge_sos,
    assign_sos_staff,
    emergency_sos_counts,
    get_active_sos_staff,
    get_all_emergency_sos,
    get_emergency_sos_history,
    manager_cancel_sos,
    resolve_sos,
)
from database.society_admin_account_db import log_admin_activity
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


STATUS_COLORS = {
    "RAISED": COLORS["danger"],
    "ACKNOWLEDGED": "#F97316",
    "ASSIGNED": COLORS["warning"],
    "DISPATCHED": COLORS["primary"],
    "ARRIVED": "#8B5CF6",
    "RESOLUTION_SUBMITTED": "#06B6D4",
    "RESOLVED": COLORS["success"],
    "CANCELLED": COLORS["text_disabled"],
}

PRIORITY_COLORS = {
    "CRITICAL": COLORS["danger"],
    "HIGH": "#EA580C",
    "MEDIUM": COLORS["warning"],
    "LOW": COLORS["primary"],
}


def _clean(value, fallback="-"):
    value = str(value or "").strip()
    return value if value else fallback


def _friendly(value):
    return _clean(value).replace("_", " ").title()


class EmergencySOSManagementPage(ctk.CTkFrame):
    """Manager-controlled SOS assignment, monitoring and closure."""

    def __init__(self, parent, admin_session=None, back_callback=None):
        super().__init__(parent, fg_color="transparent")

        self.parent_frame = parent
        self.admin_session = admin_session
        self.manager_id = int(admin_session[0]) if admin_session else 0
        self.manager_name = (
            _clean(admin_session[1], "Society Manager")
            if admin_session else "Society Manager"
        )
        self.back_callback = back_callback
        self.search_value = ctk.StringVar(value="")
        self.status_value = ctk.StringVar(value="ALL")
        self.priority_value = ctk.StringVar(value="ALL")
        self.auto_refresh_id = None

        self.pack(fill="both", expand=True)
        self._build_header()
        self._build_summary()
        self._build_filters()
        self._build_container()
        self.refresh()
        apply_button_consistency(self)

    def _build_header(self):
        header = ctk.CTkFrame(self, **frame_style("card"))
        header.pack(fill="x", padx=22, pady=(18, 8))

        left = ctk.CTkFrame(header, fg_color="transparent")
        left.pack(side="left", fill="x", expand=True, padx=18, pady=14)
        ctk.CTkLabel(
            left,
            text="🚨 Emergency/SOS Control Center",
            font=FONTS["page_title"],
            text_color=COLORS["danger"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            left,
            text=(
                "Manager acknowledgement, response assignment, live monitoring "
                "and final closure"
            ),
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(3, 0))

        ctk.CTkButton(
            header,
            text="← Manager Dashboard",
            width=175,
            command=self.go_back,
        ).pack(side="right", padx=18)

    def _build_summary(self):
        self.summary = ctk.CTkFrame(self, fg_color="transparent")
        self.summary.pack(fill="x", padx=17, pady=4)
        self.critical_label = self._summary_card("Critical Active", "0", "#EF4444")
        self.unassigned_label = self._summary_card("Needs Assignment", "0", "#F97316")
        self.active_label = self._summary_card("Response Active", "0", "#3B82F6")
        self.approval_label = self._summary_card("Awaiting Closure", "0", "#06B6D4")
        self.today_label = self._summary_card("Raised Today", "0", "#8B5CF6")

    def _summary_card(self, title, value, color):
        card = ctk.CTkFrame(self.summary, **frame_style("card"))
        card.pack(side="left", fill="x", expand=True, padx=5, pady=4)
        ctk.CTkLabel(card, text=title, font=("Segoe UI", 12, "bold")).pack(
            pady=(10, 1)
        )
        label = ctk.CTkLabel(
            card, text=value, font=("Segoe UI", 22, "bold"), text_color=color
        )
        label.pack(pady=(0, 10))
        return label

    def _build_filters(self):
        row = ctk.CTkFrame(self, **frame_style("card"))
        row.pack(fill="x", padx=22, pady=8)

        search = ctk.CTkEntry(
            row,
            textvariable=self.search_value,
            placeholder_text="Search SOS, reporter, flat, location or responder",
            width=350,
        )
        search.pack(side="left", padx=(15, 8), pady=11)
        search.bind("<Return>", lambda _event: self.refresh())

        ctk.CTkOptionMenu(
            row,
            variable=self.status_value,
            values=["ALL", *SOS_STATUSES],
            width=175,
            command=lambda _value: self.refresh(),
        ).pack(side="left", padx=5)

        ctk.CTkOptionMenu(
            row,
            variable=self.priority_value,
            values=["ALL", *PRIORITIES],
            width=135,
            command=lambda _value: self.refresh(),
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            row, text="Search", width=90, command=self.refresh
        ).pack(side="left", padx=5)
        ctk.CTkButton(
            row, text="↻ Refresh", width=100, command=self.refresh
        ).pack(side="right", padx=15)

    def _build_container(self):
        self.request_container = ctk.CTkScrollableFrame(self, **frame_style("card"))
        self.request_container.pack(
            fill="both", expand=True, padx=22, pady=(0, 18)
        )

    def go_back(self):
        self._cancel_refresh()
        if callable(self.back_callback):
            self.back_callback()

    def _cancel_refresh(self):
        if self.auto_refresh_id is not None:
            try:
                self.after_cancel(self.auto_refresh_id)
            except Exception:
                pass
            self.auto_refresh_id = None

    def refresh(self):
        self._cancel_refresh()
        for widget in self.request_container.winfo_children():
            widget.destroy()

        try:
            counts = emergency_sos_counts()
            requests = get_all_emergency_sos(
                status=self.status_value.get(),
                priority=self.priority_value.get(),
                keyword=self.search_value.get(),
            )
        except Exception as error:
            messagebox.showerror("Emergency/SOS Error", str(error))
            return

        self.critical_label.configure(text=str(counts["CRITICAL"]))
        self.unassigned_label.configure(text=str(counts["UNASSIGNED"]))
        self.active_label.configure(text=str(counts["ACTIVE"]))
        self.approval_label.configure(text=str(counts["AWAITING_MANAGER"]))
        self.today_label.configure(text=str(counts["TODAY"]))

        if not requests:
            ctk.CTkLabel(
                self.request_container,
                text="🛡\n\nNo Emergency/SOS requests match these filters.",
                font=("Segoe UI", 16),
                justify="center",
            ).pack(pady=70)
        else:
            for request in requests:
                self._request_card(request)

        if self.winfo_exists():
            self.auto_refresh_id = self.after(5000, self.refresh)

    def _request_card(self, request):
        status = request["status"]
        status_color = STATUS_COLORS.get(status, COLORS["text_disabled"])
        priority_color = PRIORITY_COLORS.get(request["priority"], COLORS["text_disabled"])

        card = ctk.CTkFrame(
            self.request_container,
            corner_radius=14,
            border_width=2 if request["priority"] == "CRITICAL" else 0,
            border_color="#DC2626",
        )
        card.pack(fill="x", padx=7, pady=7)

        accent = ctk.CTkFrame(card, width=8, fg_color=priority_color, corner_radius=4)
        accent.pack(side="left", fill="y")
        accent.pack_propagate(False)

        info = ctk.CTkFrame(card, fg_color="transparent")
        info.pack(side="left", fill="both", expand=True, padx=15, pady=11)

        top = ctk.CTkFrame(info, fg_color="transparent")
        top.pack(fill="x")
        ctk.CTkLabel(
            top,
            text=f"🚨 {request['request_number']} • {_friendly(request['emergency_type'])}",
            font=("Segoe UI", 16, "bold"),
        ).pack(side="left")
        ctk.CTkLabel(
            top,
            text=f"{request['priority']} • {_friendly(status)}",
            text_color=status_color,
            font=("Segoe UI", 12, "bold"),
        ).pack(side="right")

        ctk.CTkLabel(
            info,
            text=(
                f"Reporter: {request['reporter_name']} ({_friendly(request['reporter_type'])}) "
                f"• Flat: {_clean(request['flat_number'])}\n"
                f"Location: {request['location']}\n"
                f"Details: {request['description']}\n"
                f"Responder: {_clean(request['assigned_staff_name'])} "
                f"• Raised: {_clean(request['created_time'])}"
            ),
            justify="left",
            anchor="w",
            wraplength=760,
            font=("Segoe UI", 13),
        ).pack(fill="x", pady=(6, 0))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(side="right", padx=12, pady=9)

        if status == "RAISED":
            self._button(
                actions, "Acknowledge", "#EA580C",
                lambda item=request: self.acknowledge(item),
            )

        if status in ("RAISED", "ACKNOWLEDGED", "ASSIGNED"):
            self._button(
                actions,
                "Assign / Reassign",
                "#2563EB",
                lambda item=request: self.open_assignment(item),
            )

        if status in ("DISPATCHED", "ARRIVED", "RESOLUTION_SUBMITTED"):
            self._button(
                actions,
                "Resolve & Close",
                "#16A34A",
                lambda item=request: self.resolve(item),
            )

        if status not in ("RESOLVED", "CANCELLED"):
            self._button(
                actions,
                "Cancel",
                "#64748B",
                lambda item=request: self.cancel(item),
            )

        self._button(
            actions,
            "Full Timeline",
            "#475569",
            lambda item=request: self.show_details(item),
        )

    @staticmethod
    def _button(parent, text, color, command):
        ctk.CTkButton(
            parent,
            text=text,
            width=130,
            height=31,
            fg_color=color,
            command=command,
        ).pack(pady=3)

    def acknowledge(self, request):
        try:
            acknowledge_sos(request["id"], self.manager_id, self.manager_name)
            self._audit(
                "SOS_ACKNOWLEDGED",
                f"Acknowledged {request['request_number']}.",
                request["id"],
            )
            self.refresh()
        except Exception as error:
            messagebox.showerror("Acknowledgement Failed", str(error))

    def open_assignment(self, request):
        try:
            staff = get_active_sos_staff()
        except Exception as error:
            messagebox.showerror("Staff Loading Failed", str(error))
            return
        if not staff:
            messagebox.showwarning(
                "No Active Society Staff",
                "Create or activate a Society Staff profile before assigning this SOS.",
            )
            return

        window = ctk.CTkToplevel(self)
        window.title(f"Assign Response - {request['request_number']}")
        window.geometry("650x580")
        window.transient(self.winfo_toplevel())
        window.grab_set()

        ctk.CTkLabel(
            window,
            text="Assign Emergency Responder",
            font=("Segoe UI", 23, "bold"),
        ).pack(pady=(20, 5))
        ctk.CTkLabel(
            window,
            text=(
                f"{request['priority']} {_friendly(request['emergency_type'])}\n"
                f"{request['location']}"
            ),
            justify="center",
            text_color=PRIORITY_COLORS.get(request["priority"]),
        ).pack(pady=(0, 12))

        staff_map = {
            f"{item['name']} • {_friendly(item['staff_group'])} • "
            f"{_clean(item['staff_type'])} • {_clean(item['phone'])}": item
            for item in staff
        }
        selection = ctk.StringVar(value=next(iter(staff_map)))
        ctk.CTkOptionMenu(
            window,
            variable=selection,
            values=list(staff_map),
            width=560,
        ).pack(padx=30, pady=10)

        ctk.CTkLabel(
            window, text="Assignment Instructions", font=("Segoe UI", 13, "bold")
        ).pack(anchor="w", padx=45, pady=(12, 4))
        notes = ctk.CTkTextbox(window, width=560, height=180)
        notes.pack(padx=30, pady=(0, 10))

        def assign():
            responder = staff_map[selection.get()]
            try:
                assign_sos_staff(
                    request["id"],
                    responder["staff_group"],
                    responder["id"],
                    self.manager_id,
                    self.manager_name,
                    notes.get("1.0", "end").strip(),
                )
                self._audit(
                    "SOS_STAFF_ASSIGNED",
                    (
                        f"Assigned {responder['name']} to "
                        f"{request['request_number']}."
                    ),
                    request["id"],
                )
                messagebox.showinfo(
                    "Responder Assigned",
                    f"{responder['name']} was assigned successfully.",
                    parent=window,
                )
                window.destroy()
                self.refresh()
            except Exception as error:
                messagebox.showerror("Assignment Failed", str(error), parent=window)

        ctk.CTkButton(
            window,
            text="Assign Emergency Response",
            width=300,
            height=43,
            command=assign,
        ).pack(pady=15)

    def resolve(self, request):
        notes = simpledialog.askstring(
            "Final Emergency Resolution",
            (
                f"Enter the Manager's final resolution for {request['request_number']}.\n\n"
                f"Staff report: {_clean(request['resolution_notes'])}"
            ),
            parent=self,
        )
        if not notes or not notes.strip():
            return
        if not messagebox.askyesno(
            "Confirm SOS Closure",
            "Mark this emergency as resolved and close it?",
            parent=self,
        ):
            return
        try:
            resolve_sos(
                request["id"], self.manager_id, self.manager_name, notes.strip()
            )
            self._audit(
                "SOS_RESOLVED",
                f"Resolved {request['request_number']}: {notes.strip()}",
                request["id"],
            )
            messagebox.showinfo("SOS Resolved", "The emergency was closed successfully.")
            self.refresh()
        except Exception as error:
            messagebox.showerror("Resolution Failed", str(error))

    def cancel(self, request):
        reason = simpledialog.askstring(
            "Cancel Emergency SOS",
            f"Enter the reason for cancelling {request['request_number']}:",
            parent=self,
        )
        if not reason or not reason.strip():
            return
        if not messagebox.askyesno(
            "Confirm Cancellation",
            "Cancel this SOS and stop its active workflow?",
            icon="warning",
            parent=self,
        ):
            return
        try:
            manager_cancel_sos(
                request["id"], self.manager_id, self.manager_name, reason.strip()
            )
            self._audit(
                "SOS_CANCELLED",
                f"Cancelled {request['request_number']}: {reason.strip()}",
                request["id"],
            )
            self.refresh()
        except Exception as error:
            messagebox.showerror("Cancellation Failed", str(error))

    def show_details(self, request):
        window = ctk.CTkToplevel(self)
        window.title(f"SOS Details - {request['request_number']}")
        window.geometry("800x720")
        window.transient(self.winfo_toplevel())
        window.grab_set()

        body = ctk.CTkScrollableFrame(window)
        body.pack(fill="both", expand=True, padx=18, pady=18)
        ctk.CTkLabel(
            body,
            text=f"🚨 {request['request_number']}",
            font=("Segoe UI", 25, "bold"),
            text_color=STATUS_COLORS.get(request["status"]),
        ).pack(pady=(5, 4))

        details = (
            f"Emergency: {_friendly(request['emergency_type'])}\n"
            f"Priority: {request['priority']}  •  Status: {_friendly(request['status'])}\n"
            f"Reporter: {request['reporter_name']} ({_friendly(request['reporter_type'])})\n"
            f"Phone: {_clean(request['reporter_phone'])}  •  Flat: {_clean(request['flat_number'])}\n"
            f"Location: {request['location']}\n"
            f"Description: {request['description']}\n\n"
            f"Assigned: {_clean(request['assigned_staff_name'])} "
            f"({_friendly(request['assigned_staff_group'])})\n"
            f"Acknowledged: {_clean(request['acknowledged_time'])}\n"
            f"Dispatched: {_clean(request['dispatched_time'])}\n"
            f"Arrived: {_clean(request['arrived_time'])}\n"
            f"Resolution: {_clean(request['resolution_notes'])}\n"
            f"Cancellation: {_clean(request['cancellation_reason'])}"
        )
        ctk.CTkLabel(
            body,
            text=details,
            justify="left",
            anchor="w",
            wraplength=720,
            font=("Segoe UI", 14),
        ).pack(fill="x", padx=15, pady=12)

        ctk.CTkLabel(
            body, text="Complete Audit Timeline", font=("Segoe UI", 19, "bold")
        ).pack(anchor="w", padx=12, pady=(15, 7))
        for event in get_emergency_sos_history(request["id"]):
            ctk.CTkLabel(
                body,
                text=(
                    f"• {_clean(event['event_time'])} • {_friendly(event['action_type'])}\n"
                    f"  {_friendly(event['actor_type'])}: {_clean(event['actor_name'])}\n"
                    f"  {_clean(event['action_details'])}"
                ),
                justify="left",
                anchor="w",
                wraplength=720,
            ).pack(fill="x", padx=18, pady=5)

        ctk.CTkButton(body, text="Close", command=window.destroy).pack(pady=16)

    def _audit(self, action, details, target_id=None):
        try:
            log_admin_activity(
                self.manager_id,
                action,
                details,
                "EMERGENCY_SOS",
                target_id,
                "SUCCESS",
                self.manager_name,
            )
        except Exception as error:
            print("Manager SOS audit error:", error)


def show_emergency_sos_management(main_frame, admin_session=None, back_callback=None):
    for widget in main_frame.winfo_children():
        widget.destroy()
    return EmergencySOSManagementPage(
        main_frame,
        admin_session=admin_session,
        back_callback=back_callback,
    )


show_sos_management = show_emergency_sos_management
