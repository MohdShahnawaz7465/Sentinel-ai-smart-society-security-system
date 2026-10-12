import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES, initialize_theme
from tkinter import messagebox

from database.family_member_db import add_family_member


initialize_theme()


class AddFamilyMember(ctk.CTkToplevel):

    def __init__(self, parent, resident_id):

        super().__init__(parent, fg_color=COLORS["app_bg"])

        self.parent = parent
        self.resident_id = resident_id

        self.title("Add Family Member")
        self.geometry("600x700")
        self.resizable(False, False)

        # ==========================================
        # HEADER
        # ==========================================

        ctk.CTkLabel(
            self,
            text="➕ Add Family Member",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=(25, 5))

        ctk.CTkLabel(
            self,
            text=f"Resident ID: {resident_id}",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(pady=(0, 20))

        # ==========================================
        # FORM
        # ==========================================

        form = ctk.CTkFrame(
            self,
            fg_color=COLORS["surface"],
            corner_radius=SIZES["corner"],
        )

        form.pack(
            fill="both",
            expand=True,
            padx=30,
            pady=10
        )

        # ------------------------------------------
        # NAME
        # ------------------------------------------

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
            placeholder_text="Enter family member name",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.name_entry.pack(padx=30)

        # ------------------------------------------
        # RELATION
        # ------------------------------------------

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
            placeholder_text="Father / Mother / Son / Daughter...",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.relation_entry.pack(padx=30)

        # ------------------------------------------
        # PHONE
        # ------------------------------------------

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
            placeholder_text="Enter phone number",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.phone_entry.pack(padx=30)

        # ------------------------------------------
        # AGE
        # ------------------------------------------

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
            placeholder_text="Enter age",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.age_entry.pack(padx=30)

        # ------------------------------------------
        # GENDER
        # ------------------------------------------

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
            placeholder_text="Male / Female / Other",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.gender_entry.pack(padx=30)

        # ==========================================
        # BUTTONS
        # ==========================================

        button_frame = ctk.CTkFrame(
            self,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        button_frame.pack(
            fill="x",
            padx=30,
            pady=(5, 20)
        )

        ctk.CTkButton(
            button_frame,
            text="💾 Add Member",
            width=220,
            height=45,
            font=FONTS["button"],
            command=self.save_member,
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

        self.name_entry.focus()

    # ==================================================
    # SAVE MEMBER
    # ==================================================

    def save_member(self):

        name = self.name_entry.get().strip()
        relation = self.relation_entry.get().strip()
        phone = self.phone_entry.get().strip()
        age = self.age_entry.get().strip()
        gender = self.gender_entry.get().strip()

        # ==========================================
        # VALIDATION
        # ==========================================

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

        # Age
        if age:

            try:

                age = int(age)

                if age < 0 or age > 120:

                    raise ValueError

            except ValueError:

                messagebox.showwarning(
                    "Invalid Age",
                    "Age must be between 0 and 120."
                )

                self.age_entry.focus()
                return

        else:

            age = None

        # ==========================================
        # INSERT DATABASE
        # ==========================================

        try:

            member_id = add_family_member(
                self.resident_id,
                name,
                relation,
                phone,
                age,
                gender
            )

            messagebox.showinfo(
                "Success",
                f"Family member '{name}' added successfully."
            )

            self.destroy()

        except Exception as e:

            messagebox.showerror(
                "Database Error",
                f"Unable to add family member:\n\n{e}"
            )


# ==========================================================
# DIRECT TEST
# ==========================================================

if __name__ == "__main__":

    import sys

    if len(sys.argv) < 2:

        print(
            "Usage: python -m pages.add_family_member <resident_id>"
        )

        sys.exit(1)

    resident_id = int(sys.argv[1])

    root = ctk.CTk()
    root.withdraw()

    app = AddFamilyMember(
        root,
        resident_id
    )

    app.mainloop()