import os

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from tkinter import messagebox

from database.complaint_db import (
    add_complaint_comment,
    get_complaint_by_id,
    get_complaint_updates,
    get_worker_assigned_complaints,
    start_worker_complaint,
    submit_complaint_resolution,
    worker_complaint_counts,
)
from database.staff_work_visit_db import (
    accept_work_order,
    get_staff_work_orders,
    mark_flat_arrival,
    mark_flat_departure,
    start_work,
    submit_work_completion,
)

from pages.helpers.attachment_ui import attachment_available, open_attachment


WORKER_TYPES = ("SECURITY", "SERVICE_STAFF")

STATUS_COLORS = {
    "OPEN": COLORS["warning"],
    "ASSIGNED": COLORS["primary"],
    "IN_PROGRESS": COLORS["resident"],
    "AWAITING_MANAGER_APPROVAL": COLORS["info"],
    "RESOLVED": COLORS["success"],
    "CLOSED": COLORS["text_muted"],
    "REOPENED": COLORS["warning"],
    "REJECTED": COLORS["danger"],
}

PRIORITY_COLORS = {
    "LOW": COLORS["text_muted"],
    "NORMAL": COLORS["primary"],
    "HIGH": COLORS["warning"],
    "URGENT": COLORS["danger"],
}


def _worker_identity(worker_session):
    """Return one normalized identity for Security or Service Staff."""
    if isinstance(worker_session, dict):
        worker_id = (
            worker_session.get("id")
            or worker_session.get("staff_id")
            or worker_session.get("worker_id")
        )
        worker_name = (
            worker_session.get("name")
            or worker_session.get("full_name")
            or worker_session.get("username")
            or "Service Worker"
        )
        staff_type = (
            worker_session.get("staff_type")
            or worker_session.get("service_type")
            or "Service Staff"
        )
        worker_type = str(
            worker_session.get("staff_group") or "SERVICE_STAFF"
        ).strip().upper()
        return worker_id, str(worker_name), str(staff_type), worker_type

    if isinstance(worker_session, (tuple, list)):
        worker_id = worker_session[0] if worker_session else None
        worker_name = (
            worker_session[1]
            if len(worker_session) > 1 and worker_session[1]
            else "Service Worker"
        )
        staff_type = (
            worker_session[2]
            if len(worker_session) > 2 and worker_session[2]
            else "Service Staff"
        )
        # Legacy tuples belong to the original Security Staff flow.
        return worker_id, str(worker_name), str(staff_type), "SECURITY"

    return None, "Society Worker", "Society Staff", ""


