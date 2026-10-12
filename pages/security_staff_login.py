"""Unified Society Staff login page for Sentinel AI.

Project destination:
    pages/security_staff_login.py

The page authenticates Security Staff and general Service Staff through one
screen, then opens the role-aware Society Staff Portal inside main_frame.
"""

import os
import shutil
from datetime import datetime

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from tkinter import filedialog, messagebox

from database.create_database import get_connection
from database.security_staff_account_db import (
    create_security_staff_account_table,
    verify_security_staff_login,
)
from database.security_staff_activity_db import (
    log_security_staff_activity,
    log_staff_login,
)
from database.service_staff_account_db import verify_service_staff_login
from database.staff_registration_request_db import (
    submit_staff_registration_request,
)


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REGISTRATION_UPLOAD_DIR = os.path.join(
    PROJECT_ROOT,
    "staff_registration_uploads",
)

SECURITY_STAFF_TYPES = (
    "SECURITY GUARD",
    "GATE OPERATOR",
    "PATROL OFFICER",
    "SECURITY SUPERVISOR",
)

SERVICE_STAFF_TYPES = (
    "PLUMBER",
    "ELECTRICIAN",
    "MAINTENANCE",
    "CLEANING",
    "CARPENTER",
    "GARDENER",
    "LIFT TECHNICIAN",
    "OTHER",
)


