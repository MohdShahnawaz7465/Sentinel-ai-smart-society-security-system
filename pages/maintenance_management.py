"""Society Manager interface for maintenance bills and payments."""

import os
from datetime import datetime

import customtkinter as ctk
from tkinter import messagebox

from database.create_database import get_connection
from database.staff_work_scope import _owner_condition
from database.maintenance_db import (
    BILL_STATUSES,
    cancel_maintenance_bill,
    create_maintenance_bill,
    create_monthly_bills,
    delete_draft_bill,
    get_all_maintenance_bills,
    get_bill_payments,
    get_maintenance_bill_by_id,
    get_maintenance_bill_history,
    issue_bill,
    maintenance_counts,
    mark_overdue_bills,
    review_maintenance_payment,
)
from database.society_admin_account_db import log_admin_activity
from pages.helpers.attachment_ui import attachment_available, open_attachment


STATUS_COLORS = {
    "DRAFT": "#64748B",
    "ISSUED": "#4F46E5",
    "PARTIALLY_PAID": "#4F46E5",
    "PAID": "#22C55E",
    "OVERDUE": "#EF4444",
    "CANCELLED": "#6B7280",
}


def _manager_identity(admin_session):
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


def _active_residents():
    conn = get_connection()
    conn.row_factory = __import__("sqlite3").Row
    try:
        rows = conn.execute(
            f"""
            SELECT id, name, flat_number, COALESCE(block, '') AS block
            FROM residents
            WHERE {_owner_condition('residents', 'residents')}
              AND LOWER(COALESCE(status, 'active')) = 'active'
            ORDER BY flat_number COLLATE NOCASE, name COLLATE NOCASE
            """
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


class MaintenanceManagementPage(ctk.CTkFrame):
    """Manager control centre for monthly bills and resident payments."""

    def __init__(self, parent, admin_session=None, back_callback=None):
        super().__init__(parent, fg_color="transparent")
        self.admin_session = admin_session
        self.manager_id, self.manager_name = _manager_identity(admin_session)
        self.back_callback = back_callback
        self.search_job = None

        self._build_header()
        self._build_statistics()
        self._build_actions()
        self._build_filters()
        self._build_list()
        self.refresh_page()

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=25, pady=(18, 10))
        if callable(self.back_callback):
            ctk.CTkButton(
                header,
                text="← Back",
                width=95,
                command=self.back_callback,
            ).pack(side="left", padx=(0, 12))
        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            title_box,
            text="Maintenance Bills & Payments",
            font=("Segoe UI", 27, "bold"),
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_box,
            text="Issue monthly bills, verify payments and track outstanding balances",
            text_color="#AAB2C0",
        ).pack(anchor="w", pady=(2, 0))
        ctk.CTkButton(
            header,
            text="↻ Refresh",
            width=105,
            command=self.refresh_page,
        ).pack(side="right")

    def _build_statistics(self):
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(fill="x", padx=20, pady=5)
        self.total_label = self._stat_card(frame, "Total Bills", "0", "#4F46E5")
        self.pending_label = self._stat_card(frame, "Payment Reviews", "0", "#F59E0B")
        self.overdue_label = self._stat_card(frame, "Overdue", "0", "#EF4444")
        self.paid_label = self._stat_card(frame, "Paid", "0", "#22C55E")
        self.balance_label = self._stat_card(frame, "Outstanding", "₹0.00", "#A855F7")

    @staticmethod
    def _stat_card(parent, title, value, color):
        card = ctk.CTkFrame(parent, corner_radius=13)
        card.pack(side="left", fill="x", expand=True, padx=6, pady=4)
        ctk.CTkLabel(card, text=title, text_color="#AAB2C0").pack(pady=(9, 1))
        value_label = ctk.CTkLabel(
            card, text=value, font=("Segoe UI", 20, "bold"), text_color=color
        )
        value_label.pack(pady=(1, 10))
        return value_label

    def _build_actions(self):
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(fill="x", padx=25, pady=(5, 8))
        ctk.CTkButton(
            frame,
            text="＋ Create Individual Bill",
            width=190,
            command=self.open_create_bill,
        ).pack(side="left", padx=(0, 7))
        ctk.CTkButton(
            frame,
            text="Generate Monthly Bills",
            width=200,
            fg_color="#0F172A",
            hover_color="#1E293B",
            command=self.open_bulk_bills,
        ).pack(side="left", padx=7)
        ctk.CTkButton(
            frame,
            text="⏰ Update Overdue Bills",
            width=190,
            fg_color="#D97706",
            hover_color="#B45309",
            command=self.update_overdue,
        ).pack(side="left", padx=7)

    def _build_filters(self):
        frame = ctk.CTkFrame(self, corner_radius=12)
        frame.pack(fill="x", padx=25, pady=(0, 10))
        self.search_entry = ctk.CTkEntry(
            frame,
            width=330,
            placeholder_text="Search resident, flat, bill number or month",
        )
        self.search_entry.pack(side="left", padx=10, pady=10)
        self.search_entry.bind("<KeyRelease>", self._schedule_search)
        self.status_menu = ctk.CTkOptionMenu(
            frame,
            values=["ALL", *BILL_STATUSES],
            width=170,
            command=lambda _value: self.load_bills(),
        )
        self.status_menu.set("ALL")
        self.status_menu.pack(side="left", padx=7, pady=10)
        ctk.CTkButton(
            frame,
            text="Clear",
            width=85,
            fg_color="#4B5563",
            hover_color="#374151",
            command=self.clear_filters,
        ).pack(side="right", padx=10, pady=10)

    def _build_list(self):
        self.list_frame = ctk.CTkScrollableFrame(self, corner_radius=12)
        self.list_frame.pack(fill="both", expand=True, padx=25, pady=(0, 20))

    def _schedule_search(self, _event=None):
        if self.search_job is not None:
            self.after_cancel(self.search_job)
        self.search_job = self.after(300, self.load_bills)

    def clear_filters(self):
        self.search_entry.delete(0, "end")
        self.status_menu.set("ALL")
        self.load_bills()

    def refresh_page(self):
        try:
            mark_overdue_bills()
        except Exception as error:
            print("Overdue bill refresh error:", error)
        self.update_statistics()
        self.load_bills()

    def update_statistics(self):
        try:
            counts = maintenance_counts()
        except Exception as error:
            messagebox.showerror("Maintenance Statistics", str(error))
            return
        self.total_label.configure(text=str(counts["ALL"]))
        self.pending_label.configure(text=str(counts["PENDING_PAYMENTS"]))
        self.overdue_label.configure(text=str(counts["OVERDUE"]))
        self.paid_label.configure(text=str(counts["PAID"]))
        self.balance_label.configure(text=f"₹{counts['TOTAL_BALANCE']:.2f}")

    def load_bills(self):
        self.search_job = None
        for widget in self.list_frame.winfo_children():
            widget.destroy()
        try:
            bills = get_all_maintenance_bills(
                self.status_menu.get(),
                self.search_entry.get(),
                1000,
            )
        except Exception as error:
            messagebox.showerror("Load Bills", str(error))
            return
        if not bills:
            ctk.CTkLabel(
                self.list_frame,
                text="\n\nNo maintenance bills match the current filters.",
                font=("Segoe UI", 16),
            ).pack(pady=70)
            return
        for bill in bills:
            self._create_bill_card(bill)

    def _create_bill_card(self, bill):
        payments = get_bill_payments(bill["id"])
        pending = sum(1 for payment in payments if payment["payment_status"] == "SUBMITTED")
        card = ctk.CTkFrame(self.list_frame, corner_radius=14)
        card.pack(fill="x", padx=8, pady=7)
        ctk.CTkFrame(
            card,
            width=7,
            fg_color=STATUS_COLORS.get(bill["status"], "#64748B"),
            corner_radius=5,
        ).pack(side="left", fill="y")
        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(side="left", fill="both", expand=True, padx=14, pady=11)
        top = ctk.CTkFrame(body, fg_color="transparent")
        top.pack(fill="x")
        ctk.CTkLabel(
            top,
            text=f"{bill['bill_number']}  •  Flat {bill['flat_number']}",
            font=("Segoe UI", 16, "bold"),
        ).pack(side="left")
        ctk.CTkLabel(
            top,
            text=f" {bill['status'].replace('_', ' ')} ",
            fg_color=STATUS_COLORS.get(bill["status"], "#64748B"),
            corner_radius=7,
            font=("Segoe UI", 10, "bold"),
        ).pack(side="right")
        ctk.CTkLabel(
            body,
            text=(
                f"Resident: {bill['resident_name']}  •  Month: {bill['billing_month']}  •  "
                f"Due: {bill['due_date']}\n"
                f"Total: ₹{bill['total_amount']:.2f}  •  Paid: ₹{bill['paid_amount']:.2f}  •  "
                f"Balance: ₹{bill['balance_amount']:.2f}"
            ),
            justify="left",
            anchor="w",
            text_color="#AAB2C0",
        ).pack(fill="x", pady=(7, 0))
        if pending:
            ctk.CTkLabel(
                body,
                text=f"{pending} payment(s) waiting for Manager verification",
                text_color="#F59E0B",
                font=("Segoe UI", 12, "bold"),
            ).pack(anchor="w", pady=(6, 0))
        ctk.CTkButton(
            card,
            text="Review Payment" if pending else "Manage Bill",
            width=145,
            height=36,
            fg_color="#D97706" if pending else "#0F172A",
            command=lambda bill_id=bill["id"]: self.open_bill_details(bill_id),
        ).pack(side="right", padx=15, pady=15)

    @staticmethod
    def _entry(parent, placeholder, default=""):
        entry = ctk.CTkEntry(parent, height=39, placeholder_text=placeholder)
        entry.pack(fill="x", padx=20, pady=5)
        if default != "":
            entry.insert(0, str(default))
        return entry

    def _require_manager(self, parent=None):
        if self.manager_id is None:
            messagebox.showerror(
                "Manager Session Required",
                "Please sign in again as the Society Manager.",
                parent=parent,
            )
            return False
        return True

    def open_create_bill(self):
        residents = _active_residents()
        if not residents:
            messagebox.showwarning("Create Bill", "No active residents were found.")
            return
        window = ctk.CTkToplevel(self)
        window.title("Create Maintenance Bill")
        window.geometry("610x760")
        window.transient(self.winfo_toplevel())
        window.grab_set()
        scroll = ctk.CTkScrollableFrame(window)
        scroll.pack(fill="both", expand=True, padx=15, pady=15)
        ctk.CTkLabel(
            scroll, text="Create Individual Bill", font=("Segoe UI", 23, "bold")
        ).pack(pady=(10, 15))
        choices = {
            f"Flat {row['flat_number']} • {row['name']} • ID {row['id']}": row
            for row in residents
        }
        resident_menu = ctk.CTkOptionMenu(scroll, values=list(choices), height=40)
        resident_menu.pack(fill="x", padx=20, pady=5)
        current_month = datetime.now().strftime("%Y-%m")
        month = self._entry(scroll, "Billing month (YYYY-MM)", current_month)
        due = self._entry(scroll, "Due date (YYYY-MM-DD)")
        maintenance = self._entry(scroll, "Maintenance amount", "0")
        water = self._entry(scroll, "Water amount", "0")
        parking = self._entry(scroll, "Parking amount", "0")
        late = self._entry(scroll, "Late fee", "0")
        other = self._entry(scroll, "Other amount", "0")
        notes = ctk.CTkTextbox(scroll, height=90)
        notes.pack(fill="x", padx=20, pady=7)
        issue_now = ctk.CTkCheckBox(scroll, text="Issue bill immediately")
        issue_now.select()
        issue_now.pack(anchor="w", padx=20, pady=8)

        def save():
            if not self._require_manager(window):
                return
            try:
                resident = choices[resident_menu.get()]
                bill_id = create_maintenance_bill(
                    resident["id"], month.get(), due.get(), maintenance.get(),
                    water.get(), parking.get(), late.get(), other.get(),
                    notes.get("1.0", "end").strip(), self.manager_id,
                    self.manager_name, bool(issue_now.get()),
                )
                self._log("MAINTENANCE_BILL_CREATED", f"Created bill #{bill_id}.", bill_id)
            except Exception as error:
                messagebox.showerror("Create Bill Failed", str(error), parent=window)
                return
            messagebox.showinfo("Bill Created", f"Bill #{bill_id} was created.", parent=window)
            window.destroy()
            self.refresh_page()

        ctk.CTkButton(
            scroll, text="Create Bill", height=43, command=save
        ).pack(fill="x", padx=20, pady=(10, 20))

    def open_bulk_bills(self):
        window = ctk.CTkToplevel(self)
        window.title("Generate Monthly Bills")
        window.geometry("580x690")
        window.transient(self.winfo_toplevel())
        window.grab_set()
        scroll = ctk.CTkScrollableFrame(window)
        scroll.pack(fill="both", expand=True, padx=15, pady=15)
        ctk.CTkLabel(
            scroll, text="Generate Bills for All Residents", font=("Segoe UI", 22, "bold")
        ).pack(pady=(10, 6))
        ctk.CTkLabel(
            scroll,
            text="Existing resident/month bills are skipped safely.",
            text_color="#AAB2C0",
        ).pack(pady=(0, 12))
        month = self._entry(scroll, "Billing month (YYYY-MM)", datetime.now().strftime("%Y-%m"))
        due = self._entry(scroll, "Due date (YYYY-MM-DD)")
        maintenance = self._entry(scroll, "Maintenance amount", "0")
        water = self._entry(scroll, "Water amount", "0")
        parking = self._entry(scroll, "Parking amount", "0")
        other = self._entry(scroll, "Other amount", "0")
        notes = ctk.CTkTextbox(scroll, height=90)
        notes.pack(fill="x", padx=20, pady=7)

        def generate():
            if not self._require_manager(window):
                return
            if not messagebox.askyesno(
                "Generate Monthly Bills",
                "Issue these charges to every active resident?",
                parent=window,
            ):
                return
            try:
                result = create_monthly_bills(
                    month.get(), due.get(), maintenance.get(), water.get(),
                    parking.get(), other.get(), notes.get("1.0", "end").strip(),
                    self.manager_id, self.manager_name,
                )
                self._log(
                    "MONTHLY_BILLS_GENERATED",
                    f"Created {len(result['CREATED'])}; skipped {len(result['SKIPPED'])}; "
                    f"failed {len(result['FAILED'])}.",
                )
            except Exception as error:
                messagebox.showerror("Generation Failed", str(error), parent=window)
                return
            messagebox.showinfo(
                "Monthly Bills",
                f"Created: {len(result['CREATED'])}\n"
                f"Skipped: {len(result['SKIPPED'])}\n"
                f"Failed: {len(result['FAILED'])}",
                parent=window,
            )
            window.destroy()
            self.refresh_page()

        ctk.CTkButton(
            scroll, text="Generate & Issue Bills", height=43, command=generate
        ).pack(fill="x", padx=20, pady=(10, 20))

    def update_overdue(self):
        try:
            updated = mark_overdue_bills()
        except Exception as error:
            messagebox.showerror("Update Overdue Bills", str(error))
            return
        messagebox.showinfo("Overdue Bills", f"{updated} bill(s) marked overdue.")
        self.refresh_page()

    def open_bill_details(self, bill_id):
        bill = get_maintenance_bill_by_id(bill_id)
        if bill is None:
            messagebox.showerror("Maintenance Bill", "Bill was not found.")
            return
        window = ctk.CTkToplevel(self)
        window.title(f"Maintenance Bill {bill['bill_number']}")
        window.geometry("820x800")
        window.minsize(700, 650)
        window.transient(self.winfo_toplevel())
        window.grab_set()
        scroll = ctk.CTkScrollableFrame(window)
        scroll.pack(fill="both", expand=True, padx=15, pady=15)
        ctk.CTkLabel(
            scroll,
            text=f"{bill['bill_number']}",
            font=("Segoe UI", 24, "bold"),
        ).pack(pady=(8, 3))
        ctk.CTkLabel(
            scroll,
            text=(
                f"Resident: {bill['resident_name']} • Flat {bill['flat_number']} • "
                f"Month {bill['billing_month']}\n"
                f"Status: {bill['status'].replace('_', ' ')} • Due: {bill['due_date']}"
            ),
            text_color=STATUS_COLORS.get(bill["status"], "#AAB2C0"),
            font=("Segoe UI", 13, "bold"),
        ).pack(pady=(0, 12))
        self._bill_breakdown(scroll, bill)
        payments = get_bill_payments(bill_id)
        ctk.CTkLabel(
            scroll, text="Payment Submissions", font=("Segoe UI", 18, "bold")
        ).pack(anchor="w", padx=12, pady=(15, 7))
        if not payments:
            ctk.CTkLabel(scroll, text="No payment submitted yet.").pack(anchor="w", padx=12)
        for payment in payments:
            self._payment_card(scroll, bill, payment, window)
        self._bill_actions(scroll, bill, window)
        self._history_section(scroll, bill_id)
        ctk.CTkButton(
            scroll,
            text="Close",
            width=120,
            fg_color="#4B5563",
            command=window.destroy,
        ).pack(anchor="e", padx=12, pady=15)

    @staticmethod
    def _bill_breakdown(parent, bill):
        frame = ctk.CTkFrame(parent, corner_radius=12)
        frame.pack(fill="x", padx=12, pady=8)
        text = (
            f"Maintenance: ₹{bill['maintenance_amount']:.2f}\n"
            f"Water: ₹{bill['water_amount']:.2f}\n"
            f"Parking: ₹{bill['parking_amount']:.2f}\n"
            f"Late Fee: ₹{bill['late_fee']:.2f}\n"
            f"Other: ₹{bill['other_amount']:.2f}\n\n"
            f"Total: ₹{bill['total_amount']:.2f}   •   "
            f"Paid: ₹{bill['paid_amount']:.2f}   •   "
            f"Balance: ₹{bill['balance_amount']:.2f}\n"
            f"Notes: {bill['notes'] or '-'}"
        )
        ctk.CTkLabel(
            frame, text=text, justify="left", anchor="w", font=("Segoe UI", 13)
        ).pack(fill="x", padx=14, pady=12)

    def _payment_card(self, parent, bill, payment, window):
        frame = ctk.CTkFrame(parent, corner_radius=10)
        frame.pack(fill="x", padx=12, pady=5)
        ctk.CTkLabel(
            frame,
            text=(
                f"Payment #{payment['id']} • ₹{payment['amount']:.2f} • "
                f"{payment['payment_method']} • {payment['payment_status']}\n"
                f"Reference: {payment['transaction_reference'] or '-'} • "
                f"Submitted: {payment['submitted_time'] or '-'}\n"
                f"Resident Note: {payment['resident_notes'] or '-'}"
            ),
            justify="left",
            anchor="w",
        ).pack(side="left", fill="x", expand=True, padx=12, pady=10)
        buttons = ctk.CTkFrame(frame, fg_color="transparent")
        buttons.pack(side="right", padx=8, pady=8)
        if payment["proof_path"] and attachment_available(
            payment["proof_path"], "maintenance_payment_proof"
        ):
            ctk.CTkButton(
                buttons,
                text="Open Proof",
                width=105,
                fg_color="#4B5563",
                command=lambda path=payment["proof_path"]: open_attachment(
                    path, "maintenance_payment_proof", parent=window, title="Payment Proof"
                ),
            ).pack(pady=3)
        if payment["payment_status"] == "SUBMITTED":
            ctk.CTkButton(
                buttons,
                text="Review",
                width=105,
                fg_color="#D97706",
                command=lambda: self.open_payment_review(bill, payment, window),
            ).pack(pady=3)

    def open_payment_review(self, bill, payment, details_window):
        window = ctk.CTkToplevel(details_window)
        window.title("Review Maintenance Payment")
        window.geometry("520x470")
        window.transient(details_window)
        window.grab_set()
        ctk.CTkLabel(
            window, text="Review Resident Payment", font=("Segoe UI", 21, "bold")
        ).pack(pady=(20, 8))
        ctk.CTkLabel(
            window,
            text=(
                f"Bill: {bill['bill_number']}\nResident: {bill['resident_name']}\n"
                f"Amount: ₹{payment['amount']:.2f}\n"
                f"Method: {payment['payment_method']}\n"
                f"Reference: {payment['transaction_reference'] or '-'}"
            ),
            justify="left",
        ).pack(padx=20, pady=8)
        reason = ctk.CTkTextbox(window, height=100)
        reason.pack(fill="x", padx=25, pady=10)

        def decide(approved):
            if not self._require_manager(window):
                return
            note = reason.get("1.0", "end").strip()
            try:
                review_maintenance_payment(
                    payment["id"], approved, self.manager_id,
                    self.manager_name, note,
                )
                self._log(
                    "MAINTENANCE_PAYMENT_VERIFIED" if approved
                    else "MAINTENANCE_PAYMENT_REJECTED",
                    f"Reviewed payment #{payment['id']} for bill #{bill['id']}.",
                    payment["id"],
                )
            except Exception as error:
                messagebox.showerror("Payment Review Failed", str(error), parent=window)
                return
            messagebox.showinfo(
                "Payment Reviewed",
                "Payment verified." if approved else "Payment rejected.",
                parent=window,
            )
            window.destroy()
            details_window.destroy()
            self.refresh_page()

        row = ctk.CTkFrame(window, fg_color="transparent")
        row.pack(pady=12)
        ctk.CTkButton(
            row, text="Verify", width=140, fg_color="#16A34A",
            command=lambda: decide(True),
        ).pack(side="left", padx=6)
        ctk.CTkButton(
            row, text="Reject", width=140, fg_color="#DC2626",
            command=lambda: decide(False),
        ).pack(side="left", padx=6)

    def _bill_actions(self, parent, bill, window):
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.pack(fill="x", padx=12, pady=12)
        if bill["status"] == "DRAFT":
            ctk.CTkButton(
                frame,
                text="Issue Bill",
                width=130,
                command=lambda: self._issue_bill(bill, window),
            ).pack(side="left", padx=5)
            ctk.CTkButton(
                frame,
                text="Delete Draft",
                width=130,
                fg_color="#DC2626",
                command=lambda: self._delete_draft(bill, window),
            ).pack(side="left", padx=5)
        if bill["status"] not in ("PAID", "CANCELLED") and bill["paid_amount"] <= 0:
            ctk.CTkButton(
                frame,
                text="Cancel Bill",
                width=130,
                fg_color="#DC2626",
                command=lambda: self._cancel_bill(bill, window),
            ).pack(side="right", padx=5)

    def _issue_bill(self, bill, window):
        if not self._require_manager(window):
            return
        try:
            issue_bill(bill["id"], self.manager_id, self.manager_name)
            self._log("MAINTENANCE_BILL_ISSUED", f"Issued bill #{bill['id']}.", bill["id"])
        except Exception as error:
            messagebox.showerror("Issue Bill Failed", str(error), parent=window)
            return
        window.destroy()
        self.refresh_page()

    def _delete_draft(self, bill, window):
        if not messagebox.askyesno("Delete Draft", "Delete this draft bill?", parent=window):
            return
        try:
            delete_draft_bill(bill["id"])
        except Exception as error:
            messagebox.showerror("Delete Draft Failed", str(error), parent=window)
            return
        window.destroy()
        self.refresh_page()

    def _cancel_bill(self, bill, window):
        reason = ctk.CTkInputDialog(
            text="Enter the cancellation reason:", title="Cancel Bill"
        ).get_input()
        if not reason:
            return
        try:
            cancel_maintenance_bill(
                bill["id"], self.manager_id, self.manager_name, reason
            )
            self._log("MAINTENANCE_BILL_CANCELLED", reason, bill["id"])
        except Exception as error:
            messagebox.showerror("Cancel Bill Failed", str(error), parent=window)
            return
        window.destroy()
        self.refresh_page()

    @staticmethod
    def _history_section(parent, bill_id):
        ctk.CTkLabel(
            parent, text="Bill Audit History", font=("Segoe UI", 18, "bold")
        ).pack(anchor="w", padx=12, pady=(15, 7))
        history = get_maintenance_bill_history(bill_id)
        for event in history:
            ctk.CTkLabel(
                parent,
                text=(
                    f"{event['event_time']} • {event['action_type'].replace('_', ' ')}\n"
                    f"{event['actor_type']}: {event['actor_name'] or '-'} • "
                    f"{event['action_details'] or '-'}"
                ),
                justify="left",
                anchor="w",
                wraplength=720,
            ).pack(fill="x", padx=18, pady=4)

    def _log(self, action, details, target_id=None):
        try:
            log_admin_activity(
                self.manager_id,
                action,
                details,
                "MAINTENANCE",
                target_id,
                "SUCCESS",
                self.manager_name,
            )
        except Exception as error:
            print("Maintenance Manager audit error:", error)


def show_maintenance_management(
    main_frame,
    admin_session=None,
    back_callback=None,
):
    for widget in main_frame.winfo_children():
        widget.destroy()
    page = MaintenanceManagementPage(
        main_frame,
        admin_session=admin_session,
        back_callback=back_callback,
    )
    page.pack(fill="both", expand=True)
    return page