class ServiceStaffComplaintsPage(ctk.CTkFrame):
    """Assigned-work page with no Manager assignment or approval authority."""

    def __init__(self, parent, worker_session, back_callback=None):
        super().__init__(parent, fg_color="transparent")

        self.worker_session = worker_session
        (
            self.worker_id,
            self.worker_name,
            self.staff_type,
            self.worker_type,
        ) = _worker_identity(worker_session)
        self.back_callback = back_callback

        if self.worker_id is None:
            raise ValueError("A valid Society Staff session is required.")
        if self.worker_type not in WORKER_TYPES:
            raise ValueError("Invalid Society Staff worker group.")

        self._build_header()
        self._build_statistics()
        self._build_filters()
        self._build_list()
        self.refresh_page()

    # =====================================================
    # PAGE LAYOUT
    # =====================================================

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent",
                     corner_radius=SIZES["corner"],
                 )
        header.pack(fill="x", padx=25, pady=(20, 8))

        heading = ctk.CTkFrame(header, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        heading.pack(side="left")

        ctk.CTkLabel(
            heading,
            text="My Assigned Complaints",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")

        ctk.CTkLabel(
            heading,
            text=(
                f"{self.worker_name} • {self.staff_type} • "
                "Complete work and submit it to the Manager for approval"
            ),
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(3, 0))

        if self.back_callback:
            ctk.CTkButton(
                header,
                text="← Back",
                width=95,
                height=SIZES["button_height"],
                fg_color=COLORS["card_hover"],
                hover_color=COLORS["border"],
                command=self.back_callback,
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
            text_color="#FFFFFF",
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right", padx=5)

    def _build_statistics(self):
        frame = ctk.CTkFrame(self, fg_color="transparent",
                    corner_radius=SIZES["corner"],
                )
        frame.pack(fill="x", padx=20, pady=4)

        self.total_label = self._stat_card(frame, "Total", "0", COLORS["primary"])
        self.assigned_label = self._stat_card(
            frame, "Assigned", "0", COLORS["primary"]
        )
        self.progress_label = self._stat_card(
            frame, "In Progress", "0", COLORS["resident"]
        )
        self.approval_label = self._stat_card(
            frame, "Waiting Manager", "0", COLORS["info"]
        )
        self.resolved_label = self._stat_card(
            frame, "Approved", "0", COLORS["success"]
        )

    @staticmethod
    def _stat_card(parent, title, value, color):
        card = ctk.CTkFrame(parent, corner_radius=12,
                   fg_color=COLORS["surface"],
               )
        card.pack(side="left", fill="x", expand=True, padx=4, pady=5)

        ctk.CTkLabel(
            card,
            text=title,
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
        ).pack(pady=(8, 1))

        value_label = ctk.CTkLabel(
            card,
            text=value,
            font=FONTS["section_title"],
            text_color=color,
        )
        value_label.pack(pady=(0, 8))
        return value_label

    def _build_filters(self):
        filters = ctk.CTkFrame(self, corner_radius=12,
                      fg_color=COLORS["surface"],
                  )
        filters.pack(fill="x", padx=25, pady=(8, 10))

        ctk.CTkLabel(
            filters,
            text="Show",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(side="left", padx=(15, 7), pady=12)

        self.status_menu = ctk.CTkOptionMenu(
            filters,
            values=[
                "ACTIVE",
                "ALL",
                "ASSIGNED",
                "IN_PROGRESS",
                "AWAITING_MANAGER_APPROVAL",
                "RESOLVED",
                "CLOSED",
            ],
            width=220,
            height=38,
            command=lambda _value: self.load_complaints(),
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        )
        self.status_menu.set("ACTIVE")
        self.status_menu.pack(side="left", padx=5, pady=12)

        ctk.CTkLabel(
            filters,
            text=(
                "Only the Manager can assign work and approve the final resolution."
            ),
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(side="right", padx=15, pady=12)

    def _build_list(self):
        self.list_frame = ctk.CTkScrollableFrame(self, corner_radius=12,
                              fg_color=COLORS["surface_alt"],
                              border_width=1,
                              border_color=COLORS["border_soft"],
                          )
        self.list_frame.pack(fill="both", expand=True, padx=25, pady=(0, 20))

    # =====================================================
    # DATA AND CARDS
    # =====================================================

    def refresh_page(self):
        self.update_statistics()
        self.load_complaints()

    def _get_linked_work_order(self, complaint_id):
        """Return this worker's newest work order for one complaint."""
        orders = get_staff_work_orders(
            self.worker_type,
            self.worker_id,
            status="ALL",
            limit=500,
        )
        for order in orders:
            if order.get("complaint_id") == complaint_id:
                return order
        return None

    @staticmethod
    def _worker_action_for_order(work_order):
        """Return the worker's next step and its display priority."""
        if not work_order:
            return "Work Order Missing", COLORS["danger"], 1

        status = str(work_order.get("status") or "ASSIGNED").upper()
        access = str(
            work_order.get("resident_access_confirmation") or "PENDING"
        ).upper()
        confirmation = str(
            work_order.get("resident_confirmation") or "PENDING"
        ).upper()

        if status in ("ASSIGNED", "REWORK_REQUIRED"):
            return "Accept Assignment", COLORS["primary"], 0
        if status == "ACCEPTED":
            return "Record Flat Arrival", COLORS["primary"], 0
        if status == "AT_FLAT" and access == "CONFIRMED":
            return "Start Work", COLORS["resident"], 0
        if status == "AT_FLAT" and access == "PENDING":
            return "Waiting for Resident Access", COLORS["warning"], 2
        if status == "AT_FLAT" and access == "DENIED":
            return "Access Denied", COLORS["danger"], 1
        if status == "IN_PROGRESS":
            return "Submit Completed Work", COLORS["success"], 0
        if status in ("SUBMITTED", "COMPLETED") and not work_order.get(
            "flat_exit_time"
        ):
            return "Record Flat Departure", COLORS["warning"], 0
        if status == "SUBMITTED" and confirmation == "PENDING":
            return "Waiting for Resident", COLORS["warning"], 2
        if status == "SUBMITTED" and confirmation == "CONFIRMED":
            return "Waiting for Manager", COLORS["info"], 2
        if status == "COMPLETED":
            return "Completed", COLORS["success"], 3
        if status == "CANCELLED":
            return "Cancelled", COLORS["text_muted"], 3

        return "Open Work", COLORS["primary"], 1

    def update_statistics(self):
        try:
            counts = worker_complaint_counts(self.worker_type, self.worker_id)
        except Exception as error:
            messagebox.showerror("Complaint Statistics", str(error))
            return

        self.total_label.configure(text=str(counts.get("ALL", 0)))
        self.assigned_label.configure(text=str(counts.get("ASSIGNED", 0)))
        self.progress_label.configure(text=str(counts.get("IN_PROGRESS", 0)))
        self.approval_label.configure(
            text=str(counts.get("AWAITING_MANAGER_APPROVAL", 0))
        )
        self.resolved_label.configure(text=str(counts.get("RESOLVED", 0)))

    def load_complaints(self):
        for widget in self.list_frame.winfo_children():
            widget.destroy()

        selected_status = self.status_menu.get()

        try:
            complaints = get_worker_assigned_complaints(
                self.worker_type,
                self.worker_id,
                active_only=(selected_status == "ACTIVE"),
                limit=500,
            )
            work_orders = get_staff_work_orders(
                self.worker_type,
                self.worker_id,
                status="ALL",
                limit=500,
            )
            work_orders_by_complaint = {}
            for order in work_orders:
                complaint_id = order.get("complaint_id")
                if complaint_id is None:
                    continue
                current = work_orders_by_complaint.get(complaint_id)
                if current is None or int(order["id"]) > int(current["id"]):
                    work_orders_by_complaint[complaint_id] = order
        except Exception as error:
            messagebox.showerror("Load Assigned Complaints", str(error))
            return

        if selected_status not in ("ALL", "ACTIVE"):
            complaints = [
                complaint
                for complaint in complaints
                if complaint[10] == selected_status
            ]

        complaints.sort(
            key=lambda complaint: (
                self._worker_action_for_order(
                    work_orders_by_complaint.get(complaint[0])
                )[2],
                -int(complaint[0]),
            )
        )

        if not complaints:
            ctk.CTkLabel(
                self.list_frame,
                text="\n\nNo assigned complaints match this filter.",
                font=FONTS["body"],
                justify="center",
                text_color=COLORS["text"],
            ).pack(pady=70)
            return

        for complaint in complaints:
            self._create_card(
                complaint,
                work_orders_by_complaint.get(complaint[0]),
            )

    def _create_card(self, complaint, work_order=None):
        worker_action = self._worker_action_for_order(work_order)
        card = ctk.CTkFrame(self.list_frame, corner_radius=14,
                   fg_color=COLORS["surface"],
               )
        card.pack(fill="x", padx=8, pady=7)

        ctk.CTkFrame(
            card,
            width=7,
            fg_color=STATUS_COLORS.get(complaint[10], COLORS["text_muted"]),
            corner_radius=5,
        ).pack(side="left", fill="y")

        body = ctk.CTkFrame(card, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        body.pack(side="left", fill="both", expand=True, padx=14, pady=11)

        heading = ctk.CTkFrame(body, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        heading.pack(fill="x")

        ctk.CTkLabel(
            heading,
            text=f"#{complaint[0]}  {complaint[5]}",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(side="left")

        self._badge(
            heading,
            complaint[10].replace("_", " "),
            STATUS_COLORS.get(complaint[10], COLORS["text_muted"]),
        )
        self._badge(
            heading,
            complaint[7],
            PRIORITY_COLORS.get(complaint[7], COLORS["primary"]),
        )

        description = complaint[6] or "-"
        if len(description) > 170:
            description = description[:167] + "..."

        ctk.CTkLabel(
            body,
            text=description,
            justify="left",
            anchor="w",
            wraplength=720,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(fill="x", pady=(7, 5))

        ctk.CTkLabel(
            body,
            text=(
                f"Resident: {complaint[2]} • Flat {complaint[3]} • "
                f"Category: {complaint[4]} • Location: {complaint[8] or '-'}\n"
                f"Manager assigned to: {complaint[21] or self.worker_name} • "
                f"Updated: {complaint[16] or '-'}"
            ),
            justify="left",
            anchor="w",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
        ).pack(fill="x")

        ctk.CTkLabel(
            body,
            text=f"Next Step: {worker_action[0]}",
            justify="left",
            anchor="w",
            font=FONTS["body_bold"],
            text_color=worker_action[1],
        ).pack(fill="x", pady=(7, 0))

        ctk.CTkButton(
            card,
            text=worker_action[0],
            width=180,
            height=SIZES["button_height"],
            fg_color=worker_action[1],
            command=lambda complaint_id=complaint[0]: self.open_details(
                complaint_id
            ),
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right", padx=15, pady=15)

    @staticmethod
    def _badge(parent, text, color):
        ctk.CTkLabel(
            parent,
            text=f" {text} ",
            font=FONTS["body_bold"],
            fg_color=color,
            corner_radius=7,
            text_color=COLORS["text"],
        ).pack(side="right", padx=4)

    # =====================================================
    # DETAILS AND WORKER ACTIONS
    # =====================================================

    def open_details(self, complaint_id):
        try:
            complaint = get_complaint_by_id(complaint_id)
        except Exception as error:
            messagebox.showerror("Complaint", str(error))
            return

        if complaint is None:
            messagebox.showerror("Complaint", "Complaint was not found.")
            self.refresh_page()
            return

        if (
            str(complaint[19] or "").upper() != self.worker_type
            or complaint[20] != self.worker_id
        ):
            messagebox.showerror(
                "Access Denied",
                "This complaint is not assigned to your Society Staff account.",
            )
            self.refresh_page()
            return

        try:
            work_order = self._get_linked_work_order(complaint_id)
        except Exception as error:
            messagebox.showerror("Work Order", str(error))
            return

        if work_order is None:
            messagebox.showerror(
                "Work Order Missing",
                (
                    "This complaint has no linked flat-wise work order.\n\n"
                    "Ask the Society Manager to unassign and assign it again."
                ),
            )
            return

        window = ctk.CTkToplevel(self,
                     fg_color=COLORS["app_bg"],
                 )
        window.title(f"Assigned Complaint #{complaint_id}")
        window.geometry("830x800")
        window.minsize(700, 650)
        window.transient(self.winfo_toplevel())
        window.grab_set()

        scroll = ctk.CTkScrollableFrame(window,
                     fg_color=COLORS["surface_alt"],
                     corner_radius=SIZES["corner"],
                     border_width=1,
                     border_color=COLORS["border_soft"],
                 )
        scroll.pack(fill="both", expand=True, padx=15, pady=15)

        ctk.CTkLabel(
            scroll,
            text=f"Complaint #{complaint_id}: {complaint[5]}",
            font=FONTS["section_title"],
            wraplength=750,
            text_color=COLORS["text"],
        ).pack(pady=(10, 5))

        ctk.CTkLabel(
            scroll,
            text=(
                f"Status: {complaint[10].replace('_', ' ')} • "
                f"Priority: {complaint[7]}"
            ),
            font=FONTS["body_bold"],
            text_color=STATUS_COLORS.get(complaint[10], COLORS["text_muted"]),
        ).pack(pady=(0, 12))

        ctk.CTkLabel(
            scroll,
            text=(
                f"Resident: {complaint[2]}\n"
                f"Flat: {complaint[3]}\n"
                f"Category: {complaint[4]}\n"
                f"Location: {complaint[8] or '-'}\n\n"
                f"Description:\n{complaint[6]}\n\n"
                f"Submitted Resolution: {complaint[14] or '-'}\n"
                f"Manager Review: {complaint[22] or 'NOT SUBMITTED'}\n"
                f"Manager Notes: {complaint[23] or '-'}"
            ),
            justify="left",
            anchor="w",
            wraplength=750,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(fill="x", padx=15, pady=8)

        ctk.CTkLabel(
            scroll,
            text=(
                f"Work Order: #{work_order['id']}\n"
                f"Work Status: {work_order['status'].replace('_', ' ')}\n"
                f"Society Visit: {work_order['society_visit_id'] or 'Not linked yet'}\n"
                f"Flat Arrival: {work_order['flat_entry_time'] or '-'}\n"
                f"Flat Departure: {work_order['flat_exit_time'] or '-'}\n"
                "Resident Access: "
                f"{work_order['resident_access_confirmation'] or 'PENDING'}\n"
                "Resident Work Confirmation: "
                f"{work_order['resident_confirmation'] or 'PENDING'}\n"
                f"Manager Approval: {work_order['manager_approval'] or 'PENDING'}"
            ),
            justify="left",
            anchor="w",
            wraplength=750,
            fg_color=COLORS["surface_alt"],
            corner_radius=10,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(fill="x", padx=15, pady=8, ipady=10)

        if complaint[9] and attachment_available(complaint[9], "complaint_attachment"):
            ctk.CTkButton(
                scroll,
                text="Open Resident Attachment",
                width=210,
                command=lambda path=complaint[9]: open_attachment(
                    path, "complaint_attachment", parent=window, title="Complaint Attachment"
                ),
                fg_color=COLORS["primary"],
                hover_color=COLORS["primary_hover"],
                text_color="#FFFFFF",
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(anchor="w", padx=15, pady=5)

        self._build_work_actions(scroll, complaint, work_order, window)
        self._build_history(scroll, complaint_id, window)
        self._build_comment_box(scroll, complaint_id, window)

        ctk.CTkButton(
            scroll,
            text="Close Window",
            width=130,
            fg_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=window.destroy,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(anchor="e", padx=15, pady=15)

    def _build_work_actions(self, parent, complaint, work_order, window):
        section = ctk.CTkFrame(parent, corner_radius=12,
                      fg_color=COLORS["surface"],
                  )
        section.pack(fill="x", padx=15, pady=12)

        ctk.CTkLabel(
            section,
            text="Work Actions",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=12, pady=(12, 6))

        work_status = str(work_order.get("status") or "ASSIGNED").upper()
        access_status = str(
            work_order.get("resident_access_confirmation") or "PENDING"
        ).upper()

        ctk.CTkLabel(
            section,
            text=(
                "Required order: Accept → Arrive at Flat → Resident Allows "
                "Access → Start → Submit → Leave Flat"
            ),
            justify="left",
            anchor="w",
            wraplength=720,
            text_color=COLORS["text_muted"],
            font=FONTS["body"],
        ).pack(fill="x", padx=12, pady=(0, 8))

        if work_status in ("ASSIGNED", "REWORK_REQUIRED"):
            accept_note = ctk.CTkEntry(
                section,
                placeholder_text="Optional acceptance note",
                height=38,
                fg_color=COLORS["surface_alt"],
                text_color=COLORS["text"],
                border_color=COLORS["border"],
                font=FONTS["body"],
                placeholder_text_color=COLORS["text_muted"],
            )
            accept_note.pack(fill="x", padx=12, pady=5)

            def accept_assignment():
                try:
                    accept_work_order(
                        work_order["id"],
                        self.worker_type,
                        self.worker_id,
                        self.worker_name,
                    )
                except Exception as error:
                    messagebox.showerror(
                        "Accept Work Failed", str(error), parent=window
                    )
                    return

                messagebox.showinfo(
                    "Assignment Accepted",
                    "Now travel to the assigned flat and record your arrival.",
                    parent=window,
                )
                self._reload_details(window, complaint[0])

            ctk.CTkButton(
                section,
                text="Accept Assignment",
                width=175,
                command=accept_assignment,
                fg_color=COLORS["primary"],
                hover_color=COLORS["primary_hover"],
                text_color="#FFFFFF",
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(anchor="w", padx=12, pady=(5, 12))

        elif work_status == "ACCEPTED":
            ctk.CTkLabel(
                section,
                text=(
                    "Record arrival only after physically reaching the assigned flat. "
                    "You must already be recognized as inside the society."
                ),
                justify="left",
                anchor="w",
                wraplength=720,
                text_color=COLORS["text_muted"],
                font=FONTS["body"],
            ).pack(fill="x", padx=12, pady=5)

            def arrive_at_flat():
                if not messagebox.askyesno(
                    "Confirm Flat Arrival",
                    f"Are you now at Flat {complaint[3]}?",
                    parent=window,
                ):
                    return
                try:
                    mark_flat_arrival(
                        work_order["id"],
                        self.worker_type,
                        self.worker_id,
                        self.worker_name,
                    )
                except Exception as error:
                    messagebox.showerror(
                        "Arrival Failed", str(error), parent=window
                    )
                    return
                messagebox.showinfo(
                    "Arrival Recorded",
                    "Waiting for the resident to confirm flat access.",
                    parent=window,
                )
                self._reload_details(window, complaint[0])

            ctk.CTkButton(
                section,
                text="I Arrived at the Flat",
                width=195,
                fg_color=COLORS["primary"],
                hover_color=COLORS["primary_hover"],
                command=arrive_at_flat,
                text_color="#FFFFFF",
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(anchor="w", padx=12, pady=(5, 12))

        elif work_status == "AT_FLAT" and access_status != "CONFIRMED":
            message = (
                "⏳ Waiting for the resident to confirm access. "
                "Work cannot start until the resident allows entry."
                if access_status == "PENDING"
                else "⛔ The resident denied flat access. Contact the Manager."
            )
            ctk.CTkLabel(
                section,
                text=message,
                justify="left",
                anchor="w",
                wraplength=720,
                text_color=COLORS["warning"] if access_status == "PENDING" else COLORS["danger"],
                font=FONTS["body"],
            ).pack(fill="x", padx=12, pady=(5, 12))

        elif work_status == "AT_FLAT" and access_status == "CONFIRMED":
            start_note = ctk.CTkEntry(
                section,
                placeholder_text="Optional note before starting work",
                height=38,
                fg_color=COLORS["surface_alt"],
                text_color=COLORS["text"],
                border_color=COLORS["border"],
                font=FONTS["body"],
                placeholder_text_color=COLORS["text_muted"],
            )
            start_note.pack(fill="x", padx=12, pady=5)

            def begin_work():
                try:
                    start_work(
                        work_order["id"],
                        self.worker_type,
                        self.worker_id,
                        start_note.get().strip(),
                        staff_name=self.worker_name,
                    )
                    if complaint[10] in ("ASSIGNED", "REOPENED"):
                        start_worker_complaint(
                            complaint[0],
                            self.worker_type,
                            self.worker_id,
                            self.worker_name,
                            start_note.get().strip(),
                        )
                except Exception as error:
                    messagebox.showerror(
                        "Start Work Failed", str(error), parent=window
                    )
                    return

                messagebox.showinfo(
                    "Work Started",
                    "Work start time has been recorded.",
                    parent=window,
                )
                self._reload_details(window, complaint[0])

            ctk.CTkButton(
                section,
                text="▶ Start Work",
                width=145,
                fg_color=COLORS["resident"],
                hover_color=COLORS["resident_hover"],
                command=begin_work,
                text_color="#FFFFFF",
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(anchor="w", padx=12, pady=(5, 12))

        elif work_status == "IN_PROGRESS":
            ctk.CTkLabel(
                section,
                text=(
                    "Describe exactly what was repaired or completed. "
                    "The Manager must approve it before the resident can close the complaint."
                ),
                justify="left",
                anchor="w",
                wraplength=720,
                text_color=COLORS["text_muted"],
                font=FONTS["body"],
            ).pack(fill="x", padx=12, pady=(0, 5))

            resolution = ctk.CTkTextbox(section, height=100,
                             fg_color=COLORS["surface_alt"],
                             text_color=COLORS["text"],
                             border_color=COLORS["border"],
                             font=FONTS["body"],
                         )
            resolution.pack(fill="x", padx=12, pady=5)

            def submit_work():
                details = resolution.get("1.0", "end").strip()
                if not details:
                    messagebox.showwarning(
                        "Resolution Required",
                        "Enter the completed work details.",
                        parent=window,
                    )
                    return

                if not messagebox.askyesno(
                    "Submit to Manager",
                    "Submit this work to the Manager for approval?",
                    parent=window,
                ):
                    return

                try:
                    submit_work_completion(
                        work_order["id"],
                        self.worker_type,
                        self.worker_id,
                        details,
                        staff_name=self.worker_name,
                    )
                    submit_complaint_resolution(
                        complaint[0],
                        self.worker_type,
                        self.worker_id,
                        self.worker_name,
                        details,
                    )
                except Exception as error:
                    messagebox.showerror(
                        "Submission Failed", str(error), parent=window
                    )
                    return

                messagebox.showinfo(
                    "Submitted",
                    (
                        "Completion was recorded. The resident must confirm the "
                        "work before final Manager approval."
                    ),
                    parent=window,
                )
                self._reload_details(window, complaint[0])

            ctk.CTkButton(
                section,
                text="Submit Work to Manager",
                width=205,
                fg_color=COLORS["success"],
                hover_color=COLORS["success"],
                command=submit_work,
                text_color="#FFFFFF",
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(anchor="w", padx=12, pady=(5, 12))

        elif work_status in ("SUBMITTED", "COMPLETED"):
            if not work_order.get("flat_exit_time"):
                def leave_flat():
                    try:
                        mark_flat_departure(
                            work_order["id"],
                            self.worker_type,
                            self.worker_id,
                            self.worker_name,
                        )
                    except Exception as error:
                        messagebox.showerror(
                            "Departure Failed", str(error), parent=window
                        )
                        return
                    messagebox.showinfo(
                        "Departure Recorded",
                        f"Your departure from Flat {complaint[3]} was recorded.",
                        parent=window,
                    )
                    self._reload_details(window, complaint[0])

                ctk.CTkButton(
                    section,
                    text="Leave Flat",
                    width=150,
                    fg_color=COLORS["warning"],
                    hover_color=COLORS["warning_hover"],
                    command=leave_flat,
                    text_color=COLORS["text"],
                    font=FONTS["button"],
                    corner_radius=10,
                    height=SIZES["button_height"],
                ).pack(anchor="w", padx=12, pady=(5, 8))

            resident_confirmation = str(
                work_order.get("resident_confirmation") or "PENDING"
            ).upper()
            if work_status == "COMPLETED":
                waiting_text = "✅ Work received final Manager approval."
            elif resident_confirmation == "CONFIRMED":
                waiting_text = (
                    "✅ Resident confirmed the work. Waiting for final "
                    "Manager approval."
                )
            else:
                waiting_text = (
                    "⏳ Work submitted. Waiting for the resident to inspect "
                    "and confirm it."
                )
            ctk.CTkLabel(
                section,
                text=waiting_text,
                justify="left",
                anchor="w",
                wraplength=720,
                text_color=(
                    COLORS["success"] if work_status == "COMPLETED" else COLORS["info"]
                ),
                font=FONTS["body"],
            ).pack(fill="x", padx=12, pady=(4, 12))

        elif work_status == "CANCELLED":
            ctk.CTkLabel(
                section,
                text="This work order was cancelled by the Society Manager.",
                text_color=COLORS["danger"],
                font=FONTS["body"],
            ).pack(anchor="w", padx=12, pady=(4, 12))

        elif complaint[10] == "RESOLVED" or work_status == "COMPLETED":
            ctk.CTkLabel(
                section,
                text="The Manager approved this resolution.",
                text_color=COLORS["success"],
                font=FONTS["body"],
            ).pack(anchor="w", padx=12, pady=(4, 12))

        else:
            ctk.CTkLabel(
                section,
                text="No worker action is available for this complaint status.",
                text_color=COLORS["text_muted"],
                font=FONTS["body"],
            ).pack(anchor="w", padx=12, pady=(4, 12))

    def _build_history(self, parent, complaint_id, window):
        ctk.CTkLabel(
            parent,
            text="Complaint History",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=15, pady=(10, 7))

        try:
            updates = get_complaint_updates(complaint_id)
        except Exception as error:
            messagebox.showerror("Complaint History", str(error), parent=window)
            return

        for update in updates:
            row = ctk.CTkFrame(parent, corner_radius=10,
                      fg_color=COLORS["surface"],
                  )
            row.pack(fill="x", padx=15, pady=4)

            text = (
                f"{update[2].replace('_', ' ').title()} • "
                f"{update[6].replace('_', ' ').title()} {update[8] or ''}\n"
                f"{update[5] or '-'}"
            )
            if update[3] or update[4]:
                text += f"\nStatus: {update[3] or '-'} → {update[4] or '-'}"
            text += f"\n{update[10] or '-'}"

            ctk.CTkLabel(
                row,
                text=text,
                justify="left",
                anchor="w",
                wraplength=720,
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(fill="x", padx=12, pady=9)

    def _build_comment_box(self, parent, complaint_id, window):
        ctk.CTkLabel(
            parent,
            text="Add Work Update",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=15, pady=(18, 5))

        comment = ctk.CTkTextbox(parent, height=85,
                      fg_color=COLORS["surface_alt"],
                      text_color=COLORS["text"],
                      border_color=COLORS["border"],
                      font=FONTS["body"],
                  )
        comment.pack(fill="x", padx=15)

        def add_update():
            message = comment.get("1.0", "end").strip()
            if not message:
                messagebox.showwarning(
                    "Work Update", "Enter an update first.", parent=window
                )
                return

            try:
                add_complaint_comment(
                    complaint_id,
                    message,
                    self.worker_type,
                    self.worker_id,
                    self.worker_name,
                )
            except Exception as error:
                messagebox.showerror("Update Failed", str(error), parent=window)
                return

            self._reload_details(window, complaint_id)

        ctk.CTkButton(
            parent,
            text="Add Update",
            width=130,
            command=add_update,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color="#FFFFFF",
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(anchor="w", padx=15, pady=8)

    def _reload_details(self, window, complaint_id):
        window.destroy()
        self.refresh_page()
        self.open_details(complaint_id)


def show_service_staff_complaints(
    main_frame,
    worker_session,
    back_callback=None,
):
    """Show complaints assigned to the authenticated Society Staff worker."""
    for widget in main_frame.winfo_children():
        widget.destroy()

    page = ServiceStaffComplaintsPage(
        main_frame,
        worker_session=worker_session,
        back_callback=back_callback,
    )
    page.pack(fill="both", expand=True)
    return page


# Compatibility alias for portal code that uses the shorter name.
SocietyStaffComplaintsPage = ServiceStaffComplaintsPage
show_society_staff_complaints = show_service_staff_complaints
show_worker_complaints = show_service_staff_complaints
