"""Resident-owned maintenance bills and payment submission page."""

import os
import shutil
from datetime import datetime
from pathlib import Path

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from tkinter import filedialog, messagebox

from database.maintenance_db import (
    PAYMENT_METHODS,
    get_bill_payments,
    get_maintenance_bill_history,
    get_resident_maintenance_bills,
    maintenance_counts,
    submit_maintenance_payment,
)
from database.resident_activity_db import safe_log_resident_activity


PROJECT_ROOT = Path(__file__).resolve().parent.parent
PAYMENT_PROOF_DIR = PROJECT_ROOT / "maintenance" / "payment_proofs"

STATUS_COLORS = {
    "ISSUED": COLORS["primary"],
    "PARTIALLY_PAID": COLORS["resident"],
    "PAID": COLORS["success"],
    "OVERDUE": COLORS["danger"],
    "CANCELLED": COLORS["text_muted"],
}

PAYMENT_COLORS = {
    "SUBMITTED": COLORS["warning"],
    "VERIFIED": COLORS["success"],
    "REJECTED": COLORS["danger"],
}


def _money(value):
    return f"₹{float(value or 0):,.2f}"


def _clean(value, fallback="-"):
    value = str(value or "").strip()
    return value if value else fallback


def _friendly(value):
    return _clean(value).replace("_", " ").title()


def _format_time(value):
    value = _clean(value)
    if value == "-":
        return value
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").strftime(
            "%d %b %Y • %I:%M %p"
        )
    except ValueError:
        return value


def _format_month(value):
    try:
        return datetime.strptime(str(value), "%Y-%m").strftime("%B %Y")
    except ValueError:
        return _clean(value)


def _return_to_portal(main_frame, resident):
    from pages.resident_portal import show_resident_portal

    show_resident_portal(main_frame, resident)


