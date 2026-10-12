import sqlite3
import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from tkinter import messagebox, simpledialog
from database.create_database import get_connection
from database.profile_update_scope import REQUEST_CONDITION, request_scope, review_profile_request
from database.resident_activity_db import log_profile_activity
from database.resident_notification_db import create_notification
from database.society_admin_account_db import (
    safe_log_current_admin_activity,
)

def show_resident_update_requests(main_frame):

    # -------------------------------------------------
    # CLEAR CURRENT PAGE
    # -------------------------------------------------
    for widget in main_frame.winfo_children():
        widget.destroy()

    # -------------------------------------------------
    # TITLE
    # -------------------------------------------------
    ctk.CTkLabel(
        main_frame,
        text="📋 Resident Profile Update Requests",
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    ).pack(pady=(25, 5))

    ctk.CTkLabel(
        main_frame,
        text="Review and manage profile changes requested by residents",
        font=FONTS["body"],
        text_color=COLORS["text_secondary"],
    ).pack(pady=(0, 18))

    # -------------------------------------------------
    # LOAD REQUESTS
    # -------------------------------------------------
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id=request_scope(conn)
        if society_id is None:
            raise PermissionError('Select and unlock a society first.')
        cursor.execute(
            f"""
            SELECT
                ur.id,
                ur.resident_id,
                r.name,
                r.block,
                r.flat_number,
                r.phone,
                ur.phone,
                r.email,
                ur.email,
                r.vehicle_number,
                ur.vehicle_number,
                r.emergency_contact,
                ur.emergency_contact,
                ur.reason,
                ur.request_status,
                ur.created_time,
                ur.reviewed_time,
                ur.reviewed_by
            FROM resident_update_requests ur
            JOIN residents r
                ON ur.resident_id = r.id
            WHERE {REQUEST_CONDITION}
            ORDER BY
                CASE
                    WHEN ur.request_status = 'PENDING' THEN 0
                    WHEN ur.request_status = 'APPROVED' THEN 1
                    WHEN ur.request_status = 'REJECTED' THEN 2
                    ELSE 3
                END,
                ur.created_time DESC
            """, (society_id,society_id)
        )
        requests = cursor.fetchall()

    except (sqlite3.Error,PermissionError) as e:
        requests = []
        messagebox.showerror(
            "Database Error",
            f"Could not load profile update requests.\n\n{e}"
        )

    finally:
        conn.close()

    # -------------------------------------------------
    # SUMMARY COUNTERS
    # -------------------------------------------------
    total_count = len(requests)
    pending_count = sum(1 for row in requests if row[14] == "PENDING")
    approved_count = sum(1 for row in requests if row[14] == "APPROVED")
    rejected_count = sum(1 for row in requests if row[14] == "REJECTED")

    summary_frame = ctk.CTkFrame(
        main_frame,
        fg_color="transparent",
        corner_radius=SIZES["corner"],
    )
    summary_frame.pack(
        fill="x",
        padx=30,
        pady=(0, 15)
    )

    for column in range(4):
        summary_frame.grid_columnconfigure(column, weight=1)

    summary_items = [
        ("📋 All Requests", total_count),
        ("🟡 Pending", pending_count),
        ("🟢 Approved", approved_count),
        ("🔴 Rejected", rejected_count),
    ]

    for index, (label, value) in enumerate(summary_items):
        card = ctk.CTkFrame(
            summary_frame,
            corner_radius=12,
            fg_color=COLORS["surface"],
        )
        card.grid(
            row=0,
            column=index,
            padx=6,
            sticky="nsew"
        )

        ctk.CTkLabel(
            card,
            text=str(value),
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=(14, 2))

        ctk.CTkLabel(
            card,
            text=label,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(pady=(0, 14))

    # -------------------------------------------------
    # FILTER BAR
    # -------------------------------------------------
    filter_frame = ctk.CTkFrame(
        main_frame,
        fg_color="transparent",
        corner_radius=SIZES["corner"],
    )
    filter_frame.pack(
        fill="x",
        padx=35,
        pady=(0, 12)
    )

    ctk.CTkLabel(
        filter_frame,
        text="Filter:",
        font=FONTS["body_bold"],
        text_color=COLORS["text"],
    ).pack(side="left", padx=(0, 10))

    # -------------------------------------------------
    # SCROLLABLE CONTENT
    # -------------------------------------------------
    container = ctk.CTkScrollableFrame(
        main_frame,
        fg_color=COLORS["surface_alt"],
        corner_radius=SIZES["corner"],
        border_width=1,
        border_color=COLORS["border_soft"],
    )
    container.pack(
        fill="both",
        expand=True,
        padx=30,
        pady=(0, 25)
    )

    filter_buttons = {}

    # -------------------------------------------------
    # APPROVE
    # -------------------------------------------------
    def approve_request(
        req_id,
        res_id,
        phone_value,
        email_value,
        vehicle_value,
        emergency_value
    ):
        confirm = messagebox.askyesno(
            "Approve Request",
            "Approve this profile update request?"
        )

        if not confirm:
            return

        conn = get_connection()
        cursor = conn.cursor()

        try:
            if not review_profile_request(conn,req_id,res_id,True):
                conn.rollback()
                messagebox.showwarning('Request Unavailable','This request is unavailable in this society or no longer pending.')
                return

            conn.commit()

            log_profile_activity(
                resident_id=res_id,
                action_type="PROFILE_UPDATE_APPROVED",
                request_id=req_id,
                details=(
                    f"Profile update request #{req_id} was approved "
                    "by the society admin."
                )
            )

            safe_log_current_admin_activity(
                action_type="RESIDENT_UPDATE_APPROVED",
                action_details=(
                    f"Approved resident profile update request #{req_id}."
                ),
                target_type="RESIDENT_UPDATE_REQUEST",
                target_id=req_id,
            )

            # ---------------------------------------------
            # NOTIFY RESIDENT
            # ---------------------------------------------
            try:
                create_notification(
                    resident_id=res_id,
                    notification_type="PROFILE_UPDATE",
                    title="Profile Update Approved",
                    message=(
                        "Your profile update request has been "
                        "approved by the society admin."
                    ),
                    reference_id=req_id
                )
            except Exception as e:
                print(
                    "Profile approval notification error:",
                    e
                )

            messagebox.showinfo(
                "Request Approved",
                "Resident profile updated successfully."
            )

            show_resident_update_requests(main_frame)

        except Exception as e:
            conn.rollback()
            messagebox.showerror(
                "Approval Failed",
                f"Could not approve the request.\n\n{e}"
            )

        finally:
            conn.close()

    # -------------------------------------------------
    # REJECT
    # -------------------------------------------------
    def reject_request(
        req_id,
        res_id
    ):

        rejection_reason = simpledialog.askstring(
            "Rejection Reason",
            "Enter the reason for rejecting this profile update request:",
            parent=main_frame
        )

        if rejection_reason is None:
            return

        rejection_reason = rejection_reason.strip()

        if not rejection_reason:
            messagebox.showwarning(
                "Reason Required",
                "Please enter a rejection reason."
            )
            return

        confirm = messagebox.askyesno(
            "Reject Request",
            "Reject this profile update request?"
        )

        if not confirm:
            return

        conn = get_connection()
        cursor = conn.cursor()

        try:
            if not review_profile_request(conn,req_id,res_id,False,rejection_reason):
                conn.rollback()
                messagebox.showwarning('Request Unavailable','This request is unavailable in this society or no longer pending.')
                return

            conn.commit()

            log_profile_activity(
                resident_id=res_id,
                action_type="PROFILE_UPDATE_REJECTED",
                request_id=req_id,
                details=(
                    f"Profile update request #{req_id} was rejected "
                    f"by the society admin. Reason: {rejection_reason}"
                )
            )

            safe_log_current_admin_activity(
                action_type="RESIDENT_UPDATE_REJECTED",
                action_details=(
                    f"Rejected resident profile update request #{req_id}. "
                    f"Reason: {rejection_reason}"
                ),
                target_type="RESIDENT_UPDATE_REQUEST",
                target_id=req_id,
            )

            # ---------------------------------------------
            # NOTIFY RESIDENT
            # ---------------------------------------------
            try:
                create_notification(
                    resident_id=res_id,
                    notification_type="PROFILE_UPDATE",
                    title="Profile Update Rejected",
                    message=(
                        "Your profile update request has been "
                        "rejected by the society admin. "
                        f"Reason: {rejection_reason}"
                    ),
                    reference_id=req_id
                )
            except Exception as e:
                print(
                    "Profile rejection notification error:",
                    e
                )

            messagebox.showinfo(
                "Request Rejected",
                "The profile update request was rejected."
            )

            show_resident_update_requests(main_frame)

        except Exception as e:
            conn.rollback()
            messagebox.showerror(
                "Rejection Failed",
                f"Could not reject the request.\n\n{e}"
            )

        finally:
            conn.close()

    # -------------------------------------------------
    # DISPLAY ONE REQUEST CARD
    # -------------------------------------------------
    def display_request(request):

        (
            request_id,
            resident_id,
            resident_name,
            block,
            flat_number,
            old_phone,
            new_phone,
            old_email,
            new_email,
            old_vehicle,
            new_vehicle,
            old_emergency,
            new_emergency,
            reason,
            request_status,
            created_time,
            reviewed_time,
            reviewed_by
        ) = request

        card = ctk.CTkFrame(
            container,
            corner_radius=15,
            fg_color=COLORS["surface"],
        )
        card.pack(
            fill="x",
            padx=10,
            pady=10
        )

        # Header
        header = ctk.CTkFrame(
            card,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        header.pack(
            fill="x",
            padx=20,
            pady=(18, 5)
        )

        ctk.CTkLabel(
            header,
            text=resident_name,
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(side="left")

        if request_status == "PENDING":
            status_text = "🟡 PENDING"
            status_color = COLORS["warning"]
        elif request_status == "APPROVED":
            status_text = "🟢 APPROVED"
            status_color = COLORS["success"]
        elif request_status == "REJECTED":
            status_text = "🔴 REJECTED"
            status_color = COLORS["danger"]
        else:
            status_text = request_status or "-"
            status_color = COLORS["text_muted"]

        ctk.CTkLabel(
            header,
            text=status_text,
            text_color=status_color,
            font=FONTS["body_bold"]
        ).pack(side="right")

        ctk.CTkLabel(
            card,
            text=(
                f"Resident ID: RES-{resident_id:04d}"
                f"   •   Block {block or '-'}"
                f"   •   Flat {flat_number or '-'}"
                f"   •   Requested: {created_time or '-'}"
            ),
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=20,
            pady=(0, 12)
        )

        if request_status != "PENDING" and reviewed_time:
            ctk.CTkLabel(
                card,
                text=(
                    f"Reviewed: {reviewed_time}"
                    f"   •   By: {reviewed_by or 'ADMIN'}"
                ),
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w",
                padx=20,
                pady=(0, 12)
            )

        # Changes
        changes_frame = ctk.CTkFrame(
            card,
            corner_radius=10,
            fg_color=COLORS["surface"],
        )
        changes_frame.pack(
            fill="x",
            padx=20,
            pady=5
        )

        changes = [
            ("Phone", old_phone, new_phone),
            ("Email", old_email, new_email),
            ("Vehicle Number", old_vehicle, new_vehicle),
            ("Emergency Contact", old_emergency, new_emergency),
        ]

        changed_something = False

        for field_name, old_value, new_value in changes:

            old_value = old_value or ""
            new_value = new_value or ""

            if old_value == new_value:
                continue

            changed_something = True

            row = ctk.CTkFrame(
                changes_frame,
                fg_color="transparent",
                corner_radius=SIZES["corner"],
            )
            row.pack(
                fill="x",
                padx=15,
                pady=6
            )

            ctk.CTkLabel(
                row,
                text=field_name,
                width=150,
                anchor="w",
                font=FONTS["body_bold"],
                text_color=COLORS["text"],
            ).pack(side="left")

            ctk.CTkLabel(
                row,
                text=old_value or "-",
                width=220,
                anchor="w",
                text_color=COLORS["danger"],
                font=FONTS["body"],
            ).pack(
                side="left",
                padx=10
            )

            ctk.CTkLabel(
                row,
                text="→",
                font=FONTS["card_title"],
                text_color=COLORS["text"],
            ).pack(
                side="left",
                padx=10
            )

            ctk.CTkLabel(
                row,
                text=new_value or "-",
                anchor="w",
                text_color=COLORS["success"],
                font=FONTS["body"],
            ).pack(
                side="left",
                padx=10
            )

        if not changed_something:
            ctk.CTkLabel(
                changes_frame,
                text="No profile field changes detected.",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w",
                padx=15,
                pady=10
            )

        # Reason
        ctk.CTkLabel(
            card,
            text=f"Reason: {reason or '-'}",
            wraplength=850,
            justify="left",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=20,
            pady=(10, 15)
        )

        # Actions only for pending requests
        if request_status == "PENDING":

            button_frame = ctk.CTkFrame(
                card,
                fg_color="transparent",
                corner_radius=SIZES["corner"],
            )
            button_frame.pack(
                anchor="e",
                padx=20,
                pady=(5, 18)
            )

            ctk.CTkButton(
                button_frame,
                text="✓ Approve",
                width=130,
                height=SIZES["button_height"],
                fg_color=COLORS["success"],
                hover_color=COLORS["success"],
                command=lambda: approve_request(
                    request_id,
                    resident_id,
                    new_phone,
                    new_email,
                    new_vehicle,
                    new_emergency
                ),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
            ).pack(
                side="left",
                padx=5
            )

            ctk.CTkButton(
                button_frame,
                text="✕ Reject",
                width=130,
                height=SIZES["button_height"],
                fg_color=COLORS["danger"],
                hover_color=COLORS["danger_hover"],
                command=lambda: reject_request(
                    request_id,
                    resident_id
                ),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
            ).pack(
                side="left",
                padx=5
            )

    # -------------------------------------------------
    # FILTER / REFRESH DISPLAY
    # -------------------------------------------------
    def show_filter(status="ALL"):

        for widget in container.winfo_children():
            widget.destroy()

        for key, button in filter_buttons.items():
            if key == status:
                button.configure(state="disabled")
            else:
                button.configure(state="normal")

        if status == "ALL":
            filtered_requests = requests
        else:
            filtered_requests = [
                row
                for row in requests
                if row[14] == status
            ]

        if not filtered_requests:

            messages = {
                "ALL": "No profile update requests found.",
                "PENDING": "No pending profile update requests.",
                "APPROVED": "No approved profile update requests.",
                "REJECTED": "No rejected profile update requests.",
            }

            ctk.CTkLabel(
                container,
                text=messages.get(
                    status,
                    "No profile update requests found."
                ),
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(pady=50)

            return

        for request in filtered_requests:
            display_request(request)

    # -------------------------------------------------
    # FILTER BUTTONS
    # -------------------------------------------------
    filter_options = [
        ("ALL", f"All ({total_count})"),
        ("PENDING", f"Pending ({pending_count})"),
        ("APPROVED", f"Approved ({approved_count})"),
        ("REJECTED", f"Rejected ({rejected_count})"),
    ]

    for status_value, button_text in filter_options:

        button = ctk.CTkButton(
            filter_frame,
            text=button_text,
            width=130,
            height=SIZES["button_height"],
            command=lambda value=status_value: show_filter(value),
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        )

        button.pack(
            side="left",
            padx=5
        )

        filter_buttons[status_value] = button

    # Pending is the most important admin work,
    # so show it first when pending requests exist.
    if pending_count > 0:
        show_filter("PENDING")
    else:
        show_filter("ALL")
