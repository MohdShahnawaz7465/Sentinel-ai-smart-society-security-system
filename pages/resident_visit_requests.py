"""Resident-owned visitor request approval page for Sentinel AI."""

import os

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from PIL import Image
from tkinter import messagebox, simpledialog

from database.create_database import get_connection
from database.society_session import begin_account_scope
from database.visit_request_scope import (
    resident_request_reviewer, verified_resident_on, request_belongs_on,
    pending_requests_on, active_guest_pass_on, save_guest_pass_on, restore_request_on,
)
from database.db_helper import approve_visitor, reject_visitor
from database.resident_activity_db import log_guest_activity
from database.resident_notification_db import (
    create_resident_notification
)
from gate_pass.generate_qr import generate_gate_pass
from gate_pass.gate_pass_window import show_gate_pass


BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)


# =========================================================
# BACK TO RESIDENT PORTAL
# =========================================================

def go_back_to_resident_portal(main_frame, resident):
    # Local import avoids a circular import.
    from pages.resident_portal import show_resident_portal

    show_resident_portal(
        main_frame,
        resident
    )


# =========================================================
# OWNER VERIFICATION
# =========================================================

def get_verified_resident(
    resident_id,
    expected_flat=None
):
    """Reload the active resident instead of trusting UI arguments."""

    conn = get_connection()
    try:
        if begin_account_scope(conn) is None:
            return None
        return verified_resident_on(conn, resident_id, expected_flat)
    finally:
        conn.close()


def request_belongs_to_resident(
    request_id,
    visitor_id,
    resident_id,
    require_pending=True
):
    """Return request details only when its flat belongs to the owner."""

    conn = get_connection()
    try:
        if begin_account_scope(conn) is None:
            return None
        return request_belongs_on(conn, request_id, visitor_id, resident_id, require_pending)
    finally:
        conn.close()


# =========================================================
# GUEST PASS HELPERS
# =========================================================

def get_active_guest_pass(visitor_id):


    conn = get_connection()
    try:
        if begin_account_scope(conn) is None:
            return None
        return active_guest_pass_on(conn, visitor_id)
    finally:
        conn.close()


def save_guest_pass(
    visitor_id,
    flat_number,
    request_id,
    qr_path
):
    """Create one 24-hour pass unless a usable active pass exists."""

    conn = get_connection()
    try:
        pass_id = save_guest_pass_on(conn, visitor_id, flat_number, request_id, qr_path)
        conn.commit()
        return pass_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def restore_request_to_pending(
    request_id,
    visitor_id
):
    """Compensating update used if Guest QR generation fails."""

    conn = get_connection()
    try:
        restore_request_on(conn, request_id, visitor_id)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _guest_pass_for_request(visitor_id, request_id):
    conn = get_connection()
    try:
        if begin_account_scope(conn) is None:
            return None
        return active_guest_pass_on(conn, visitor_id, request_id)
    finally:
        conn.close()


# =========================================================
# RESIDENT VISITOR REQUESTS
# =========================================================