class ResidentMaintenancePage(ctk.CTkFrame):
    """Show bills belonging only to the authenticated resident."""

    def __init__(self, parent, resident, back_callback=None):
        super().__init__(parent, fg_color="transparent")

        self.parent_frame = parent
        self.resident = resident
        self.resident_id = int(resident[0])
        self.resident_name = _clean(resident[1], "Resident")
        self.flat_number = _clean(resident[2])
        self.back_callback = back_callback
        self.status_value = ctk.StringVar(value="ALL")

        self.pack(fill="both", expand=True)
        self._build_header()
        self._build_summary()
        self._build_filters()
        self._build_bill_container()
        self.refresh()

    def _build_header(self):
        header = ctk.CTkFrame(self, corner_radius=16,
                     fg_color=COLORS["surface"],
                 )
        header.pack(fill="x", padx=25, pady=(20, 10))

        left = ctk.CTkFrame(header, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        left.pack(side="left", fill="x", expand=True, padx=20, pady=16)

        ctk.CTkLabel(
            left,
            text="🧾 My Maintenance",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            left,
            text=f"{self.resident_name}  •  Flat {self.flat_number}",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(anchor="w", pady=(4, 0))

        ctk.CTkButton(
            header,
            text="← Back to Portal",
            width=150,
            command=self.go_back,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right", padx=20)

    def _build_summary(self):
        self.summary = ctk.CTkFrame(self, fg_color="transparent",
                           corner_radius=SIZES["corner"],
                       )
        self.summary.pack(fill="x", padx=20, pady=5)

        self.balance_label = self._summary_card(
            "Outstanding", "₹0.00", COLORS["danger"]
        )
        self.paid_label = self._summary_card("Total Paid", "₹0.00", COLORS["success"])
        self.overdue_label = self._summary_card("Overdue Bills", "0", COLORS["warning"])
        self.pending_label = self._summary_card(
            "Payments Under Review", "0", COLORS["warning"]
        )

    def _summary_card(self, title, value, color):
        card = ctk.CTkFrame(self.summary, corner_radius=14,
                   fg_color=COLORS["surface"],
               )
        card.pack(side="left", fill="x", expand=True, padx=5, pady=5)
        ctk.CTkLabel(
            card, text=title, font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(pady=(12, 2))
        label = ctk.CTkLabel(
            card, text=value, font=FONTS["section_title"], text_color=color
        )
        label.pack(pady=(0, 12))
        return label

    def _build_filters(self):
        row = ctk.CTkFrame(self, corner_radius=14,
                  fg_color=COLORS["surface"],
              )
        row.pack(fill="x", padx=25, pady=10)

        ctk.CTkLabel(
            row, text="Bill status", font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(side="left", padx=(18, 8), pady=12)

        ctk.CTkOptionMenu(
            row,
            variable=self.status_value,
            values=["ALL", "ISSUED", "PARTIALLY_PAID", "PAID", "OVERDUE", "CANCELLED"],
            width=175,
            command=lambda _value: self.refresh(),
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        ).pack(side="left", pady=12)

        ctk.CTkButton(
            row, text="↻ Refresh", width=110, command=self.refresh,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right", padx=18, pady=12)

    def _build_bill_container(self):
        self.bill_container = ctk.CTkScrollableFrame(self, corner_radius=15,
                                  fg_color=COLORS["surface_alt"],
                                  border_width=1,
                                  border_color=COLORS["border_soft"],
                              )
        self.bill_container.pack(
            fill="both", expand=True, padx=25, pady=(0, 20)
        )

    def go_back(self):
        if callable(self.back_callback):
            self.back_callback()
        else:
            _return_to_portal(self.parent_frame, self.resident)

    def refresh(self):
        for widget in self.bill_container.winfo_children():
            widget.destroy()

        try:
            counts = maintenance_counts(self.resident_id)
            bills = get_resident_maintenance_bills(
                self.resident_id,
                self.status_value.get(),
            )
        except Exception as error:
            messagebox.showerror("Maintenance Error", str(error))
            return

        self.balance_label.configure(text=_money(counts["TOTAL_BALANCE"]))
        self.paid_label.configure(text=_money(counts["TOTAL_PAID"]))
        self.overdue_label.configure(text=str(counts["OVERDUE"]))
        self.pending_label.configure(text=str(counts["PENDING_PAYMENTS"]))

        if not bills:
            ctk.CTkLabel(
                self.bill_container,
                text="🧾\n\nNo maintenance bills found for this filter.",
                font=FONTS["body"],
                justify="center",
                text_color=COLORS["text"],
            ).pack(pady=70)
            return

        for bill in bills:
            self._create_bill_card(bill)

    def _create_bill_card(self, bill):
        status = bill["status"]
        color = STATUS_COLORS.get(status, COLORS["text_muted"])
        card = ctk.CTkFrame(self.bill_container, corner_radius=15,
                   fg_color=COLORS["surface"],
               )
        card.pack(fill="x", padx=8, pady=8)

        accent = ctk.CTkFrame(card, width=7, fg_color=color, corner_radius=4)
        accent.pack(side="left", fill="y")
        accent.pack_propagate(False)

        info = ctk.CTkFrame(card, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        info.pack(side="left", fill="both", expand=True, padx=16, pady=13)

        top = ctk.CTkFrame(info, fg_color="transparent",
                  corner_radius=SIZES["corner"],
              )
        top.pack(fill="x")
        ctk.CTkLabel(
            top,
            text=f"{_format_month(bill['billing_month'])}  •  {bill['bill_number']}",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(side="left")
        ctk.CTkLabel(
            top,
            text=_friendly(status),
            text_color=color,
            font=FONTS["body_bold"],
        ).pack(side="right")

        ctk.CTkLabel(
            info,
            text=(
                f"Total: {_money(bill['total_amount'])}   •   "
                f"Paid: {_money(bill['paid_amount'])}   •   "
                f"Balance: {_money(bill['balance_amount'])}\n"
                f"Due date: {_clean(bill['due_date'])}"
            ),
            justify="left",
            anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(fill="x", pady=(7, 0))

        actions = ctk.CTkFrame(card, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        actions.pack(side="right", padx=14, pady=12)

        ctk.CTkButton(
            actions,
            text="View Details",
            width=120,
            command=lambda item=bill: self.show_details(item),
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(pady=4)

        if status in ("ISSUED", "PARTIALLY_PAID", "OVERDUE"):
            has_pending = any(
                payment["payment_status"] == "SUBMITTED"
                for payment in get_bill_payments(bill["id"])
            )
            ctk.CTkButton(
                actions,
                text="Under Review" if has_pending else "Submit Payment",
                width=120,
                fg_color=COLORS["text_muted"] if has_pending else COLORS["success"],
                hover_color=COLORS["text_muted"] if has_pending else COLORS["success"],
                state="disabled" if has_pending else "normal",
                command=lambda item=bill: self.open_payment_form(item),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(pady=4)

    def show_details(self, bill):
        window = ctk.CTkToplevel(self,
                     fg_color=COLORS["app_bg"],
                 )
        window.title(f"Maintenance Bill - {bill['bill_number']}")
        window.geometry("760x720")
        window.minsize(700, 600)
        window.transient(self.winfo_toplevel())
        window.grab_set()

        body = ctk.CTkScrollableFrame(window,
                   fg_color=COLORS["surface_alt"],
                   corner_radius=SIZES["corner"],
                   border_width=1,
                   border_color=COLORS["border_soft"],
               )
        body.pack(fill="both", expand=True, padx=18, pady=18)

        ctk.CTkLabel(
            body,
            text=f"🧾 {_format_month(bill['billing_month'])}",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=(5, 2))
        ctk.CTkLabel(
            body,
            text=f"{bill['bill_number']}  •  {_friendly(bill['status'])}",
            font=FONTS["body_bold"],
            text_color=STATUS_COLORS.get(bill["status"], COLORS["text_secondary"]),
        ).pack(pady=(0, 15))

        breakdown = ctk.CTkFrame(body, corner_radius=14,
                        fg_color=COLORS["surface"],
                    )
        breakdown.pack(fill="x", padx=8, pady=8)
        self._detail_row(breakdown, "Maintenance charge", bill["maintenance_amount"])
        self._detail_row(breakdown, "Water charge", bill["water_amount"])
        self._detail_row(breakdown, "Parking charge", bill["parking_amount"])
        self._detail_row(breakdown, "Late fee", bill["late_fee"])
        self._detail_row(breakdown, "Other charge", bill["other_amount"])
        self._detail_row(breakdown, "Total amount", bill["total_amount"], True)
        self._detail_row(breakdown, "Verified paid", bill["paid_amount"], True)
        self._detail_row(breakdown, "Outstanding balance", bill["balance_amount"], True)

        ctk.CTkLabel(
            body,
            text=f"Due date: {_clean(bill['due_date'])}\nNotes: {_clean(bill['notes'])}",
            justify="left",
            anchor="w",
            wraplength=650,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(fill="x", padx=16, pady=10)

        self._payment_history(body, bill["id"])
        self._bill_timeline(body, bill["id"])

        ctk.CTkButton(body, text="Close", command=window.destroy,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(pady=15)

    @staticmethod
    def _detail_row(parent, label, value, bold=False):
        row = ctk.CTkFrame(parent, fg_color="transparent",
                  corner_radius=SIZES["corner"],
              )
        row.pack(fill="x", padx=16, pady=5)
        font = ("Segoe UI", 13, "bold" if bold else "normal")
        ctk.CTkLabel(row, text=label, font=font,
            text_color=COLORS["text"],
        ).pack(side="left")
        ctk.CTkLabel(row, text=_money(value), font=font,
            text_color=COLORS["text"],
        ).pack(side="right")

    def _payment_history(self, parent, bill_id):
        ctk.CTkLabel(
            parent, text="Payment History", font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=10, pady=(18, 5))
        payments = get_bill_payments(bill_id)
        if not payments:
            ctk.CTkLabel(parent, text="No payments submitted yet.",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w", padx=16, pady=8
            )
            return

        for payment in payments:
            status = payment["payment_status"]
            card = ctk.CTkFrame(parent, corner_radius=10,
                       fg_color=COLORS["surface"],
                   )
            card.pack(fill="x", padx=8, pady=5)
            text = (
                f"{_money(payment['amount'])} via {_friendly(payment['payment_method'])}\n"
                f"Reference: {_clean(payment['transaction_reference'])}  •  "
                f"Submitted: {_format_time(payment['submitted_time'])}\n"
                f"Status: {_friendly(status)}"
            )
            if payment.get("rejection_reason"):
                text += f"\nReason: {payment['rejection_reason']}"
            ctk.CTkLabel(
                card,
                text=text,
                justify="left",
                anchor="w",
                text_color=PAYMENT_COLORS.get(status),
                font=FONTS["body"],
            ).pack(fill="x", padx=12, pady=10)

    def _bill_timeline(self, parent, bill_id):
        ctk.CTkLabel(
            parent, text="Bill Timeline", font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=10, pady=(18, 5))
        for entry in get_maintenance_bill_history(bill_id):
            ctk.CTkLabel(
                parent,
                text=(
                    f"• {_friendly(entry['action_type'])} — "
                    f"{_format_time(entry['event_time'])}\n"
                    f"  {_clean(entry['action_details'])}"
                ),
                justify="left",
                anchor="w",
                wraplength=650,
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(fill="x", padx=16, pady=4)

    def open_payment_form(self, bill):
        window = ctk.CTkToplevel(self,
                     fg_color=COLORS["app_bg"],
                 )
        window.title("Submit Maintenance Payment")
        window.geometry("620x650")
        window.resizable(False, False)
        window.transient(self.winfo_toplevel())
        window.grab_set()

        ctk.CTkLabel(
            window, text="💳 Submit Payment", font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=(22, 5))
        ctk.CTkLabel(
            window,
            text=(
                f"{bill['bill_number']}  •  {_format_month(bill['billing_month'])}\n"
                f"Outstanding balance: {_money(bill['balance_amount'])}"
            ),
            justify="center",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(pady=(0, 15))

        form = ctk.CTkFrame(window, corner_radius=14,
                   fg_color=COLORS["surface"],
               )
        form.pack(fill="both", expand=True, padx=28, pady=(0, 15))

        amount = self._form_entry(
            form, "Payment Amount *", str(float(bill["balance_amount"]))
        )
        ctk.CTkLabel(
            form, text="Payment Method *", font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=22, pady=(8, 4))
        method = ctk.StringVar(value="UPI")
        ctk.CTkOptionMenu(
            form, variable=method, values=list(PAYMENT_METHODS), width=500,
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        ).pack(padx=22, pady=(0, 8))

        reference = self._form_entry(form, "Transaction / Cheque Reference")
        notes = self._form_entry(form, "Notes")

        proof_value = ctk.StringVar(value="")
        ctk.CTkLabel(
            form, text="Payment Proof", font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=22, pady=(8, 4))
        proof_row = ctk.CTkFrame(form, fg_color="transparent",
                        corner_radius=SIZES["corner"],
                    )
        proof_row.pack(fill="x", padx=22)
        proof_entry = ctk.CTkEntry(
            proof_row, textvariable=proof_value, state="readonly",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            placeholder_text_color=COLORS["text_muted"],
        )
        proof_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        def browse():
            path = filedialog.askopenfilename(
                parent=window,
                title="Select Payment Proof",
                filetypes=[
                    ("Image or PDF", "*.jpg *.jpeg *.png *.pdf"),
                    ("All files", "*.*"),
                ],
            )
            if path:
                proof_value.set(path)

        ctk.CTkButton(proof_row, text="Browse", width=90, command=browse,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(
            side="right"
        )

        warning = ctk.CTkLabel(
            form,
            text="The Manager must verify this payment before your balance changes.",
            text_color=COLORS["warning"],
            font=FONTS["body"],
        )
        warning.pack(pady=(13, 4))

        submit_button = ctk.CTkButton(
            form,
            text="Submit Payment for Verification",
            height=SIZES["button_height"],
            fg_color=COLORS["success"],
            hover_color=COLORS["success"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        )
        submit_button.pack(fill="x", padx=22, pady=(8, 16))

        def submit():
            submit_button.configure(state="disabled", text="Submitting...")
            copied_proof = ""
            try:
                proof_source = proof_value.get().strip()
                if proof_source:
                    copied_proof = self._copy_payment_proof(
                        proof_source, bill["id"]
                    )

                payment_id = submit_maintenance_payment(
                    bill_id=bill["id"],
                    resident_id=self.resident_id,
                    amount=amount.get().strip(),
                    payment_method=method.get(),
                    transaction_reference=reference.get().strip(),
                    proof_path=copied_proof,
                    resident_notes=notes.get().strip(),
                    resident_name=self.resident_name,
                )

                safe_log_resident_activity(
                    self.resident_id,
                    "MAINTENANCE_PAYMENT_SUBMITTED",
                    (
                        f"Submitted {_money(amount.get())} for "
                        f"bill {bill['bill_number']}."
                    ),
                    "MAINTENANCE_PAYMENT",
                    payment_id,
                    "SUCCESS",
                )
                messagebox.showinfo(
                    "Payment Submitted",
                    "Your payment was submitted successfully and is awaiting Manager verification.",
                    parent=window,
                )
                window.destroy()
                self.refresh()
            except Exception as error:
                if copied_proof and os.path.exists(copied_proof):
                    try:
                        os.remove(copied_proof)
                    except OSError:
                        pass
                messagebox.showerror("Payment Failed", str(error), parent=window)
                submit_button.configure(
                    state="normal", text="Submit Payment for Verification"
                )

        submit_button.configure(command=submit)

    @staticmethod
    def _form_entry(parent, label, default=""):
        ctk.CTkLabel(
            parent, text=label, font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=22, pady=(10, 4))
        entry = ctk.CTkEntry(parent, height=38,
                    fg_color=COLORS["surface_alt"],
                    text_color=COLORS["text"],
                    border_color=COLORS["border"],
                    font=FONTS["body"],
                    placeholder_text_color=COLORS["text_muted"],
                )
        entry.pack(fill="x", padx=22, pady=(0, 4))
        if default:
            entry.insert(0, default)
        return entry

    def _copy_payment_proof(self, source, bill_id):
        source_path = Path(source)
        if not source_path.is_file():
            raise ValueError("The selected payment proof file was not found.")
        if source_path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".pdf"):
            raise ValueError("Payment proof must be a JPG, PNG, or PDF file.")
        PAYMENT_PROOF_DIR.mkdir(parents=True, exist_ok=True)
        filename = (
            f"resident_{self.resident_id}_bill_{int(bill_id)}_"
            f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
            f"{source_path.suffix.lower()}"
        )
        destination = PAYMENT_PROOF_DIR / filename
        shutil.copy2(source_path, destination)
        return os.path.relpath(destination, PROJECT_ROOT)


def show_resident_maintenance(main_frame, resident, back_callback=None):
    """Open the maintenance page for the authenticated resident."""
    for widget in main_frame.winfo_children():
        widget.destroy()

    return ResidentMaintenancePage(
        main_frame,
        resident,
        back_callback=back_callback,
    )


# Compatibility alias for older navigation code.
show_my_maintenance = show_resident_maintenance
