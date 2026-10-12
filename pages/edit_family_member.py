import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES, initialize_theme
from tkinter import messagebox

from database.family_member_db import (
    get_family_member_by_id,
    update_family_member
)

initialize_theme()

class EditFamilyMember(ctk.CTkToplevel):

    def __init__(self, parent, member_id):

        super().__init__(parent, fg_color=COLORS["app_bg"])

        self.parent = parent
        self.member_id = member_id

        self.title("Edit Family Member")
        self.geometry("600x720")
        self.resizable(False, False)

        # ==================================================
        # HEADER
        # ==================================================

        ctk.CTkLabel(
            self,
            text="✏️ Edit Family Member",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=(25, 5))

        ctk.CTkLabel(
            self,
            text="Update family member information",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(pady=(0, 20))

        # ==================================================
        # FORM
        # ==================================================

        form = ctk.CTkScrollableFrame(
            self,
            fg_color=COLORS["surface"],
            corner_radius=SIZES["corner"],
            scrollbar_button_color=COLORS["border"],
            scrollbar_button_hover_color=COLORS["primary"],
        )


        # Name
        ctk.CTkLabel(
            form,
            text="Name",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=30,
            pady=(20, 5)
        )

        self.name_entry = ctk.CTkEntry(
            form,
            width=450,
            height=40,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.name_entry.pack(
            padx=30
        )

        # Relation
        ctk.CTkLabel(
            form,
            text="Relation",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=30,
            pady=(15, 5)
        )

        self.relation_entry = ctk.CTkEntry(
            form,
            width=450,
            height=40,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.relation_entry.pack(
            padx=30
        )

        # Phone
        ctk.CTkLabel(
            form,
            text="Phone",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=30,
            pady=(15, 5)
        )

        self.phone_entry = ctk.CTkEntry(
            form,
            width=450,
            height=40,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.phone_entry.pack(
            padx=30
        )

        # Age
        ctk.CTkLabel(
            form,
            text="Age",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=30,
            pady=(15, 5)
        )

        self.age_entry = ctk.CTkEntry(
            form,
            width=450,
            height=40,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.age_entry.pack(
            padx=30
        )

        # Gender
        ctk.CTkLabel(
            form,
            text="Gender",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=30,
            pady=(15, 5)
        )

        self.gender_entry = ctk.CTkEntry(
            form,
            width=450,
            height=40,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.gender_entry.pack(
            padx=30
        )

        # Status
        ctk.CTkLabel(
            form,
            text="Status",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=30,
            pady=(15, 5)
        )

        self.status_entry = ctk.CTkEntry(
            form,
            width=450,
            height=40,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.status_entry.pack(
            padx=30
        )

        # ==================================================
        # BUTTON
        # ==================================================

        # ==================================================
        # ACTION BUTTONS
        # ==================================================

        button_frame = ctk.CTkFrame(
            self,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        button_frame.pack(
            fill="x",
            padx=30,
            pady=(5, 15)
        )

        ctk.CTkButton(
            button_frame,
            text="💾 Save Changes",
            width=220,
            height=45,
            font=FONTS["button"],
            command=self.save_changes,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            corner_radius=10,
        ).pack(
            side="left",
            padx=10
        )

        ctk.CTkButton(
            button_frame,
            text="Cancel",
            width=150,
            height=45,
            font=FONTS["button"],
            fg_color=COLORS["border"],
            hover_color=COLORS["card_hover"],
            command=self.destroy,
            text_color=COLORS["text"],
            corner_radius=10,
        ).pack(
            side="right",
            padx=10
        )

        form.pack(
            fill="both",
            expand=True,
            padx=30,
            pady=(5, 5),
            before=button_frame
        )

        # Load existing member
        self.load_member()

    # ==========================================================
    # LOAD EXISTING MEMBER
    # ==========================================================

    def load_member(self):

        try:

            member = get_family_member_by_id(
                self.member_id
            )

            if not member:

                messagebox.showerror(
                    "Error",
                    "Family member not found."
                )

                self.destroy()
                return

            # Based on your family_members table:
            #
            # 0 = id
            # 1 = resident_id
            # 2 = name
            # 3 = relation
            # 4 = phone
            # 5 = age
            # 6 = gender
            # 7 = photo
            # 8 = face_folder
            # 9 = status

            self.name_entry.insert(
                0,
                member[2] or ""
            )

            self.relation_entry.insert(
                0,
                member[3] or ""
            )

            self.phone_entry.insert(
                0,
                member[4] or ""
            )

            self.age_entry.insert(
                0,
                member[5] or ""
            )

            self.gender_entry.insert(
                0,
                member[6] or ""
            )

            self.status_entry.insert(
                0,
                member[9] or ""
            )

        except Exception as e:

            messagebox.showerror(
                "Database Error",
                f"Unable to load family member:\n\n{e}"
            )

    # ==========================================================
    # SAVE CHANGES
    # ==========================================================

    def save_changes(self):

        name = self.name_entry.get().strip()
        relation = self.relation_entry.get().strip()
        phone = self.phone_entry.get().strip()
        age = self.age_entry.get().strip()
        gender = self.gender_entry.get().strip()
        status = self.status_entry.get().strip()

        # ------------------------------------------------------
        # VALIDATION
        # ------------------------------------------------------

        if not name:

            messagebox.showwarning(
                "Missing Information",
                "Please enter the family member name."
            )

            self.name_entry.focus()
            return

        if not relation:

            messagebox.showwarning(
                "Missing Information",
                "Please enter the relation."
            )

            self.relation_entry.focus()
            return

        if age:

            try:

                age = int(age)

                if age < 0 or age > 120:

                    raise ValueError

            except ValueError:

                messagebox.showwarning(
                    "Invalid Age",
                    "Age must be a valid number between 0 and 120."
                )

                self.age_entry.focus()
                return

        else:

            age = None

        # ------------------------------------------------------
        # UPDATE DATABASE
        # ------------------------------------------------------

        try:

            update_family_member(
                self.member_id,
                name,
                relation,
                phone,
                age,
                gender,
                status
            )

            messagebox.showinfo(
                "Success",
                "Family member updated successfully."
            )

            self.destroy()

        except Exception as e:

            messagebox.showerror(
                "Database Error",
                f"Unable to update family member:\n\n{e}"
            )