def show_resident_visit_requests(
    main_frame,
    flat_number,
    resident_name,
    resident
):

    resident_id = resident[0]

    verified_resident = get_verified_resident(
        resident_id,
        flat_number
    )

    for widget in main_frame.winfo_children():
        widget.destroy()

    if verified_resident is None:
        messagebox.showerror(
            "Access Denied",
            (
                "Your active resident account could not be verified "
                "for this flat. Please sign in again."
            )
        )
        return

    verified_name = verified_resident[1]
    verified_flat = verified_resident[2]

    title = ctk.CTkLabel(
        main_frame,
        text="🚪 Visitor Approval Requests",
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    )
    title.pack(pady=(25, 5))

    subtitle = ctk.CTkLabel(
        main_frame,
        text=(
            f"Pending requests belonging only to Flat {verified_flat}"
        ),
        font=FONTS["body"],
        text_color=COLORS["text_secondary"],
    )
    subtitle.pack(pady=(0, 10))

    back_btn = ctk.CTkButton(
        main_frame,
        text="← Back to Resident Portal",
        width=220,
        height=SIZES["button_height"],
        command=lambda: go_back_to_resident_portal(
            main_frame,
            resident
        ),
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    )
    back_btn.pack(pady=(0, 15))

    summary_label = ctk.CTkLabel(
        main_frame,
        text="Pending Requests: 0",
        font=FONTS["card_title"],
        text_color=COLORS["warning"]
    )
    summary_label.pack(pady=(0, 5))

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
        pady=10
    )

    # Keep image references alive while request cards exist.
    request_images = []

    # -------------------------------------------------
    # LOAD REQUESTS
    # -------------------------------------------------

    def load_requests():

        current_owner = get_verified_resident(
            resident_id,
            verified_flat
        )

        if current_owner is None:
            messagebox.showerror(
                "Access Denied",
                "Resident ownership verification failed."
            )
            go_back_to_resident_portal(
                main_frame,
                resident
            )
            return

        for widget in container.winfo_children():
            widget.destroy()

        request_images.clear()

        conn = get_connection()
        cursor = conn.cursor()

        try:
            if begin_account_scope(conn) is None:
                requests = []
            else:
                requests = pending_requests_on(conn, resident_id)

        finally:
            conn.close()

        summary_label.configure(
            text=f"Pending Requests: {len(requests)}"
        )

        if not requests:
            ctk.CTkLabel(
                container,
                text="No pending visitor requests.",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(pady=40)
            return

        # -------------------------------------------------
        # APPROVE
        # -------------------------------------------------

        def approve_request(
            request_id,
            visitor_id,
            requested_flat,
            visitor_name,
            visitor_type
        ):

            owned_request = request_belongs_to_resident(
                request_id,
                visitor_id,
                resident_id,
                require_pending=True
            )

            if owned_request is None:
                messagebox.showwarning(
                    "Request Changed",
                    (
                        "This request is no longer pending or does not "
                        "belong to your flat."
                    )
                )
                load_requests()
                return

            requested_flat = owned_request[2]
            visitor_name = owned_request[5]
            visitor_type = owned_request[6]

            if str(owned_request[7] or "").lower() != "registered":
                messagebox.showerror(
                    "Registration Incomplete",
                    (
                        "This visitor has not completed the required "
                        "registration workflow."
                    )
                )
                return

            confirmed = messagebox.askyesno(
                "Approve Visitor",
                (
                    f"Approve {visitor_name} to visit "
                    f"Flat {requested_flat}?"
                )
            )

            if not confirmed:
                return

            try:
                with resident_request_reviewer(resident_id):
                    approved = approve_visitor(
                        visitor_id=visitor_id,
                        approved_by=verified_name,
                        request_id=request_id
                    )

                if not approved:
                    raise RuntimeError(
                        "Visitor approval was not saved."
                    )

                log_guest_activity(
                    resident_id=resident_id,
                    action_type="REQUEST_APPROVED",
                    guest_id=visitor_id,
                    details=(
                        f"Approved visitor request #{request_id} for "
                        f"{visitor_name} to visit Flat {requested_flat}."
                    )
                )

                qr_path = None
                pass_id = None

                if str(visitor_type).lower() == "guest":
                    active_pass = _guest_pass_for_request(visitor_id, request_id)

                    if active_pass:
                        pass_id = active_pass[0]
                        qr_path = active_pass[1]
                    else:
                        try:
                            qr_path = generate_gate_pass(
                                visitor_name,
                                visitor_id
                            )

                            if not qr_path:
                                raise RuntimeError(
                                    "QR generator did not return a file path."
                                )

                            with resident_request_reviewer(resident_id):
                                pass_id = save_guest_pass(
                                    visitor_id=visitor_id,
                                    flat_number=requested_flat,
                                    request_id=request_id,
                                    qr_path=qr_path
                                )

                        except Exception:
                            with resident_request_reviewer(resident_id):
                                restore_request_to_pending(
                                    request_id,
                                    visitor_id
                                )
                            raise

                try:
                    create_resident_notification(
                        resident_id=resident_id,
                        notification_type="GUEST_APPROVED",
                        title="Visitor Request Approved",
                        message=(
                            f"You approved {visitor_name} for "
                            f"Flat {requested_flat}."
                        ),
                        reference_type="VISITOR_REQUEST",
                        reference_id=request_id
                    )

                except Exception as notification_error:
                    print(
                        "Approval notification error:",
                        notification_error
                    )

                messagebox.showinfo(
                    "Visitor Approved",
                    (
                        f"Visitor request approved for "
                        f"Flat {requested_flat}.\n\n"
                        + (
                            "A one-time Guest QR Pass valid for "
                            "24 hours has been generated."
                            if qr_path
                            else
                            "Entry will be recorded when the visitor "
                            "is verified at the gate."
                        )
                    )
                )

                if qr_path:
                    try:
                        show_gate_pass(
                            visitor_name,
                            visitor_id,
                            qr_path
                        )

                    except Exception as display_error:
                        messagebox.showwarning(
                            "Pass Created",
                            (
                                "The Guest Pass was created, but its "
                                "preview could not be opened.\n\n"
                                f"Saved path: {qr_path}\n\n"
                                f"Error: {display_error}"
                            )
                        )

                load_requests()

            except Exception as error:
                messagebox.showerror(
                    "Approval Error",
                    str(error)
                )

        # -------------------------------------------------
        # REJECT
        # -------------------------------------------------

        def reject_request(
            request_id,
            visitor_id,
            visitor_name
        ):

            owned_request = request_belongs_to_resident(
                request_id,
                visitor_id,
                resident_id,
                require_pending=True
            )

            if owned_request is None:
                messagebox.showwarning(
                    "Request Changed",
                    (
                        "This request is no longer pending or does not "
                        "belong to your flat."
                    )
                )
                load_requests()
                return

            reason = simpledialog.askstring(
                "Reject Visitor",
                (
                    f"Enter the rejection reason for {visitor_name}:"
                ),
                parent=main_frame
            )

            if reason is None:
                return

            reason = reason.strip()

            if not reason:
                messagebox.showwarning(
                    "Reason Required",
                    "Please provide a reason for rejection."
                )
                return

            confirmed = messagebox.askyesno(
                "Confirm Rejection",
                f"Reject the request from {visitor_name}?"
            )

            if not confirmed:
                return

            try:
                with resident_request_reviewer(resident_id):
                    rejected = reject_visitor(
                        visitor_id=visitor_id,
                        approved_by=verified_name,
                        reason=reason,
                        request_id=request_id
                    )

                if not rejected:
                    raise RuntimeError(
                        "Visitor rejection was not saved."
                    )

                log_guest_activity(
                    resident_id=resident_id,
                    action_type="REQUEST_REJECTED",
                    guest_id=visitor_id,
                    details=(
                        f"Rejected visitor request #{request_id} from "
                        f"{visitor_name}. Reason: {reason}"
                    )
                )

                try:
                    create_resident_notification(
                        resident_id=resident_id,
                        notification_type="GUEST_REJECTED",
                        title="Visitor Request Rejected",
                        message=(
                            f"You rejected {visitor_name}. Reason: {reason}"
                        ),
                        reference_type="VISITOR_REQUEST",
                        reference_id=request_id
                    )

                except Exception as notification_error:
                    print(
                        "Rejection notification error:",
                        notification_error
                    )

                messagebox.showinfo(
                    "Visitor Rejected",
                    "Visitor entry request rejected."
                )

                load_requests()

            except Exception as error:
                messagebox.showerror(
                    "Rejection Error",
                    str(error)
                )

        # -------------------------------------------------
        # REQUEST CARDS
        # -------------------------------------------------

        for request in requests:

            (
                request_id,
                visitor_id,
                name,
                phone,
                company,
                visitor_type,
                requested_flat,
                request_time,
                approval_status,
                purpose,
                image_path,
                vehicle_number,
                id_proof,
                registration_status
            ) = request

            card = ctk.CTkFrame(
                container,
                fg_color=COLORS["surface"],
                corner_radius=SIZES["corner"],
            )
            card.pack(
                fill="x",
                padx=10,
                pady=8
            )

            photo_label = ctk.CTkLabel(
                card,
                text="📷\nNo Photo",
                width=90,
                height=90,
                font=FONTS["body"],
                text_color=COLORS["text"],
            )
            photo_label.pack(
                side="left",
                padx=(15, 5),
                pady=15
            )

            resolved_image_path = image_path or ""

            if (
                resolved_image_path
                and not os.path.isabs(resolved_image_path)
            ):
                resolved_image_path = os.path.join(
                    BASE_DIR,
                    resolved_image_path
                )

            if (
                resolved_image_path
                and os.path.isfile(resolved_image_path)
            ):
                try:
                    pil_image = Image.open(
                        resolved_image_path
                    )
                    pil_image.load()

                    card_image = ctk.CTkImage(
                        light_image=pil_image,
                        dark_image=pil_image,
                        size=(85, 85)
                    )

                    request_images.append(card_image)

                    photo_label.configure(
                        image=card_image,
                        text=""
                    )

                except Exception as error:
                    print(
                        "Visitor request photo error:",
                        error
                    )

            info = (
                f"{name}  |  {visitor_type}\n"
                f"Phone: {phone or '-'}\n"
                f"Company: {company or '-'}\n"
                f"Purpose: {purpose or '-'}\n"
                f"Vehicle: {vehicle_number or '-'}\n"
                f"ID Proof: {id_proof or '-'}\n"
                f"Flat: {requested_flat}\n"
                f"Requested: {request_time}\n"
                f"Registration: {registration_status}\n"
                f"Approval: {approval_status}"
            )

            ctk.CTkLabel(
                card,
                text=info,
                justify="left",
                anchor="w",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                side="left",
                fill="x",
                expand=True,
                padx=15,
                pady=15
            )

            ctk.CTkButton(
                card,
                text="Reject",
                width=100,
                fg_color=COLORS["danger"],
                hover_color=COLORS["danger_hover"],
                command=(
                    lambda rid=request_id,
                           vid=visitor_id,
                           vname=name:
                    reject_request(
                        rid,
                        vid,
                        vname
                    )
                ),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(
                side="right",
                padx=5,
                pady=15
            )

            ctk.CTkButton(
                card,
                text="Approve",
                width=100,
                command=(
                    lambda rid=request_id,
                           vid=visitor_id,
                           flat=requested_flat,
                           vname=name,
                           vtype=visitor_type:
                    approve_request(
                        rid,
                        vid,
                        flat,
                        vname,
                        vtype
                    )
                ),
                fg_color=COLORS["primary"],
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(
                side="right",
                padx=5,
                pady=15
            )

    load_requests()
