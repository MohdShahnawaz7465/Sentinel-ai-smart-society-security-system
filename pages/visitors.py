import os
import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES, initialize_theme, configure_root, page_header
from tkinter import messagebox

import subprocess
import sys

from database.create_database import get_connection
from database.visit_request_scope import create_visit_request_on
from database.society_session import begin_account_scope, get_current_society
from database.guest_pass_scope import latest_pass_on, consumed_pass_on
from database.resident_activity_db import log_guest_activity
from database.visitor_db import (
    add_visitor,
    get_visitor_by_id,
    find_duplicate_visitor,
    update_visitor_face_folder,
    update_visitor_status,
)
from database.face_registry_db import save_face_registry
from database.resident_notification_db import create_resident_notification
from gate_pass.gate_pass_window import show_gate_pass
from gate_pass.generate_qr import generate_gate_pass
from gate_pass.scan_qr import scan_qr
from pages.visitor_approvals import show_visitor_approvals
from ui.visitor_verify_popup import VisitorVerifyPopup

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CAPTURE_SCRIPT = os.path.join(BASE_DIR, "capture_faces.py")

TRAIN_SCRIPT = os.path.join(BASE_DIR, "train_model.py")


def _get_active_resident(flat_number):

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return None
        cursor.execute("""SELECT r.id,r.name,r.flat_number FROM residents r
            JOIN sentinel_society_records own ON own.table_name='residents'
              AND own.record_key=CAST(r.id AS TEXT) AND own.society_id=?
            WHERE LOWER(TRIM(r.flat_number))=LOWER(TRIM(?)) AND LOWER(r.status)='active'
            ORDER BY r.id LIMIT 1""", (society_id, flat_number))

        return cursor.fetchone()

    finally:
        conn.close()


def _create_visit_request(visitor_id, flat_number, purpose):

    conn = get_connection()
    try:
        request_id, resident_id, created = create_visit_request_on(conn, visitor_id, flat_number, purpose)
        conn.commit()
        return request_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------- DATABASE ---------------- #


def save_visitor_to_db(
    name,
    phone,
    company,
    visiting_flat,
    visitor_type,
    email=None,
    image_path=None,
    purpose="",
    vehicle_number="",
    id_proof="",
    status="Pending",
):

    if name.strip() == "":
        print("Please enter visitor name!")
        return False

    duplicate = find_duplicate_visitor(phone=phone, id_proof=id_proof)

    if duplicate:
        print("Visitor already exists:", duplicate[0], duplicate[1])
        return False

    visitor_id = add_visitor(
        name=name,
        phone=phone,
        company=company,
        visitor_type=visitor_type,
        image_path=image_path or "",
        purpose=purpose,
        visiting_flat=visiting_flat,
        vehicle_number=vehicle_number,
        id_proof=id_proof,
        face_folder="",
        status=status,
        email=email or "",
    )

    print("Visitor Registered Successfully!")

    # Resident Activity is created only after add_visitor() returns the
    # committed visitor ID. Permanent service visitors are not part of the
    # resident's personal guest-pass history.
    if visitor_id and str(visitor_type or "").strip().lower() == "guest":
        try:
            resident = _get_active_resident(visiting_flat)

            if resident:
                guest_purpose = (
                    str(purpose or "").strip()
                    or str(company or "").strip()
                    or "Not specified"
                )

                log_guest_activity(
                    resident_id=resident[0],
                    action_type="PASS_CREATED",
                    guest_id=visitor_id,
                    details=(
                        f"Guest pass request created for {name.strip()} "
                        f"to visit Flat {resident[2]}; purpose: "
                        f"{guest_purpose}."
                    ),
                )

        except Exception as error:
            # Activity history must not roll back a successfully committed
            # guest registration.
            print("Guest pass activity error:", error)

    return visitor_id


# ---------------- PAGE ---------------- #


