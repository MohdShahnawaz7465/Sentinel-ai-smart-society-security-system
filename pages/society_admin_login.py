"""Secure login page for the primary Society Manager.

Project destination:
    pages/society_admin_login.py
"""

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from tkinter import messagebox

from database.society_admin_account_db import (
    MAX_FAILED_ATTEMPTS,
    get_society_admin,
    society_admin_exists,
    verify_society_admin_login,
)


class SocietyAdminLoginPage(ctk.CTkFrame):
    """Authenticate the Society Manager before opening admin features."""

    def __init__(
        self,
        parent,
        success_callback=None,
        setup_callback=None,
        back_callback=None,
    ):
        super().__init__(parent, fg_color="transparent")

        self.parent_frame = parent
        self.success_callback = success_callback
        self.setup_callback = setup_callback
        self.back_callback = back_callback
        self.password_visible = False
        self.submitting = False

        self.pack(fill="both", expand=True)
        self._build_page()
        self.after(100, self._check_account_state)

    # =====================================================
    # LAYOUT
    # =====================================================

    def _build_page(self):
        header = ctk.CTkFrame(self, fg_color="transparent",
                     corner_radius=SIZES["corner"],
                 )
        header.pack(fill="x", padx=25, pady=(20, 5))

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
            ).pack(side="left")

        ctk.CTkLabel(
            header,
            text="Sentinel AI Smart Society",
            font=FONTS["card_title"],
            text_color=COLORS["primary"],
        ).pack(side="right")

        body = ctk.CTkFrame(self, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        body.pack(fill="both", expand=True, padx=25, pady=(5, 25))

        card = ctk.CTkFrame(body, width=500, height=535, corner_radius=20,
                   fg_color=COLORS["surface"],
               )
        card.place(relx=0.5, rely=0.48, anchor="center")
        card.pack_propagate(False)

        ctk.CTkLabel(
            card,
            text="🛡️",
            font=("Segoe UI Emoji", 48),
            text_color=COLORS["text"],
        ).pack(pady=(30, 4))

        ctk.CTkLabel(
            card,
            text="Society Manager Login",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=(0, 4))

        ctk.CTkLabel(
            card,
            text="Authorized administration access only",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(pady=(0, 22))

        form = ctk.CTkFrame(card, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        form.pack(fill="x", padx=55)

        ctk.CTkLabel(
            form,
            text="Username or Email",
            font=FONTS["body_bold"],
            anchor="w",
            text_color=COLORS["text"],
        ).pack(fill="x", pady=(0, 4))

        self.login_entry = ctk.CTkEntry(
            form,
            height=43,
            placeholder_text="Enter username or email",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.login_entry.pack(fill="x", pady=(0, 13))
        self.login_entry.bind("<Return>", lambda _event: self.password_entry.focus())

        ctk.CTkLabel(
            form,
            text="Password",
            font=FONTS["body_bold"],
            anchor="w",
            text_color=COLORS["text"],
        ).pack(fill="x", pady=(0, 4))

        password_row = ctk.CTkFrame(form, fg_color="transparent",
                           corner_radius=SIZES["corner"],
                       )
        password_row.pack(fill="x", pady=(0, 6))

        self.password_entry = ctk.CTkEntry(
            password_row,
            height=43,
            placeholder_text="Enter password",
            show="•",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.password_entry.pack(side="left", fill="x", expand=True)
        self.password_entry.bind("<Return>", lambda _event: self.login())

        self.show_button = ctk.CTkButton(
            password_row,
            text="Show",
            width=65,
            height=SIZES["button_height"],
            fg_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=self.toggle_password,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        )
        self.show_button.pack(side="left", padx=(7, 0))

        self.status_label = ctk.CTkLabel(
            form,
            text="",
            height=38,
            font=FONTS["body_bold"],
            wraplength=380,
            justify="center",
            text_color=COLORS["text"],
        )
        self.status_label.pack(fill="x", pady=(3, 3))

        self.login_button = ctk.CTkButton(
            form,
            text="🔐 Login as Society Manager",
            height=45,
            font=FONTS["button"],
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            command=self.login,
            text_color=COLORS["text"],
            corner_radius=10,
        )
        self.login_button.pack(fill="x", pady=(2, 12))

        ctk.CTkLabel(
            form,
            text=(
                f"Security protection: the account locks after "
                f"{MAX_FAILED_ATTEMPTS} failed attempts."
            ),
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
            wraplength=380,
            justify="center",
        ).pack(pady=(0, 8))

        self.setup_button = ctk.CTkButton(
            form,
            text="First-time Manager Setup",
            height=SIZES["button_height"],
            fg_color="transparent",
            border_width=1,
            border_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=self.open_setup,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        )
        self.setup_button.pack(fill="x")

    # =====================================================
    # ACCOUNT STATE
    # =====================================================

    def _check_account_state(self):
        try:
            exists = society_admin_exists()
        except Exception as error:
            self._set_status(f"Database error: {error}", error=True)
            self.login_button.configure(state="disabled")
            return

        if exists:
            self.setup_button.configure(state="disabled")
            admin = get_society_admin()

            if admin:
                account_status = str(admin[6] or "").upper()
                failed_attempts = int(admin[7] or 0)

                if account_status == "LOCKED":
                    self._set_status(
                        "Manager account is locked. Use the local recovery process.",
                        error=True,
                    )
                elif account_status == "INACTIVE":
                    self._set_status("Manager account is inactive.", error=True)
                elif failed_attempts:
                    remaining = max(0, MAX_FAILED_ATTEMPTS - failed_attempts)
                    self._set_status(
                        f"Security notice: {remaining} login attempt(s) remaining.",
                        warning=True,
                    )

            self.login_entry.focus()
            return

        self.login_button.configure(state="disabled")
        self._set_status(
            "No Society Manager exists. Complete first-time setup.",
            warning=True,
        )

        if self.setup_callback is not None:
            self.after(700, self.setup_callback)

    def open_setup(self):
        if self.setup_callback is None:
            messagebox.showinfo(
                "First-Time Setup",
                "The Society Manager setup page is not connected yet.",
            )
            return

        self.setup_callback()

    # =====================================================
    # LOGIN
    # =====================================================

    def toggle_password(self):
        self.password_visible = not self.password_visible
        self.password_entry.configure(
            show="" if self.password_visible else "•"
        )
        self.show_button.configure(
            text="Hide" if self.password_visible else "Show"
        )

    def _set_status(self, message, error=False, warning=False):
        color = COLORS["danger"] if error else COLORS["warning"] if warning else COLORS["success"]
        self.status_label.configure(text=message, text_color=color)

    def login(self):
        if self.submitting:
            return

        login_value = self.login_entry.get().strip()
        password = self.password_entry.get()

        if not login_value or not password:
            self._set_status("Enter your username/email and password.", error=True)
            messagebox.showwarning(
                "Missing Details",
                "Please enter your username/email and password.",
            )
            return

        self.submitting = True
        self.login_button.configure(state="disabled", text="Verifying...")
        self._set_status("Verifying secure manager credentials...")

        try:
            status, admin_session = verify_society_admin_login(
                login_value,
                password,
            )

            if status == "SUCCESS":
                self.password_entry.delete(0, "end")
                self._set_status("Login successful. Opening Manager Portal...")

                if self.success_callback is None:
                    messagebox.showinfo(
                        "Login Successful",
                        f"Welcome, {admin_session[1]}.",
                    )
                else:
                    self.after(150, lambda: self.success_callback(admin_session))
                return

            if status == "LOCKED":
                message = (
                    "The Society Manager account is locked after too many "
                    "failed attempts. Use the local recovery process."
                )
                self.login_button.configure(state="disabled")
            elif status == "INACTIVE":
                message = "The Society Manager account is inactive."
                self.login_button.configure(state="disabled")
            elif status == "INVALID":
                message = "Enter your username/email and password."
            else:
                message = "Invalid username/email or password."

            self.password_entry.delete(0, "end")
            self.password_entry.focus()
            self._set_status(message, error=True)
            messagebox.showerror("Manager Login Failed", message)

        except Exception as error:
            self._set_status(f"Login error: {error}", error=True)
            messagebox.showerror("Manager Login Error", str(error))

        finally:
            self.submitting = False
            if self.winfo_exists() and self.login_button.cget("state") != "disabled":
                self.login_button.configure(
                    state="normal",
                    text="🔐 Login as Society Manager",
                )
            elif self.winfo_exists() and self.login_button.cget("text") == "Verifying...":
                admin = get_society_admin()
                if admin and str(admin[6]).upper() == "ACTIVE":
                    self.login_button.configure(
                        state="normal",
                        text="🔐 Login as Society Manager",
                    )


def show_society_admin_login(
    parent,
    success_callback=None,
    setup_callback=None,
    back_callback=None,
):
    """Clear a container and show the secure Manager Login page."""
    for widget in parent.winfo_children():
        widget.destroy()

    return SocietyAdminLoginPage(
        parent,
        success_callback=success_callback,
        setup_callback=setup_callback,
        back_callback=back_callback,
    )


# Compatibility aliases.
show_admin_login = show_society_admin_login
show_manager_login = show_society_admin_login
