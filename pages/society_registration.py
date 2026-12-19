"""Professional Society & First Manager Unified Onboarding."""

import sqlite3
from tkinter import messagebox
import customtkinter as ctk

from database.society_db import register_society_with_manager
from database.society_admin_account_db import hash_admin_password, validate_admin_password
from ui.theme import COLORS, FONTS, button_style


class SocietyRegistration(ctk.CTkFrame):
    """Clean, centered card modal creating Society, Manager and Security PINs together."""

    def __init__(self, parent, back_callback=None, created_callback=None, database_path=None):
        super().__init__(parent, fg_color=COLORS["app_bg"])
        self.database_path = database_path
        self.back_callback = back_callback
        self.created_callback = created_callback
        self.entries = {}

        # Centering layout (wrapper sits centered horizontally & vertically)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Centered container frame (does NOT stretch edge-to-edge)
        container = ctk.CTkFrame(self, fg_color="transparent")
        container.grid(row=0, column=0, padx=20, pady=16)

        # Sleek, bounded card
        card = ctk.CTkFrame(
            container,
            fg_color=COLORS["surface"],
            corner_radius=20,
            border_width=1,
            border_color=COLORS["border"],
            width=620,
        )
        card.pack()

        # Card Header with Back button and badge
        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=28, pady=(20, 8))

        if callable(back_callback):
            ctk.CTkButton(
                header,
                text="← Back to Society Selection",
                command=back_callback,
                height=32,
                font=("Segoe UI", 11, "bold"),
                fg_color=COLORS["surface_alt"],
                hover_color=COLORS["card_hover"],
                border_width=1,
                border_color=COLORS["border"],
                text_color=COLORS["text"],
                corner_radius=8,
            ).pack(side="left")

        badge = ctk.CTkFrame(
            header,
            fg_color=COLORS["surface_alt"],
            corner_radius=10,
            border_width=1,
            border_color=COLORS["border"],
        )
        badge.pack(side="right")
        ctk.CTkLabel(
            badge,
            text=" INITIAL SETUP ",
            font=("Segoe UI", 9, "bold"),
            text_color=COLORS["primary_soft"],
        ).pack(padx=8, pady=2)

        # Title & Subtitle inside card
        ctk.CTkLabel(
            card,
            text="Register New Residential Society",
            font=("Segoe UI", 19, "bold"),
            text_color=COLORS["text"],
        ).pack(padx=28, pady=(4, 2))

        ctk.CTkLabel(
            card,
            text="Initialize society profile, first manager account & security access PINs",
            font=("Segoe UI", 11),
            text_color=COLORS["text_secondary"],
        ).pack(padx=28, pady=(0, 10))

        # Compact Scrollable form container
        scroll = ctk.CTkScrollableFrame(
            card,
            fg_color="transparent",
            width=540,
            height=490,
        )
        scroll.pack(padx=24, pady=(0, 20))
        scroll.grid_columnconfigure(0, weight=1)
        scroll.grid_columnconfigure(1, weight=1)

        # Information Card
        intro_frame = ctk.CTkFrame(scroll, fg_color=COLORS["surface_alt"], corner_radius=10)
        intro_frame.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 12))

        intro_text = (
            "ℹ️  All credentials and PINs are initialized together in a single verified transaction.\n"
            "• Society PIN: 6-digit access code for staff and manager desktop portals.\n"
            "• Gate Camera PIN: 6-digit confidential code for guard gate cameras."
        )
        ctk.CTkLabel(
            intro_frame,
            text=intro_text,
            font=("Segoe UI", 11),
            text_color=COLORS["text_secondary"],
            justify="left",
            wraplength=500,
        ).pack(padx=14, pady=10, anchor="w")

        current_row = 1

        # Section 1: Society Details
        current_row = self._add_section_header(scroll, "🏢  RESIDENTIAL SOCIETY INFORMATION", current_row)
        current_row = self._add_full_row(scroll, "society_name", "Society Name *", "e.g. Royal Palms Residency", False, current_row)
        current_row = self._add_full_row(scroll, "address", "Postal Address (Optional)", "e.g. Sector 12, Expressway", False, current_row)

        # Section 2: Manager Account
        current_row = self._add_section_header(scroll, "👤  FIRST MANAGER ACCOUNT", current_row)
        current_row = self._add_full_row(scroll, "manager_name", "First Manager Full Name *", "e.g. Rahul Sharma", False, current_row)
        current_row = self._add_full_row(scroll, "username", "Manager Username * (4+ characters, no spaces)", "e.g. rahul_admin", False, current_row)
        current_row = self._add_two_col_row(
            scroll,
            ("email", "Manager Email (Optional)", "e.g. admin@society.com", False),
            ("phone", "Manager Phone (Optional)", "e.g. 9876543210", False),
            current_row,
        )
        current_row = self._add_two_col_row(
            scroll,
            ("password", "Manager Password *", "••••••••", True),
            ("confirm_password", "Confirm Password *", "••••••••", True),
            current_row,
        )

        # Section 3: Security PINs
        current_row = self._add_section_header(scroll, "🔑  SECURITY ACCESS PINS", current_row)
        current_row = self._add_two_col_row(
            scroll,
            ("society_pin", "Society PIN * (6 digits)", "••••••", True),
            ("confirm_society_pin", "Confirm Society PIN *", "••••••", True),
            current_row,
        )
        current_row = self._add_two_col_row(
            scroll,
            ("camera_pin", "Gate Camera PIN * (Diff 6 digits)", "••••••", True),
            ("confirm_camera_pin", "Confirm Gate PIN *", "••••••", True),
            current_row,
        )

        # Status Message
        self.status = ctk.CTkLabel(
            scroll,
            text="",
            font=("Segoe UI", 11),
            wraplength=500,
            text_color=COLORS["danger"],
            justify="center",
        )
        self.status.grid(row=current_row, column=0, columnspan=2, padx=10, pady=6)
        current_row += 1

        # Submit Button
        self.save_button = ctk.CTkButton(
            scroll,
            text="Create Society & First Manager Account",
            command=self._create,
            height=42,
            font=("Segoe UI", 13, "bold"),
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color="#FFFFFF",
            corner_radius=10,
        )
        self.save_button.grid(row=current_row, column=0, columnspan=2, sticky="ew", padx=10, pady=(6, 16))

    def _add_section_header(self, parent, text, row):
        lbl = ctk.CTkLabel(
            parent,
            text=text,
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["primary_soft"],
            anchor="w",
        )
        lbl.grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(14, 4))
        return row + 1

    def _add_full_row(self, parent, key, label, placeholder, secret, row):
        ctk.CTkLabel(
            parent,
            text=label,
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=row, column=0, columnspan=2, sticky="w", padx=10, pady=(2, 1))
        row += 1

        entry = ctk.CTkEntry(
            parent,
            placeholder_text=placeholder,
            height=38,
            show="•" if secret else "",
            font=("Segoe UI", 12),
            fg_color=COLORS["surface"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            corner_radius=8,
        )
        entry.grid(row=row, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 6))
        self.entries[key] = entry
        return row + 1

    def _add_two_col_row(self, parent, left_field, right_field, row):
        l_key, l_label, l_ph, l_secret = left_field
        r_key, r_label, r_ph, r_secret = right_field

        # Labels
        ctk.CTkLabel(
            parent,
            text=l_label,
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=row, column=0, sticky="w", padx=(10, 6), pady=(2, 1))

        ctk.CTkLabel(
            parent,
            text=r_label,
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=row, column=1, sticky="w", padx=(6, 10), pady=(2, 1))
        row += 1

        # Inputs
        l_entry = ctk.CTkEntry(
            parent,
            placeholder_text=l_ph,
            height=38,
            show="•" if l_secret else "",
            font=("Segoe UI", 12),
            fg_color=COLORS["surface"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            corner_radius=8,
        )
        l_entry.grid(row=row, column=0, sticky="ew", padx=(10, 6), pady=(0, 6))
        self.entries[l_key] = l_entry

        r_entry = ctk.CTkEntry(
            parent,
            placeholder_text=r_ph,
            height=38,
            show="•" if r_secret else "",
            font=("Segoe UI", 12),
            fg_color=COLORS["surface"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            corner_radius=8,
        )
        r_entry.grid(row=row, column=1, sticky="ew", padx=(6, 10), pady=(0, 6))
        self.entries[r_key] = r_entry

        return row + 1

    def _values(self):
        return {key: widget.get().strip() for key, widget in self.entries.items()}

    def _clear_secrets(self):
        secret_keys = (
            "password",
            "confirm_password",
            "society_pin",
            "confirm_society_pin",
            "camera_pin",
            "confirm_camera_pin",
        )
        for key in secret_keys:
            if key in self.entries:
                self.entries[key].delete(0, "end")

    def _create(self):
        values = self._values()
        try:
            required = (
                "society_name",
                "manager_name",
                "username",
                "password",
                "confirm_password",
                "society_pin",
                "confirm_society_pin",
                "camera_pin",
                "confirm_camera_pin",
            )
            if any(not values.get(key) for key in required):
                raise ValueError("Please complete all required fields marked with *.")

            if values["password"] != values["confirm_password"]:
                raise ValueError("Manager password confirmation does not match.")

            valid, message = validate_admin_password(values["password"])
            if not valid:
                raise ValueError(message)

            if values["society_pin"] != values["confirm_society_pin"]:
                raise ValueError("Society PIN confirmation does not match.")

            if values["camera_pin"] != values["confirm_camera_pin"]:
                raise ValueError("Gate Camera PIN confirmation does not match.")

            for key in ("society_pin", "camera_pin"):
                pin_val = values[key]
                if len(pin_val) != 6 or not pin_val.isdigit():
                    lbl = "Society PIN" if key == "society_pin" else "Gate Camera PIN"
                    raise ValueError(f"{lbl} must contain exactly 6 digits.")

            if values["society_pin"] == values["camera_pin"]:
                raise ValueError("Society PIN and Gate Camera PIN must be different.")

            self.save_button.configure(state="disabled")
            result = register_society_with_manager(
                name=values["society_name"],
                address=values["address"],
                manager_name=values["manager_name"],
                username=values["username"],
                password_hash=hash_admin_password(values["password"]),
                society_pin=values["society_pin"],
                camera_pin=values["camera_pin"],
                email=values["email"],
                phone=values["phone"],
                database_path=self.database_path,
            )

            self._clear_secrets()
            society = result["society"]

            messagebox.showinfo(
                "Society Created Successfully",
                f"🎉 Welcome to Sentinel AI!\n\n"
                f"Society Name: {society['name']}\n"
                f"Unique Society Code: {society['society_code']}\n"
                f"First Manager: {values['username']} ({values['manager_name']})\n\n"
                f"Your society is fully initialized and operational. You can now unlock portals using your 6-digit Society PIN.",
                parent=self,
            )

            if callable(self.created_callback):
                self.created_callback(society)

        except (sqlite3.Error, OSError, ValueError, RuntimeError) as error:
            self.status.configure(text=str(error), text_color=COLORS["danger"])
        finally:
            self.save_button.configure(state="normal")
            values.clear()


def show_society_registration(
    parent,
    back_callback=None,
    created_callback=None,
    database_path=None,
):
    frame = SocietyRegistration(parent, back_callback, created_callback, database_path)
    frame.pack(fill="both", expand=True)
    return frame