def show_visitors_page(main_frame, clear_main_frame, refresh_dashboard):

    clear_main_frame()

    main_frame.configure(fg_color=COLORS["app_bg"])
    page_header(
        main_frame,
        "Visitor Management",
        "Register visitors, monitor resident approvals, and verify guest QR passes.",
        icon="👤",
    )
    form = ctk.CTkScrollableFrame(
        main_frame,
        fg_color=COLORS["surface"],
        corner_radius=SIZES["card_corner"],
        border_width=1,
        border_color=COLORS["border_soft"],
    )
    form.pack(fill="both", expand=True, padx=24, pady=(0, 12))
    form.grid_columnconfigure((0, 1), weight=1, uniform="visitor_fields")

    def make_field(label, placeholder, row, column):
        field = ctk.CTkFrame(form, fg_color="transparent")
        field.grid(row=row, column=column, sticky="ew", padx=12, pady=8)
        ctk.CTkLabel(
            field,
            text=label,
            font=FONTS["body_bold"],
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).pack(fill="x", pady=(0, 4))
        entry = ctk.CTkEntry(
            field,
            placeholder_text=placeholder,
            height=SIZES["button_height"],
            fg_color=COLORS["surface_alt"],
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            placeholder_text_color=COLORS["text_muted"],
            font=FONTS["body"],
        )
        entry.pack(fill="x")
        return entry

    name_entry = make_field("Visitor Name *", "Visitor Name", 0, 0)
    phone_entry = make_field("Phone Number", "Phone Number", 0, 1)
    company_entry = make_field("Company", "Company", 1, 0)
    purpose_entry = make_field("Purpose of Visit", "Purpose of Visit", 1, 1)
    email_entry = make_field("Email Address (Optional)", "Email Address", 2, 0)
    flat_entry = make_field("Visiting Flat *", "Flat Number", 2, 1)
    vehicle_entry = make_field("Vehicle Number (Optional)", "Vehicle Number", 3, 0)
    id_proof_entry = make_field("ID Proof Number (Optional)", "ID Proof Number", 3, 1)

    type_field = ctk.CTkFrame(form, fg_color="transparent")
    type_field.grid(row=4, column=0, columnspan=2, sticky="ew", padx=12, pady=8)
    ctk.CTkLabel(
        type_field,
        text="Visitor Type",
        font=FONTS["body_bold"],
        text_color=COLORS["text_secondary"],
    ).pack(anchor="w", pady=(0, 4))
    visitor_type_menu = ctk.CTkOptionMenu(
        type_field,
        values=["Guest", "Delivery", "Service", "Cab", "Maintenance", "Other"],
        height=SIZES["button_height"],
        font=FONTS["body"],
        fg_color=COLORS["primary"],
        button_color=COLORS["primary_hover"],
        button_hover_color=COLORS["primary"],
    )
    visitor_type_menu.set("Delivery")
    visitor_type_menu.pack(fill="x")

    status_label = ctk.CTkLabel(
        form,
        text="",
        font=FONTS["body_bold"],
        text_color=COLORS["text_secondary"],
        wraplength=600,
    )
    status_label.grid(row=5, column=0, columnspan=2, sticky="ew", padx=12, pady=8)
    actions = ctk.CTkFrame(form, fg_color="transparent")
    actions.grid(row=6, column=0, columnspan=2, sticky="ew", padx=12, pady=(4, 18))
    actions.grid_columnconfigure((0, 1), weight=1)

    # ---------------- REGISTER ---------------- #

    def on_register_click():

        visitor_name = name_entry.get().strip()
        visitor_phone = phone_entry.get().strip()
        company = company_entry.get().strip()
        purpose = purpose_entry.get().strip()
        email = email_entry.get().strip()
        flat_number = flat_entry.get().strip()
        vehicle_number = vehicle_entry.get().strip()
        id_proof = id_proof_entry.get().strip()
        visitor_type = visitor_type_menu.get()

        permanent_face_types = ["Delivery", "Service", "Cab", "Maintenance"]

        if not visitor_name:
            messagebox.showerror("Validation", "Visitor Name is required.")
            name_entry.focus()
            return

        if visitor_phone and (not visitor_phone.isdigit() or len(visitor_phone) != 10):
            messagebox.showerror(
                "Validation", "Phone Number must contain exactly 10 digits."
            )
            phone_entry.focus()
            return

        if email and ("@" not in email or "." not in email.rsplit("@", 1)[-1]):
            messagebox.showerror("Validation", "Please enter a valid email address.")
            email_entry.focus()
            return

        if not flat_number:
            messagebox.showerror("Validation", "Visiting Flat Number is required.")
            flat_entry.focus()
            return

        resident = _get_active_resident(flat_number)

        if resident is None:
            messagebox.showerror(
                "Invalid Flat", f"No active resident was found for Flat {flat_number}."
            )
            flat_entry.focus()
            return

        if visitor_type in permanent_face_types and not os.path.isfile(CAPTURE_SCRIPT):
            messagebox.showerror(
                "Missing File",
                f"Face capture script was not found:\n\n{CAPTURE_SCRIPT}",
            )
            return

        if visitor_type in permanent_face_types and not os.path.isfile(TRAIN_SCRIPT):
            messagebox.showerror(
                "Missing File", f"Training script was not found:\n\n{TRAIN_SCRIPT}"
            )
            return

        try:
            visitor_id = save_visitor_to_db(
                visitor_name,
                visitor_phone,
                company,
                flat_number,
                visitor_type,
                email=email,
                purpose=purpose,
                vehicle_number=vehicle_number,
                id_proof=id_proof,
                status="Pending",
            )

        except Exception as error:
            status_label.configure(
                text="❌ Visitor registration failed", text_color=COLORS["danger"]
            )

            messagebox.showerror("Registration Error", str(error))
            return

        if not visitor_id:
            status_label.configure(
                text="❌ Visitor already exists or details are invalid",
                text_color=COLORS["danger"],
            )
            return

        # Permanent service visitors require a reusable face identity.
        if visitor_type in permanent_face_types:

            status_label.configure(
                text=f"📷 Capturing face for {visitor_name}...",
                text_color=COLORS["warning"],
            )
            main_frame.update_idletasks()

            result = subprocess.run(
                [
                    sys.executable,
                    CAPTURE_SCRIPT,
                    "Visitor",
                    str(visitor_id),
                    visitor_name,
                ],
                cwd=BASE_DIR,
            )

            if result.returncode != 0:
                update_visitor_status(visitor_id, "Pending")
                status_label.configure(
                    text="❌ Face capture was not completed",
                    text_color=COLORS["danger"],
                )
                return

            print("Visitor Face Capture Successful")

            # Save permanent visitor face identity
            dataset_path = os.path.join("dataset", f"Visitor_{visitor_id}")

            try:
                save_face_registry(
                    person_name=visitor_name,
                    person_type="Visitor",
                    person_id=visitor_id,
                    dataset_path=dataset_path,
                )

                print("Visitor Face Registry Saved")

                face_folder_updated = update_visitor_face_folder(
                    visitor_id, dataset_path
                )

                if not face_folder_updated:
                    raise RuntimeError("Visitor face-folder record was not updated.")

                # -------------------------------------------------
                # TRAIN FACE MODEL
                # -------------------------------------------------

                status_label.configure(
                    text="🧠 Training face recognition model...",
                    text_color=COLORS["warning"],
                )

                main_frame.update_idletasks()

                train_result = subprocess.run(
                    [sys.executable, TRAIN_SCRIPT], cwd=BASE_DIR
                )

                if train_result.returncode != 0:

                    update_visitor_status(visitor_id, "Pending")

                    status_label.configure(
                        text="❌ Face model training failed",
                        text_color=COLORS["danger"],
                    )

                    return

                print("Visitor Face Model Training Successful")

                update_visitor_status(visitor_id, "Registered")

            except Exception as e:

                update_visitor_status(visitor_id, "Pending")

                print("Face Registry Error:", e)

                status_label.configure(
                    text="❌ Unable to register visitor face",
                    text_color=COLORS["danger"],
                )

                return

        else:
            # One-time guests are verified using an approved QR pass.
            update_visitor_status(visitor_id, "Registered")

        try:
            request_id = _create_visit_request(visitor_id, flat_number, purpose)

        except Exception as error:
            status_label.configure(
                text="❌ Unable to create resident approval request",
                text_color=COLORS["danger"],
            )

            messagebox.showerror("Approval Request Error", str(error))
            return

        try:
            create_resident_notification(
                resident_id=resident[0],
                notification_type="GUEST_REQUEST",
                title="New Visitor Request",
                message=(
                    f"{visitor_name} ({visitor_type}) is requesting "
                    f"permission to visit Flat {flat_number}."
                ),
                reference_type="VISITOR_REQUEST",
                reference_id=request_id,
            )

        except Exception as notification_error:
            print("Visitor request notification error:", notification_error)

        status_label.configure(
            text=f"⏳ Approval pending from Flat {flat_number}",
            text_color=COLORS["warning"],
        )

        name_entry.delete(0, "end")
        phone_entry.delete(0, "end")
        company_entry.delete(0, "end")
        purpose_entry.delete(0, "end")
        email_entry.delete(0, "end")
        flat_entry.delete(0, "end")
        vehicle_entry.delete(0, "end")
        id_proof_entry.delete(0, "end")

        refresh_dashboard()

    # ---------------- GUEST QR ENTRY ---------------- #

    def guest_qr_verified(visitor):

        visitor_id = visitor[0]
        visitor_name = visitor[1]
        flat_number = visitor[7]

        conn = get_connection()
        try:
            if begin_account_scope(conn) is None:
                guest_pass = None
            else:
                guest_pass = consumed_pass_on(conn, visitor_id)
            if guest_pass is None:
                status_label.configure(text="❌ Guest entry has not been finalized", text_color=COLORS["danger"])
                return
            guest_pass_id = guest_pass[0]
            flat_number = guest_pass[5]
        except Exception as error:
            status_label.configure(text=f"❌ Guest entry confirmation failed: {error}", text_color=COLORS["danger"])
            return
        finally:
            conn.close()

        try:
            resident = _get_active_resident(flat_number)

            if resident:
                log_guest_activity(
                    resident_id=resident[0],
                    action_type="ENTRY",
                    guest_id=visitor_id,
                    details=(
                        f"Guest {visitor_name} entered the society "
                        f"using Guest Pass #{guest_pass_id} for "
                        f"Flat {resident[2]}."
                    ),
                )

                create_resident_notification(
                    resident_id=resident[0],
                    notification_type="GUEST_ENTRY",
                    title="Guest Entered",
                    message=(
                        f"{visitor_name} has entered the society "
                        "using your approved Guest Pass."
                    ),
                    reference_type="GUEST_PASS",
                    reference_id=guest_pass_id,
                )

        except Exception as error:
            print("Guest entry notification error:", error)

        status_label.configure(
            text=f"✅ {visitor_name} entered successfully", text_color=COLORS["success"]
        )

        refresh_dashboard()

    # ---------------- QR SCAN ---------------- #

    def open_qr_scanner():

        visitor_id = scan_qr()

        if visitor_id is None:
            return

        try:
            visitor_id = int(visitor_id)
        except (TypeError, ValueError):
            status_label.configure(
                text="❌ QR code does not contain a valid visitor ID",
                text_color=COLORS["danger"],
            )
            return

        visitor = get_visitor_by_id(visitor_id)

        if visitor is None:
            status_label.configure(
                text="❌ Visitor Not Found", text_color=COLORS["danger"]
            )
            return

        # Check Guest Pass BEFORE opening verification popup
        registration_status = str(visitor[11] or "Pending").lower()
        approval_status = str(visitor[12] or "PENDING").upper()

        if registration_status != "registered":
            status_label.configure(
                text="❌ Visitor registration is incomplete",
                text_color=COLORS["danger"],
            )
            return

        if approval_status != "APPROVED":
            status_label.configure(
                text=f"❌ Resident approval is {approval_status}",
                text_color=COLORS["danger"],
            )
            return

        conn = get_connection()
        try:
            guest_pass = latest_pass_on(conn, visitor_id) if begin_account_scope(conn) is not None else None
        finally:
            conn.close()

        if guest_pass is None:
            status_label.configure(
                text="❌ Guest Pass not found", text_color=COLORS["danger"]
            )
            return

        pass_status = str(guest_pass[1] or "").upper()

        if guest_pass[6]:
            status_label.configure(
                text="❌ Guest Pass has expired", text_color=COLORS["danger"]
            )
            return

        if pass_status == "REVOKED":
            status_label.configure(
                text="❌ Guest Pass has been revoked", text_color=COLORS["danger"]
            )
            return

        if pass_status == "USED":
            status_label.configure(
                text="❌ Guest Pass has already been used", text_color=COLORS["danger"]
            )
            return

        if pass_status != "ACTIVE":
            status_label.configure(
                text=f"❌ Guest Pass is not active ({pass_status})",
                text_color=COLORS["danger"],
            )
            return

        # Only ACTIVE Guest Pass reaches this popup
        VisitorVerifyPopup(
            parent=main_frame,
            visitor=visitor,
            allow_callback=guest_qr_verified,
        )

    # ---------------- BUTTONS ---------------- #

    register_btn = ctk.CTkButton(
        actions,
        text="Register Visitor",
        command=on_register_click,
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
        height=SIZES["button_height"],
    )
    register_btn.grid(row=0, column=0, sticky="ew", padx=6, pady=6)

    view_btn = ctk.CTkButton(
        actions,
        text="View Visitors",
        command=lambda: subprocess.Popen(
            [sys.executable, "-m", "pages.view_visitors"], cwd=BASE_DIR
        ),
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
        height=SIZES["button_height"],
    )
    view_btn.grid(row=0, column=1, sticky="ew", padx=6, pady=6)

    approval_btn = ctk.CTkButton(
        actions,
        text="🚪 Visitor Request Monitor",
        width=220,
        height=SIZES["button_height"],
        command=lambda: show_visitor_approvals(main_frame),
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    )
    approval_btn.grid(row=1, column=0, sticky="ew", padx=6, pady=6)

    scan_btn = ctk.CTkButton(
        actions,
        text="📷 Scan QR",
        width=220,
        height=SIZES["button_height"],
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        command=open_qr_scanner,
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    )
    scan_btn.grid(row=1, column=1, sticky="ew", padx=6, pady=6)
