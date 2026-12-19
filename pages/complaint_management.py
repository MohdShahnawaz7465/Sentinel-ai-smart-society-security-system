import os

import customtkinter as ctk
from tkinter import messagebox

from database.create_database import get_connection
from database.staff_scope import staff_condition
from database.complaint_db import (
    COMPLAINT_CATEGORIES,
    COMPLAINT_PRIORITIES,
    add_complaint_comment,
    assign_complaint_to_worker,
    complaint_counts,
    get_complaint_by_id,
    get_complaint_updates,
    get_complaints,
    review_complaint_resolution,
    unassign_complaint,
    update_complaint_priority,
    update_complaint_status,
)
from database.staff_work_visit_db import (
    get_all_work_orders,
    get_complaint_work_order,
    get_work_order_history,
)

from pages.helpers.attachment_ui import attachment_available, open_attachment
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


STATUS_COLORS = {
    "OPEN": COLORS["warning"],
    "ASSIGNED": COLORS["primary"],
    "IN_PROGRESS": "#4F46E5",
    "AWAITING_MANAGER_APPROVAL": "#0EA5E9",
    "RESOLVED": COLORS["success"],
    "CLOSED": COLORS["text_disabled"],
    "REOPENED": "#F97316",
    "REJECTED": COLORS["danger"],
}

PRIORITY_COLORS = {
    "LOW": "#64748B",
    "NORMAL": "#4F46E5",
    "HIGH": "#F59E0B",
    "URGENT": "#EF4444",
}


def _manager_identity(admin_session):
    """Support the tuple and dictionary session formats used by the project."""
    if isinstance(admin_session, dict):
        manager_id = admin_session.get("id") or admin_session.get("admin_id")
        manager_name = (
            admin_session.get("full_name")
            or admin_session.get("name")
            or admin_session.get("username")
            or "Society Manager"
        )
        return manager_id, str(manager_name)

    if isinstance(admin_session, (tuple, list)):
        manager_id = admin_session[0] if admin_session else None
        manager_name = (
            admin_session[1]
            if len(admin_session) > 1 and admin_session[1]
            else "Society Manager"
        )
        return manager_id, str(manager_name)

    return None, "Society Manager"