class SecurityStaffLoginPage(ctk.CTkFrame):
    """Embedded unified login screen for registered society personnel."""

    def __init__(
        self,
        parent,
        back_callback=None,
        success_callback=None,
    ):
        super().__init__(parent, fg_color="transparent")

        self.parent_frame = parent
        self.back_callback = back_callback
        self.success_callback = success_callback
        self.password_visible = False
        self.login_in_progress = False

        self._build_page()
        self.after(150, self.login_entry.focus_set)

    # =====================================================
    # PAGE LAYOUT
    # =====================================================

    def _build_page(self):
        outer = ctk.CTkFrame(self, fg_color="transparent",
                    corner_radius=SIZES["corner"],
                )
        outer.pack(fill="both", expand=True, padx=25, pady=25)

        self._build_brand_panel(outer)
        self._build_login_panel(outer)

    def _build_brand_panel(self, parent):
        brand_panel = ctk.CTkFrame(
            parent,
            width=420,
            corner_radius=20,
            fg_color=COLORS["surface_alt"],
        )
        brand_panel.pack(
            side="left",
            fill="both",
            expand=True,
            padx=(0, 12),
        )
        brand_panel.pack_propagate(False)

        brand_content = ctk.CTkFrame(
            brand_panel,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        brand_content.place(relx=0.5, rely=0.46, anchor="center")

        ctk.CTkLabel(
            brand_content,
            text="🛡",
            font=("Segoe UI Emoji", 70),
            text_color=COLORS["text"],
        ).pack(pady=(0, 10))

        ctk.CTkLabel(
            brand_content,
            text="Sentinel AI",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack()

        ctk.CTkLabel(
            brand_content,
            text="Society Staff Access",
            font=FONTS["section_title"],
            text_color=COLORS["primary"],
        ).pack(pady=(5, 18))

        ctk.CTkLabel(
            brand_content,
            text=(
                "One secure portal for authorized society workers.\n\n"
                "• Security and gate personnel\n"
                "• Electricians, plumbers and maintenance staff\n"
                "• Cleaning and other service teams"
            ),
            font=FONTS["body"],
            justify="left",
            text_color=COLORS["text"],
        ).pack()

        ctk.CTkLabel(
            brand_panel,
            text="Smart Society Management System",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(side="bottom", pady=22)

    def _build_login_panel(self, parent):
        login_panel = ctk.CTkFrame(
            parent,
            width=470,
            corner_radius=20,
            fg_color=COLORS["surface"],
        )
        login_panel.pack(
            side="right",
            fill="both",
            expand=True,
            padx=(12, 0),
        )
        login_panel.pack_propagate(False)

        content = ctk.CTkFrame(login_panel, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        content.place(relx=0.5, rely=0.48, anchor="center")

        ctk.CTkLabel(
            content,
            text="👥 Society Staff Login",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=(0, 6))

        ctk.CTkLabel(
            content,
            text="Enter your assigned account details",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(pady=(0, 26))

        ctk.CTkLabel(
            content,
            text="Username or Phone Number",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(anchor="w", pady=(0, 5))

        self.login_entry = ctk.CTkEntry(
            content,
            width=350,
            height=46,
            placeholder_text="Enter username or phone",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.login_entry.pack(pady=(0, 15))

        ctk.CTkLabel(
            content,
            text="Password",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(anchor="w", pady=(0, 5))

        password_row = ctk.CTkFrame(content, fg_color="transparent",
                           corner_radius=SIZES["corner"],
                       )
        password_row.pack(fill="x", pady=(0, 7))

        self.password_entry = ctk.CTkEntry(
            password_row,
            width=292,
            height=46,
            placeholder_text="Enter password",
            show="•",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.password_entry.pack(side="left")

        self.show_password_button = ctk.CTkButton(
            password_row,
            text="Show",
            width=53,
            height=46,
            fg_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=self.toggle_password,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        )
        self.show_password_button.pack(side="right", padx=(5, 0))

        self.password_entry.bind("<Return>", lambda _event: self.login())
        self.login_entry.bind(
            "<Return>",
            lambda _event: self.password_entry.focus_set(),
        )

        self.message_label = ctk.CTkLabel(
            content,
            text="",
            width=350,
            font=FONTS["body"],
            wraplength=340,
            text_color=COLORS["text"],
        )
        self.message_label.pack(pady=(4, 7))

        self.login_button = ctk.CTkButton(
            content,
            text="Login to Society Staff Portal",
            width=350,
            height=46,
            font=FONTS["button"],
            command=self.login,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            corner_radius=10,
        )
        self.login_button.pack(pady=(5, 10))

        ctk.CTkButton(
            content,
            text="Clear Fields",
            width=350,
            height=SIZES["button_height"],
            fg_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=self.clear_fields,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(pady=(0, 9))

        ctk.CTkButton(
            content,
            text="📝 Request New Registration",
            width=350,
            height=SIZES["button_height"],
            fg_color=COLORS["staff"],
            hover_color=COLORS["staff_hover"],
            font=FONTS["button"],
            command=self.open_registration_request,
            text_color=COLORS["text"],
            corner_radius=10,
        ).pack(pady=(0, 9))

        if self.back_callback is not None:
            ctk.CTkButton(
                content,
                text="← Back",
                width=350,
                height=SIZES["button_height"],
                fg_color="transparent",
                border_width=1,
                border_color=COLORS["text_muted"],
                hover_color=COLORS["surface_alt"],
                command=self.go_back,
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
            ).pack(pady=(0, 14))

        ctk.CTkLabel(
            content,
            text=(
                "Accounts are created and controlled by the Society Manager.\n"
                "Contact the Manager if you cannot sign in."
            ),
            font=FONTS["caption"],
            justify="center",
            text_color=COLORS["text_muted"],
        ).pack(pady=(8, 0))

    # =====================================================
    # FIELD ACTIONS
    # =====================================================

    def toggle_password(self):
        self.password_visible = not self.password_visible

        if self.password_visible:
            self.password_entry.configure(show="")
            self.show_password_button.configure(text="Hide")
        else:
            self.password_entry.configure(show="•")
            self.show_password_button.configure(text="Show")

    def clear_fields(self):
        self.login_entry.delete(0, "end")
        self.password_entry.delete(0, "end")
        self._set_message("")
        self.login_entry.focus_set()

    def _set_message(self, message, error=False):
        self.message_label.configure(
            text=message,
            text_color=COLORS["danger"] if error else COLORS["success"],
        )

    def _set_loading(self, loading):
        self.login_in_progress = loading
        self.login_button.configure(
            state="disabled" if loading else "normal",
            text=(
                "Checking Account..."
                if loading
                else "Login to Society Staff Portal"
            ),
        )

    # =====================================================
    # AUTHENTICATION
    # =====================================================

    @staticmethod
    def _security_session(staff):
        """Convert the existing Security Staff tuple into one staff session."""
        (
            staff_id,
            staff_name,
            phone,
            shift,
            photo,
            staff_status,
            role,
            account_status,
        ) = staff

        return {
            "id": staff_id,
            "staff_id": staff_id,
            "name": staff_name,
            "phone": phone,
            "shift": shift,
            "photo": photo,
            "staff_status": staff_status,
            "status": staff_status,
            "original_role": role,
            "role": "SOCIETY_STAFF",
            "staff_group": "SECURITY",
            "staff_type": "Security Guard",
            "account_status": account_status,
        }

    @staticmethod
    def _service_session(staff):
        """Normalize the Service Staff account dictionary for the same portal."""
        return {
            "id": staff.get("staff_id") or staff.get("id"),
            "staff_id": staff.get("staff_id") or staff.get("id"),
            "account_id": staff.get("account_id"),
            "name": staff.get("name") or "Service Worker",
            "phone": staff.get("phone"),
            "email": staff.get("email"),
            "shift": staff.get("shift"),
            "photo": staff.get("photo"),
            "skills": staff.get("skills"),
            "staff_status": staff.get("status"),
            "status": staff.get("status"),
            "original_role": staff.get("role"),
            "role": "SOCIETY_STAFF",
            "staff_group": "SERVICE_STAFF",
            "staff_type": staff.get("staff_type") or "Service Staff",
            "account_status": staff.get("account_status"),
            "username": staff.get("username"),
        }

    @staticmethod
    def _resolve_account_type(login_value):
        """Find the correct account table before checking its password."""
        conn = get_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("""
                SELECT 'SECURITY', a.username
                FROM security_staff_accounts a
                JOIN security_staff s ON s.id = a.staff_id
                WHERE LOWER(a.username) = LOWER(?) OR TRIM(s.phone) = TRIM(?)

                UNION ALL

                SELECT 'SERVICE_STAFF', a.username
                FROM service_staff_accounts a
                JOIN society_service_staff s ON s.id = a.staff_id
                WHERE LOWER(a.username) = LOWER(?) OR TRIM(s.phone) = TRIM(?)
            """, (
                login_value,
                login_value,
                login_value,
                login_value,
            ))
            return cursor.fetchall()
        finally:
            conn.close()

    def _verify_society_staff(self, login_value, password):
        """Authenticate only against the account system owning the login."""
        matches = self._resolve_account_type(login_value)

        if not matches:
            return None

        groups = {str(row[0]).upper() for row in matches}
        if len(matches) > 1 or len(groups) > 1:
            raise ValueError(
                "This login matches more than one staff account. "
                "The Society Manager must assign a unique username or phone."
            )

        staff_group, account_username = matches[0]

        if staff_group == "SECURITY":
            security_staff = verify_security_staff_login(login_value, password)
            if security_staff is not None:
                return self._security_session(security_staff)
            return None

        service_staff = verify_service_staff_login(account_username, password)
        if service_staff is not None:
            return self._service_session(service_staff)
        return None

    def _record_login_activity(
        self,
        result,
        login_value,
        staff_id=None,
        staff_name=None,
        details=None,
    ):
        """Write login audit data without interrupting authentication."""
        try:
            if result == "SUCCESS" and staff_id is not None:
                log_staff_login(
                    staff_id=staff_id,
                    staff_name=staff_name,
                    gate="Main Gate",
                    result="SUCCESS",
                )
            else:
                safe_login = str(login_value or "").strip()
                activity_details = details or (
                    f"Failed Society Staff Portal login for: {safe_login}"
                )

                log_security_staff_activity(
                    staff_id=staff_id,
                    staff_name=staff_name or "Unverified Login",
                    action_type="LOGIN",
                    action_details=activity_details,
                    gate="Main Gate",
                    result=result,
                )

        except Exception as error:
            # Authentication remains available even if audit storage fails.
            print("Security staff login activity error:", error)

    def login(self):
        if self.login_in_progress:
            return

        login_value = self.login_entry.get().strip()
        password = self.password_entry.get()

        if not login_value:
            self._set_message("Please enter your username or phone number.", True)
            self.login_entry.focus_set()
            return

        if not password:
            self._set_message("Please enter your password.", True)
            self.password_entry.focus_set()
            return

        self._set_loading(True)
        self._set_message("Verifying your society staff account...")
        self.update_idletasks()

        try:
            create_security_staff_account_table()
            staff_session = self._verify_society_staff(login_value, password)

        except Exception as error:
            self._set_loading(False)
            self._set_message("Unable to access the staff account database.", True)
            self._record_login_activity(
                result="FAILED",
                login_value=login_value,
                details="Society Staff login database error",
            )
            messagebox.showerror(
                "Login Error",
                f"Society Staff login could not be completed.\n\n{error}",
            )
            return

        self._set_loading(False)

        if staff_session is None:
            self._record_login_activity(
                result="DENIED",
                login_value=login_value,
                details=(
                    "Society Staff login denied: invalid credentials, inactive staff, "
                    "or inactive account"
                ),
            )
            self.password_entry.delete(0, "end")
            self._set_message(
                "Invalid login details, or this staff account is inactive.",
                True,
            )
            self.password_entry.focus_set()
            return

        staff_id = staff_session.get("staff_id")
        staff_name = staff_session.get("name") or "Society Staff"
        staff_group = str(staff_session.get("staff_group") or "").upper()
        staff_type = staff_session.get("staff_type") or "Society Staff"
        account_status = str(
            staff_session.get("account_status") or ""
        ).upper()
        staff_status = str(
            staff_session.get("staff_status")
            or staff_session.get("status")
            or ""
        ).upper()

        if staff_group not in ("SECURITY", "SERVICE_STAFF"):
            self._record_login_activity(
                result="DENIED",
                login_value=login_value,
                staff_id=staff_id,
                staff_name=staff_name,
                details=f"Login denied for unauthorized staff group: {staff_group}",
            )
            self._set_message("This account does not have staff portal access.", True)
            messagebox.showerror(
                "Access Denied",
                "This account is not authorized to open the Society Staff Portal.",
            )
            return

        if account_status != "ACTIVE" or staff_status != "ACTIVE":
            self._record_login_activity(
                result="DENIED",
                login_value=login_value,
                staff_id=staff_id,
                staff_name=staff_name,
                details="Login denied because staff or account is inactive",
            )
            self._set_message("This staff profile or account is inactive.", True)
            messagebox.showerror(
                "Account Inactive",
                "Contact the Society Manager to reactivate this account.",
            )
            return

        # Preserve the existing Security Staff audit workflow. General
        # Service Staff activity will be recorded through its assigned-work
        # actions after the unified portal is upgraded.
        if staff_group == "SECURITY":
            self._record_login_activity(
                result="SUCCESS",
                login_value=login_value,
                staff_id=staff_id,
                staff_name=staff_name,
            )

        self._set_message(f"Login successful. Welcome, {staff_name}.")

        messagebox.showinfo(
            "Login Successful",
            (
                f"Welcome {staff_name}\n"
                f"Staff Type: {staff_type}\n"
                f"Group: {staff_group.replace('_', ' ').title()}"
            ),
        )

        self.open_security_portal(staff_session)

    def open_security_portal(self, staff_session):
        """Use a callback or open the existing role-aware staff portal."""
        if self.success_callback is not None:
            self.success_callback(staff_session)
            return

        try:
            # Local import prevents a circular import and allows this login
            # page to compile before the portal is added in the next step.
            from pages.security_staff_portal import show_security_staff_portal

            show_security_staff_portal(
                self.parent_frame,
                staff_session,
                logout_callback=self.back_callback,
            )

        except ImportError:
            messagebox.showwarning(
                "Portal Not Installed",
                (
                    "Login was successful, but pages/security_staff_portal.py "
                    "has not been added yet."
                ),
            )

        except Exception as error:
            messagebox.showerror(
                "Portal Error",
                f"Unable to open the Society Staff Portal.\n\n{error}",
            )

    def go_back(self):
        if callable(self.back_callback):
            self.back_callback()

    def open_registration_request(self):
        """Open the Manager-controlled Society Staff request form."""

        show_staff_registration_request(
            self.parent_frame,
            back_callback=lambda: show_security_staff_login(
                self.parent_frame,
                back_callback=self.back_callback,
                success_callback=self.success_callback,
            ),
        )


# ==========================================================
# STAFF REGISTRATION REQUEST PAGE
# ==========================================================

class StaffRegistrationRequestPage(ctk.CTkFrame):
    """Public request form; approval and activation remain Manager-only."""

    def __init__(self, parent, back_callback=None):
        super().__init__(parent, fg_color="transparent")

        self.parent_frame = parent
        self.back_callback = back_callback
        self.photo_source = ""
        self.id_proof_source = ""
        self.submission_in_progress = False

        self._build_page()
        self.after(150, self.name_entry.focus_set)

    # =====================================================
    # PAGE LAYOUT
    # =====================================================

    def _build_page(self):
        scroll = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            corner_radius=0,
            border_width=1,
            border_color=COLORS["border_soft"],
        )
        scroll.pack(fill="both", expand=True, padx=20, pady=20)

        card = ctk.CTkFrame(scroll, corner_radius=20,
                   fg_color=COLORS["surface"],
               )
        card.pack(fill="x", expand=True, padx=35, pady=15)

        ctk.CTkLabel(
            card,
            text="📝 Society Staff Registration Request",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=(28, 6))

        ctk.CTkLabel(
            card,
            text=(
                "Submit your details for Society Manager approval. "
                "This does not create an active account."
            ),
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
            wraplength=820,
            justify="center",
        ).pack(pady=(0, 18))

        notice = ctk.CTkFrame(card, fg_color=COLORS["surface_alt"], corner_radius=12)
        notice.pack(fill="x", padx=45, pady=(0, 20))

        ctk.CTkLabel(
            notice,
            text=(
                "Approval process: Manager review → Face capture → "
                "Account creation → Society Staff login"
            ),
            font=FONTS["body_bold"],
            text_color=COLORS["primary"],
            wraplength=780,
        ).pack(padx=18, pady=13)

        form = ctk.CTkFrame(card, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        form.pack(fill="x", padx=45, pady=(0, 10))
        form.grid_columnconfigure((0, 1), weight=1, uniform="registration")

        left = ctk.CTkFrame(form, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 12))

        right = ctk.CTkFrame(form, fg_color="transparent",
                    corner_radius=SIZES["corner"],
                )
        right.grid(row=0, column=1, sticky="nsew", padx=(12, 0))

        self.name_entry = self._create_entry(left, "Full Name *")
        self.phone_entry = self._create_entry(left, "Phone Number *")
        self.email_entry = self._create_entry(left, "Email Address")

        self._create_label(left, "Staff Group *")
        self.group_menu = ctk.CTkOptionMenu(
            left,
            values=["SERVICE_STAFF", "SECURITY"],
            height=42,
            command=self._change_staff_group,
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        )
        self.group_menu.set("SERVICE_STAFF")
        self.group_menu.pack(fill="x", pady=(0, 13))

        self._create_label(left, "Staff Type *")
        self.staff_type_menu = ctk.CTkOptionMenu(
            left,
            values=list(SERVICE_STAFF_TYPES),
            height=42,
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        )
        self.staff_type_menu.set(SERVICE_STAFF_TYPES[0])
        self.staff_type_menu.pack(fill="x", pady=(0, 13))

        self._create_label(right, "Skills / Experience *")
        self.skills_text = ctk.CTkTextbox(right, height=95,
                               fg_color=COLORS["surface_alt"],
                               text_color=COLORS["text"],
                               border_color=COLORS["border"],
                               font=FONTS["body"],
                           )
        self.skills_text.pack(fill="x", pady=(0, 13))

        self._create_label(right, "Address")
        self.address_text = ctk.CTkTextbox(right, height=80,
                                fg_color=COLORS["surface_alt"],
                                text_color=COLORS["text"],
                                border_color=COLORS["border"],
                                font=FONTS["body"],
                            )
        self.address_text.pack(fill="x", pady=(0, 13))

        self.photo_label = self._create_file_selector(
            right,
            "Profile Photo *",
            "Choose Photo",
            self.choose_photo,
        )

        self.id_proof_label = self._create_file_selector(
            right,
            "ID Proof (Optional)",
            "Choose ID Proof",
            self.choose_id_proof,
        )

        self.confirm_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            card,
            text=(
                "I confirm that these details are correct and understand "
                "that Manager approval is required."
            ),
            variable=self.confirm_var,
            font=FONTS["body"],
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            border_color=COLORS["border"],
            text_color=COLORS["text"],
        ).pack(padx=50, pady=(8, 10))

        self.message_label = ctk.CTkLabel(
            card,
            text="",
            font=FONTS["body"],
            wraplength=800,
            text_color=COLORS["text"],
        )
        self.message_label.pack(pady=(0, 8))

        actions = ctk.CTkFrame(card, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        actions.pack(pady=(5, 28))

        self.submit_button = ctk.CTkButton(
            actions,
            text="Submit Registration Request",
            width=260,
            height=44,
            font=FONTS["button"],
            command=self.submit_request,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            corner_radius=10,
        )
        self.submit_button.pack(side="left", padx=8)

        ctk.CTkButton(
            actions,
            text="Clear Form",
            width=150,
            height=44,
            fg_color=COLORS["card_hover"],
            hover_color=COLORS["border"],
            command=self.clear_form,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="left", padx=8)

        ctk.CTkButton(
            actions,
            text="← Back to Login",
            width=170,
            height=44,
            fg_color="transparent",
            border_width=1,
            border_color=COLORS["text_muted"],
            hover_color=COLORS["surface_alt"],
            command=self.go_back,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="left", padx=8)

    @staticmethod
    def _create_label(parent, text):
        ctk.CTkLabel(
            parent,
            text=text,
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(anchor="w", pady=(0, 5))

    def _create_entry(self, parent, label):
        self._create_label(parent, label)
        entry = ctk.CTkEntry(parent, height=42,
                    fg_color=COLORS["surface_alt"],
                    text_color=COLORS["text"],
                    border_color=COLORS["border"],
                    font=FONTS["body"],
                    placeholder_text_color=COLORS["text_muted"],
                )
        entry.pack(fill="x", pady=(0, 13))
        return entry

    def _create_file_selector(self, parent, label, button_text, command):
        self._create_label(parent, label)

        row = ctk.CTkFrame(parent, fg_color="transparent",
                  corner_radius=SIZES["corner"],
              )
        row.pack(fill="x", pady=(0, 13))

        file_label = ctk.CTkLabel(
            row,
            text="No file selected",
            anchor="w",
            width=240,
            text_color=COLORS["text_muted"],
            font=FONTS["body"],
        )
        file_label.pack(side="left", fill="x", expand=True)

        ctk.CTkButton(
            row,
            text=button_text,
            width=130,
            height=SIZES["button_height"],
            command=command,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right", padx=(8, 0))

        return file_label

    # =====================================================
    # FORM ACTIONS
    # =====================================================

    def _change_staff_group(self, group):
        if group == "SECURITY":
            values = list(SECURITY_STAFF_TYPES)
        else:
            values = list(SERVICE_STAFF_TYPES)

        self.staff_type_menu.configure(values=values)
        self.staff_type_menu.set(values[0])

    def choose_photo(self):
        path = filedialog.askopenfilename(
            title="Select Profile Photo",
            filetypes=[
                ("Image Files", "*.jpg *.jpeg *.png *.webp *.bmp"),
                ("All Files", "*.*"),
            ],
        )
        if path:
            self.photo_source = path
            self.photo_label.configure(
                text=os.path.basename(path),
                text_color=COLORS["success"],
            )

    def choose_id_proof(self):
        path = filedialog.askopenfilename(
            title="Select ID Proof",
            filetypes=[
                ("Documents", "*.jpg *.jpeg *.png *.pdf"),
                ("All Files", "*.*"),
            ],
        )
        if path:
            self.id_proof_source = path
            self.id_proof_label.configure(
                text=os.path.basename(path),
                text_color=COLORS["success"],
            )

    def _set_message(self, message, error=False):
        self.message_label.configure(
            text=message,
            text_color=COLORS["danger"] if error else COLORS["success"],
        )

    def _set_loading(self, loading):
        self.submission_in_progress = loading
        self.submit_button.configure(
            state="disabled" if loading else "normal",
            text="Submitting..." if loading else "Submit Registration Request",
        )

    @staticmethod
    def _validate_phone(phone):
        compact = phone.replace(" ", "").replace("-", "")
        digits = compact[1:] if compact.startswith("+") else compact
        return digits.isdigit() and 7 <= len(digits) <= 15

    @staticmethod
    def _copy_upload(source_path, phone, file_role):
        if not source_path:
            return ""
        if not os.path.isfile(source_path):
            raise ValueError(f"Selected {file_role} file no longer exists.")

        safe_phone = "".join(ch for ch in phone if ch.isdigit()) or "unknown"
        target_dir = os.path.join(REGISTRATION_UPLOAD_DIR, safe_phone)
        os.makedirs(target_dir, exist_ok=True)

        extension = os.path.splitext(source_path)[1].lower()
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        destination = os.path.join(
            target_dir,
            f"{file_role}_{timestamp}{extension}",
        )
        shutil.copy2(source_path, destination)
        return os.path.relpath(destination, PROJECT_ROOT)

    @staticmethod
    def _remove_copied_files(paths):
        for path in paths:
            if not path:
                continue
            absolute_path = (
                path if os.path.isabs(path) else os.path.join(PROJECT_ROOT, path)
            )
            try:
                if os.path.isfile(absolute_path):
                    os.remove(absolute_path)
            except OSError as error:
                print("Registration upload cleanup error:", error)

    def submit_request(self):
        if self.submission_in_progress:
            return

        full_name = self.name_entry.get().strip()
        phone = self.phone_entry.get().strip()
        email = self.email_entry.get().strip()
        staff_group = self.group_menu.get().strip()
        staff_type = self.staff_type_menu.get().strip()
        skills = self.skills_text.get("1.0", "end").strip()
        address = self.address_text.get("1.0", "end").strip()

        if not full_name:
            self._set_message("Please enter your full name.", True)
            self.name_entry.focus_set()
            return

        if not self._validate_phone(phone):
            self._set_message("Enter a valid phone number containing 7–15 digits.", True)
            self.phone_entry.focus_set()
            return

        if email and ("@" not in email or "." not in email.split("@")[-1]):
            self._set_message("Enter a valid email address or leave it empty.", True)
            self.email_entry.focus_set()
            return

        if not staff_type:
            self._set_message("Please select your staff type.", True)
            return

        if not skills:
            self._set_message("Please enter your skills or work experience.", True)
            self.skills_text.focus_set()
            return

        if not self.photo_source:
            self._set_message("Please select a profile photo.", True)
            return

        if not self.confirm_var.get():
            self._set_message("Confirm that your submitted details are correct.", True)
            return

        self._set_loading(True)
        self._set_message("Saving and submitting your request...")
        self.update_idletasks()

        copied_files = []

        try:
            photo_path = self._copy_upload(self.photo_source, phone, "photo")
            copied_files.append(photo_path)

            id_proof_path = self._copy_upload(
                self.id_proof_source,
                phone,
                "id_proof",
            )
            copied_files.append(id_proof_path)

            request_id = submit_staff_registration_request(
                full_name=full_name,
                phone=phone,
                email=email,
                staff_group=staff_group,
                staff_type=staff_type,
                skills=skills,
                address=address,
                photo_path=photo_path,
                id_proof_path=id_proof_path,
            )

        except Exception as error:
            self._remove_copied_files(copied_files)
            self._set_loading(False)
            self._set_message(str(error), True)
            messagebox.showerror(
                "Registration Request Failed",
                f"Unable to submit the registration request.\n\n{error}",
            )
            return

        self._set_loading(False)
        self._set_message(f"Request #{request_id} submitted successfully.")

        messagebox.showinfo(
            "Request Submitted",
            (
                f"Your registration request #{request_id} was submitted.\n\n"
                "The Society Manager will review it. After approval, you "
                "must complete face registration before receiving login access."
            ),
        )

        self.go_back()

    def clear_form(self):
        self.name_entry.delete(0, "end")
        self.phone_entry.delete(0, "end")
        self.email_entry.delete(0, "end")
        self.group_menu.set("SERVICE_STAFF")
        self._change_staff_group("SERVICE_STAFF")
        self.skills_text.delete("1.0", "end")
        self.address_text.delete("1.0", "end")
        self.photo_source = ""
        self.id_proof_source = ""
        self.photo_label.configure(
            text="No file selected",
            text_color=COLORS["text_muted"],
        )
        self.id_proof_label.configure(
            text="No file selected",
            text_color=COLORS["text_muted"],
        )
        self.confirm_var.set(False)
        self._set_message("")
        self.name_entry.focus_set()

    def go_back(self):
        if callable(self.back_callback):
            self.back_callback()


# ==========================================================
# PUBLIC PAGE FUNCTION
# ==========================================================

def show_security_staff_login(
    main_frame,
    back_callback=None,
    success_callback=None,
):
    """Clear main_frame and display the unified Society Staff login screen."""
    for widget in main_frame.winfo_children():
        widget.destroy()

    page = SecurityStaffLoginPage(
        main_frame,
        back_callback=back_callback,
        success_callback=success_callback,
    )
    page.pack(fill="both", expand=True)
    return page


def show_staff_registration_request(
    main_frame,
    back_callback=None,
):
    """Clear main_frame and display the public registration-request form."""

    for widget in main_frame.winfo_children():
        widget.destroy()

    page = StaffRegistrationRequestPage(
        main_frame,
        back_callback=back_callback,
    )
    page.pack(fill="both", expand=True)
    return page


# Compatibility aliases for alternative imports.
SocietyStaffLoginPage = SecurityStaffLoginPage
SocietyStaffRegistrationRequestPage = StaffRegistrationRequestPage
show_society_staff_login = show_security_staff_login
show_staff_login = show_security_staff_login
show_guard_login = show_security_staff_login
show_society_staff_registration = show_staff_registration_request
show_staff_registration = show_staff_registration_request
