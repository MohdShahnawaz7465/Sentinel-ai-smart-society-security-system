import os
import shutil
from pathlib import Path

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from tkinter import filedialog, messagebox

from database.complaint_db import (
    COMPLAINT_CATEGORIES,
    COMPLAINT_PRIORITIES,
    add_complaint_comment,
    close_complaint,
    create_complaint,
    get_complaint_updates,
    get_resident_complaint,
    get_resident_complaints,
    reopen_complaint,
    resident_complaint_counts,
)
from database.staff_work_visit_db import (
    confirm_flat_access,
    get_resident_work_orders,
    get_work_order_history,
    resident_confirm_work,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent
ATTACHMENT_DIR = PROJECT_ROOT / "complaint_attachments"

STATUS_COLORS = {
    "OPEN": COLORS["warning"],
    "ASSIGNED": COLORS["primary"],
    "IN_PROGRESS": COLORS["resident"],
    "RESOLVED": COLORS["success"],
    "CLOSED": COLORS["text_muted"],
    "REOPENED": COLORS["warning"],
    "REJECTED": COLORS["danger"],
    "AWAITING_MANAGER_APPROVAL": COLORS["info"],
}

PRIORITY_COLORS = {
    "LOW": COLORS["text_muted"],
    "NORMAL": COLORS["primary"],
    "HIGH": COLORS["warning"],
    "URGENT": COLORS["danger"],
}


def _copy_attachment(source_path, prefix):
    """Copy one selected attachment into the project-controlled folder."""
    source_path = str(source_path or "").strip()
    if not source_path:
        return None

    source = Path(source_path)
    if not source.exists() or not source.is_file():
        raise ValueError("The selected attachment no longer exists.")

    if source.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("Attachment size must not exceed 10 MB.")

    ATTACHMENT_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = "".join(
        character if character.isalnum() or character in "._-" else "_"
        for character in source.name
    )
    destination = ATTACHMENT_DIR / f"{prefix}_{safe_name}"

    counter = 1
    while destination.exists():
        destination = ATTACHMENT_DIR / f"{prefix}_{counter}_{safe_name}"
        counter += 1

    shutil.copy2(source, destination)
    return str(destination)


class ResidentComplaintsPage(ctk.CTkFrame):
    """Resident-owned complaint submission and tracking page."""

    def __init__(self, parent, resident, back_callback=None):
        super().__init__(parent, fg_color="transparent")

        self.parent_frame = parent
        self.resident = resident
        self.resident_id = resident[0]
        self.resident_name = resident[1]
        self.flat_number = resident[2]
        self.back_callback = back_callback
        self.search_job = None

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
            text="🛠 My Complaints",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")

        ctk.CTkLabel(
            heading,
            text=f"Submit and track service requests • Flat {self.flat_number}",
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
            text="＋ New Complaint",
            width=155,
            height=SIZES["button_height"],
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            command=self.open_new_complaint,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right", padx=5)

        ctk.CTkButton(
            header,
            text="↻ Refresh",
            width=100,
            height=SIZES["button_height"],
            command=self.refresh_page,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right", padx=5)

    def _build_statistics(self):
        frame = ctk.CTkFrame(self, fg_color="transparent",
                    corner_radius=SIZES["corner"],
                )
        frame.pack(fill="x", padx=18, pady=4)

        self.total_label = self._stat_card(frame, "Total", "0", COLORS["primary"])
        self.active_label = self._stat_card(frame, "Active", "0", COLORS["warning"])
        self.progress_label = self._stat_card(
            frame, "In Progress", "0", COLORS["resident"]
        )
        self.resolved_label = self._stat_card(
            frame, "Resolved", "0", COLORS["success"]
        )
        self.closed_label = self._stat_card(frame, "Closed", "0", COLORS["text_muted"])
        self.urgent_label = self._stat_card(frame, "Urgent", "0", COLORS["danger"])

    @staticmethod
    def _stat_card(parent, title, value, color):
        card = ctk.CTkFrame(parent, corner_radius=12,
                   fg_color=COLORS["surface"],
               )
        card.pack(side="left", fill="x", expand=True, padx=5, pady=5)

        ctk.CTkLabel(
            card,
            text=title,
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
        ).pack(pady=(9, 1))

        label = ctk.CTkLabel(
            card,
            text=value,
            font=FONTS["section_title"],
            text_color=color,
        )
        label.pack(pady=(0, 9))
        return label

    def _build_filters(self):
        filters = ctk.CTkFrame(self, corner_radius=12,
                      fg_color=COLORS["surface"],
                  )
        filters.pack(fill="x", padx=25, pady=(8, 10))

        self.search_entry = ctk.CTkEntry(
            filters,
            width=260,
            height=38,
            placeholder_text="Search subject, description or location",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.search_entry.pack(side="left", padx=(12, 6), pady=12)
        self.search_entry.bind("<KeyRelease>", self._schedule_search)

        self.status_menu = ctk.CTkOptionMenu(
            filters,
            width=145,
            values=[
                "ALL", "ACTIVE", "OPEN", "ASSIGNED", "IN_PROGRESS",
                "RESOLVED", "CLOSED", "REOPENED", "REJECTED",
            ],
            command=lambda _value: self.load_complaints(),
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        )
        self.status_menu.set("ALL")
        self.status_menu.pack(side="left", padx=6, pady=12)

        self.category_menu = ctk.CTkOptionMenu(
            filters,
            width=145,
            values=["ALL", *COMPLAINT_CATEGORIES],
            command=lambda _value: self.load_complaints(),
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        )
        self.category_menu.set("ALL")
        self.category_menu.pack(side="left", padx=6, pady=12)

        self.priority_menu = ctk.CTkOptionMenu(
            filters,
            width=125,
            values=["ALL", *COMPLAINT_PRIORITIES],
            command=lambda _value: self.load_complaints(),
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        )
        self.priority_menu.set("ALL")
        self.priority_menu.pack(side="left", padx=6, pady=12)

        ctk.CTkButton(
            filters,
            text="Clear",
            width=80,
            height=SIZES["button_height"],
            fg_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=self.clear_filters,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right", padx=12, pady=12)

    def _build_list(self):
        self.list_frame = ctk.CTkScrollableFrame(self, corner_radius=12,
                              fg_color=COLORS["surface_alt"],
                              border_width=1,
                              border_color=COLORS["border_soft"],
                          )
        self.list_frame.pack(
            fill="both",
            expand=True,
            padx=25,
            pady=(0, 20),
        )

    # =====================================================
    # REFRESH / FILTERS
    # =====================================================

    def refresh_page(self):
        self.update_statistics()
        self.load_complaints()

    def _get_linked_work_order(self, complaint_id):
        """Return this resident's newest work order for one complaint."""
        orders = get_resident_work_orders(
            self.resident_id,
            status="ALL",
            limit=500,
        )
        for order in orders:
            if order.get("complaint_id") == complaint_id:
                return order
        return None

    @staticmethod
    def _resident_action_for_order(work_order):
        """Return the action currently required from the flat owner."""
        if not work_order:
            return None

        status = str(work_order.get("status") or "").upper()
        access = str(
            work_order.get("resident_access_confirmation") or "PENDING"
        ).upper()
        confirmation = str(
            work_order.get("resident_confirmation") or "PENDING"
        ).upper()

        if status == "AT_FLAT" and access == "PENDING":
            return "Confirm Staff Access", COLORS["warning"]

        if status == "SUBMITTED" and confirmation == "PENDING":
            return "Review Completed Work", COLORS["info"]

        return None

    def update_statistics(self):
        try:
            counts = resident_complaint_counts(self.resident_id)
        except Exception as error:
            messagebox.showerror("Complaint Statistics", str(error))
            return

        self.total_label.configure(text=str(counts["ALL"]))
        self.active_label.configure(text=str(counts["ACTIVE"]))
        self.progress_label.configure(text=str(counts["IN_PROGRESS"]))
        self.resolved_label.configure(text=str(counts["RESOLVED"]))
        self.closed_label.configure(text=str(counts["CLOSED"]))
        self.urgent_label.configure(text=str(counts["URGENT"]))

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

    def load_complaints(self):
        self.search_job = None
        for widget in self.list_frame.winfo_children():
            widget.destroy()

        try:
            complaints = get_resident_complaints(self.resident_id, limit=300)
            work_orders = get_resident_work_orders(
                self.resident_id,
                status="ALL",
                limit=500,
            )
            work_orders_by_complaint = {}
            for order in work_orders:
                complaint_id = order.get("complaint_id")
                if complaint_id is not None:
                    work_orders_by_complaint.setdefault(
                        complaint_id,
                        order,
                    )
            keyword = self.search_entry.get().strip().lower()
            status = self.status_menu.get().upper()
            category = self.category_menu.get().upper()
            priority = self.priority_menu.get().upper()

            filtered = []
            for complaint in complaints:
                complaint_status = str(complaint[10] or "").upper()
                if status == "ACTIVE" and complaint_status not in {
                    "OPEN", "ASSIGNED", "IN_PROGRESS", "REOPENED",
                    "AWAITING_MANAGER_APPROVAL",
                }:
                    continue
                if status not in {"ALL", "ACTIVE"} and complaint_status != status:
                    continue
                if category != "ALL" and str(complaint[4]).upper() != category:
                    continue
                if priority != "ALL" and str(complaint[7]).upper() != priority:
                    continue
                searchable = " ".join(
                    str(value or "")
                    for value in (complaint[4], complaint[5], complaint[6], complaint[8])
                ).lower()
                if keyword and keyword not in searchable:
                    continue
                filtered.append(complaint)

            # Put complaints requiring an immediate resident decision first.
            filtered.sort(
                key=lambda complaint: (
                    0
                    if self._resident_action_for_order(
                        work_orders_by_complaint.get(complaint[0])
                    )
                    else 1,
                    -int(complaint[0]),
                )
            )

        except Exception as error:
            messagebox.showerror("Load Complaints", str(error))
            return

        if not filtered:
            ctk.CTkLabel(
                self.list_frame,
                text=(
                    "🛠\n\nNo complaints found.\n"
                    "Use ‘New Complaint’ when you need society assistance."
                ),
                font=FONTS["body"],
                justify="center",
                text_color=COLORS["text"],
            ).pack(pady=70)
            return

        for complaint in filtered:
            self._create_complaint_card(
                complaint,
                work_orders_by_complaint.get(complaint[0]),
            )

    # =====================================================
    # COMPLAINT CARDS
    # =====================================================

    def _create_complaint_card(self, complaint, work_order=None):
        complaint_id = complaint[0]
        category = complaint[4]
        subject = complaint[5]
        description = complaint[6]
        priority = complaint[7]
        location = complaint[8]
        status = complaint[10]
        assigned_name = complaint[12]
        created_time = complaint[15]
        updated_time = complaint[16]
        required_action = self._resident_action_for_order(work_order)

        card = ctk.CTkFrame(self.list_frame, corner_radius=14,
                   fg_color=COLORS["surface"],
               )
        card.pack(fill="x", padx=8, pady=7)

        accent = ctk.CTkFrame(
            card,
            width=7,
            fg_color=STATUS_COLORS.get(status, COLORS["text_muted"]),
            corner_radius=5,
        )
        accent.pack(side="left", fill="y")

        body = ctk.CTkFrame(card, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        body.pack(side="left", fill="both", expand=True, padx=15, pady=12)

        top = ctk.CTkFrame(body, fg_color="transparent",
                  corner_radius=SIZES["corner"],
              )
        top.pack(fill="x")

        ctk.CTkLabel(
            top,
            text=f"#{complaint_id}  {subject}",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(side="left")

        ctk.CTkLabel(
            top,
            text=f" {status.replace('_', ' ')} ",
            font=FONTS["body_bold"],
            fg_color=STATUS_COLORS.get(status, COLORS["text_muted"]),
            corner_radius=7,
            text_color=COLORS["text"],
        ).pack(side="right", padx=4)

        ctk.CTkLabel(
            top,
            text=f" {priority} ",
            font=FONTS["body_bold"],
            fg_color=PRIORITY_COLORS.get(priority, COLORS["primary"]),
            corner_radius=7,
            text_color=COLORS["text"],
        ).pack(side="right", padx=4)

        preview = description if len(description) <= 150 else description[:147] + "..."
        ctk.CTkLabel(
            body,
            text=preview,
            justify="left",
            anchor="w",
            wraplength=720,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(fill="x", anchor="w", pady=(7, 6))

        meta = (
            f"Category: {category}   •   Location: {location or '-'}   •   "
            f"Assigned to: {assigned_name or 'Not assigned'}\n"
            f"Created: {created_time or '-'}"
        )
        if updated_time:
            meta += f"   •   Updated: {updated_time}"

        ctk.CTkLabel(
            body,
            text=meta,
            justify="left",
            anchor="w",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
        ).pack(fill="x", anchor="w")

        if required_action:
            action_text, action_color = required_action
            ctk.CTkLabel(
                body,
                text=f"⚡ Action Required: {action_text}",
                justify="left",
                anchor="w",
                font=FONTS["body_bold"],
                text_color=action_color,
            ).pack(fill="x", anchor="w", pady=(7, 0))

        ctk.CTkButton(
            card,
            text=(required_action[0] if required_action else "View Details"),
            width=(175 if required_action else 115),
            height=SIZES["button_height"],
            fg_color=(required_action[1] if required_action else None),
            command=lambda cid=complaint_id: self.open_details(cid),
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right", padx=15, pady=15)

    # =====================================================
    # CREATE COMPLAINT
    # =====================================================

    def open_new_complaint(self):
        window = ctk.CTkToplevel(self,
                     fg_color=COLORS["app_bg"],
                 )
        window.title("Submit New Complaint")
        window.geometry("650x720")
        window.minsize(580, 650)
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
            text="🛠 Submit New Complaint",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=(10, 4))

        ctk.CTkLabel(
            scroll,
            text=f"Resident: {self.resident_name} • Flat {self.flat_number}",
            text_color=COLORS["text_muted"],
            font=FONTS["body"],
        ).pack(pady=(0, 18))

        category = self._labeled_menu(scroll, "Category *", COMPLAINT_CATEGORIES)
        priority = self._labeled_menu(scroll, "Priority *", COMPLAINT_PRIORITIES)
        priority.set("NORMAL")
        subject = self._labeled_entry(scroll, "Subject *", "Short complaint title")
        location = self._labeled_entry(
            scroll, "Location", "Example: Block A lift or Parking P12"
        )

        ctk.CTkLabel(scroll, text="Description *", anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            fill="x", padx=25, pady=(10, 4)
        )
        description = ctk.CTkTextbox(scroll, height=150,
                          fg_color=COLORS["surface_alt"],
                          text_color=COLORS["text"],
                          border_color=COLORS["border"],
                          font=FONTS["body"],
                      )
        description.pack(fill="x", padx=25)

        attachment_value = ctk.StringVar(value="")
        attachment_label = ctk.CTkLabel(
            scroll,
            text="No attachment selected",
            anchor="w",
            text_color=COLORS["text_muted"],
            font=FONTS["body"],
        )
        attachment_label.pack(fill="x", padx=25, pady=(12, 4))

        def choose_attachment():
            path = filedialog.askopenfilename(
                parent=window,
                title="Select complaint attachment",
                filetypes=[
                    ("Supported files", "*.jpg *.jpeg *.png *.pdf *.txt"),
                    ("All files", "*.*"),
                ],
            )
            if path:
                attachment_value.set(path)
                attachment_label.configure(text=os.path.basename(path))

        ctk.CTkButton(
            scroll,
            text="📎 Choose Attachment",
            width=180,
            fg_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=choose_attachment,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(anchor="w", padx=25, pady=(0, 15))

        def submit():
            description_value = description.get("1.0", "end").strip()
            if not subject.get().strip() or not description_value:
                messagebox.showwarning(
                    "Missing Details",
                    "Subject and description are required.",
                    parent=window,
                )
                return

            saved_attachment = None
            try:
                if attachment_value.get():
                    saved_attachment = _copy_attachment(
                        attachment_value.get(),
                        f"resident_{self.resident_id}",
                    )

                complaint_id = create_complaint(
                    resident_id=self.resident_id,
                    category=category.get(),
                    subject=subject.get(),
                    description=description_value,
                    priority=priority.get(),
                    location=location.get(),
                    attachment_path=saved_attachment,
                )
            except Exception as error:
                messagebox.showerror("Submission Failed", str(error), parent=window)
                return

            messagebox.showinfo(
                "Complaint Submitted",
                f"Complaint #{complaint_id} was submitted successfully.",
                parent=window,
            )
            window.destroy()
            self.refresh_page()

        ctk.CTkButton(
            scroll,
            text="Submit Complaint",
            width=220,
            height=44,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            command=submit,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(pady=(10, 25))

    @staticmethod
    def _labeled_entry(parent, label, placeholder):
        ctk.CTkLabel(parent, text=label, anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            fill="x", padx=25, pady=(10, 4)
        )
        entry = ctk.CTkEntry(parent, height=40, placeholder_text=placeholder,
                    fg_color=COLORS["surface_alt"],
                    text_color=COLORS["text"],
                    border_color=COLORS["border"],
                    font=FONTS["body"],
                    placeholder_text_color=COLORS["text_muted"],
                )
        entry.pack(fill="x", padx=25)
        return entry

    @staticmethod
    def _labeled_menu(parent, label, values):
        ctk.CTkLabel(parent, text=label, anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            fill="x", padx=25, pady=(10, 4)
        )
        menu = ctk.CTkOptionMenu(parent, values=list(values), height=40,
                   fg_color=COLORS["primary"],
                   button_color=COLORS["primary_hover"],
                   button_hover_color=COLORS["primary"],
                   font=FONTS["body"],
                   dropdown_fg_color=COLORS["surface"],
                   dropdown_hover_color=COLORS["card_hover"],
                   dropdown_text_color=COLORS["text"],
                   dropdown_font=FONTS["body"],
               )
        menu.pack(fill="x", padx=25)
        return menu

    # =====================================================
    # DETAILS / HISTORY
    # =====================================================

    def open_details(self, complaint_id):
        complaint = get_resident_complaint(complaint_id, self.resident_id)
        if complaint is None:
            messagebox.showerror("Complaint", "Complaint was not found.")
            self.refresh_page()
            return

        try:
            work_order = self._get_linked_work_order(complaint_id)
        except Exception as error:
            messagebox.showerror("Work Order", str(error))
            return

        window = ctk.CTkToplevel(self,
                     fg_color=COLORS["app_bg"],
                 )
        window.title(f"Complaint #{complaint_id}")
        window.geometry("760x760")
        window.minsize(650, 650)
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
            wraplength=680,
            text_color=COLORS["text"],
        ).pack(pady=(10, 6))

        ctk.CTkLabel(
            scroll,
            text=(
                f"Status: {complaint[10].replace('_', ' ')}   •   "
                f"Priority: {complaint[7]}   •   Category: {complaint[4]}"
            ),
            text_color=STATUS_COLORS.get(complaint[10], COLORS["text_muted"]),
            font=FONTS["body_bold"],
        ).pack(pady=(0, 12))

        details = (
            f"Description:\n{complaint[6]}\n\n"
            f"Location: {complaint[8] or '-'}\n"
            f"Assigned Staff: {complaint[12] or 'Not assigned'}\n"
            f"Created: {complaint[15] or '-'}\n"
            f"Last Updated: {complaint[16] or '-'}\n"
            f"Resolution: {complaint[14] or '-'}"
        )
        ctk.CTkLabel(
            scroll,
            text=details,
            justify="left",
            anchor="w",
            wraplength=680,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(fill="x", padx=15, pady=10)

        if work_order is not None:
            ctk.CTkLabel(
                scroll,
                text=(
                    f"Work Order: #{work_order['id']}\n"
                    f"Assigned Worker: {work_order['staff_name'] or '-'}\n"
                    f"Work Status: {work_order['status'].replace('_', ' ')}\n"
                    f"Flat Arrival: {work_order['flat_entry_time'] or '-'}\n"
                    f"Flat Departure: {work_order['flat_exit_time'] or '-'}\n"
                    "Access Decision: "
                    f"{work_order['resident_access_confirmation'] or 'PENDING'}\n"
                    "Work Confirmation: "
                    f"{work_order['resident_confirmation'] or 'PENDING'}\n"
                    f"Manager Approval: {work_order['manager_approval'] or 'PENDING'}"
                ),
                justify="left",
                anchor="w",
                wraplength=680,
                fg_color=COLORS["surface_alt"],
                corner_radius=10,
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(fill="x", padx=15, pady=10, ipady=10)

            self._build_resident_work_actions(
                scroll,
                complaint,
                work_order,
                window,
            )

            self._build_flat_work_history(
                scroll,
                work_order["id"],
                window,
            )

        if complaint[9] and os.path.exists(complaint[9]):
            ctk.CTkButton(
                scroll,
                text="📎 Open Original Attachment",
                width=210,
                command=lambda path=complaint[9]: os.startfile(path),
                fg_color=COLORS["primary"],
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(anchor="w", padx=15, pady=5)

        ctk.CTkLabel(
            scroll,
            text="Activity History",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=15, pady=(18, 8))

        try:
            updates = get_complaint_updates(complaint_id)
        except Exception as error:
            messagebox.showerror("Complaint History", str(error), parent=window)
            window.destroy()
            return

        for update in updates:
            history = ctk.CTkFrame(scroll, corner_radius=10,
                          fg_color=COLORS["surface"],
                      )
            history.pack(fill="x", padx=15, pady=4)
            text = (
                f"{update[2].replace('_', ' ').title()} • "
                f"{update[6].title()} {update[8] or ''}\n"
                f"{update[5] or '-'}"
            )
            if update[3] or update[4]:
                text += f"\nStatus: {update[3] or '-'} → {update[4] or '-'}"
            text += f"\n{update[10] or '-'}"
            ctk.CTkLabel(
                history,
                text=text,
                justify="left",
                anchor="w",
                wraplength=650,
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(fill="x", padx=12, pady=9)

        ctk.CTkLabel(
            scroll,
            text="Add Comment",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=15, pady=(18, 5))
        comment = ctk.CTkTextbox(scroll, height=90,
                      fg_color=COLORS["surface_alt"],
                      text_color=COLORS["text"],
                      border_color=COLORS["border"],
                      font=FONTS["body"],
                  )
        comment.pack(fill="x", padx=15)

        def save_comment():
            value = comment.get("1.0", "end").strip()
            if not value:
                messagebox.showwarning("Comment", "Enter a comment first.", parent=window)
                return
            try:
                add_complaint_comment(
                    complaint_id,
                    value,
                    "RESIDENT",
                    self.resident_id,
                    self.resident_name,
                )
            except Exception as error:
                messagebox.showerror("Comment Failed", str(error), parent=window)
                return
            window.destroy()
            self.open_details(complaint_id)
            self.update_statistics()

        actions = ctk.CTkFrame(scroll, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        actions.pack(fill="x", padx=15, pady=15)

        ctk.CTkButton(
            actions,
            text="Add Comment",
            width=130,
            command=save_comment,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="left", padx=(0, 6))

        if complaint[10] == "RESOLVED":
            ctk.CTkButton(
                actions,
                text="✓ Confirm & Close",
                width=145,
                fg_color=COLORS["success"],
                hover_color=COLORS["success"],
                command=lambda: self._close_from_window(window, complaint_id),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(side="left", padx=6)

        if complaint[10] in ("RESOLVED", "CLOSED"):
            ctk.CTkButton(
                actions,
                text="↻ Reopen",
                width=110,
                fg_color=COLORS["warning"],
                hover_color=COLORS["warning_hover"],
                command=lambda: self._reopen_dialog(window, complaint_id),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(side="left", padx=6)

        ctk.CTkButton(
            actions,
            text="Close Window",
            width=115,
            fg_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=window.destroy,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right")

    def _build_resident_work_actions(
        self,
        parent,
        complaint,
        work_order,
        window,
    ):
        """Show only decisions belonging to the authenticated flat owner."""
        section = ctk.CTkFrame(parent, corner_radius=12,
                      fg_color=COLORS["surface"],
                  )
        section.pack(fill="x", padx=15, pady=12)

        ctk.CTkLabel(
            section,
            text="Resident Work Confirmation",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=12, pady=(12, 6))

        status = str(work_order.get("status") or "").upper()
        access = str(
            work_order.get("resident_access_confirmation") or "PENDING"
        ).upper()
        confirmation = str(
            work_order.get("resident_confirmation") or "PENDING"
        ).upper()

        if status == "AT_FLAT" and access == "PENDING":
            ctk.CTkLabel(
                section,
                text=(
                    f"{work_order['staff_name']} has recorded arrival at "
                    f"Flat {self.flat_number}. Confirm only after checking "
                    "the worker at your door."
                ),
                justify="left",
                anchor="w",
                wraplength=650,
                text_color=COLORS["warning"],
                font=FONTS["body"],
            ).pack(fill="x", padx=12, pady=5)

            buttons = ctk.CTkFrame(section, fg_color="transparent",
                          corner_radius=SIZES["corner"],
                      )
            buttons.pack(fill="x", padx=12, pady=(5, 12))

            def decide_access(allowed):
                title = "Allow Staff Access" if allowed else "Deny Staff Access"
                question = (
                    "Confirm this worker is at your door and allow access?"
                    if allowed
                    else "Deny this worker access to your flat?"
                )
                if not messagebox.askyesno(title, question, parent=window):
                    return
                try:
                    confirm_flat_access(
                        work_order["id"],
                        self.resident_id,
                        allowed,
                        self.resident_name,
                    )
                except Exception as error:
                    messagebox.showerror(title, str(error), parent=window)
                    return
                window.destroy()
                self.refresh_page()
                self.open_details(complaint[0])

            ctk.CTkButton(
                buttons,
                text="✓ Allow Access",
                width=145,
                fg_color=COLORS["success"],
                hover_color=COLORS["success"],
                command=lambda: decide_access(True),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(side="left", padx=(0, 6))

            ctk.CTkButton(
                buttons,
                text="✕ Deny Access",
                width=140,
                fg_color=COLORS["danger"],
                hover_color=COLORS["danger_hover"],
                command=lambda: decide_access(False),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(side="left", padx=6)

        elif status == "SUBMITTED" and confirmation == "PENDING":
            ctk.CTkLabel(
                section,
                text=(
                    "The worker submitted this job as complete. Inspect the "
                    "work, then confirm it or return it for correction."
                ),
                justify="left",
                anchor="w",
                wraplength=650,
                text_color=COLORS["info"],
                font=FONTS["body"],
            ).pack(fill="x", padx=12, pady=5)

            feedback = ctk.CTkTextbox(section, height=85,
                           fg_color=COLORS["surface_alt"],
                           text_color=COLORS["text"],
                           border_color=COLORS["border"],
                           font=FONTS["body"],
                       )
            feedback.pack(fill="x", padx=12, pady=5)

            rating_row = ctk.CTkFrame(section, fg_color="transparent",
                             corner_radius=SIZES["corner"],
                         )
            rating_row.pack(fill="x", padx=12, pady=5)
            ctk.CTkLabel(rating_row, text="Rating:",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(side="left")
            rating_menu = ctk.CTkOptionMenu(
                rating_row,
                values=["5", "4", "3", "2", "1"],
                width=90,
                fg_color=COLORS["primary"],
                button_color=COLORS["primary_hover"],
                button_hover_color=COLORS["primary"],
                font=FONTS["body"],
                height=SIZES["button_height"],
                dropdown_fg_color=COLORS["surface"],
                dropdown_hover_color=COLORS["card_hover"],
                dropdown_text_color=COLORS["text"],
                dropdown_font=FONTS["body"],
            )
            rating_menu.set("5")
            rating_menu.pack(side="left", padx=8)

            decision_row = ctk.CTkFrame(section, fg_color="transparent",
                               corner_radius=SIZES["corner"],
                           )
            decision_row.pack(fill="x", padx=12, pady=(5, 12))

            def review_work(confirmed):
                note = feedback.get("1.0", "end").strip()
                if not confirmed and not note:
                    messagebox.showwarning(
                        "Correction Details Required",
                        "Explain what still needs correction.",
                        parent=window,
                    )
                    return
                question = (
                    "Confirm the work is completed correctly?"
                    if confirmed
                    else "Return this work to the staff member for correction?"
                )
                if not messagebox.askyesno(
                    "Review Completed Work", question, parent=window
                ):
                    return
                try:
                    resident_confirm_work(
                        work_order["id"],
                        self.resident_id,
                        confirmed,
                        note,
                        int(rating_menu.get()) if confirmed else None,
                        self.resident_name,
                    )
                except Exception as error:
                    messagebox.showerror(
                        "Work Review Failed", str(error), parent=window
                    )
                    return
                window.destroy()
                self.refresh_page()
                self.open_details(complaint[0])

            ctk.CTkButton(
                decision_row,
                text="✓ Confirm Work",
                width=145,
                fg_color=COLORS["success"],
                hover_color=COLORS["success"],
                command=lambda: review_work(True),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(side="left", padx=(0, 6))

            ctk.CTkButton(
                decision_row,
                text="↻ Needs Correction",
                width=165,
                fg_color=COLORS["warning"],
                hover_color=COLORS["warning_hover"],
                command=lambda: review_work(False),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(side="left", padx=6)

        else:
            state_messages = {
                "ASSIGNED": "The worker has not accepted this assignment yet.",
                "ACCEPTED": "The worker accepted the assignment and is travelling to the flat.",
                "AT_FLAT": f"Flat-access decision: {access}.",
                "IN_PROGRESS": "The assigned worker is currently completing this work.",
                "SUBMITTED": f"Your work confirmation: {confirmation}.",
                "REWORK_REQUIRED": "The job was returned to the worker for correction.",
                "COMPLETED": "The resident and Society Manager approved this work.",
                "CANCELLED": "The Society Manager cancelled this work order.",
            }
            ctk.CTkLabel(
                section,
                text=state_messages.get(status, "No resident action is required now."),
                justify="left",
                anchor="w",
                wraplength=650,
                text_color=COLORS["text_muted"],
                font=FONTS["body"],
            ).pack(fill="x", padx=12, pady=(5, 12))

    def _build_flat_work_history(self, parent, work_order_id, window):
        ctk.CTkLabel(
            parent,
            text="Flat Work Visit History",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=15, pady=(18, 8))

        try:
            events = get_work_order_history(work_order_id)
        except Exception as error:
            messagebox.showerror("Work History", str(error), parent=window)
            return

        if not events:
            ctk.CTkLabel(
                parent,
                text="No work-visit events recorded yet.",
                text_color=COLORS["text_muted"],
                font=FONTS["body"],
            ).pack(anchor="w", padx=15, pady=5)
            return

        for event in events:
            row = ctk.CTkFrame(parent, corner_radius=10,
                      fg_color=COLORS["surface"],
                  )
            row.pack(fill="x", padx=15, pady=4)
            text = (
                f"{event['action_type'].replace('_', ' ').title()} • "
                f"{event['performed_by_type'].replace('_', ' ').title()} "
                f"{event['performed_by_name'] or ''}\n"
                f"{event['action_details'] or '-'}"
            )
            if event["old_status"] or event["new_status"]:
                text += (
                    f"\nStatus: {event['old_status'] or '-'} → "
                    f"{event['new_status'] or '-'}"
                )
            text += f"\n{event['event_time'] or '-'}"
            ctk.CTkLabel(
                row,
                text=text,
                justify="left",
                anchor="w",
                wraplength=650,
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(fill="x", padx=12, pady=9)

    def _close_from_window(self, window, complaint_id):
        if not messagebox.askyesno(
            "Close Complaint",
            "Confirm that the issue is resolved and close this complaint?",
            parent=window,
        ):
            return
        try:
            close_complaint(
                complaint_id,
                self.resident_id,
                self.resident_name,
                "Resident confirmed that the issue is resolved.",
            )
        except Exception as error:
            messagebox.showerror("Close Failed", str(error), parent=window)
            return
        window.destroy()
        self.refresh_page()

    def _reopen_dialog(self, details_window, complaint_id):
        dialog = ctk.CTkToplevel(details_window,
                     fg_color=COLORS["app_bg"],
                 )
        dialog.title("Reopen Complaint")
        dialog.geometry("480x300")
        dialog.transient(details_window)
        dialog.grab_set()

        ctk.CTkLabel(
            dialog,
            text="Why is the issue not resolved?",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=(20, 10))

        reason = ctk.CTkTextbox(dialog, height=120,
                     fg_color=COLORS["surface_alt"],
                     text_color=COLORS["text"],
                     border_color=COLORS["border"],
                     font=FONTS["body"],
                 )
        reason.pack(fill="x", padx=20)

        def submit_reopen():
            value = reason.get("1.0", "end").strip()
            if not value:
                messagebox.showwarning("Reason Required", "Enter a reopening reason.", parent=dialog)
                return
            try:
                reopen_complaint(
                    complaint_id,
                    self.resident_id,
                    self.resident_name,
                    value,
                )
            except Exception as error:
                messagebox.showerror("Reopen Failed", str(error), parent=dialog)
                return
            dialog.destroy()
            details_window.destroy()
            self.refresh_page()

        ctk.CTkButton(
            dialog,
            text="Reopen Complaint",
            width=180,
            fg_color=COLORS["warning"],
            hover_color=COLORS["warning_hover"],
            command=submit_reopen,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(pady=16)


def show_resident_complaints(main_frame, resident, back_callback=None):
    """Clear the current page and display resident complaint management."""
    for widget in main_frame.winfo_children():
        widget.destroy()

    page = ResidentComplaintsPage(
        main_frame,
        resident,
        back_callback=back_callback,
    )
    page.pack(fill="both", expand=True)
    return page