def _active_security_staff():
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            SELECT id, name, COALESCE(shift, '')
            FROM security_staff
            WHERE {staff_condition('security_staff')} AND UPPER(COALESCE(status, 'ACTIVE')) = 'ACTIVE'
            ORDER BY name COLLATE NOCASE
        """)
        return cursor.fetchall()
    finally:
        conn.close()


def _active_service_staff():
    """Return active maintenance and service workers."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            SELECT id, name, COALESCE(staff_type, 'Service Staff'),
                   COALESCE(skills, '')
            FROM society_service_staff
            WHERE {staff_condition('society_service_staff')} AND UPPER(COALESCE(status, 'ACTIVE')) = 'ACTIVE'
            ORDER BY staff_type COLLATE NOCASE, name COLLATE NOCASE
        """)
        return cursor.fetchall()
    finally:
        conn.close()


class ComplaintManagementPage(ctk.CTkFrame):
    """Society Manager control centre for resident complaints."""

    def __init__(self, parent, admin_session=None, back_callback=None):
        super().__init__(parent, fg_color="transparent")
        self.admin_session = admin_session
        self.manager_id, self.manager_name = _manager_identity(admin_session)
        self.back_callback = back_callback
        self.search_job = None

        self._build_header()
        self._build_statistics()
        self._build_filters()
        self._build_list()
        self.refresh_page()
        apply_button_consistency(self)

    # =====================================================
    # LAYOUT
    # =====================================================

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=25, pady=(20, 8))

        heading = ctk.CTkFrame(header, fg_color="transparent")
        heading.pack(side="left")

        ctk.CTkLabel(
            heading,
            text="Complaint Management",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            heading,
            text="Review, assign, prioritize and resolve resident service requests",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(3, 0))

        if self.back_callback:
            ctk.CTkButton(
                header,
                text="← Back",
                width=95,
                height=38,
                fg_color=COLORS["surface_alt"],
                hover_color=COLORS["card_hover"],
                command=self.back_callback,
            ).pack(side="right", padx=5)

        ctk.CTkButton(
            header,
            text="↻ Refresh",
            width=105,
            height=38,
            command=self.refresh_page,
        ).pack(side="right", padx=5)

    def _build_statistics(self):
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(fill="x", padx=18, pady=4)

        self.total_label = self._stat_card(frame, "Total", "0", "#4F46E5")
        self.active_label = self._stat_card(frame, "Active", "0", "#F59E0B")
        self.open_label = self._stat_card(frame, "Open", "0", "#F97316")
        self.assigned_label = self._stat_card(frame, "Assigned", "0", "#4F46E5")
        self.progress_label = self._stat_card(frame, "In Progress", "0", "#4F46E5")
        self.approval_label = self._stat_card(
            frame, "Needs Approval", "0", "#0EA5E9"
        )
        self.urgent_label = self._stat_card(frame, "Urgent", "0", "#EF4444")
        self.resolved_label = self._stat_card(frame, "Resolved", "0", "#22C55E")

    @staticmethod
    def _stat_card(parent, title, value, color):
        card = ctk.CTkFrame(parent, **frame_style("card"))
        card.pack(side="left", fill="x", expand=True, padx=4, pady=5)
        ctk.CTkLabel(
            card, text=title, font=FONTS["caption"], text_color=COLORS["text_muted"]
        ).pack(pady=(8, 1))
        label = ctk.CTkLabel(
            card, text=value, font=("Segoe UI", 21, "bold"), text_color=color
        )
        label.pack(pady=(0, 8))
        return label

    def _build_filters(self):
        filters = ctk.CTkFrame(self, **frame_style("card"))
        filters.pack(fill="x", padx=25, pady=(8, 10))

        self.search_entry = ctk.CTkEntry(
            filters,
            width=260,
            height=38,
            placeholder_text="Search resident, flat, issue or location",
        )
        self.search_entry.pack(side="left", padx=(12, 5), pady=12)
        self.search_entry.bind("<KeyRelease>", self._schedule_search)

        self.status_menu = self._filter_menu(
            filters,
            [
                "ALL", "ACTIVE", "OPEN", "ASSIGNED", "IN_PROGRESS",
                "AWAITING_MANAGER_APPROVAL", "RESOLVED", "CLOSED",
                "REOPENED", "REJECTED",
            ],
            135,
        )
        self.category_menu = self._filter_menu(
            filters, ["ALL", *COMPLAINT_CATEGORIES], 135
        )
        self.priority_menu = self._filter_menu(
            filters, ["ALL", *COMPLAINT_PRIORITIES], 115
        )

        ctk.CTkButton(
            filters,
            text="Clear",
            width=75,
            fg_color="#4B5563",
            hover_color="#374151",
            command=self.clear_filters,
        ).pack(side="right", padx=12, pady=12)

    def _filter_menu(self, parent, values, width):
        menu = ctk.CTkOptionMenu(
            parent,
            values=list(values),
            width=width,
            height=38,
            command=lambda _value: self.load_complaints(),
        )
        menu.set("ALL")
        menu.pack(side="left", padx=5, pady=12)
        return menu

    def _build_list(self):
        self.list_frame = ctk.CTkScrollableFrame(self, corner_radius=12)
        self.list_frame.pack(fill="both", expand=True, padx=25, pady=(0, 20))

    # =====================================================
    # DATA
    # =====================================================

    def refresh_page(self):
        self.update_statistics()
        self.load_complaints()

    def update_statistics(self):
        try:
            counts = complaint_counts()
        except Exception as error:
            messagebox.showerror("Complaint Statistics", str(error))
            return

        self.total_label.configure(text=str(counts["ALL"]))
        self.active_label.configure(text=str(counts["ACTIVE"]))
        self.open_label.configure(text=str(counts["OPEN"]))
        self.assigned_label.configure(text=str(counts["ASSIGNED"]))
        self.progress_label.configure(text=str(counts["IN_PROGRESS"]))
        self.approval_label.configure(
            text=str(counts.get("AWAITING_MANAGER_APPROVAL", 0))
        )
        self.urgent_label.configure(text=str(counts["URGENT"]))
        self.resolved_label.configure(text=str(counts["RESOLVED"]))

    def clear_filters(self):
        self.search_entry.delete(0, "end")
        self.status_menu.set("ALL")
        self.category_menu.set("ALL")
        self.priority_menu.set("ALL")
        self.load_complaints()

    def _schedule_search(self, _event=None):
        if self.search_job is not None:
            self.after_cancel(self.search_job)
        self.search_job = self.after(300, self.load_complaints)

    @staticmethod
    def _manager_action_for_order(complaint, work_order):
        """Describe the current Manager-side review stage."""
        if str(complaint[10] or "").upper() != "AWAITING_MANAGER_APPROVAL":
            return None

        if not work_order:
            return "Work Order Missing", "#EF4444", 2

        work_status = str(work_order.get("status") or "").upper()
        resident_decision = str(
            work_order.get("resident_confirmation") or "PENDING"
        ).upper()
        manager_decision = str(
            work_order.get("manager_approval") or "PENDING"
        ).upper()

        if (
            work_status == "SUBMITTED"
            and resident_decision == "CONFIRMED"
            and manager_decision == "PENDING"
        ):
            return "Final Approval Ready", "#16A34A", 0

        if work_status == "SUBMITTED" and resident_decision == "PENDING":
            return "Waiting for Resident", "#F59E0B", 1

        return "Review Required", "#0EA5E9", 2

    def load_complaints(self):
        self.search_job = None
        for widget in self.list_frame.winfo_children():
            widget.destroy()

        try:
            rows = get_complaints(
                status=self.status_menu.get(),
                category=self.category_menu.get(),
                priority=self.priority_menu.get(),
                keyword=self.search_entry.get(),
                limit=500,
            )
            work_orders = get_all_work_orders(limit=1000)
            work_orders_by_complaint = {}
            for order in work_orders:
                complaint_id = order.get("complaint_id")
                if complaint_id is None:
                    continue
                current = work_orders_by_complaint.get(complaint_id)
                if current is None or int(order["id"]) > int(current["id"]):
                    work_orders_by_complaint[complaint_id] = order

            rows.sort(
                key=lambda complaint: (
                    (
                        self._manager_action_for_order(
                            complaint,
                            work_orders_by_complaint.get(complaint[0]),
                        )
                        or ("", "", 3)
                    )[2],
                    -int(complaint[0]),
                )
            )
        except Exception as error:
            messagebox.showerror("Load Complaints", str(error))
            return

        if not rows:
            ctk.CTkLabel(
                self.list_frame,
                text="\n\nNo complaints match the current filters.",
                font=("Segoe UI", 16),
                justify="center",
            ).pack(pady=70)
            return

        for complaint in rows:
            self._create_card(
                complaint,
                work_orders_by_complaint.get(complaint[0]),
            )

    def _create_card(self, complaint, work_order=None):
        manager_action = self._manager_action_for_order(
            complaint,
            work_order,
        )
        card = ctk.CTkFrame(self.list_frame, **frame_style("card"))
        card.pack(fill="x", padx=8, pady=7)

        ctk.CTkFrame(
            card,
            width=7,
            fg_color=STATUS_COLORS.get(complaint[10], "#64748B"),
            corner_radius=5,
        ).pack(side="left", fill="y")

        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(side="left", fill="both", expand=True, padx=14, pady=11)

        heading = ctk.CTkFrame(body, fg_color="transparent")
        heading.pack(fill="x")

        ctk.CTkLabel(
            heading,
            text=f"#{complaint[0]}  {complaint[5]}",
            font=("Segoe UI", 16, "bold"),
        ).pack(side="left")

        self._badge(
            heading,
            complaint[10].replace("_", " "),
            STATUS_COLORS.get(complaint[10], "#64748B"),
        )
        self._badge(
            heading,
            complaint[7],
            PRIORITY_COLORS.get(complaint[7], "#4F46E5"),
        )

        preview = complaint[6] or "-"
        if len(preview) > 160:
            preview = preview[:157] + "..."
        ctk.CTkLabel(
            body,
            text=preview,
            justify="left",
            anchor="w",
            wraplength=720,
        ).pack(fill="x", pady=(7, 5))

        ctk.CTkLabel(
            body,
            text=(
                f"Resident: {complaint[2]} • Flat {complaint[3]} • "
                f"Category: {complaint[4]} • Location: {complaint[8] or '-'}\n"
                f"Assigned: {complaint[21] or complaint[12] or 'Not assigned'} • "
                f"Created: {complaint[15] or '-'}"
            ),
            justify="left",
            anchor="w",
            font=("Segoe UI", 11),
            text_color=COLORS["text_muted"],
        ).pack(fill="x")

        if manager_action:
            action_text, action_color, _rank = manager_action
            ctk.CTkLabel(
                body,
                text=f"Manager Action: {action_text}",
                justify="left",
                anchor="w",
                font=("Segoe UI", 12, "bold"),
                text_color=action_color,
            ).pack(fill="x", pady=(7, 0))

        ctk.CTkButton(
            card,
            text=(manager_action[0] if manager_action else "Manage"),
            width=(165 if manager_action else 105),
            height=36,
            fg_color=(manager_action[1] if manager_action else "#0F172A"),
            command=lambda cid=complaint[0]: self.open_details(cid),
        ).pack(side="right", padx=15, pady=15)

    @staticmethod
    def _badge(parent, text, color):
        ctk.CTkLabel(
            parent,
            text=f" {text} ",
            font=("Segoe UI", 10, "bold"),
            fg_color=color,
            corner_radius=7,
        ).pack(side="right", padx=4)

    # =====================================================
    # DETAILS AND MANAGER ACTIONS
    # =====================================================

    def open_details(self, complaint_id):
        complaint = get_complaint_by_id(complaint_id)
        if complaint is None:
            messagebox.showerror("Complaint", "Complaint was not found.")
            self.refresh_page()
            return

        window = ctk.CTkToplevel(self)
        window.title(f"Manage Complaint #{complaint_id}")
        window.geometry("850x820")
        window.minsize(720, 680)
        window.transient(self.winfo_toplevel())
        window.grab_set()

        scroll = ctk.CTkScrollableFrame(window)
        scroll.pack(fill="both", expand=True, padx=15, pady=15)

        ctk.CTkLabel(
            scroll,
            text=f"Complaint #{complaint_id}: {complaint[5]}",
            font=("Segoe UI", 23, "bold"),
            wraplength=760,
        ).pack(pady=(10, 5))

        ctk.CTkLabel(
            scroll,
            text=(
                f"Resident: {complaint[2]} • Flat {complaint[3]} • "
                f"Status: {complaint[10].replace('_', ' ')} • Priority: {complaint[7]}"
            ),
            font=("Segoe UI", 13, "bold"),
            text_color=STATUS_COLORS.get(complaint[10], "#AAB2C0"),
        ).pack(pady=(0, 12))

        ctk.CTkLabel(
            scroll,
            text=(
                f"Description:\n{complaint[6]}\n\n"
                f"Category: {complaint[4]}\n"
                f"Location: {complaint[8] or '-'}\n"
                f"Assigned Worker: {complaint[21] or complaint[12] or 'Not assigned'}\n"
                f"Worker Type: {complaint[19] or ('SECURITY' if complaint[11] else '-')}\n"
                f"Manager Approval: {complaint[22] or 'NOT SUBMITTED'}\n"
                f"Manager Review Notes: {complaint[23] or '-'}\n"
                f"Created: {complaint[15] or '-'}\n"
                f"Updated: {complaint[16] or '-'}\n"
                f"Resolution: {complaint[14] or '-'}"
            ),
            justify="left",
            anchor="w",
            wraplength=760,
        ).pack(fill="x", padx=15, pady=8)

        if complaint[9] and attachment_available(complaint[9], "complaint_attachment"):
            ctk.CTkButton(
                scroll,
                text="Open Attachment",
                width=180,
                command=lambda path=complaint[9]: open_attachment(
                    path, "complaint_attachment", parent=window, title="Complaint Attachment"
                ),
            ).pack(anchor="w", padx=15, pady=5)

        self._build_work_order_summary(scroll, complaint, window)

        controls = ctk.CTkFrame(scroll)
        controls.pack(fill="x", padx=15, pady=15)

        self._build_assignment_controls(controls, complaint, window)
        self._build_priority_controls(controls, complaint, window)
        self._build_status_controls(controls, complaint, window)
        self._build_resolution_review_controls(controls, complaint, window)

        ctk.CTkLabel(
            scroll,
            text="Complaint History",
            font=("Segoe UI", 18, "bold"),
        ).pack(anchor="w", padx=15, pady=(10, 7))

        try:
            updates = get_complaint_updates(complaint_id)
        except Exception as error:
            messagebox.showerror("Complaint History", str(error), parent=window)
            window.destroy()
            return

        for update in updates:
            row = ctk.CTkFrame(scroll, corner_radius=10)
            row.pack(fill="x", padx=15, pady=4)
            text = (
                f"{update[2].replace('_', ' ').title()} • "
                f"{update[6].title()} {update[8] or ''}\n"
                f"{update[5] or '-'}"
            )
            if update[3] or update[4]:
                text += f"\nStatus: {update[3] or '-'} → {update[4] or '-'}"
            text += f"\n{update[10] or '-'}"
            ctk.CTkLabel(
                row, text=text, justify="left", anchor="w", wraplength=730
            ).pack(fill="x", padx=12, pady=9)

        ctk.CTkLabel(
            scroll,
            text="Manager Comment",
            font=("Segoe UI", 16, "bold"),
        ).pack(anchor="w", padx=15, pady=(18, 5))
        comment = ctk.CTkTextbox(scroll, height=85)
        comment.pack(fill="x", padx=15)

        def add_comment():
            value = comment.get("1.0", "end").strip()
            if not value:
                messagebox.showwarning("Comment", "Enter a comment first.", parent=window)
                return
            try:
                add_complaint_comment(
                    complaint_id,
                    value,
                    "MANAGER",
                    self.manager_id,
                    self.manager_name,
                )
            except Exception as error:
                messagebox.showerror("Comment Failed", str(error), parent=window)
                return
            self._reload_details(window, complaint_id)

        actions = ctk.CTkFrame(scroll, fg_color="transparent")
        actions.pack(fill="x", padx=15, pady=15)
        ctk.CTkButton(
            actions, text="Add Comment", width=130, command=add_comment
        ).pack(side="left")
        ctk.CTkButton(
            actions,
            text="Close Window",
            width=120,
            fg_color="#4B5563",
            hover_color="#374151",
            command=window.destroy,
        ).pack(side="right")

    def _build_work_order_summary(self, parent, complaint, window):
        """Show the Manager the linked flat visit and its complete timeline."""
        try:
            work_order = get_complaint_work_order(complaint[0])
        except Exception as error:
            ctk.CTkLabel(
                parent,
                text=f"Unable to load linked work order: {error}",
                text_color="#EF4444",
                justify="left",
            ).pack(fill="x", padx=15, pady=8)
            return

        if work_order is None:
            if complaint[19] or complaint[11]:
                ctk.CTkLabel(
                    parent,
                    text="No linked flat-work order was found for this assignment.",
                    text_color="#F59E0B",
                ).pack(anchor="w", padx=15, pady=8)
            return

        section = ctk.CTkFrame(parent, **frame_style("card"))
        section.pack(fill="x", padx=15, pady=(12, 8))

        ctk.CTkLabel(
            section,
            text=f"Linked Flat Work Order #{work_order['id']}",
            font=("Segoe UI", 18, "bold"),
        ).pack(anchor="w", padx=14, pady=(12, 4))

        visit_id = work_order.get("society_visit_id")
        summary = (
            f"Worker: {work_order.get('staff_name') or '-'} "
            f"({work_order.get('staff_group') or '-'})\n"
            f"Work: {work_order.get('work_type') or '-'} • "
            f"Priority: {work_order.get('priority') or '-'} • "
            f"Status: {(work_order.get('status') or '-').replace('_', ' ')}\n"
            f"Society Visit: #{visit_id if visit_id is not None else '-'} • "
            f"Scheduled: {work_order.get('scheduled_date') or '-'} "
            f"{work_order.get('scheduled_start_time') or ''}\n"
            f"Flat Arrival: {work_order.get('flat_entry_time') or '-'} • "
            f"Flat Departure: {work_order.get('flat_exit_time') or '-'}\n"
            f"Work Started: {work_order.get('actual_start_time') or '-'} • "
            f"Submitted: {work_order.get('completion_submitted_time') or '-'}\n"
            f"Flat Access: {work_order.get('resident_access_confirmation') or 'PENDING'} • "
            f"Resident Decision: {work_order.get('resident_confirmation') or 'PENDING'}\n"
            f"Resident Rating: {work_order.get('resident_rating') or '-'} / 5 • "
            f"Manager Decision: {work_order.get('manager_approval') or 'PENDING'}\n"
            f"Worker Notes: {work_order.get('worker_notes') or '-'}\n"
            f"Resident Feedback: {work_order.get('resident_feedback') or '-'}\n"
            f"Manager Notes: {work_order.get('manager_notes') or '-'}"
        )

        ctk.CTkLabel(
            section,
            text=summary,
            justify="left",
            anchor="w",
            wraplength=730,
        ).pack(fill="x", padx=14, pady=(4, 9))

        evidence = ctk.CTkFrame(section, fg_color="transparent")
        evidence.pack(fill="x", padx=14, pady=(0, 8))

        evidence_found = False
        for label, path in (
            ("📷 Before Photo", work_order.get("before_photo_path")),
            ("📷 After Photo", work_order.get("after_photo_path")),
        ):
            if path and attachment_available(path, "service_work_evidence"):
                evidence_found = True
                ctk.CTkButton(
                    evidence,
                    text=label,
                    width=145,
                    command=lambda selected_path=path: open_attachment(
                        selected_path,
                        "service_work_evidence",
                        parent=window,
                        title="Work evidence",
                    ),
                ).pack(side="left", padx=(0, 7))

        if not evidence_found:
            ctk.CTkLabel(
                evidence,
                text="No before/after work evidence attached.",
                text_color=COLORS["text_muted"],
            ).pack(anchor="w")

        ctk.CTkLabel(
            section,
            text="Work Timeline",
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=14, pady=(4, 5))

        try:
            history = get_work_order_history(work_order["id"])
        except Exception as error:
            history = []
            messagebox.showerror("Work Timeline", str(error), parent=window)

        if not history:
            ctk.CTkLabel(
                section,
                text="No work-history events are available.",
                text_color=COLORS["text_muted"],
            ).pack(anchor="w", padx=14, pady=(0, 12))
            return

        for event in history:
            event_card = ctk.CTkFrame(section, **frame_style("subtle"))
            event_card.pack(fill="x", padx=14, pady=3)
            status_change = ""
            if event.get("old_status") or event.get("new_status"):
                status_change = (
                    f"\nStatus: {event.get('old_status') or '-'} → "
                    f"{event.get('new_status') or '-'}"
                )
            event_text = (
                f"{(event.get('action_type') or 'UPDATE').replace('_', ' ').title()} • "
                f"{event.get('performed_by_type') or '-'} "
                f"{event.get('performed_by_name') or ''}\n"
                f"{event.get('action_details') or '-'}"
                f"{status_change}\n{event.get('event_time') or '-'}"
            )
            ctk.CTkLabel(
                event_card,
                text=event_text,
                justify="left",
                anchor="w",
                wraplength=700,
                font=("Segoe UI", 11),
            ).pack(fill="x", padx=10, pady=7)

        ctk.CTkFrame(section, height=6, fg_color="transparent").pack()

    def _build_assignment_controls(self, parent, complaint, window):
        section = ctk.CTkFrame(parent, fg_color="transparent")
        section.pack(fill="x", padx=10, pady=8)
        ctk.CTkLabel(
            section, text="Worker Assignment", width=140, anchor="w"
        ).pack(side="left")

        try:
            security_rows = _active_security_staff()
            service_rows = _active_service_staff()
        except Exception as error:
            security_rows = []
            service_rows = []
            print("Complaint worker load error:", error)

        display_to_worker = {}
        for staff_id, name, shift in security_rows:
            display = f"Security • {name} • {shift or 'No shift'} • ID {staff_id}"
            display_to_worker[display] = ("SECURITY", staff_id)

        for staff_id, name, staff_type, skills in service_rows:
            display = f"{staff_type} • {name} • {skills or 'General'} • ID {staff_id}"
            display_to_worker[display] = ("SERVICE_STAFF", staff_id)

        values = list(display_to_worker) or ["No active workers available"]
        menu = ctk.CTkOptionMenu(section, values=values, width=360)
        menu.set(values[0])
        menu.pack(side="left", padx=5)

        def assign():
            worker = display_to_worker.get(menu.get())
            if worker is None:
                messagebox.showwarning(
                    "No Worker", "No active worker is available.", parent=window
                )
                return
            worker_type, worker_id = worker
            try:
                assign_complaint_to_worker(
                    complaint[0],
                    worker_type,
                    worker_id,
                    self.manager_id,
                    self.manager_name,
                )
            except Exception as error:
                messagebox.showerror("Assignment Failed", str(error), parent=window)
                return
            self._reload_details(window, complaint[0])

        ctk.CTkButton(
            section, text="Assign", width=85, command=assign
        ).pack(side="left", padx=5)

        if complaint[20] is not None or complaint[11] is not None:
            def unassign():
                try:
                    unassign_complaint(
                        complaint[0], self.manager_id, self.manager_name
                    )
                except Exception as error:
                    messagebox.showerror("Unassign Failed", str(error), parent=window)
                    return
                self._reload_details(window, complaint[0])

            ctk.CTkButton(
                section,
                text="Unassign",
                width=90,
                fg_color="#4B5563",
                hover_color="#374151",
                command=unassign,
            ).pack(side="left", padx=5)

    def _build_priority_controls(self, parent, complaint, window):
        section = ctk.CTkFrame(parent, fg_color="transparent")
        section.pack(fill="x", padx=10, pady=8)
        ctk.CTkLabel(
            section, text="Priority", width=140, anchor="w"
        ).pack(side="left")
        menu = ctk.CTkOptionMenu(
            section, values=list(COMPLAINT_PRIORITIES), width=160
        )
        menu.set(complaint[7])
        menu.pack(side="left", padx=5)

        def save_priority():
            try:
                update_complaint_priority(
                    complaint[0], menu.get(), self.manager_id, self.manager_name
                )
            except Exception as error:
                messagebox.showerror("Priority Failed", str(error), parent=window)
                return
            self._reload_details(window, complaint[0])

        ctk.CTkButton(
            section, text="Update Priority", width=130, command=save_priority
        ).pack(side="left", padx=5)

    def _build_status_controls(self, parent, complaint, window):
        # Resolution and closure must follow the controlled review workflow.
        if complaint[10] in (
            "AWAITING_MANAGER_APPROVAL",
            "RESOLVED",
            "CLOSED",
        ):
            return

        section = ctk.CTkFrame(parent, fg_color="transparent")
        section.pack(fill="x", padx=10, pady=8)
        ctk.CTkLabel(
            section, text="Manager Status", width=140, anchor="w"
        ).pack(side="left")
        values = ["OPEN", "IN_PROGRESS", "REJECTED"]
        if complaint[10] not in values:
            values.insert(0, complaint[10])
        menu = ctk.CTkOptionMenu(section, values=values, width=170)
        menu.set(complaint[10])
        menu.pack(side="left", padx=5)

        note = ctk.CTkEntry(
            section, width=250, placeholder_text="Status note / resolution reason"
        )
        note.pack(side="left", padx=5)

        def save_status():
            new_status = menu.get()
            if new_status == "REJECTED" and not note.get().strip():
                messagebox.showwarning(
                    "Reason Required",
                    "Enter resolution or rejection details.",
                    parent=window,
                )
                return
            try:
                changed = update_complaint_status(
                    complaint[0],
                    new_status,
                    "MANAGER",
                    self.manager_id,
                    self.manager_name,
                    note.get(),
                )
            except Exception as error:
                messagebox.showerror("Status Failed", str(error), parent=window)
                return
            if not changed:
                messagebox.showinfo("Complaint", "Status is already unchanged.", parent=window)
                return
            self._reload_details(window, complaint[0])

        ctk.CTkButton(
            section, text="Update Status", width=120, command=save_status
        ).pack(side="left", padx=5)

    def _build_resolution_review_controls(self, parent, complaint, window):
        """Allow the Manager to approve or return worker-submitted work."""
        if complaint[10] != "AWAITING_MANAGER_APPROVAL":
            return

        try:
            work_order = get_complaint_work_order(complaint[0])
        except Exception as error:
            messagebox.showerror(
                "Work Order Error",
                str(error),
                parent=window,
            )
            return

        resident_decision = str(
            (work_order or {}).get("resident_confirmation") or "PENDING"
        ).strip().upper()
        approval_ready = (
            work_order is not None
            and str(work_order.get("status") or "").strip().upper() == "SUBMITTED"
            and resident_decision == "CONFIRMED"
        )

        section = ctk.CTkFrame(parent, **frame_style("card"))
        section.pack(fill="x", padx=10, pady=10)

        ctk.CTkLabel(
            section,
            text="Manager Resolution Review",
            font=("Segoe UI", 15, "bold"),
        ).pack(anchor="w", padx=12, pady=(10, 4))

        ctk.CTkLabel(
            section,
            text=(
                "The assigned worker submitted this resolution:\n"
                f"{complaint[14] or '-'}\n\n"
                f"Resident Decision: {resident_decision.replace('_', ' ')}"
            ),
            justify="left",
            anchor="w",
            wraplength=720,
        ).pack(fill="x", padx=12, pady=(0, 7))

        review_notes = ctk.CTkTextbox(section, height=75)
        review_notes.pack(fill="x", padx=12, pady=5)

        buttons = ctk.CTkFrame(section, fg_color="transparent")
        buttons.pack(fill="x", padx=12, pady=(5, 12))

        def review(approved):
            if approved and not approval_ready:
                messagebox.showwarning(
                    "Resident Confirmation Required",
                    (
                        "The resident must confirm the completed work before "
                        "the Manager can give final approval."
                    ),
                    parent=window,
                )
                return

            notes = review_notes.get("1.0", "end").strip()
            if not approved and not notes:
                messagebox.showwarning(
                    "Review Notes Required",
                    "Enter what the worker must correct before returning the work.",
                    parent=window,
                )
                return
            try:
                review_complaint_resolution(
                    complaint[0],
                    approved,
                    self.manager_id,
                    self.manager_name,
                    notes,
                )
            except Exception as error:
                messagebox.showerror(
                    "Resolution Review Failed", str(error), parent=window
                )
                return

            messagebox.showinfo(
                "Resolution Reviewed",
                (
                    "The completed work was approved and the complaint was resolved."
                    if approved
                    else "The complaint was returned to the assigned worker."
                ),
                parent=window,
            )
            self._reload_details(window, complaint[0])

        approve_button = ctk.CTkButton(
            buttons,
            text=(
                "✓ Final Approval"
                if approval_ready
                else "Waiting for Resident"
            ),
            width=165,
            fg_color="#16A34A",
            hover_color="#15803D",
            command=lambda: review(True),
            state="normal" if approval_ready else "disabled",
        )
        approve_button.pack(side="left", padx=(0, 7))

        ctk.CTkButton(
            buttons,
            text="↩ Return to Worker",
            width=165,
            fg_color="#DC2626",
            hover_color="#B91C1C",
            command=lambda: review(False),
        ).pack(side="left", padx=7)

    def _reload_details(self, window, complaint_id):
        window.destroy()
        self.refresh_page()
        self.open_details(complaint_id)


def show_complaint_management(
    main_frame,
    admin_session=None,
    back_callback=None,
):
    """Clear the manager content area and display complaint management."""
    for widget in main_frame.winfo_children():
        widget.destroy()

    page = ComplaintManagementPage(
        main_frame,
        admin_session=admin_session,
        back_callback=back_callback,
    )
    page.pack(fill="both", expand=True)
    return page
