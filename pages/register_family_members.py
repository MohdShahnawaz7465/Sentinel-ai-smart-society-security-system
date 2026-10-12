import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES, initialize_theme
from tkinter import messagebox, filedialog
import os

from database.family_member_db import add_family_member
from database.create_database import get_connection

initialize_theme()


class RegisterFamilyMembers(ctk.CTkToplevel):

    def __init__(self, parent, resident_id, family_count=1):

        super().__init__(parent, fg_color=COLORS["app_bg"])

        self.parent = parent

        try:
            self.resident_id = int(resident_id)
            self.family_count = int(family_count)
        except (TypeError, ValueError):
            messagebox.showerror(
                "Registration Error",
                "Resident ID and family count must be valid numbers.",
                parent=self
            )
            self.destroy()
            return

        if self.resident_id <= 0 or self.family_count <= 0:
            messagebox.showerror(
                "Registration Error",
                "Resident ID and family count must be greater than zero.",
                parent=self
            )
            self.destroy()
            return

        self.resident = self.get_verified_resident()

        if self.resident is None:
            messagebox.showerror(
                "Access Denied",
                "The resident does not exist or cannot add family members.",
                parent=self
            )
            self.destroy()
            return

        # These values are read by register_resident.py
        self.created_member_ids = []
        self.completed = False

        # Prevent double save
        self.is_saving = False

        self.title("Register Family Members")
        self.geometry("900x700")
        self.minsize(
            750,
            600
        )
        self.resizable(
            True,
            True
        )
        try:
            self.state("zoomed")
        except Exception:
            pass

        # ==================================================
        # HEADER
        # ==================================================

        ctk.CTkLabel(
            self,
            text="👨‍👩‍👧‍👦 Register Family Members",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(
            pady=(25, 5)
        )

        ctk.CTkLabel(
            self,
            text=(
                f"Resident: {self.resident[1]}  •  "
                f"Flat {self.resident[2]}  •  "
                f"ID {self.resident_id}"
            ),
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            pady=(0, 10)
        )

        ctk.CTkLabel(
            self,
            text=(
                f"Register all {self.family_count} "
                "family member(s)"
            ),
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(
            pady=(0, 5)
        )

        ctk.CTkLabel(
            self,
            text="A clear profile photo is required for every family member.",
            font=FONTS["body"],
            text_color=COLORS["text_muted"]
        ).pack(
            pady=(0, 10)
        )

        # ==================================================
        # SCROLLABLE AREA
        # ==================================================

        self.scroll_frame = ctk.CTkScrollableFrame(
            self,
            width=620,
            height=470,
            fg_color=COLORS["surface_alt"],
            corner_radius=SIZES["corner"],
            border_width=1,
            border_color=COLORS["border_soft"],
        )


        self.member_forms = []

        self.create_member_forms()

        # ==================================================
        # BUTTON AREA
        # ==================================================

        button_frame = ctk.CTkFrame(
            self,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        button_frame.pack(
            fill="x",
            padx=25,
            pady=(5, 15)
        )

        self.save_button = ctk.CTkButton(
            button_frame,
            text="💾 Save Family Members",
            width=280,
            height=50,
            font=FONTS["button"],
            command=self.save_members,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            corner_radius=10,
        )

        self.save_button.pack(
            side="left",
            padx=10
        )

        ctk.CTkButton(
            button_frame,
            text="Cancel",
            width=140,
            height=50,
            fg_color=COLORS["border"],
            hover_color=COLORS["card_hover"],
            command=self.cancel_registration,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(
            side="right",
            padx=10
        )

        self.scroll_frame.pack(
            padx=20,
            pady=10,
            fill="both",
            expand=True,
            before=button_frame
        )

        # Focus first member name field
        if self.member_forms:
            self.member_forms[0]["name"].focus()

        self.protocol(
            "WM_DELETE_WINDOW",
            self.cancel_registration
        )

    # ==================================================
    # VERIFY RESIDENT OWNER
    # ==================================================

    def get_verified_resident(self):
        """Allow family creation only for an active/pending resident."""

        conn = get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute(
                """
                SELECT
                    id,
                    name,
                    flat_number,
                    status
                FROM residents
                WHERE id = ?
                  AND LOWER(status) IN (
                        'active',
                        'pending'
                      )
                LIMIT 1
                """,
                (self.resident_id,)
            )

            return cursor.fetchone()

        finally:
            conn.close()

    # ==================================================
    # CREATE MEMBER FORMS
    # ==================================================

    def create_member_forms(self):

        for i in range(self.family_count):

            member_frame = ctk.CTkFrame(
                self.scroll_frame,
                fg_color=COLORS["surface"],
                corner_radius=SIZES["corner"],
            )

            member_frame.pack(
                fill="x",
                padx=10,
                pady=10
            )

            ctk.CTkLabel(
                member_frame,
                text=f"Member {i + 1}",
                font=FONTS["card_title"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w",
                padx=15,
                pady=(10, 5)
            )

            # ==================================================
            # NAME
            # ==================================================

            name_entry = ctk.CTkEntry(
                member_frame,
                width=540,
                height=38,
                placeholder_text="Name *",
                fg_color=COLORS["surface_alt"],
                text_color=COLORS["text"],
                border_color=COLORS["border"],
                font=FONTS["body"],
                placeholder_text_color=COLORS["text_muted"],
            )

            name_entry.pack(
                padx=15,
                pady=5
            )

            # ==================================================
            # RELATION
            # ==================================================

            relation_entry = ctk.CTkEntry(
                member_frame,
                width=540,
                height=38,
                placeholder_text=(
                    "Relation * "
                    "(Father, Mother, Son, Daughter, Wife...)"
                ),
                fg_color=COLORS["surface_alt"],
                text_color=COLORS["text"],
                border_color=COLORS["border"],
                font=FONTS["body"],
                placeholder_text_color=COLORS["text_muted"],
            )

            relation_entry.pack(
                padx=15,
                pady=5
            )

            # ==================================================
            # PHONE
            # ==================================================

            phone_entry = ctk.CTkEntry(
                member_frame,
                width=540,
                height=38,
                placeholder_text="Phone",
                fg_color=COLORS["surface_alt"],
                text_color=COLORS["text"],
                border_color=COLORS["border"],
                font=FONTS["body"],
                placeholder_text_color=COLORS["text_muted"],
            )

            phone_entry.pack(
                padx=15,
                pady=5
            )

            # ==================================================
            # AGE
            # ==================================================

            age_entry = ctk.CTkEntry(
                member_frame,
                width=540,
                height=38,
                placeholder_text="Age",
                fg_color=COLORS["surface_alt"],
                text_color=COLORS["text"],
                border_color=COLORS["border"],
                font=FONTS["body"],
                placeholder_text_color=COLORS["text_muted"],
            )

            age_entry.pack(
                padx=15,
                pady=5
            )

            # ==================================================
            # GENDER
            # ==================================================

            gender_entry = ctk.CTkEntry(
                member_frame,
                width=540,
                height=38,
                placeholder_text="Gender",
                fg_color=COLORS["surface_alt"],
                text_color=COLORS["text"],
                border_color=COLORS["border"],
                font=FONTS["body"],
                placeholder_text_color=COLORS["text_muted"],
            )

            gender_entry.pack(
                padx=15,
                pady=5
            )

            # ==================================================
            # PROFILE PHOTO
            # ==================================================

            photo_label = ctk.CTkLabel(
                member_frame,
                text="No photo selected",
                font=FONTS["body"],
                text_color=COLORS["text_muted"]
            )

            photo_label.pack(
                padx=15,
                pady=(8, 4)
            )

            photo_button = ctk.CTkButton(
                member_frame,
                text="📷 Select Photo *",
                width=200,
                height=SIZES["button_height"],
                fg_color=COLORS["primary"],
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
            )

            photo_button.pack(
                padx=15,
                pady=(0, 15)
            )

            # Store form first
            form = {
                "name": name_entry,
                "relation": relation_entry,
                "phone": phone_entry,
                "age": age_entry,
                "gender": gender_entry,
                "photo_path": "",
                "photo_label": photo_label,
                "photo_button": photo_button
            }

            self.member_forms.append(form)

            # Pass exact form to callback
            photo_button.configure(
                command=lambda current_form=form: self.select_photo(current_form)
            )

    # ==================================================
    # SELECT MEMBER PHOTO
    # ==================================================

    def select_photo(self, form):

        file_path = filedialog.askopenfilename(
            parent=self,
            title="Select Family Member Photo",
            filetypes=[
                (
                    "Image Files",
                    "*.jpg *.jpeg *.png *.webp"
                ),
                (
                    "All Files",
                    "*.*"
                )
            ]
        )

        if not file_path:
            return

        form["photo_path"] = file_path

        file_name = os.path.basename(file_path)

        form["photo_label"].configure(
            text=f"Selected: {file_name}",
            text_color=COLORS["success"]
        )

        form["photo_button"].configure(
            text="✅ Change Photo"
        )

    # ==================================================
    # CHECK EXISTING PHONE NUMBER
    # ==================================================

    def phone_already_registered(self, phone):
        if not phone:
            return None

        conn = get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute(
                """
                SELECT person_type, person_name
                FROM (
                    SELECT
                        'Resident' AS person_type,
                        name AS person_name
                    FROM residents
                    WHERE TRIM(phone) = ?

                    UNION ALL

                    SELECT
                        'Family Member' AS person_type,
                        name AS person_name
                    FROM family_members
                    WHERE TRIM(phone) = ?
                )
                LIMIT 1
                """,
                (phone, phone)
            )

            return cursor.fetchone()

        finally:
            conn.close()

    # ==================================================
    # VALIDATE MEMBERS
    # ==================================================

    def validate_members(self):

        member_data = []
        entered_phones = set()

        for index, form in enumerate(
            self.member_forms,
            start=1
        ):

            name = (
                form["name"]
                .get()
                .strip()
            )

            relation = (
                form["relation"]
                .get()
                .strip()
            )

            phone = (
                form["phone"]
                .get()
                .strip()
            )

            age = (
                form["age"]
                .get()
                .strip()
            )

            gender = (
                form["gender"]
                .get()
                .strip()
            )

            photo_path = form["photo_path"]

            # ==================================================
            # NAME REQUIRED
            # ==================================================

            if not name:

                messagebox.showwarning(
                    "Missing Information",
                    f"Please enter name for Member {index}."
                )

                form["name"].focus()

                return None

            # ==================================================
            # RELATION REQUIRED
            # ==================================================

            if not relation:

                messagebox.showwarning(
                    "Missing Information",
                    f"Please enter relation for Member {index}."
                )

                form["relation"].focus()

                return None

            # ==================================================
            # PHONE VALIDATION
            # ==================================================

            if phone:

                if not phone.isdigit() or len(phone) != 10:

                    messagebox.showwarning(
                        "Invalid Phone",
                        (
                            f"Phone number for Member {index} "
                            "must contain exactly 10 digits."
                        )
                    )

                    form["phone"].focus()

                    return None

                if phone in entered_phones:
                    messagebox.showwarning(
                        "Duplicate Phone",
                        (
                            f"Phone number {phone} was entered "
                            "for more than one family member."
                        )
                    )

                    form["phone"].focus()
                    return None

                existing_phone = self.phone_already_registered(
                    phone
                )

                if existing_phone:
                    messagebox.showwarning(
                        "Phone Already Registered",
                        (
                            f"Phone number {phone} already belongs to "
                            f"{existing_phone[1]} "
                            f"({existing_phone[0]})."
                        )
                    )

                    form["phone"].focus()
                    return None

                entered_phones.add(phone)

            # ==================================================
            # AGE VALIDATION
            # ==================================================

            if age:

                try:

                    age = int(age)

                    if age < 0 or age > 120:
                        raise ValueError

                except ValueError:

                    messagebox.showwarning(
                        "Invalid Age",
                        (
                            f"Age for Member {index} "
                            "must be between 0 and 120."
                        )
                    )

                    form["age"].focus()

                    return None

            else:

                age = None

            # ==================================================
            # PHOTO REQUIRED
            # ==================================================

            if not photo_path:

                messagebox.showwarning(
                    "Photo Required",
                    (
                        f"Please select a profile photo "
                        f"for Member {index}."
                    )
                )

                return None

            if not os.path.exists(photo_path):

                messagebox.showwarning(
                    "Photo Not Found",
                    (
                        f"The selected photo for Member {index} "
                        "could not be found.\n\n"
                        "Please select the photo again."
                    )
                )

                return None

            # ==================================================
            # ADD VALIDATED MEMBER
            # ==================================================

            member_data.append({
                "name": name,
                "relation": relation,
                "phone": phone,
                "age": age,
                "gender": gender,
                "photo": photo_path
            })

        return member_data

    # ==================================================
    # SAVE ALL MEMBERS IN ONE TRANSACTION
    # ==================================================

    def save_members_transaction(self, member_data):
        """Save every member or roll back the complete group."""

        conn = get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute(
                """
                SELECT id
                FROM residents
                WHERE id = ?
                  AND LOWER(status) IN (
                        'active',
                        'pending'
                      )
                LIMIT 1
                """,
                (self.resident_id,)
            )

            if cursor.fetchone() is None:
                raise PermissionError(
                    "Resident ownership verification failed."
                )

            created_ids = []

            for member in member_data:
                cursor.execute(
                    """
                    INSERT INTO family_members
                    (
                        resident_id,
                        name,
                        relation,
                        phone,
                        age,
                        gender,
                        photo,
                        face_folder,
                        status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        self.resident_id,
                        member["name"],
                        member["relation"],
                        member["phone"],
                        member["age"],
                        member["gender"],
                        member["photo"],
                        "",
                        "Active"
                    )
                )

                created_ids.append(
                    cursor.lastrowid
                )

            if len(created_ids) != self.family_count:
                raise RuntimeError(
                    "The complete family group was not saved."
                )

            cursor.execute(
                """
                UPDATE residents
                SET family_members = (
                    SELECT COUNT(*)
                    FROM family_members
                    WHERE resident_id = ?
                      AND LOWER(status) = 'active'
                )
                WHERE id = ?
                """,
                (
                    self.resident_id,
                    self.resident_id
                )
            )

            conn.commit()

            return created_ids

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    # ==================================================
    # SAVE MEMBERS
    # ==================================================

    def save_members(self):

        if self.is_saving:
            return

        self.is_saving = True

        self.save_button.configure(
            state="disabled",
            text="Saving..."
        )

        try:

            # ==================================================
            # VALIDATE EVERYTHING FIRST
            # ==================================================

            member_data = self.validate_members()

            if member_data is None:

                self.save_button.configure(
                    state="normal",
                    text="💾 Save Family Members"
                )

                self.is_saving = False

                return

            # ==================================================
            # COUNT CHECK
            # ==================================================

            if len(member_data) != self.family_count:

                messagebox.showwarning(
                    "Registration Incomplete",
                    (
                        f"You must register exactly "
                        f"{self.family_count} family member(s)."
                    )
                )

                self.save_button.configure(
                    state="normal",
                    text="💾 Save Family Members"
                )

                self.is_saving = False

                return

            # ==================================================
            # SAVE ALL MEMBERS
            # ==================================================

            created_ids = self.save_members_transaction(
                member_data
            )

            # ==================================================
            # DOUBLE CHECK
            # ==================================================

            if len(created_ids) != self.family_count:

                messagebox.showerror(
                    "Registration Error",
                    (
                        "Family member registration "
                        "did not complete correctly."
                    )
                )

                self.save_button.configure(
                    state="normal",
                    text="💾 Save Family Members"
                )

                self.is_saving = False

                return

            # ==================================================
            # SUCCESS
            # ==================================================

            self.created_member_ids = created_ids
            self.completed = True

            messagebox.showinfo(
                "Success",
                (
                    f"All {len(created_ids)} family member(s) "
                    "registered successfully.\n\n"
                    "Profile photos have also been saved."
                )
            )

            print(
                "Family Member IDs:",
                self.created_member_ids
            )

            self.destroy()

        except Exception as e:

            messagebox.showerror(
                "Database Error",
                (
                    "Unable to save family members:\n\n"
                    f"{e}"
                )
            )

            self.save_button.configure(
                state="normal",
                text="💾 Save Family Members"
            )

            self.is_saving = False

    # ==================================================
    # CANCEL REGISTRATION
    # ==================================================

    def cancel_registration(self):

        confirm = messagebox.askyesno(
            "Cancel Registration",
            (
                "Family member registration is mandatory.\n\n"
                "Are you sure you want to stop the "
                "registration process?"
            )
        )

        if confirm:

            self.completed = False

            self.destroy()


# ==========================================================
# DIRECT TEST
# ==========================================================

if __name__ == "__main__":

    import sys

    if len(sys.argv) < 2:

        print(
            "Usage: "
            "python -m pages.register_family_members "
            "<resident_id> [family_count]"
        )

        sys.exit(1)

    resident_id = int(
        sys.argv[1]
    )

    family_count = 1

    if len(sys.argv) >= 3:

        family_count = int(
            sys.argv[2]
        )

    # Temporary root for standalone testing
    root = ctk.CTk()

    root.withdraw()

    app = RegisterFamilyMembers(
        root,
        resident_id,
        family_count
    )

    app.mainloop()
