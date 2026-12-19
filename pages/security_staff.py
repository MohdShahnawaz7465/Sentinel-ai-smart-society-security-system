"""Security Staff management page for Sentinel AI.

Project destination:
    pages/security_staff.py
"""

import os
import shutil
from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image

from database.security_staff_db import (
    activate_security_staff,
    add_security_staff,
    deactivate_security_staff,
    delete_security_staff,
    get_all_security_staff,
    get_security_staff_by_id,
    security_staff_counts,
    update_security_staff,
)
from database.security_staff_account_db import (
    activate_security_staff_account,
    create_security_staff_account,
    create_security_staff_account_table,
    deactivate_security_staff_account,
    delete_security_staff_account,
    get_security_staff_account,
    lock_security_staff_account,
    reset_security_staff_password,
    update_security_staff_account,
)
from database.society_admin_account_db import (
    safe_log_current_admin_activity,
)
from database.attachment_scope import (
    remove_society_attachment,
    resolve_society_attachment,
    store_society_attachment,
)
from database.service_staff_db import (
    SERVICE_STAFF_TYPES,
    activate_service_staff,
    add_service_staff,
    deactivate_service_staff,
    delete_service_staff,
    get_all_service_staff,
    get_service_staff_by_id,
    service_staff_counts,
    update_service_staff,
)
from database.service_staff_account_db import (
    activate_service_staff_account,
    create_service_staff_account,
    deactivate_service_staff_account,
    delete_service_staff_account,
    get_service_staff_account,
    reset_service_staff_password,
)
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAFF_PHOTO_DIR = os.path.join(PROJECT_ROOT, "uploads", "security_staff")
SERVICE_PHOTO_DIR = os.path.join(PROJECT_ROOT, "uploads", "service_staff")

STATUS_OPTIONS = ("ALL", "ACTIVE", "INACTIVE")
SHIFT_OPTIONS = (
    "General",
    "Morning",
    "Evening",
    "Night",
)


def _safe_filename(value):
    """Return a filesystem-safe short name."""
    cleaned = "".join(
        character if character.isalnum() or character in ("-", "_") else "_"
        for character in str(value).strip()
    )
    return cleaned.strip("_") or "security_staff"


def _project_relative_path(path):
    """Store project files as relative paths when possible."""
    absolute_path = os.path.abspath(path)

    try:
        if os.path.commonpath((PROJECT_ROOT, absolute_path)) == PROJECT_ROOT:
            return os.path.relpath(absolute_path, PROJECT_ROOT)
    except ValueError:
        pass

    return absolute_path


def _resolve_path(path, category):
    """Resolve a staff photo only inside this society's managed folders."""
    if not path:
        return ""
    categories = [category, "staff_registration_upload"]
    for item in categories:
        try:
            return str(resolve_society_attachment(path, item, require_exists=True))
        except (PermissionError, FileNotFoundError, ValueError, OSError):
            continue
    return ""


def _copy_staff_photo(source_path, staff_name):
    """Copy a security-staff image into the selected society's photo folder."""
    return store_society_attachment(
        source_path,
        "security_staff_photo",
        prefix=_safe_filename(staff_name),
        allowed_extensions=(".jpg", ".jpeg", ".png", ".webp", ".bmp"),
        max_bytes=10 * 1024 * 1024,
    )


def _copy_service_staff_photo(source_path, staff_name):
    """Copy a service-staff image into the selected society's photo folder."""
    return store_society_attachment(
        source_path,
        "service_staff_photo",
        prefix=_safe_filename(staff_name),
        allowed_extensions=(".jpg", ".jpeg", ".png", ".webp", ".bmp"),
        max_bytes=10 * 1024 * 1024,
    )


