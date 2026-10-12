"""First-run setup page for the primary Society Manager account.

Project destination:
    pages/society_admin_setup.py
"""

import re
from tkinter import messagebox

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES

from database.society_admin_account_db import (
    create_society_admin,
    society_admin_exists,
    validate_admin_password,
)


EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class SocietyAdminSetupPage(ctk.CTkFrame):
    """Secure first-run registration screen for one Society Manager."""

    def __init__(self, parent, login_callback=None, back_callback=None):
        super().__init__(parent, fg_color="transparent")

        self.parent_frame = parent
        self.login_callback = login_callback
        self.back_callback = back_callback
        self.password_visible = False
        self.confirm_visible = False
        self.submitting = False

        self.pack(fill="both", expand=True)
        self._build_page()
        self._check_existing_account()

    # =====================================================
    # PAGE LAYOUT
    # =====================================================

    def _build_page(self):
        outer = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            corner_radius=0,
            border_width=1,
            border_color=COLORS["border_soft"],
        )
        outer.pack(fill="both", expand=True, padx=20, pady=15)

        header = ctk.CTkFrame(outer, fg_color="transparent",
                     corner_radius=SIZES["corner"],
                 )
        header.pack(fill="x", pady=(5, 18))

        if self.back_callback is not None:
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
            ).pack(side="left", padx=5)

        ctk.CTkLabel(
            header,
            text="🛡️ Sentinel AI",
            font=FONTS["card_title"],
            text_color=COLORS["primary"],
        ).pack(side="right", padx=8)

        ctk.CTkLabel(
            outer,
            text="Create Society Manager",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=(4, 4))

        ctk.CTkLabel(
            outer,
            text=(
                "First-time secure setup for the person responsible for "
                "managing the complete society."
            ),
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
            wraplength=680,
            justify="center",
        ).pack(pady=(0, 18))

        # Allow the card to grow with all form widgets. A fixed height clips
        # the submit button on shorter displays even though the outer page is
        # scrollable.
        card = ctk.CTkFrame(outer, width=610, corner_radius=18,
                   fg_color=COLORS["surface"],
               )
        card.pack(pady=(5, 25), padx=20)

        ctk.CTkLabel(
            card,
            text="Primary Manager Details",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=(22, 15))

        form = ctk.CTkFrame(card, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        form.pack(fill="both", expand=True, padx=45)

        self.name_entry = self._field(
            form,
            "Full Name *",
            "Enter the Society Manager's full name",
        )
        self.username_entry = self._field(
            form,
            "Username *",
            "Minimum 4 characters",
        )
        self.email_entry = self._field(
            form,
            "Email Address",
            "manager@example.com",
        )
        self.phone_entry = self._field(
            form,
            "Phone Number",
            "Enter phone number",
        )

        self.password_entry = self._password_field(
            form,
            "Password *",
            "Create a strong password",
            self.toggle_password,
        )
        self.password_entry.bind("<KeyRelease>", self._update_password_help)

        self.password_help = ctk.CTkLabel(
            form,
            text=(
                "Use 8+ characters with uppercase, lowercase, "
                "number and special character."
            ),
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
            anchor="w",
            wraplength=490,
        )
        self.password_help.pack(fill="x", pady=(0, 5))

        self.confirm_entry = self._password_field(
            form,
            "Confirm Password *",
            "Enter the password again",
            self.toggle_confirm_password,
        )
        self.confirm_entry.bind("<Return>", lambda _event: self.create_account())

        self.status_label = ctk.CTkLabel(
            form,
            text="",
            font=FONTS["body_bold"],
            wraplength=490,
            text_color=COLORS["text"],
        )
        self.status_label.pack(pady=(4, 2))

        self.create_button = ctk.CTkButton(
            form,
            text="🔐 Create Society Manager Account",
            height=44,
            font=FONTS["button"],
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            command=self.create_account,
            text_color=COLORS["text"],
            corner_radius=10,
        )
        self.create_button.pack(fill="x", pady=(5, 8))

        ctk.CTkLabel(
            form,
            text=(
                "Only one primary Society Manager can be created. "
                "The password is stored as a salted secure hash."
            ),
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
            wraplength=490,
            justify="center",
        ).pack(pady=(0, 15))

    def _field(self, parent, label, placeholder):
        ctk.CTkLabel(
            parent,
            text=label,
            font=FONTS["body_bold"],
            anchor="w",
            text_color=COLORS["text"],
        ).pack(fill="x", pady=(4, 3))

        entry = ctk.CTkEntry(
            parent,
            height=38,
            placeholder_text=placeholder,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        entry.pack(fill="x", pady=(0, 5))
        return entry

    def _password_field(self, parent, label, placeholder, toggle_command):
        ctk.CTkLabel(
            parent,
            text=label,
            font=FONTS["body_bold"],
            anchor="w",
            text_color=COLORS["text"],
        ).pack(fill="x", pady=(4, 3))

        row = ctk.CTkFrame(parent, fg_color="transparent",
                  corner_radius=SIZES["corner"],
              )
        row.pack(fill="x", pady=(0, 5))

        entry = ctk.CTkEntry(
            row,
            height=38,
            placeholder_text=placeholder,
            show="•",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        entry.pack(side="left", fill="x", expand=True)

        ctk.CTkButton(
            row,
            text="Show",
            width=65,
            height=SIZES["button_height"],
            fg_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=toggle_command,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="left", padx=(7, 0))

        return entry

    # =====================================================
    # PASSWORD VISIBILITY AND FEEDBACK
    # =====================================================

    def toggle_password(self):
        self.password_visible = not self.password_visible
        self.password_entry.configure(
            show="" if self.password_visible else "•"
        )

    def toggle_confirm_password(self):
        self.confirm_visible = not self.confirm_visible
        self.confirm_entry.configure(
            show="" if self.confirm_visible else "•"
        )

    def _update_password_help(self, _event=None):
        password = self.password_entry.get()
        if not password:
            self.password_help.configure(
                text=(
                    "Use 8+ characters with uppercase, lowercase, "
                    "number and special character."
                ),
                text_color=COLORS["text_muted"],
            )
            return

        valid, message = validate_admin_password(password)
        self.password_help.configure(
            text="✓ Strong password" if valid else message,
            text_color=COLORS["success"] if valid else COLORS["warning"],
        )

    # =====================================================
    # ACCOUNT STATE
    # =====================================================

    def _check_existing_account(self):
        try:
            exists = society_admin_exists()
        except Exception as error:
            self._show_status(f"Database error: {error}", error=True)
            self.create_button.configure(state="disabled")
            return

        if exists:
            self.create_button.configure(state="disabled")
            self._show_status(
                "A Society Manager account already exists. Opening login...",
                error=False,
            )
            self.after(700, self._open_login)

    def _open_login(self):
        if self.login_callback is not None:
            self.login_callback()
            return

        messagebox.showinfo(
            "Manager Account Exists",
            "A Society Manager is already registered. Please open Manager Login.",
        )

    def _show_status(self, message, error=False):
        self.status_label.configure(
            text=message,
            text_color=COLORS["danger"] if error else COLORS["success"],
        )

    # =====================================================
    # VALIDATION
    # =====================================================

    def _validated_form(self):
        full_name = self.name_entry.get().strip()
        username = self.username_entry.get().strip()
        email = self.email_entry.get().strip()
        phone = self.phone_entry.get().strip()
        password = self.password_entry.get()
        confirm_password = self.confirm_entry.get()

        if not full_name:
            return None, "Please enter the Manager's full name."
        if len(username) < 4:
            return None, "Username must contain at least 4 characters."
        if any(character.isspace() for character in username):
            return None, "Username cannot contain spaces."
        if email and not EMAIL_PATTERN.match(email):
            return None, "Please enter a valid email address."
        if phone and (not phone.isdigit() or len(phone) < 10):
            return None, "Phone number must contain at least 10 digits."

        valid, password_message = validate_admin_password(password)
        if not valid:
            return None, password_message
        if password != confirm_password:
            return None, "Password and Confirm Password do not match."

        return {
            "full_name": full_name,
            "username": username,
            "email": email,
            "phone": phone,
            "password": password,
        }, None

    # =====================================================
    # CREATE ACCOUNT
    # =====================================================

    def create_account(self):
        if self.submitting:
            return

        form, error = self._validated_form()
        if error:
            self._show_status(error, error=True)
            messagebox.showwarning("Invalid Details", error)
            return

        confirmed = messagebox.askyesno(
            "Create Society Manager",
            (
                f"Create the primary Society Manager account for "
                f"{form['full_name']}?\n\n"
                "Only one primary manager account is allowed."
            ),
        )
        if not confirmed:
            return

        self.submitting = True
        self.create_button.configure(state="disabled", text="Creating Account...")
        self._show_status("Creating the secure manager account...")

        try:
            status, detail = create_society_admin(**form)

            if status == "CREATED":
                self._show_status("Society Manager account created successfully.")
                messagebox.showinfo(
                    "Setup Complete",
                    "Society Manager account created successfully. Please log in.",
                )
                self.after(300, self._open_login)
                return

            if status == "EXISTS":
                self._show_status(str(detail), error=True)
                messagebox.showwarning("Account Already Exists", str(detail))
                self.after(300, self._open_login)
                return

            self._show_status(str(detail or "Unable to create account."), error=True)
            messagebox.showerror(
                "Setup Failed",
                str(detail or "Unable to create the Society Manager account."),
            )

        except Exception as error:
            self._show_status(f"Setup failed: {error}", error=True)
            messagebox.showerror("Setup Failed", str(error))

        finally:
            self.submitting = False
            if self.winfo_exists():
                self.create_button.configure(
                    state="normal",
                    text="🔐 Create Society Manager Account",
                )


def show_society_admin_setup(parent, login_callback=None, back_callback=None):
    """Clear a container and show the first-run manager setup page."""
    for widget in parent.winfo_children():
        widget.destroy()

    page = SocietyAdminSetupPage(
        parent,
        login_callback=login_callback,
        back_callback=back_callback,
    )
    return page


# Compatibility aliases.
show_admin_setup = show_society_admin_setup
show_manager_setup = show_society_admin_setup
