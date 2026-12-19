"""Profile and password management page for the Society Manager.

Project destination:
    pages/society_admin_profile.py
"""

import re
from tkinter import messagebox

import customtkinter as ctk

from database.society_admin_account_db import (
    change_society_admin_password,
    get_society_admin,
    update_society_admin_profile,
    validate_admin_password,
)
from ui.theme import COLORS, FONTS, apply_button_consistency, button_style, frame_style


EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class SocietyAdminProfilePage(ctk.CTkFrame):
    """View and safely update the authenticated Manager account."""

    def __init__(
        self,
        parent,
        admin_session,
        back_callback=None,
        session_update_callback=None,
    ):
        super().__init__(parent, fg_color="transparent")

        if not admin_session:
            raise ValueError("A valid Society Manager session is required.")

        self.admin_session = admin_session
        self.admin_id = admin_session[0]
        self.back_callback = back_callback
        self.session_update_callback = session_update_callback
        self.password_fields_visible = False
        self.saving_profile = False
        self.changing_password = False

        self.pack(fill="both", expand=True)
        self._build_page()
        self.load_profile()
        apply_button_consistency(self)

    # =====================================================
    # PAGE LAYOUT
    # =====================================================

    def _build_page(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=25, pady=(18, 8))

        heading = ctk.CTkFrame(header, fg_color="transparent")
        heading.pack(side="left")

        ctk.CTkLabel(
            heading,
            text="Society Manager Profile",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")

        ctk.CTkLabel(
            heading,
            text="Manage your administrator identity and account security",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(3, 0))

        if self.back_callback is not None:
            ctk.CTkButton(
                header,
                text="← Back to Dashboard",
                width=160,
                command=self.back_callback,
                **button_style("neutral"),
            ).pack(side="right", padx=5)

        body = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            corner_radius=0,
        )
        body.pack(fill="both", expand=True, padx=20, pady=(5, 20))

        self._build_account_summary(body)
        self._build_profile_form(body)
        self._build_password_form(body)

    # =====================================================
    # ACCOUNT SUMMARY
    # =====================================================

    def _build_account_summary(self, parent):
        summary = ctk.CTkFrame(parent, **frame_style("card"))
        summary.pack(fill="x", padx=12, pady=(5, 10))

        ctk.CTkLabel(
            summary,
            text="Account Overview",
            font=("Segoe UI", 18, "bold"),
        ).pack(anchor="w", padx=20, pady=(16, 8))

        values = ctk.CTkFrame(summary, fg_color="transparent")
        values.pack(fill="x", padx=15, pady=(0, 16))

        self.role_value = self._summary_item(values, "Role", "-")
        self.status_value = self._summary_item(values, "Account Status", "-")
        self.created_value = self._summary_item(values, "Created", "-")
        self.login_value = self._summary_item(values, "Last Login", "-")

    @staticmethod
    def _summary_item(parent, title, value):
        card = ctk.CTkFrame(parent, **frame_style("subtle"))
        card.pack(side="left", fill="x", expand=True, padx=5)

        ctk.CTkLabel(
            card,
            text=title,
            font=("Segoe UI", 11),
            text_color=COLORS["text_muted"],
        ).pack(pady=(9, 2))

        value_label = ctk.CTkLabel(
            card,
            text=value,
            font=("Segoe UI", 13, "bold"),
            wraplength=190,
        )
        value_label.pack(pady=(0, 9))
        return value_label

    # =====================================================
    # PROFILE FORM
    # =====================================================

    def _build_profile_form(self, parent):
        card = ctk.CTkFrame(parent, **frame_style("card"))
        card.pack(fill="x", padx=12, pady=10)

        ctk.CTkLabel(
            card,
            text="Personal and Login Details",
            font=("Segoe UI", 18, "bold"),
        ).pack(anchor="w", padx=22, pady=(17, 12))

        form = ctk.CTkFrame(card, fg_color="transparent")
        form.pack(fill="x", padx=22, pady=(0, 18))

        first_row = ctk.CTkFrame(form, fg_color="transparent")
        first_row.pack(fill="x", pady=5)

        self.name_entry = self._profile_field(
            first_row,
            "Full Name *",
            "Manager's full name",
        )
        self.username_entry = self._profile_field(
            first_row,
            "Username *",
            "Login username",
        )

        second_row = ctk.CTkFrame(form, fg_color="transparent")
        second_row.pack(fill="x", pady=5)

        self.email_entry = self._profile_field(
            second_row,
            "Email Address",
            "manager@example.com",
        )
        self.phone_entry = self._profile_field(
            second_row,
            "Phone Number",
            "Phone number",
        )

        self.profile_status_label = ctk.CTkLabel(
            form,
            text="",
            font=("Segoe UI", 12, "bold"),
        )
        self.profile_status_label.pack(pady=(5, 2))

        self.save_profile_button = ctk.CTkButton(
            form,
            text="Save Profile Changes",
            width=220,
            height=41,
            font=("Segoe UI", 13, "bold"),
            command=self.save_profile,
        )
        self.save_profile_button.pack(pady=(2, 5))

    @staticmethod
    def _profile_field(parent, label, placeholder):
        section = ctk.CTkFrame(parent, fg_color="transparent")
        section.pack(side="left", fill="x", expand=True, padx=7)

        ctk.CTkLabel(
            section,
            text=label,
            font=("Segoe UI", 12, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        entry = ctk.CTkEntry(
            section,
            height=39,
            placeholder_text=placeholder,
        )
        entry.pack(fill="x")
        return entry

    # =====================================================
    # PASSWORD FORM
    # =====================================================

    def _build_password_form(self, parent):
        card = ctk.CTkFrame(parent, **frame_style("card"))
        card.pack(fill="x", padx=12, pady=10)

        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=22, pady=(17, 8))

        ctk.CTkLabel(
            top,
            text="Account Security",
            font=("Segoe UI", 18, "bold"),
        ).pack(side="left")

        self.visibility_button = ctk.CTkButton(
            top,
            text="Show Passwords",
            width=125,
            height=32,
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["card_hover"],
            command=self.toggle_password_visibility,
        )
        self.visibility_button.pack(side="right")

        ctk.CTkLabel(
            card,
            text=(
                "Your current password is required. The new password must "
                "contain uppercase, lowercase, number and special characters."
            ),
            font=("Segoe UI", 12),
            text_color=COLORS["text_muted"],
            wraplength=850,
            justify="left",
        ).pack(anchor="w", padx=22, pady=(0, 10))

        form = ctk.CTkFrame(card, fg_color="transparent")
        form.pack(fill="x", padx=22, pady=(0, 18))

        self.current_password_entry = self._password_entry(
            form,
            "Current Password *",
            "Enter current password",
        )
        self.new_password_entry = self._password_entry(
            form,
            "New Password *",
            "Enter new strong password",
        )
        self.new_password_entry.bind("<KeyRelease>", self.update_password_help)
        self.confirm_password_entry = self._password_entry(
            form,
            "Confirm New Password *",
            "Enter new password again",
        )
        self.confirm_password_entry.bind(
            "<Return>", lambda _event: self.change_password()
        )

        self.password_help_label = ctk.CTkLabel(
            form,
            text="Use at least 8 characters with all required character types.",
            font=("Segoe UI", 11),
            text_color=COLORS["text_muted"],
            wraplength=850,
        )
        self.password_help_label.pack(pady=(1, 4))

        self.password_status_label = ctk.CTkLabel(
            form,
            text="",
            font=("Segoe UI", 12, "bold"),
        )
        self.password_status_label.pack(pady=(2, 2))

        self.change_password_button = ctk.CTkButton(
            form,
            text="Change Password",
            width=210,
            height=41,
            fg_color=COLORS["manager"],
            text_color="#FFFFFF",
            hover_color=COLORS["manager_hover"],
            command=self.change_password,
        )
        self.change_password_button.pack(pady=(2, 5))

    @staticmethod
    def _password_entry(parent, label, placeholder):
        ctk.CTkLabel(
            parent,
            text=label,
            font=("Segoe UI", 12, "bold"),
            anchor="w",
        ).pack(fill="x", pady=(5, 3))

        entry = ctk.CTkEntry(
            parent,
            height=39,
            placeholder_text=placeholder,
            show="•",
        )
        entry.pack(fill="x", pady=(0, 4))
        return entry

    # =====================================================
    # LOAD AND REFRESH
    # =====================================================

    @staticmethod
    def _set_entry(entry, value):
        entry.delete(0, "end")
        entry.insert(0, str(value or ""))

    def load_profile(self):
        try:
            admin = get_society_admin(self.admin_id)
        except Exception as error:
            messagebox.showerror("Profile Error", str(error))
            return

        if admin is None:
            messagebox.showerror("Profile Error", "Manager account was not found.")
            return

        self.admin_record = admin
        self._set_entry(self.name_entry, admin[1])
        self._set_entry(self.username_entry, admin[2])
        self._set_entry(self.email_entry, admin[3])
        self._set_entry(self.phone_entry, admin[4])

        self.role_value.configure(text=admin[5] or "-")
        self.status_value.configure(
            text=admin[6] or "-",
            text_color="#22C55E" if str(admin[6]).upper() == "ACTIVE" else "#EF4444",
        )
        self.created_value.configure(text=admin[8] or "-")
        self.login_value.configure(text=admin[10] or "-")

    # =====================================================
    # SAVE PROFILE
    # =====================================================

    def _profile_values(self):
        name = self.name_entry.get().strip()
        username = self.username_entry.get().strip()
        email = self.email_entry.get().strip()
        phone = self.phone_entry.get().strip()

        if not name:
            return None, "Full name is required."
        if len(username) < 4:
            return None, "Username must contain at least 4 characters."
        if any(character.isspace() for character in username):
            return None, "Username cannot contain spaces."
        if email and not EMAIL_PATTERN.match(email):
            return None, "Enter a valid email address."
        if phone and (not phone.isdigit() or len(phone) < 10):
            return None, "Phone number must contain at least 10 digits."

        return (name, username, email, phone), None

    def save_profile(self):
        if self.saving_profile:
            return

        values, error = self._profile_values()
        if error:
            self.profile_status_label.configure(text=error, text_color="#EF4444")
            messagebox.showwarning("Invalid Profile", error)
            return

        if not messagebox.askyesno("Save Profile", "Save these Manager profile changes?"):
            return

        self.saving_profile = True
        self.save_profile_button.configure(state="disabled", text="Saving...")

        try:
            changed = update_society_admin_profile(self.admin_id, *values)
            if not changed:
                raise ValueError("Manager profile could not be updated.")

            refreshed = get_society_admin(self.admin_id)
            new_session = (
                refreshed[0],
                refreshed[1],
                refreshed[2],
                refreshed[3],
                refreshed[4],
                refreshed[5],
                refreshed[6],
            )
            self.admin_session = new_session

            if self.session_update_callback is not None:
                self.session_update_callback(new_session)

            self.profile_status_label.configure(
                text="Profile updated successfully.",
                text_color="#22C55E",
            )
            self.load_profile()
            messagebox.showinfo("Profile Updated", "Manager profile updated successfully.")

        except Exception as error:
            self.profile_status_label.configure(text=str(error), text_color="#EF4444")
            messagebox.showerror("Profile Update Failed", str(error))

        finally:
            self.saving_profile = False
            if self.winfo_exists():
                self.save_profile_button.configure(
                    state="normal",
                    text="Save Profile Changes",
                )

    # =====================================================
    # CHANGE PASSWORD
    # =====================================================

    def toggle_password_visibility(self):
        self.password_fields_visible = not self.password_fields_visible
        show_value = "" if self.password_fields_visible else "•"
        for entry in (
            self.current_password_entry,
            self.new_password_entry,
            self.confirm_password_entry,
        ):
            entry.configure(show=show_value)

        self.visibility_button.configure(
            text="Hide Passwords" if self.password_fields_visible else "Show Passwords"
        )

    def update_password_help(self, _event=None):
        password = self.new_password_entry.get()
        if not password:
            self.password_help_label.configure(
                text="Use at least 8 characters with all required character types.",
                text_color="#9CA3AF",
            )
            return

        valid, message = validate_admin_password(password)
        self.password_help_label.configure(
            text="Strong password" if valid else message,
            text_color="#22C55E" if valid else "#F59E0B",
        )

    def change_password(self):
        if self.changing_password:
            return

        current_password = self.current_password_entry.get()
        new_password = self.new_password_entry.get()
        confirm_password = self.confirm_password_entry.get()

        if not current_password:
            error = "Enter your current password."
        else:
            valid, error = validate_admin_password(new_password)
            if valid:
                error = None

        if error:
            self.password_status_label.configure(text=error, text_color="#EF4444")
            messagebox.showwarning("Invalid Password", error)
            return
        if new_password != confirm_password:
            error = "New Password and Confirm New Password do not match."
            self.password_status_label.configure(text=error, text_color="#EF4444")
            messagebox.showwarning("Password Mismatch", error)
            return
        if current_password == new_password:
            error = "New password must be different from the current password."
            self.password_status_label.configure(text=error, text_color="#EF4444")
            messagebox.showwarning("Password Not Changed", error)
            return

        if not messagebox.askyesno("Change Password", "Change the Manager account password?"):
            return

        self.changing_password = True
        self.change_password_button.configure(state="disabled", text="Changing...")

        try:
            status, detail = change_society_admin_password(
                self.admin_id,
                current_password,
                new_password,
            )

            if status == "CHANGED":
                for entry in (
                    self.current_password_entry,
                    self.new_password_entry,
                    self.confirm_password_entry,
                ):
                    entry.delete(0, "end")

                self.password_status_label.configure(
                    text="Password changed successfully.",
                    text_color="#22C55E",
                )
                messagebox.showinfo(
                    "Password Changed",
                    "Manager password changed successfully. Use the new password next time.",
                )
            elif status == "WRONG_PASSWORD":
                raise ValueError("The current password is incorrect.")
            elif status == "NOT_FOUND":
                raise ValueError("Manager account was not found.")
            else:
                raise ValueError(str(detail or "Password could not be changed."))

        except Exception as error:
            self.password_status_label.configure(text=str(error), text_color="#EF4444")
            messagebox.showerror("Password Change Failed", str(error))

        finally:
            self.changing_password = False
            if self.winfo_exists():
                self.change_password_button.configure(
                    state="normal",
                    text="Change Password",
                )


def show_society_admin_profile(
    parent,
    admin_session,
    back_callback=None,
    session_update_callback=None,
):
    """Clear a container and show the authenticated Manager profile."""
    for widget in parent.winfo_children():
        widget.destroy()

    return SocietyAdminProfilePage(
        parent,
        admin_session,
        back_callback=back_callback,
        session_update_callback=session_update_callback,
    )


# Compatibility aliases.
show_admin_profile = show_society_admin_profile
show_manager_profile = show_society_admin_profile