class SecurityStaffPage(ctk.CTkFrame):
    """Complete administrator page for security-staff records."""

    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")

        self.selected_staff_id = None
        self.selected_photo_source = ""
        self.existing_photo_path = ""
        self.photo_image = None
        self.current_filter = "ALL"

        self._build_header()
        self._build_statistics()
        self._build_toolbar()
        self._build_content()
        self.load_staff()
        apply_button_consistency(self)

    # =====================================================
    # PAGE LAYOUT
    # =====================================================

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=25, pady=(20, 8))

        heading_group = ctk.CTkFrame(header, fg_color="transparent")
        heading_group.pack(side="left")

        ctk.CTkLabel(
            heading_group,
            text="Security Staff Management",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")

        ctk.CTkLabel(
            heading_group,
            text="Register staff, manage shifts, photos and account status",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(3, 0))

        ctk.CTkButton(
            header,
            text="↻ Refresh",
            width=110,
            height=36,
            command=self.load_staff,
        ).pack(side="right", padx=5)

    def _build_statistics(self):
        self.statistics_frame = ctk.CTkFrame(self, **frame_style("card"))
        self.statistics_frame.pack(fill="x", padx=25, pady=8)

        self.total_label = self._create_stat_card(
            self.statistics_frame,
            "Total Staff",
            "0",
            "#0F172A",
        )
        self.active_label = self._create_stat_card(
            self.statistics_frame,
            "Active",
            "0",
            "#16A34A",
        )
        self.inactive_label = self._create_stat_card(
            self.statistics_frame,
            "Inactive",
            "0",
            "#DC2626",
        )

    def _create_stat_card(self, parent, title, value, color):
        card = ctk.CTkFrame(parent, **frame_style("subtle"))
        card.pack(side="left", fill="x", expand=True, padx=7, pady=10)

        ctk.CTkLabel(
            card,
            text=title,
            font=("Segoe UI", 13),
            text_color=COLORS["text_secondary"],
        ).pack(pady=(10, 2))

        value_label = ctk.CTkLabel(
            card,
            text=value,
            font=("Segoe UI", 25, "bold"),
            text_color=color,
        )
        value_label.pack(pady=(0, 10))
        return value_label

    def _build_toolbar(self):
        toolbar = ctk.CTkFrame(self, **frame_style("card"))
        toolbar.pack(fill="x", padx=25, pady=8)

        self.search_entry = ctk.CTkEntry(
            toolbar,
            width=310,
            height=40,
            placeholder_text="Search name, phone or shift",
        )
        self.search_entry.pack(side="left", padx=(12, 7), pady=12)
        self.search_entry.bind("<Return>", lambda _event: self.load_staff())
        self.search_entry.bind("<KeyRelease>", self._schedule_search)

        ctk.CTkButton(
            toolbar,
            text="Search",
            width=90,
            height=40,
            command=self.load_staff,
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            toolbar,
            text="Clear",
            width=80,
            height=40,
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["card_hover"],
            command=self.clear_search,
        ).pack(side="left", padx=5)

        self.filter_menu = ctk.CTkOptionMenu(
            toolbar,
            values=list(STATUS_OPTIONS),
            width=130,
            height=40,
            command=self.change_filter,
        )
        self.filter_menu.set("ALL")
        self.filter_menu.pack(side="right", padx=12, pady=12)

        ctk.CTkLabel(
            toolbar,
            text="Status:",
            font=("Segoe UI", 13, "bold"),
        ).pack(side="right", padx=(5, 0))

    def _build_content(self):
        content = ctk.CTkFrame(self, fg_color="transparent")
        content.pack(fill="both", expand=True, padx=25, pady=(8, 20))

        self._build_form(content)

        self.list_frame = ctk.CTkScrollableFrame(
            content,
            label_text="Registered Security Staff",
            label_font=("Segoe UI", 16, "bold"),
        )
        self.list_frame.pack(
            side="left",
            fill="both",
            expand=True,
            padx=(10, 0),
        )

    def _build_form(self, parent):
        form = ctk.CTkFrame(parent, width=355, **frame_style("card"))
        form.pack(side="left", fill="y", padx=(0, 10))
        form.pack_propagate(False)

        self.form_title = ctk.CTkLabel(
            form,
            text="Add Security Staff",
            font=("Segoe UI", 20, "bold"),
        )
        self.form_title.pack(pady=(18, 12))

        self.photo_preview = ctk.CTkLabel(
            form,
            text="No Photo\nSelected",
            width=125,
            height=110,
            corner_radius=10,
            fg_color=COLORS["surface_alt"],
        )
        self.photo_preview.pack(pady=(0, 8))

        ctk.CTkButton(
            form,
            text="Choose Photo",
            width=145,
            height=32,
            command=self.choose_photo,
        ).pack(pady=(0, 12))

        self.name_entry = self._form_entry(form, "Full Name *")
        self.phone_entry = self._form_entry(form, "Phone Number")

        ctk.CTkLabel(
            form,
            text="Duty Shift",
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w", padx=25, pady=(7, 3))

        self.shift_menu = ctk.CTkComboBox(
            form,
            values=list(SHIFT_OPTIONS),
            width=305,
            height=38,
        )
        self.shift_menu.set("General")
        self.shift_menu.pack(padx=25, pady=(0, 5))

        ctk.CTkLabel(
            form,
            text="Status",
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w", padx=25, pady=(7, 3))

        self.status_menu = ctk.CTkOptionMenu(
            form,
            values=["ACTIVE", "INACTIVE"],
            width=305,
            height=38,
        )
        self.status_menu.set("ACTIVE")
        self.status_menu.pack(padx=25, pady=(0, 13))

        self.save_button = ctk.CTkButton(
            form,
            text="＋ Add Staff",
            width=145,
            height=40,
            fg_color="#16A34A",
            hover_color="#15803D",
            command=self.save_staff,
        )
        self.save_button.pack(side="left", padx=(25, 5), pady=8)

        ctk.CTkButton(
            form,
            text="Reset",
            width=145,
            height=40,
            fg_color="#4B5563",
            hover_color="#374151",
            command=self.reset_form,
        ).pack(side="right", padx=(5, 25), pady=8)

    def _form_entry(self, parent, placeholder):
        entry = ctk.CTkEntry(
            parent,
            width=305,
            height=38,
            placeholder_text=placeholder,
        )
        entry.pack(padx=25, pady=6)
        return entry

    # =====================================================
    # SEARCH / FILTER
    # =====================================================

    def _schedule_search(self, _event=None):
        previous_job = getattr(self, "search_job", None)

        if previous_job:
            self.after_cancel(previous_job)

        self.search_job = self.after(350, self.load_staff)

    def clear_search(self):
        self.search_entry.delete(0, "end")
        self.load_staff()

    def change_filter(self, selected_status):
        self.current_filter = selected_status
        self.load_staff()

    # =====================================================
    # PHOTO MANAGEMENT
    # =====================================================

    def choose_photo(self):
        selected = filedialog.askopenfilename(
            title="Select Security Staff Photo",
            filetypes=(
                ("Image Files", "*.jpg *.jpeg *.png *.webp *.bmp"),
                ("All Files", "*.*"),
            ),
        )

        if not selected:
            return

        self.selected_photo_source = selected
        self.show_photo_preview(selected)

    def show_photo_preview(self, path):
        resolved = _resolve_path(path, "security_staff_photo")
        if not resolved and self.selected_photo_source and os.path.abspath(path) == os.path.abspath(self.selected_photo_source):
            resolved = path if os.path.isfile(path) else ""

        if not resolved or not os.path.isfile(resolved):
            self.photo_image = None
            self.photo_preview.configure(image=None, text="No Photo\nSelected")
            return

        try:
            with Image.open(resolved) as source_image:
                preview_image = source_image.convert("RGB").copy()

            self.photo_image = ctk.CTkImage(
                light_image=preview_image,
                dark_image=preview_image,
                size=(110, 100),
            )
            self.photo_preview.configure(image=self.photo_image, text="")

        except Exception as error:
            print("Security staff photo preview error:", error)
            self.photo_image = None
            self.photo_preview.configure(image=None, text="Invalid Photo")

    # =====================================================
    # SAVE / EDIT FORM
    # =====================================================

    def save_staff(self):
        name = self.name_entry.get().strip()
        phone = self.phone_entry.get().strip()
        shift = self.shift_menu.get().strip()
        status = self.status_menu.get().strip().upper()

        if not name:
            messagebox.showwarning("Missing Name", "Please enter the staff name.")
            self.name_entry.focus()
            return

        if phone and not self._valid_phone(phone):
            messagebox.showwarning(
                "Invalid Phone",
                "Phone may contain digits, spaces, +, - and parentheses only.",
            )
            self.phone_entry.focus()
            return

        copied_photo = ""

        try:
            if self.selected_photo_source:
                copied_photo = _copy_staff_photo(
                    self.selected_photo_source,
                    name,
                )

            photo = copied_photo or self.existing_photo_path

            if self.selected_staff_id is None:
                staff_id = add_security_staff(
                    name=name,
                    phone=phone,
                    shift=shift,
                    photo=photo,
                    status=status,
                )
                safe_log_current_admin_activity(
                    "SECURITY_STAFF_CREATED",
                    f"Created security staff profile for {name}.",
                    target_type="SECURITY_STAFF",
                    target_id=staff_id,
                )
                messagebox.showinfo(
                    "Staff Added",
                    f"{name} was registered successfully.\nStaff ID: {staff_id}",
                )
            else:
                updated = update_security_staff(
                    staff_id=self.selected_staff_id,
                    name=name,
                    phone=phone,
                    shift=shift,
                    photo=photo,
                    status=status,
                )

                if not updated:
                    raise ValueError("The selected security staff record was not found.")

                safe_log_current_admin_activity(
                    "SECURITY_STAFF_UPDATED",
                    f"Updated security staff profile for {name}.",
                    target_type="SECURITY_STAFF",
                    target_id=self.selected_staff_id,
                )

                messagebox.showinfo(
                    "Staff Updated",
                    f"{name}'s details were updated successfully.",
                )

            self.reset_form()
            self.load_staff()

        except Exception as error:
            if copied_photo:
                try:
                    remove_society_attachment(
                        copied_photo, "security_staff_photo"
                    )
                except Exception as cleanup_error:
                    print("Security staff photo cleanup error:", cleanup_error)

            messagebox.showerror("Unable to Save", str(error))

    @staticmethod
    def _valid_phone(phone):
        allowed = set("0123456789+()- ")
        return all(character in allowed for character in phone)

    def edit_staff(self, staff_id):
        try:
            staff = get_security_staff_by_id(staff_id)
        except Exception as error:
            messagebox.showerror("Database Error", str(error))
            return

        if staff is None:
            messagebox.showwarning("Not Found", "Security staff record was not found.")
            self.load_staff()
            return

        (
            staff_id,
            name,
            phone,
            shift,
            photo,
            status,
            _created_time,
        ) = staff

        self.reset_form()
        self.selected_staff_id = staff_id
        self.existing_photo_path = photo or ""

        self.name_entry.insert(0, name or "")
        self.phone_entry.insert(0, phone or "")
        self.shift_menu.set(shift or "General")
        self.status_menu.set((status or "ACTIVE").upper())

        self.form_title.configure(text=f"Edit Staff #{staff_id}")
        self.save_button.configure(
            text="Update Staff",
            fg_color="#0F172A",
            hover_color="#1E293B",
        )
        self.show_photo_preview(self.existing_photo_path)

    def reset_form(self):
        self.selected_staff_id = None
        self.selected_photo_source = ""
        self.existing_photo_path = ""
        self.photo_image = None

        self.name_entry.delete(0, "end")
        self.phone_entry.delete(0, "end")
        self.shift_menu.set("General")
        self.status_menu.set("ACTIVE")
        self.photo_preview.configure(image=None, text="No Photo\nSelected")
        self.form_title.configure(text="Add Security Staff")
        self.save_button.configure(
            text="＋ Add Staff",
            fg_color="#16A34A",
            hover_color="#15803D",
        )

    # =====================================================
    # LOAD STAFF CARDS
    # =====================================================

    def load_staff(self):
        self.search_job = None

        for widget in self.list_frame.winfo_children():
            widget.destroy()

        try:
            counts = security_staff_counts()
            staff_records = get_all_security_staff(
                status=self.current_filter,
                keyword=self.search_entry.get().strip(),
            )
        except Exception as error:
            messagebox.showerror("Database Error", str(error))
            return

        self.total_label.configure(text=str(counts["ALL"]))
        self.active_label.configure(text=str(counts["ACTIVE"]))
        self.inactive_label.configure(text=str(counts["INACTIVE"]))

        if not staff_records:
            ctk.CTkLabel(
                self.list_frame,
                text=(
                    "No security staff records found.\n"
                    "Change the search/filter or add a staff member."
                ),
                font=("Segoe UI", 15),
                justify="center",
            ).pack(pady=70)
            return

        for staff in staff_records:
            self._create_staff_card(staff)

    def _create_staff_card(self, staff):
        (
            staff_id,
            name,
            phone,
            shift,
            photo,
            status,
            created_time,
        ) = staff

        normalized_status = (status or "ACTIVE").upper()
        active = normalized_status == "ACTIVE"

        card = ctk.CTkFrame(self.list_frame, **frame_style("card"))
        card.pack(fill="x", padx=8, pady=7)

        image_frame = ctk.CTkFrame(
            card,
            width=88,
            height=88,
            fg_color="#30343B",
            corner_radius=10,
        )
        image_frame.pack(side="left", padx=(12, 10), pady=12)
        image_frame.pack_propagate(False)

        photo_label = ctk.CTkLabel(
            image_frame,
            text="",
            font=("Segoe UI Emoji", 32),
        )
        photo_label.pack(fill="both", expand=True)

        resolved_photo = _resolve_path(photo, "security_staff_photo")
        if resolved_photo and os.path.isfile(resolved_photo):
            try:
                with Image.open(resolved_photo) as source_image:
                    staff_image_data = source_image.convert("RGB").copy()

                staff_image = ctk.CTkImage(
                    light_image=staff_image_data,
                    dark_image=staff_image_data,
                    size=(78, 78),
                )
                photo_label.configure(image=staff_image, text="")
                photo_label.image = staff_image
            except Exception as error:
                print("Security staff card photo error:", error)

        details = ctk.CTkFrame(card, fg_color="transparent")
        details.pack(side="left", fill="both", expand=True, pady=11)

        heading = ctk.CTkFrame(details, fg_color="transparent")
        heading.pack(fill="x")

        ctk.CTkLabel(
            heading,
            text=f"{name}  •  ID {staff_id}",
            font=("Segoe UI", 17, "bold"),
        ).pack(side="left")

        ctk.CTkLabel(
            heading,
            text=normalized_status,
            font=("Segoe UI", 11, "bold"),
            text_color="#22C55E" if active else "#EF4444",
        ).pack(side="left", padx=12)

        ctk.CTkLabel(
            details,
            text=(
                f"Phone: {phone or '-'}\n"
                f"Shift: {shift or '-'}\n"
                f"Registered: {created_time or '-'}"
            ),
            font=("Segoe UI", 13),
            justify="left",
            anchor="w",
        ).pack(anchor="w", pady=(5, 0))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(side="right", padx=10, pady=10)

        ctk.CTkButton(
            actions,
            text="Edit",
            width=92,
            height=31,
            command=lambda sid=staff_id: self.edit_staff(sid),
        ).pack(pady=3)

        ctk.CTkButton(
            actions,
            text="Account",
            width=92,
            height=31,
            fg_color="#0F172A",
            hover_color="#1E293B",
            command=lambda sid=staff_id, staff_name=name: self.manage_staff_account(
                sid,
                staff_name,
            ),
        ).pack(pady=3)

        if active:
            ctk.CTkButton(
                actions,
                text="Deactivate",
                width=92,
                height=31,
                fg_color="#D97706",
                hover_color="#B45309",
                command=lambda sid=staff_id, staff_name=name: self.change_status(
                    sid,
                    staff_name,
                    False,
                ),
            ).pack(pady=3)
        else:
            ctk.CTkButton(
                actions,
                text="Activate",
                width=92,
                height=31,
                fg_color="#16A34A",
                hover_color="#15803D",
                command=lambda sid=staff_id, staff_name=name: self.change_status(
                    sid,
                    staff_name,
                    True,
                ),
            ).pack(pady=3)

        ctk.CTkButton(
            actions,
            text="Delete",
            width=92,
            height=31,
            fg_color="#DC2626",
            hover_color="#B91C1C",
            command=lambda sid=staff_id, staff_name=name: self.remove_staff(
                sid,
                staff_name,
            ),
        ).pack(pady=3)

    # =====================================================
    # SECURITY STAFF LOGIN ACCOUNT
    # =====================================================

    def manage_staff_account(self, staff_id, staff_name):
        """Create or manage the selected guard's login account."""
        try:
            create_security_staff_account_table()
            account = get_security_staff_account(staff_id)
        except Exception as error:
            messagebox.showerror("Account Database Error", str(error))
            return

        window = ctk.CTkToplevel(self)
        window.title(f"Security Account - {staff_name}")
        window.geometry("550x690")
        window.resizable(False, False)
        window.transient(self.winfo_toplevel())
        window.grab_set()
        window.after(100, window.lift)

        ctk.CTkLabel(
            window,
            text="Security Staff Login Account",
            font=("Segoe UI", 23, "bold"),
        ).pack(pady=(22, 5))

        ctk.CTkLabel(
            window,
            text=f"{staff_name}  •  Staff ID {staff_id}",
            font=("Segoe UI", 14),
            text_color="#AAB2C0",
        ).pack(pady=(0, 16))

        if account is None:
            self._build_create_account_form(
                window,
                staff_id,
                staff_name,
            )
        else:
            self._build_manage_account_form(
                window,
                staff_id,
                staff_name,
                account,
            )

    def _build_create_account_form(self, window, staff_id, staff_name):
        card = ctk.CTkFrame(window, corner_radius=15)
        card.pack(fill="both", expand=True, padx=35, pady=(5, 25))

        ctk.CTkLabel(
            card,
            text="Create Login Account",
            font=("Segoe UI", 19, "bold"),
        ).pack(pady=(22, 6))

        ctk.CTkLabel(
            card,
            text=(
                "This guard does not have a portal account yet.\n"
                "Create a username and temporary password."
            ),
            font=("Segoe UI", 12),
            justify="center",
            text_color="#AAB2C0",
        ).pack(pady=(0, 18))

        username_entry = ctk.CTkEntry(
            card,
            width=390,
            height=42,
            placeholder_text="Username (optional if phone is available)",
        )
        username_entry.pack(pady=7)

        password_entry = ctk.CTkEntry(
            card,
            width=390,
            height=42,
            placeholder_text="Temporary password",
            show="•",
        )
        password_entry.pack(pady=7)

        confirm_entry = ctk.CTkEntry(
            card,
            width=390,
            height=42,
            placeholder_text="Confirm temporary password",
            show="•",
        )
        confirm_entry.pack(pady=7)

        show_password_var = ctk.BooleanVar(value=False)

        def toggle_passwords():
            show_value = "" if show_password_var.get() else "•"
            password_entry.configure(show=show_value)
            confirm_entry.configure(show=show_value)

        ctk.CTkCheckBox(
            card,
            text="Show passwords",
            variable=show_password_var,
            command=toggle_passwords,
        ).pack(anchor="w", padx=48, pady=(5, 12))

        ctk.CTkLabel(
            card,
            text=(
                "Password requirements:\n"
                "At least 8 characters, including one letter and one number."
            ),
            font=("Segoe UI", 11),
            justify="left",
            text_color="#9CA3AF",
        ).pack(anchor="w", padx=48, pady=(0, 15))

        def create_account():
            username = username_entry.get().strip()
            password = password_entry.get()
            confirmation = confirm_entry.get()

            if password != confirmation:
                messagebox.showwarning(
                    "Password Mismatch",
                    "Password and confirmation do not match.",
                    parent=window,
                )
                return

            try:
                account_id = create_security_staff_account(
                    staff_id=staff_id,
                    password=password,
                    username=username,
                )
                safe_log_current_admin_activity(
                    "SECURITY_STAFF_ACCOUNT_CREATED",
                    f"Created portal account for {staff_name}.",
                    target_type="SECURITY_STAFF",
                    target_id=staff_id,
                )
                messagebox.showinfo(
                    "Account Created",
                    (
                        f"Login account created for {staff_name}.\n"
                        f"Account ID: {account_id}\n\n"
                        "Ask the guard to change the temporary password after login."
                    ),
                    parent=window,
                )
                window.destroy()
                self.load_staff()
            except Exception as error:
                messagebox.showerror(
                    "Account Creation Failed",
                    str(error),
                    parent=window,
                )

        ctk.CTkButton(
            card,
            text="Create Security Account",
            width=390,
            height=43,
            fg_color="#16A34A",
            hover_color="#15803D",
            command=create_account,
        ).pack(pady=(8, 9))

        ctk.CTkButton(
            card,
            text="Cancel",
            width=390,
            height=38,
            fg_color="#4B5563",
            hover_color="#374151",
            command=window.destroy,
        ).pack(pady=(0, 15))

    def _build_manage_account_form(
        self,
        window,
        staff_id,
        staff_name,
        account,
    ):
        (
            account_id,
            _account_staff_id,
            _name,
            phone,
            shift,
            username,
            role,
            account_status,
            failed_attempts,
            created_time,
            updated_time,
            last_login,
        ) = account

        card = ctk.CTkScrollableFrame(window, corner_radius=15)
        card.pack(fill="both", expand=True, padx=35, pady=(5, 25))

        status_color = (
            "#22C55E"
            if str(account_status).upper() == "ACTIVE"
            else "#EF4444"
        )

        ctk.CTkLabel(
            card,
            text=f"Account Status: {account_status}",
            font=("Segoe UI", 16, "bold"),
            text_color=status_color,
        ).pack(pady=(18, 8))

        account_details = (
            f"Account ID: {account_id}\n"
            f"Phone Login: {phone or '-'}\n"
            f"Shift: {shift or '-'}\n"
            f"Role: {role or 'SECURITY'}\n"
            f"Failed Attempts: {failed_attempts or 0}\n"
            f"Created: {created_time or '-'}\n"
            f"Updated: {updated_time or '-'}\n"
            f"Last Login: {last_login or 'Never'}"
        )

        ctk.CTkLabel(
            card,
            text=account_details,
            font=("Segoe UI", 12),
            justify="left",
            anchor="w",
        ).pack(fill="x", padx=28, pady=(0, 15))

        username_entry = ctk.CTkEntry(
            card,
            width=390,
            height=40,
            placeholder_text="Username",
        )
        username_entry.pack(pady=6)
        username_entry.insert(0, username or "")

        def save_username():
            try:
                changed = update_security_staff_account(
                    staff_id,
                    username_entry.get().strip(),
                    role or "SECURITY",
                )
                if changed:
                    safe_log_current_admin_activity(
                        "SECURITY_STAFF_ACCOUNT_UPDATED",
                        f"Updated portal username for {staff_name}.",
                        target_type="SECURITY_STAFF",
                        target_id=staff_id,
                    )
                    messagebox.showinfo(
                        "Account Updated",
                        "Username was updated successfully.",
                        parent=window,
                    )
                else:
                    messagebox.showwarning(
                        "Not Found",
                        "The login account was not found.",
                        parent=window,
                    )
            except Exception as error:
                messagebox.showerror("Update Failed", str(error), parent=window)

        ctk.CTkButton(
            card,
            text="Update Username",
            width=390,
            height=37,
            command=save_username,
        ).pack(pady=(3, 14))

        ctk.CTkLabel(
            card,
            text="Administrator Password Reset",
            font=("Segoe UI", 14, "bold"),
        ).pack(pady=(3, 5))

        new_password_entry = ctk.CTkEntry(
            card,
            width=390,
            height=40,
            placeholder_text="New temporary password",
            show="•",
        )
        new_password_entry.pack(pady=5)

        confirm_password_entry = ctk.CTkEntry(
            card,
            width=390,
            height=40,
            placeholder_text="Confirm new password",
            show="•",
        )
        confirm_password_entry.pack(pady=5)

        def reset_password():
            password = new_password_entry.get()

            if password != confirm_password_entry.get():
                messagebox.showwarning(
                    "Password Mismatch",
                    "The new passwords do not match.",
                    parent=window,
                )
                return

            confirmed = messagebox.askyesno(
                "Reset Password",
                f"Reset the login password for {staff_name}?",
                parent=window,
            )

            if not confirmed:
                return

            try:
                changed = reset_security_staff_password(staff_id, password)
                if changed:
                    safe_log_current_admin_activity(
                        "SECURITY_STAFF_PASSWORD_RESET",
                        f"Reset portal password for {staff_name}.",
                        target_type="SECURITY_STAFF",
                        target_id=staff_id,
                    )
                    new_password_entry.delete(0, "end")
                    confirm_password_entry.delete(0, "end")
                    messagebox.showinfo(
                        "Password Reset",
                        "The temporary password was saved successfully.",
                        parent=window,
                    )
                else:
                    messagebox.showwarning(
                        "Not Found",
                        "The login account was not found.",
                        parent=window,
                    )
            except Exception as error:
                messagebox.showerror("Reset Failed", str(error), parent=window)

        ctk.CTkButton(
            card,
            text="Reset Password",
            width=390,
            height=37,
            fg_color="#D97706",
            hover_color="#B45309",
            command=reset_password,
        ).pack(pady=(4, 14))

        status_buttons = ctk.CTkFrame(card, fg_color="transparent")
        status_buttons.pack(fill="x", padx=27, pady=5)

        def change_account_status(target_status):
            confirmed = messagebox.askyesno(
                "Change Account Status",
                f"Set {staff_name}'s login account to {target_status}?",
                parent=window,
            )

            if not confirmed:
                return

            try:
                if target_status == "ACTIVE":
                    changed = activate_security_staff_account(staff_id)
                elif target_status == "LOCKED":
                    changed = lock_security_staff_account(staff_id)
                else:
                    changed = deactivate_security_staff_account(staff_id)

                if not changed:
                    raise ValueError("The login account was not found.")

                safe_log_current_admin_activity(
                    "SECURITY_STAFF_ACCOUNT_STATUS",
                    f"Changed {staff_name}'s portal account to {target_status}.",
                    target_type="SECURITY_STAFF",
                    target_id=staff_id,
                )

                messagebox.showinfo(
                    "Account Status Updated",
                    f"Account status is now {target_status}.",
                    parent=window,
                )
                window.destroy()
                self.manage_staff_account(staff_id, staff_name)
            except Exception as error:
                messagebox.showerror("Status Update Failed", str(error), parent=window)

        ctk.CTkButton(
            status_buttons,
            text="Activate / Unlock",
            width=125,
            height=35,
            fg_color="#16A34A",
            hover_color="#15803D",
            command=lambda: change_account_status("ACTIVE"),
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            status_buttons,
            text="Deactivate",
            width=110,
            height=35,
            fg_color="#D97706",
            hover_color="#B45309",
            command=lambda: change_account_status("INACTIVE"),
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            status_buttons,
            text="Lock",
            width=85,
            height=35,
            fg_color="#0F172A",
            hover_color="#1E293B",
            command=lambda: change_account_status("LOCKED"),
        ).pack(side="left", padx=3)

        def remove_account():
            confirmed = messagebox.askyesno(
                "Delete Login Account",
                (
                    f"Delete {staff_name}'s login account?\n\n"
                    "The staff profile will remain, but portal access will be removed."
                ),
                icon="warning",
                parent=window,
            )

            if not confirmed:
                return

            try:
                deleted = delete_security_staff_account(staff_id)
                if not deleted:
                    raise ValueError("The login account was not found.")

                safe_log_current_admin_activity(
                    "SECURITY_STAFF_ACCOUNT_DELETED",
                    f"Deleted portal account for {staff_name}.",
                    target_type="SECURITY_STAFF",
                    target_id=staff_id,
                )

                messagebox.showinfo(
                    "Account Deleted",
                    "The login account was deleted. The staff profile was preserved.",
                    parent=window,
                )
                window.destroy()
                self.load_staff()
            except Exception as error:
                messagebox.showerror("Delete Failed", str(error), parent=window)

        ctk.CTkButton(
            card,
            text="Delete Login Account",
            width=390,
            height=38,
            fg_color="#DC2626",
            hover_color="#B91C1C",
            command=remove_account,
        ).pack(pady=(12, 8))

        ctk.CTkButton(
            card,
            text="Close",
            width=390,
            height=36,
            fg_color="#4B5563",
            hover_color="#374151",
            command=window.destroy,
        ).pack(pady=(0, 18))

    # =====================================================
    # STATUS / DELETE ACTIONS
    # =====================================================

    def change_status(self, staff_id, staff_name, activate):
        action = "activate" if activate else "deactivate"

        confirmed = messagebox.askyesno(
            "Confirm Status Change",
            f"Do you want to {action} {staff_name}?",
        )

        if not confirmed:
            return

        try:
            changed = (
                activate_security_staff(staff_id)
                if activate
                else deactivate_security_staff(staff_id)
            )

            if not changed:
                messagebox.showwarning("Not Found", "Security staff record was not found.")
            else:
                safe_log_current_admin_activity(
                    "SECURITY_STAFF_ACTIVATED" if activate
                    else "SECURITY_STAFF_DEACTIVATED",
                    (
                        f"{'Activated' if activate else 'Deactivated'} "
                        f"security staff {staff_name}."
                    ),
                    target_type="SECURITY_STAFF",
                    target_id=staff_id,
                )
                messagebox.showinfo(
                    "Status Updated",
                    f"{staff_name} is now {'ACTIVE' if activate else 'INACTIVE'}.",
                )

            if self.selected_staff_id == staff_id:
                self.reset_form()

            self.load_staff()

        except Exception as error:
            messagebox.showerror("Status Update Failed", str(error))

    def remove_staff(self, staff_id, staff_name):
        confirmed = messagebox.askyesno(
            "Permanently Delete Staff",
            (
                f"Permanently delete {staff_name}?\n\n"
                "Use Deactivate if you want to preserve the staff record. "
                "Permanent deletion cannot be undone."
            ),
            icon="warning",
        )

        if not confirmed:
            return

        final_confirm = messagebox.askyesno(
            "Final Confirmation",
            f"Are you absolutely sure you want to delete {staff_name}?",
            icon="warning",
        )

        if not final_confirm:
            return

        try:
            deleted = delete_security_staff(staff_id)

            if deleted:
                safe_log_current_admin_activity(
                    "SECURITY_STAFF_DELETED",
                    f"Permanently deleted security staff {staff_name}.",
                    target_type="SECURITY_STAFF",
                    target_id=staff_id,
                )
                messagebox.showinfo("Staff Deleted", f"{staff_name} was deleted.")
            else:
                messagebox.showwarning("Not Found", "Security staff record was not found.")

            if self.selected_staff_id == staff_id:
                self.reset_form()

            self.load_staff()

        except Exception as error:
            messagebox.showerror("Delete Failed", str(error))


# ==========================================================
# GENERAL SERVICE STAFF MANAGEMENT
# ==========================================================

class ServiceStaffPage(ctk.CTkFrame):
    """Manager controls for non-security society workers."""

    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self.selected_staff_id = None
        self.selected_photo_source = ""
        self.existing_photo_path = ""
        self.photo_image = None
        self.search_job = None

        self._build_header()
        self._build_statistics()
        self._build_toolbar()
        self._build_content()
        self.load_staff()
        apply_button_consistency(self)

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=20, pady=(15, 5))
        ctk.CTkLabel(
            header,
            text="Service Staff Management",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(side="left")
        ctk.CTkButton(
            header, text="↻ Refresh", width=100, command=self.load_staff
        ).pack(side="right")

    def _build_statistics(self):
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(fill="x", padx=15, pady=5)
        self.total_label = self._stat_card(frame, "Total", "0", "#4F46E5")
        self.active_label = self._stat_card(frame, "Active", "0", "#22C55E")
        self.inactive_label = self._stat_card(frame, "Inactive", "0", "#EF4444")

    @staticmethod
    def _stat_card(parent, title, value, color):
        card = ctk.CTkFrame(parent, **frame_style("card"))
        card.pack(side="left", fill="x", expand=True, padx=5, pady=4)
        ctk.CTkLabel(card, text=title, font=("Segoe UI", 11)).pack(
            pady=(8, 1)
        )
        label = ctk.CTkLabel(
            card, text=value, font=("Segoe UI", 22, "bold"), text_color=color
        )
        label.pack(pady=(0, 8))
        return label

    def _build_toolbar(self):
        toolbar = ctk.CTkFrame(self, **frame_style("card"))
        toolbar.pack(fill="x", padx=20, pady=(5, 10))

        self.search_entry = ctk.CTkEntry(
            toolbar,
            width=280,
            height=38,
            placeholder_text="Search name, phone, email, type or skills",
        )
        self.search_entry.pack(side="left", padx=(12, 5), pady=10)
        self.search_entry.bind("<KeyRelease>", self._schedule_search)

        self.status_filter = ctk.CTkOptionMenu(
            toolbar,
            values=["ALL", "ACTIVE", "INACTIVE"],
            width=120,
            command=lambda _value: self.load_staff(),
        )
        self.status_filter.set("ALL")
        self.status_filter.pack(side="left", padx=5)

        self.type_filter = ctk.CTkOptionMenu(
            toolbar,
            values=["ALL", *SERVICE_STAFF_TYPES],
            width=170,
            command=lambda _value: self.load_staff(),
        )
        self.type_filter.set("ALL")
        self.type_filter.pack(side="left", padx=5)

        ctk.CTkButton(
            toolbar,
            text="Clear",
            width=80,
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["card_hover"],
            command=self.clear_filters,
        ).pack(side="right", padx=12)

    def _build_content(self):
        content = ctk.CTkFrame(self, fg_color="transparent")
        content.pack(fill="both", expand=True, padx=20, pady=(0, 15))
        self._build_form(content)

        self.list_frame = ctk.CTkScrollableFrame(content, **frame_style("card"))
        self.list_frame.pack(side="right", fill="both", expand=True, padx=(10, 0))

    def _build_form(self, parent):
        form = ctk.CTkScrollableFrame(parent, width=350, **frame_style("card"))
        form.pack(side="left", fill="y", padx=(0, 10))

        self.form_title = ctk.CTkLabel(
            form, text="Add Service Staff", font=("Segoe UI", 19, "bold")
        )
        self.form_title.pack(pady=(15, 12))

        self.name_entry = self._entry(form, "Full name *")
        self.phone_entry = self._entry(form, "Phone number")
        self.email_entry = self._entry(form, "Email address")

        self.type_menu = ctk.CTkOptionMenu(
            form, values=list(SERVICE_STAFF_TYPES), width=300
        )
        self.type_menu.set("MAINTENANCE")
        self.type_menu.pack(pady=6)

        self.skills_box = ctk.CTkTextbox(form, width=300, height=75)
        self.skills_box.pack(pady=6)
        self.skills_box.insert("1.0", "")

        self.status_menu = ctk.CTkOptionMenu(
            form, values=["ACTIVE", "INACTIVE"], width=300
        )
        self.status_menu.set("ACTIVE")
        self.status_menu.pack(pady=6)

        self.photo_label = ctk.CTkLabel(
            form,
            text="No photo selected",
            width=150,
            height=105,
            fg_color="#2F343D",
            corner_radius=10,
        )
        self.photo_label.pack(pady=(10, 5))

        ctk.CTkButton(
            form, text="Choose Photo", width=160, command=self.choose_photo
        ).pack(pady=5)

        self.save_button = ctk.CTkButton(
            form,
            text="Add Service Staff",
            width=300,
            height=42,
            command=self.save_staff,
        )
        self.save_button.pack(pady=(12, 6))

        ctk.CTkButton(
            form,
            text="Reset Form",
            width=300,
            fg_color="#4B5563",
            hover_color="#374151",
            command=self.reset_form,
        ).pack(pady=(0, 15))

    @staticmethod
    def _entry(parent, placeholder):
        entry = ctk.CTkEntry(parent, width=300, height=38, placeholder_text=placeholder)
        entry.pack(pady=6)
        return entry

    def _schedule_search(self, _event=None):
        if self.search_job:
            self.after_cancel(self.search_job)
        self.search_job = self.after(300, self.load_staff)

    def clear_filters(self):
        self.search_entry.delete(0, "end")
        self.status_filter.set("ALL")
        self.type_filter.set("ALL")
        self.load_staff()

    def choose_photo(self):
        path = filedialog.askopenfilename(
            title="Select Service Staff Photo",
            filetypes=[("Images", "*.jpg *.jpeg *.png *.webp *.bmp")],
        )
        if path:
            self.selected_photo_source = path
            self.show_photo_preview(path)

    def show_photo_preview(self, path):
        resolved = _resolve_path(path, "service_staff_photo")
        if not resolved and self.selected_photo_source and os.path.abspath(path) == os.path.abspath(self.selected_photo_source):
            resolved = path if os.path.isfile(path) else ""
        if not resolved or not os.path.isfile(resolved):
            self.photo_label.configure(image=None, text="Photo unavailable")
            self.photo_image = None
            return
        try:
            with Image.open(resolved) as source:
                image = source.convert("RGB").copy()
            self.photo_image = ctk.CTkImage(
                light_image=image, dark_image=image, size=(105, 95)
            )
            self.photo_label.configure(image=self.photo_image, text="")
        except Exception as error:
            self.photo_image = None
            self.photo_label.configure(image=None, text="Photo error")
            print("Service Staff photo preview error:", error)

    def save_staff(self):
        name = self.name_entry.get().strip()
        phone = self.phone_entry.get().strip()
        email = self.email_entry.get().strip()
        staff_type = self.type_menu.get()
        skills = self.skills_box.get("1.0", "end").strip()
        status = self.status_menu.get()

        if not name:
            messagebox.showwarning("Missing Name", "Enter the worker's name.")
            return

        photo = self.existing_photo_path
        copied_photo = ""
        try:
            if self.selected_photo_source:
                copied_photo = _copy_service_staff_photo(
                    self.selected_photo_source, name
                )
                photo = copied_photo

            if self.selected_staff_id is None:
                staff_id = add_service_staff(
                    name, phone, email, staff_type, skills, photo, status
                )
                action = "SERVICE_STAFF_ADDED"
                details = f"Added {staff_type} service worker {name}."
                message = f"{name} was added successfully."
            else:
                staff_id = self.selected_staff_id
                if not update_service_staff(
                    staff_id, name, phone, email, staff_type,
                    skills, photo, status,
                ):
                    raise ValueError("Service staff record was not found.")
                action = "SERVICE_STAFF_UPDATED"
                details = f"Updated {staff_type} service worker {name}."
                message = f"{name} was updated successfully."

            safe_log_current_admin_activity(
                action,
                details,
                target_type="SERVICE_STAFF",
                target_id=staff_id,
            )
            messagebox.showinfo("Service Staff", message)
            self.reset_form()
            self.load_staff()
        except Exception as error:
            if copied_photo:
                try:
                    remove_society_attachment(
                        copied_photo, "service_staff_photo"
                    )
                except Exception as cleanup_error:
                    print("Service staff photo cleanup error:", cleanup_error)
            messagebox.showerror("Save Failed", str(error))

    def edit_staff(self, staff_id):
        staff = get_service_staff_by_id(staff_id)
        if staff is None:
            messagebox.showerror("Not Found", "Service staff record was not found.")
            self.load_staff()
            return

        self.reset_form()
        self.selected_staff_id = staff[0]
        self.name_entry.insert(0, staff[1] or "")
        self.phone_entry.insert(0, staff[2] or "")
        self.email_entry.insert(0, staff[3] or "")
        self.type_menu.set(staff[4] or "OTHER")
        self.skills_box.insert("1.0", staff[5] or "")
        self.existing_photo_path = staff[6] or ""
        self.status_menu.set(staff[7] or "ACTIVE")
        self.form_title.configure(text="Edit Service Staff")
        self.save_button.configure(text="Save Changes")
        self.show_photo_preview(self.existing_photo_path)

    def reset_form(self):
        self.selected_staff_id = None
        self.selected_photo_source = ""
        self.existing_photo_path = ""
        for entry in (self.name_entry, self.phone_entry, self.email_entry):
            entry.delete(0, "end")
        self.skills_box.delete("1.0", "end")
        self.type_menu.set("MAINTENANCE")
        self.status_menu.set("ACTIVE")
        self.form_title.configure(text="Add Service Staff")
        self.save_button.configure(text="Add Service Staff")
        self.photo_image = None
        self.photo_label.configure(image=None, text="No photo selected")

    def load_staff(self):
        self.search_job = None
        for widget in self.list_frame.winfo_children():
            widget.destroy()
        try:
            counts = service_staff_counts()
            self.total_label.configure(text=str(counts["ALL"]))
            self.active_label.configure(text=str(counts["ACTIVE"]))
            self.inactive_label.configure(text=str(counts["INACTIVE"]))
            rows = get_all_service_staff(
                status=self.status_filter.get(),
                staff_type=self.type_filter.get(),
                keyword=self.search_entry.get(),
            )
        except Exception as error:
            messagebox.showerror("Load Service Staff", str(error))
            return

        if not rows:
            ctk.CTkLabel(
                self.list_frame,
                text="No Service Staff records found.",
                font=("Segoe UI", 16),
            ).pack(pady=50)
            return

        for staff in rows:
            self._create_staff_card(staff)

    def _create_staff_card(self, staff):
        staff_id, name, phone, email, staff_type, skills, photo, status = staff[:8]
        card = ctk.CTkFrame(self.list_frame, **frame_style("card"))
        card.pack(fill="x", padx=7, pady=6)

        photo_label = ctk.CTkLabel(
            card, text="", width=70, font=("Segoe UI Emoji", 27)
        )
        photo_label.pack(side="left", padx=10, pady=10)
        resolved = _resolve_path(photo, "service_staff_photo")
        if resolved and os.path.isfile(resolved):
            try:
                with Image.open(resolved) as source:
                    image = source.convert("RGB").copy()
                card_image = ctk.CTkImage(
                    light_image=image, dark_image=image, size=(62, 62)
                )
                photo_label.configure(image=card_image, text="")
                photo_label.image = card_image
            except Exception:
                pass

        ctk.CTkLabel(
            card,
            text=(
                f"{name}  •  {staff_type}\n"
                f"Phone: {phone or '-'}  •  Email: {email or '-'}\n"
                f"Skills: {skills or '-'}  •  Status: {status}"
            ),
            justify="left",
            anchor="w",
            wraplength=560,
        ).pack(side="left", fill="x", expand=True, padx=8, pady=12)

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(side="right", padx=10, pady=8)
        ctk.CTkButton(
            actions, text="Edit", width=90,
            command=lambda sid=staff_id: self.edit_staff(sid),
        ).pack(pady=3)
        ctk.CTkButton(
            actions, text="Account", width=90,
            command=lambda sid=staff_id, n=name: self.manage_account(sid, n),
        ).pack(pady=3)
        ctk.CTkButton(
            actions,
            text="Deactivate" if status == "ACTIVE" else "Activate",
            width=90,
            fg_color="#D97706" if status == "ACTIVE" else "#16A34A",
            command=lambda sid=staff_id, n=name, active=status == "ACTIVE": (
                self.change_status(sid, n, not active)
            ),
        ).pack(pady=3)
        ctk.CTkButton(
            actions, text="Delete", width=90,
            fg_color="#DC2626", hover_color="#B91C1C",
            command=lambda sid=staff_id, n=name: self.remove_staff(sid, n),
        ).pack(pady=3)

    def manage_account(self, staff_id, staff_name):
        account = get_service_staff_account(staff_id)
        window = ctk.CTkToplevel(self)
        window.title(f"Portal Account: {staff_name}")
        window.geometry("520x590")
        window.transient(self.winfo_toplevel())
        window.grab_set()

        ctk.CTkLabel(
            window,
            text=f"{staff_name}",
            font=("Segoe UI", 22, "bold"),
        ).pack(pady=(22, 5))

        if account is None:
            self._build_create_account(window, staff_id, staff_name)
        else:
            self._build_manage_account(window, staff_id, staff_name, account)

    def _password_fields(self, parent):
        password = ctk.CTkEntry(
            parent, width=350, height=40, placeholder_text="Password", show="*"
        )
        password.pack(pady=7)
        confirm = ctk.CTkEntry(
            parent, width=350, height=40,
            placeholder_text="Confirm password", show="*",
        )
        confirm.pack(pady=7)
        return password, confirm

    def _build_create_account(self, window, staff_id, staff_name):
        ctk.CTkLabel(
            window,
            text="This worker does not have a Society Staff login account.",
            text_color="#AAB2C0",
        ).pack(pady=(8, 18))
        username = ctk.CTkEntry(
            window, width=350, height=40, placeholder_text="Username"
        )
        username.pack(pady=7)
        password, confirm = self._password_fields(window)

        def create_account():
            if password.get() != confirm.get():
                messagebox.showwarning(
                    "Password Mismatch", "Passwords do not match.", parent=window
                )
                return
            try:
                account_id = create_service_staff_account(
                    staff_id, username.get(), password.get()
                )
                safe_log_current_admin_activity(
                    "SERVICE_STAFF_ACCOUNT_CREATED",
                    f"Created Society Staff account for {staff_name}.",
                    target_type="SERVICE_STAFF",
                    target_id=staff_id,
                )
                messagebox.showinfo(
                    "Account Created",
                    f"Account #{account_id} created for {staff_name}.",
                    parent=window,
                )
                window.destroy()
                self.load_staff()
            except Exception as error:
                messagebox.showerror("Account Failed", str(error), parent=window)

        ctk.CTkButton(
            window, text="Create Account", width=350, height=42,
            command=create_account,
        ).pack(pady=20)

    def _build_manage_account(self, window, staff_id, staff_name, account):
        ctk.CTkLabel(
            window,
            text=(
                f"Username: {account[2]}\n"
                f"Role: {account[3]}\n"
                f"Account Status: {account[4]}\n"
                f"Failed Attempts: {account[5]}\n"
                f"Last Login: {account[8] or '-'}"
            ),
            justify="left",
        ).pack(pady=(12, 18))

        password, confirm = self._password_fields(window)

        def reset_password():
            if password.get() != confirm.get():
                messagebox.showwarning(
                    "Password Mismatch", "Passwords do not match.", parent=window
                )
                return
            try:
                if not reset_service_staff_password(staff_id, password.get()):
                    raise ValueError("Login account was not found.")
                safe_log_current_admin_activity(
                    "SERVICE_STAFF_PASSWORD_RESET",
                    f"Reset Society Staff password for {staff_name}.",
                    target_type="SERVICE_STAFF",
                    target_id=staff_id,
                )
                messagebox.showinfo(
                    "Password Reset", "Password updated successfully.", parent=window
                )
                password.delete(0, "end")
                confirm.delete(0, "end")
            except Exception as error:
                messagebox.showerror("Reset Failed", str(error), parent=window)

        ctk.CTkButton(
            window, text="Reset Password", width=350, command=reset_password
        ).pack(pady=8)

        buttons = ctk.CTkFrame(window, fg_color="transparent")
        buttons.pack(pady=10)

        def set_account(active):
            try:
                changed = (
                    activate_service_staff_account(staff_id)
                    if active else deactivate_service_staff_account(staff_id)
                )
                if not changed:
                    raise ValueError("Login account was not found.")
                safe_log_current_admin_activity(
                    "SERVICE_STAFF_ACCOUNT_STATUS",
                    f"Set {staff_name}'s account to "
                    f"{'ACTIVE' if active else 'INACTIVE'}.",
                    target_type="SERVICE_STAFF",
                    target_id=staff_id,
                )
                window.destroy()
                self.manage_account(staff_id, staff_name)
            except Exception as error:
                messagebox.showerror("Account Failed", str(error), parent=window)

        ctk.CTkButton(
            buttons, text="Activate", width=120, fg_color="#16A34A",
            command=lambda: set_account(True),
        ).pack(side="left", padx=5)
        ctk.CTkButton(
            buttons, text="Deactivate", width=120, fg_color="#D97706",
            command=lambda: set_account(False),
        ).pack(side="left", padx=5)

        def remove_account():
            if not messagebox.askyesno(
                "Delete Account",
                f"Delete {staff_name}'s login account?",
                parent=window,
            ):
                return
            try:
                if not delete_service_staff_account(staff_id):
                    raise ValueError("Login account was not found.")
                safe_log_current_admin_activity(
                    "SERVICE_STAFF_ACCOUNT_DELETED",
                    f"Deleted Society Staff account for {staff_name}.",
                    target_type="SERVICE_STAFF",
                    target_id=staff_id,
                )
                window.destroy()
                self.load_staff()
            except Exception as error:
                messagebox.showerror("Delete Failed", str(error), parent=window)

        ctk.CTkButton(
            window,
            text="Delete Login Account",
            width=350,
            fg_color="#DC2626",
            hover_color="#B91C1C",
            command=remove_account,
        ).pack(pady=8)

    def change_status(self, staff_id, staff_name, activate):
        target = "ACTIVE" if activate else "INACTIVE"
        if not messagebox.askyesno(
            "Change Staff Status",
            f"Set {staff_name} to {target}?",
        ):
            return
        try:
            changed = (
                activate_service_staff(staff_id)
                if activate else deactivate_service_staff(staff_id)
            )
            if not changed:
                raise ValueError("Service staff record was not found.")
            safe_log_current_admin_activity(
                "SERVICE_STAFF_STATUS_CHANGED",
                f"Set {staff_name} to {target}.",
                target_type="SERVICE_STAFF",
                target_id=staff_id,
            )
            if self.selected_staff_id == staff_id:
                self.reset_form()
            self.load_staff()
        except Exception as error:
            messagebox.showerror("Status Failed", str(error))

    def remove_staff(self, staff_id, staff_name):
        if not messagebox.askyesno(
            "Delete Service Staff",
            (
                f"Permanently delete {staff_name}?\n\n"
                "The linked login account will also be deleted. "
                "Use Deactivate if the record should be preserved."
            ),
            icon="warning",
        ):
            return
        if not messagebox.askyesno(
            "Final Confirmation",
            f"Are you absolutely sure you want to delete {staff_name}?",
            icon="warning",
        ):
            return
        try:
            if not delete_service_staff(staff_id):
                raise ValueError("Service staff record was not found.")
            safe_log_current_admin_activity(
                "SERVICE_STAFF_DELETED",
                f"Permanently deleted Service Staff {staff_name}.",
                target_type="SERVICE_STAFF",
                target_id=staff_id,
            )
            if self.selected_staff_id == staff_id:
                self.reset_form()
            self.load_staff()
        except Exception as error:
            messagebox.showerror("Delete Failed", str(error))


class SocietyStaffManagementPage(ctk.CTkFrame):
    """One Manager page for Security Staff and general Service Staff."""

    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=22, pady=(16, 4))
        ctk.CTkLabel(
            header,
            text="Society Staff Management",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            header,
            text=(
                "Manage Security Staff, maintenance teams and every "
                "authorized society worker from one place"
            ),
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(3, 0))

        tabs = ctk.CTkTabview(self, corner_radius=14)
        tabs.pack(fill="both", expand=True, padx=18, pady=(8, 18))
        security_tab = tabs.add("Security Staff")
        service_tab = tabs.add("Service Staff")

        SecurityStaffPage(security_tab).pack(fill="both", expand=True)
        ServiceStaffPage(service_tab).pack(fill="both", expand=True)
        apply_button_consistency(self)


# ==========================================================
# PAGE ENTRY POINT
# ==========================================================

def show_security_staff(parent):
    """Open unified Society Staff Management inside the supplied frame."""
    for widget in parent.winfo_children():
        widget.destroy()

    page = SocietyStaffManagementPage(parent)
    page.pack(fill="both", expand=True)


# Compatibility alias for alternate button naming.
show_society_staff = show_security_staff
show_society_staff_page = show_security_staff
show_security_staff_page = show_security_staff
