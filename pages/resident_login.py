import os
import inspect
import subprocess
import sys

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from tkinter import messagebox

from database.resident_account_db import verify_resident_login
from database.resident_activity_db import log_resident_login
from pages.resident_portal import show_resident_portal


# ==========================================================
# PROJECT SETTINGS
# ==========================================================

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

registration_process = None


# ==========================================================
# RESIDENT LOGIN PAGE
# ==========================================================

def show_resident_login(
    main_frame,
    back_callback=None
):
    """Display a clean Resident login page.

    ``back_callback`` is optional for compatibility with older callers. When
    supplied by main.py, it returns the user to the secure Portal Selection
    screen without exposing the Society Manager sidebar.
    """

    # ------------------------------------------------------
    # CLEAR CURRENT SCREEN AND OLD RESIDENT PAGE STATE
    # ------------------------------------------------------

    for widget in main_frame.winfo_children():
        widget.destroy()

    # ------------------------------------------------------
    # PAGE HEADER / PORTAL NAVIGATION
    # ------------------------------------------------------

    page_header = ctk.CTkFrame(
        main_frame,
        fg_color="transparent",
        corner_radius=SIZES["corner"],
    )

    page_header.pack(
        fill="x",
        padx=25,
        pady=(18, 0)
    )

    if callable(back_callback):
        ctk.CTkButton(
            page_header,
            text="← Portal Selection",
            width=150,
            height=SIZES["button_height"],
            fg_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=back_callback,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="left")

    ctk.CTkLabel(
        page_header,
        text="🛡️ Sentinel AI",
        font=FONTS["card_title"],
        text_color=COLORS["primary"]
    ).pack(side="right")

    # ------------------------------------------------------
    # LOGIN CARD
    # ------------------------------------------------------

    login_card = ctk.CTkFrame(
        main_frame,
        corner_radius=18,
        fg_color=COLORS["surface"],
    )

    login_card.pack(
        pady=(25, 45),
        padx=30
    )

    # ------------------------------------------------------
    # TITLE
    # ------------------------------------------------------

    title = ctk.CTkLabel(
        login_card,
        text="🏠 Resident Login",
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    )

    title.pack(
        padx=55,
        pady=(35, 10)
    )

    subtitle = ctk.CTkLabel(
        login_card,
        text="Access your Smart Society resident portal",
        font=FONTS["body"],
        text_color=COLORS["text"],
    )

    subtitle.pack(
        padx=40,
        pady=(0, 25)
    )

    # ------------------------------------------------------
    # LOGIN FIELD
    # ------------------------------------------------------

    login_entry = ctk.CTkEntry(
        login_card,
        width=340,
        height=45,
        placeholder_text="Phone Number or Email",
        fg_color=COLORS["surface_alt"],
        text_color=COLORS["text"],
        border_color=COLORS["border"],
        font=FONTS["body"],
        placeholder_text_color=COLORS["text_muted"],
    )

    login_entry.pack(pady=10)

    # ------------------------------------------------------
    # PASSWORD FIELD
    # ------------------------------------------------------

    password_entry = ctk.CTkEntry(
        login_card,
        width=340,
        height=45,
        placeholder_text="Password",
        show="*",
        fg_color=COLORS["surface_alt"],
        text_color=COLORS["text"],
        border_color=COLORS["border"],
        font=FONTS["body"],
        placeholder_text_color=COLORS["text_muted"],
    )

    password_entry.pack(pady=(10, 5))

    show_password_value = ctk.BooleanVar(
        value=False
    )

    def toggle_password_visibility():
        password_entry.configure(
            show=(
                ""
                if show_password_value.get()
                else "*"
            )
        )

    show_password_checkbox = ctk.CTkCheckBox(
        login_card,
        text="Show password",
        variable=show_password_value,
        command=toggle_password_visibility,
        font=FONTS["body"],
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        border_color=COLORS["border"],
        text_color=COLORS["text"],
    )

    show_password_checkbox.pack(
        anchor="w",
        padx=62,
        pady=(5, 10)
    )

    # ------------------------------------------------------
    # LOGIN FUNCTION
    # ------------------------------------------------------

    def login(event=None):
        login_value = login_entry.get().strip()
        password = password_entry.get()

        if not login_value or not password:
            messagebox.showwarning(
                "Missing Details",
                "Please enter phone/email and password."
            )
            return

        login_btn.configure(
            state="disabled",
            text="Checking..."
        )

        try:
            resident = verify_resident_login(
                login_value,
                password
            )

        except Exception as error:
            # Technical details remain in the developer terminal,
            # but passwords and password hashes are never printed.
            print("Resident login database error:", error)

            password_entry.delete(0, "end")

            messagebox.showerror(
                "Login Unavailable",
                (
                    "Resident login is temporarily unavailable. "
                    "Please try again."
                )
            )
            return

        finally:
            if login_btn.winfo_exists():
                login_btn.configure(
                    state="normal",
                    text="Login"
                )

        if resident is None:
            password_entry.delete(0, "end")

            messagebox.showerror(
                "Login Failed",
                "Invalid phone/email or password."
            )
            return

        if len(resident) < 7:
            password_entry.delete(0, "end")

            messagebox.showerror(
                "Login Failed",
                "The resident account data is incomplete."
            )
            return

        resident_id = resident[0]
        resident_name = resident[1]
        flat_number = resident[2]
        role = resident[6]

        if (
            not isinstance(resident_id, int)
            or not resident_name
            or not flat_number
        ):
            password_entry.delete(0, "end")

            messagebox.showerror(
                "Login Failed",
                "The resident account data is invalid."
            )
            return

        normalized_role = str(role or "").strip().upper()

        if normalized_role != "RESIDENT":
            password_entry.delete(0, "end")

            messagebox.showerror(
                "Access Denied",
                "This account does not have resident access."
            )
            return

        # Remove credentials from the widgets before opening
        # the authenticated resident portal.
        login_entry.delete(0, "end")
        password_entry.delete(0, "end")

        # Activity logging must never prevent a valid resident from opening
        # their portal. The helper uses the verified resident ID to resolve
        # the authoritative name and flat number from the database.
        try:
            log_resident_login(
                resident_id
            )
        except Exception as error:
            print(
                "Resident login activity error:",
                error
            )

        messagebox.showinfo(
            "Login Successful",
            f"Welcome {resident_name}"
        )

        # Newer Resident Portal versions accept logout_callback. Keep a
        # compatibility path until that portal is upgraded in the next step.
        portal_parameters = inspect.signature(
            show_resident_portal
        ).parameters

        if "logout_callback" in portal_parameters:
            show_resident_portal(
                main_frame,
                resident,
                logout_callback=back_callback
            )
        else:
            show_resident_portal(
                main_frame,
                resident
            )

    # ------------------------------------------------------
    # LOGIN BUTTON
    # ------------------------------------------------------

    login_btn = ctk.CTkButton(
        login_card,
        text="Login",
        width=340,
        height=45,
        command=login,
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    )

    login_btn.pack(pady=(12, 25))

    # Enter can submit from either field.
    login_entry.bind("<Return>", login)
    password_entry.bind("<Return>", login)

    # ------------------------------------------------------
    # REGISTER RESIDENT
    # ------------------------------------------------------

    register_text = ctk.CTkLabel(
        login_card,
        text="New resident?",
        font=FONTS["body"],
        text_color=COLORS["text"],
    )

    register_text.pack(pady=(0, 8))

    def open_registration():
        global registration_process

        if (
            registration_process is not None
            and registration_process.poll() is None
        ):
            messagebox.showwarning(
                "Registration Already Open",
                "The resident registration window is already running."
            )
            return

        startupinfo = None

        if os.name == "nt":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= (
                subprocess.STARTF_USESHOWWINDOW
            )
            startupinfo.wShowWindow = subprocess.SW_HIDE

        try:
            registration_process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "pages.register_resident"
                ],
                cwd=PROJECT_ROOT,
                startupinfo=startupinfo
            )

        except Exception as error:
            messagebox.showerror(
                "Registration Error",
                (
                    "Could not open resident registration.\n\n"
                    f"{error}"
                )
            )

    register_btn = ctk.CTkButton(
        login_card,
        text="📝 Register Resident",
        width=340,
        height=45,
        command=open_registration,
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    )

    register_btn.pack(
        pady=(0, 35)
    )

    # Put the keyboard cursor in the login field.
    login_entry.focus_set()


# Compatibility names used by startup and portal routing modules.
show_resident_login_page = show_resident_login
open_resident_login = show_resident_login
