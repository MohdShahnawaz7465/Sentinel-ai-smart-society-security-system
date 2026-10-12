import os
import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from PIL import Image
from tkinter import messagebox
from database.create_database import get_connection
from database.society_session import begin_account_scope, get_current_society
from database.visit_request_scope import verified_resident_on
from database.guest_pass_scope import resident_passes_on, revoke_pass_on
from gate_pass.gate_pass_window import resolve_qr_path

import webbrowser
from urllib.parse import quote

import smtplib
from email.message import EmailMessage
from dotenv import load_dotenv


load_dotenv()


# =========================================================
# BACK TO RESIDENT PORTAL
# =========================================================
def go_back_to_resident_portal(main_frame, resident):
    # Local import avoids circular import:
    # resident_portal -> guest_pass_history -> resident_portal
    from pages.resident_portal import show_resident_portal

    show_resident_portal(
        main_frame,
        resident
    )


# =========================================================
# GUEST PASS HISTORY
# =========================================================
def show_guest_pass_history(main_frame, flat_number, resident):

    resident_id = resident[0]
    opened_society = get_current_society()
    conn = get_connection()
    try:
        if begin_account_scope(conn) is None:
            owner = None
        else:
            owner = verified_resident_on(conn, resident_id, flat_number)
    finally:
        conn.close()
    if owner is None:
        messagebox.showerror("Access Denied", "Sign in to an active resident account for this flat.")
        return
    flat_number = owner[2]

    def current_pass(pass_id):
        if get_current_society() != opened_society:
            return None
        conn = get_connection()
        try:
            if begin_account_scope(conn) is None:
                return None
            rows = resident_passes_on(conn, resident_id, flat_number, pass_id)
            return rows[0] if rows else None
        finally:
            conn.close()

    # Clear current page
    for widget in main_frame.winfo_children():
        widget.destroy()

    # -----------------------------------------------------
    # Title
    # -----------------------------------------------------
    title = ctk.CTkLabel(
        main_frame,
        text="📋 My Guest Passes",
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    )
    title.pack(pady=(25, 5))

    subtitle = ctk.CTkLabel(
        main_frame,
        text=f"Guest passes for Flat {flat_number}",
        font=FONTS["body"],
        text_color=COLORS["text_secondary"],
    )
    subtitle.pack(pady=(0, 10))

    # -----------------------------------------------------
    # Back Button
    # -----------------------------------------------------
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

    # -----------------------------------------------------
    # Scrollable Container
    # -----------------------------------------------------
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

    # -----------------------------------------------------
    # Load Guest Passes
    # -----------------------------------------------------
    conn = get_connection()
    try:
        passes = resident_passes_on(conn, resident_id, flat_number) if begin_account_scope(conn) is not None else []
    finally:
        conn.close()

    # -----------------------------------------------------
    # No Passes
    # -----------------------------------------------------
    if not passes:

        ctk.CTkLabel(
            container,
            text="No Guest Passes Found",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(pady=40)

        return

    # -----------------------------------------------------
    # Display Passes
    # -----------------------------------------------------
    for guest_pass in passes:

        (
            pass_id,
            visitor_id,
            guest_name,
            phone,
            guest_email,
            purpose,
            qr_path,
            created_time,
            pass_status
        ) = guest_pass

        # =================================================
        # REVOKE PASS
        # =================================================
        def revoke_pass(
            guest_pass_id=pass_id,
            name=guest_name
        ):

            if current_pass(guest_pass_id) is None:
                messagebox.showwarning("Access Denied", "This pass is no longer available to your account.")
                return
            conn = get_connection()
            try:
                changed = revoke_pass_on(conn, resident_id, guest_pass_id, flat_number)
                conn.commit()
            except Exception as error:
                conn.rollback()
                messagebox.showerror("Revoke Error", str(error))
                return
            finally:
                conn.close()

            if changed:

                messagebox.showinfo(
                    "Pass Revoked",
                    f"{name}'s Guest Pass has been revoked."
                )

                # Refresh page while keeping resident session
                show_guest_pass_history(
                    main_frame,
                    flat_number,
                    resident
                )

            else:

                messagebox.showwarning(
                    "Unable to Revoke",
                    "This Guest Pass is already inactive."
                )

        # =================================================
        # CARD
        # =================================================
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

        info = (
            f"Guest: {guest_name}\n"
            f"Phone: {phone or '-'}\n"
            f"Purpose: {purpose or '-'}\n"
            f"Created: {created_time}\n"
            f"Status: {pass_status}"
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
            padx=15,
            pady=15
        )

        # =================================================
        # VIEW QR
        # =================================================
        def view_qr(
            path=qr_path,
            name=guest_name,
            guest_pass_id=pass_id
        ):

            record = current_pass(guest_pass_id)
            if record is None:
                messagebox.showwarning("Access Denied", "This pass is no longer available to your account.")
                return
            path, name = resolve_qr_path(record[6]), record[2]
            if not path or not os.path.exists(path):

                messagebox.showwarning(
                    "QR Not Found",
                    "QR code file could not be found."
                )

                return

            win = ctk.CTkToplevel(
                      fg_color=COLORS["app_bg"],
                  )
            win.title("Guest QR Pass")
            win.geometry("400x480")
            win.resizable(False, False)

            ctk.CTkLabel(
                win,
                text=f"Guest Pass - {name}",
                font=FONTS["section_title"],
                text_color=COLORS["text"],
            ).pack(pady=20)

            qr_image = Image.open(path)

            img = ctk.CTkImage(
                light_image=qr_image,
                dark_image=qr_image,
                size=(280, 280)
            )

            label = ctk.CTkLabel(
                win,
                text="",
                image=img,
                font=FONTS["body"],
                text_color=COLORS["text"],
            )

            label.image = img
            label.pack(pady=15)

            ctk.CTkButton(
                win,
                text="Close",
                command=win.destroy,
                fg_color=COLORS["primary"],
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(pady=10)

        # =================================================
        # WHATSAPP
        # =================================================
        def share_whatsapp(
            phone_number=phone,
            name=guest_name,
            flat=flat_number,
            created=created_time,
            guest_pass_id=pass_id
        ):

            record = current_pass(guest_pass_id)
            if record is None:
                messagebox.showwarning("Access Denied", "This pass is no longer available to your account.")
                return
            phone_number, name, flat, created = record[3], record[2], flat_number, record[7]
            if not phone_number:

                messagebox.showwarning(
                    "Phone Missing",
                    "No phone number is available for this guest."
                )

                return

            # Keep only digits
            phone_number = "".join(
                ch for ch in phone_number
                if ch.isdigit()
            )

            # Add India country code for 10-digit numbers
            if len(phone_number) == 10:
                phone_number = "91" + phone_number

            message = (
                f"Smart Society Guest Pass\n\n"
                f"Guest: {name}\n"
                f"Visiting Flat: {flat}\n"
                f"Created: {created}\n\n"
                f"Please carry your Guest QR Pass "
                f"for entry at the society gate."
            )

            url = (
                f"https://wa.me/{phone_number}"
                f"?text={quote(message)}"
            )

            webbrowser.open(url)

        # =================================================
        # EMAIL
        # =================================================
        def send_email(
            email_address=guest_email,
            name=guest_name,
            qr_file=qr_path,
            flat=flat_number,
            guest_pass_id=pass_id
        ):

            record = current_pass(guest_pass_id)
            if record is None:
                messagebox.showwarning("Access Denied", "This pass is no longer available to your account.")
                return
            email_address, name, qr_file, flat = record[4], record[2], resolve_qr_path(record[6]), flat_number
            print("EMAIL BUTTON CLICKED")
            print("Guest:", name)
            print("Guest Email:", email_address)

            if not email_address:

                messagebox.showwarning(
                    "Email Missing",
                    "No email address is available for this guest."
                )

                return

            sender_email = os.getenv("SOCIETY_EMAIL")
            app_password = os.getenv(
                "SOCIETY_EMAIL_APP_PASSWORD"
            )

            if not sender_email or not app_password:

                messagebox.showerror(
                    "Email Configuration Error",
                    "Society email credentials are not configured."
                )

                return

            msg = EmailMessage()

            msg["Subject"] = "Smart Society Guest Pass"
            msg["From"] = sender_email
            msg["To"] = email_address

            msg.set_content(
                f"""
Hello {name},

Your Smart Society Guest Pass has been created.

Visiting Flat: {flat}

Please show the attached QR code at the society gate.

Regards,
Smart Society Security System
"""
            )

            # Attach QR
            if qr_file and os.path.exists(qr_file):

                with open(qr_file, "rb") as f:
                    qr_data = f.read()

                msg.add_attachment(
                    qr_data,
                    maintype="image",
                    subtype="png",
                    filename=os.path.basename(qr_file)
                )

            try:

                with smtplib.SMTP_SSL(
                    "smtp.gmail.com",
                    465
                ) as smtp:

                    smtp.login(
                        sender_email,
                        app_password
                    )

                    smtp.send_message(msg)

                print("Guest Pass Email Sent")

                messagebox.showinfo(
                    "Email Sent",
                    f"Guest Pass sent successfully to {email_address}."
                )

            except Exception as e:

                print("Email Error:", e)

                messagebox.showerror(
                    "Email Failed",
                    "Guest Pass email could not be sent.\n\n"
                    f"Error: {e}"
                )

        # =================================================
        # BUTTONS
        # =================================================
        ctk.CTkButton(
            card,
            text="View QR",
            width=100,
            command=view_qr,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(
            side="right",
            padx=15,
            pady=15
        )

        ctk.CTkButton(
            card,
            text="WhatsApp",
            width=100,
            command=share_whatsapp,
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

        ctk.CTkButton(
            card,
            text="Email",
            width=100,
            command=send_email,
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

        # Only ACTIVE passes can be revoked
        if pass_status == "ACTIVE":

            ctk.CTkButton(
                card,
                text="Revoke",
                width=100,
                fg_color=COLORS["danger"],
                hover_color=COLORS["danger_hover"],
                command=revoke_pass,
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(
                side="right",
                padx=5,
                pady=15
            )
