import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES, initialize_theme, configure_root, page_header
from tkinter import filedialog, messagebox
from PIL import Image
import os
import re
import sys

from database.resident_db import (
    get_resident_by_id,
    update_resident
)
from database.create_database import get_connection


# ==========================================
# Project Path
# ==========================================

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

# ==========================================
# Theme
# ==========================================

initialize_theme()


class EditResidentApp(ctk.CTk):

    def __init__(self, resident_id):

        super().__init__()
        configure_root(self)

        try:
            self.resident_id = int(resident_id)
        except (TypeError, ValueError):
            messagebox.showerror(
                "Resident Error",
                "Resident ID must be a valid number."
            )
            self.destroy()
            return

        self.title("Edit Resident")

        self.geometry("1100x750")
        self.minsize(900, 650)
        self.resizable(True, True)
        try:
            self.state("zoomed")
        except Exception:
            pass

        self.photo_path = ""

        self.face_folder = ""

        # ==========================================

        title = ctk.CTkLabel(

            self,

            text="✏ Edit Resident",

            font=FONTS["page_title"],
            text_color=COLORS["text"],
        )

        title.pack(pady=(20,10))

        subtitle = ctk.CTkLabel(

            self,

            text="Sentinel AI Smart Society Management System",

            font=FONTS["body"],
            text_color=COLORS["text"],
        )

        subtitle.pack()

        # ==========================================

        self.body = ctk.CTkScrollableFrame(

            self,

            width=860,

            height=650,
            fg_color=COLORS["surface_alt"],
            corner_radius=SIZES["corner"],
            border_width=1,
            border_color=COLORS["border_soft"],
        )

        self.body.pack(

            fill="both",

            expand=True,

            padx=20,

            pady=20

        )

        # ==========================================

        content = ctk.CTkFrame(

            self.body,

            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        content.pack(fill="both", expand=True)

        left = ctk.CTkFrame(

            content,

            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        left.pack(

            side="left",

            fill="both",

            expand=True,

            padx=(0,20)

        )

        right = ctk.CTkFrame(

            content,

            width=260,

            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        right.pack(

            side="right",

            fill="y"

        )

        right.pack_propagate(False)

        # ==========================================
        # Resident Information
        # ==========================================

        self.section_title("🏠 Resident Information", left)

        self.name_entry = self.create_entry(
            left,
            "Resident Name"
        )

        block_label = ctk.CTkLabel(
            left,
            text="🏢 Block",
            font=FONTS["body"],
            text_color=COLORS["text"],
        )

        block_label.pack(anchor="w")

        self.block_combo = ctk.CTkComboBox(
            left,
            width=300,
            values=[
                "A",
                "B",
                "C",
                "D",
                "E"
            ],
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
        )

        self.block_combo.pack(
            anchor="w",
            pady=(5,15)
        )

        self.flat_entry = self.create_entry(
            left,
            "Flat Number"
        )

        self.section_title("📞 Contact", left)

        self.phone_entry = self.create_entry(
            left,
            "Phone"
        )

        self.email_entry = self.create_entry(
            left,
            "Email"
        )

        self.section_title("🚗 Additional", left)

        self.vehicle_entry = self.create_entry(
            left,
            "Vehicle Number"
        )

        self.emergency_entry = self.create_entry(
            left,
            "Emergency Contact"
        )

        self.family_entry = self.create_entry(
            left,
            "Family Members"
        )

        self.family_entry.configure(
            state="disabled"
        )

        ctk.CTkLabel(
            left,
            text=(
                "Family count is calculated from the "
                "registered family records."
            ),
            text_color=COLORS["text_muted"],
            font=FONTS["body"],
            wraplength=300,
            justify="left"
        ).pack(
            anchor="w",
            pady=(0, 10)
        )

        self.section_title("⚙ Status", left)

        self.status_combo = ctk.CTkComboBox(
            left,
            width=300,
            values=[
                "Active",
                "Inactive"
            ],
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
        )

        self.status_combo.pack(anchor="w")

        # ==========================================
        # PHOTO SECTION (RIGHT SIDE)
        # ==========================================

        ctk.CTkLabel(
            right,
            text="Resident Photo",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=15)

        self.preview = ctk.CTkLabel(
            right,
            text="📷\nNo Photo",
            width=220,
            height=220,
            font=FONTS["section_title"],
            corner_radius=15,
            text_color=COLORS["text"],
        )

        self.preview.pack(pady=10)

        ctk.CTkButton(
            right,
            text="Browse Photo",
            width=180,
            height=SIZES["button_height"],
            command=self.select_photo,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(pady=10)

        self.photo_label = ctk.CTkLabel(
            right,
            text="No Photo Selected",
            wraplength=200,
            font=FONTS["body"],
            text_color=COLORS["text"],
        )

        self.photo_label.pack()

        # ==========================================
        # FACE DATASET
        # ==========================================

        ctk.CTkLabel(
            right,
            text="Face Dataset",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=(25, 10))

        ctk.CTkButton(
            right,
            text="Managed by Face Enrollment",
            width=180,
            state="disabled",
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack()

        ctk.CTkLabel(
            right,
            text=(
                "Use the Resident/Family profile face-enrollment "
                "button to capture 100 verified images."
            ),
            text_color=COLORS["text_muted"],
            font=FONTS["body"],
            wraplength=250,
            justify="center"
        ).pack(pady=(8, 0))

        self.folder_label = ctk.CTkLabel(
            right,
            text="No Folder Selected",
            wraplength=200,
            font=FONTS["body"],
            text_color=COLORS["text"],
        )

        self.folder_label.pack(pady=8)

        # ==========================================
        # BUTTONS
        # ==========================================

        button_frame = ctk.CTkFrame(
            self.body,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        button_frame.pack(pady=30)

        ctk.CTkButton(
            button_frame,
            text="💾 Update Resident",
            width=190,
            height=48,
            font=FONTS["button"],
            command=self.update_resident_data,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            corner_radius=10,
        ).grid(row=0, column=0, padx=10)

        ctk.CTkButton(
            button_frame,
            text="🧹 Reset",
            width=190,
            height=48,
            font=FONTS["button"],
            fg_color=COLORS["warning"],
            hover_color=COLORS["warning_hover"],
            command=self.load_resident,
            text_color=COLORS["text"],
            corner_radius=10,
        ).grid(row=0, column=1, padx=10)

        ctk.CTkButton(
            button_frame,
            text="❌ Cancel",
            width=190,
            height=48,
            font=FONTS["button"],
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            command=self.destroy,
            text_color=COLORS["text"],
            corner_radius=10,
        ).grid(row=0, column=2, padx=10)

        # ==========================================
        # FOOTER
        # ==========================================

        ctk.CTkLabel(
            self,
            text="Sentinel AI Security System v2.0",
            text_color=COLORS["text_muted"],
            font=FONTS["body"]
        ).pack(pady=8)

        # ==========================================
        # LOAD DATA FROM DATABASE
        # ==========================================

        self.load_resident()

    # ==========================================================
    # SECTION TITLE
    # ==========================================================

    def section_title(self, text, parent):

        frame = ctk.CTkFrame(
            parent,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        frame.pack(fill="x", pady=(20, 10))

        ctk.CTkLabel(
            frame,
            text=text,
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")

        ctk.CTkFrame(
            frame,
            height=2,
            fg_color=COLORS["border"],
            corner_radius=SIZES["corner"],
        ).pack(fill="x", pady=(6, 0))

    # ==========================================================
    # CREATE ENTRY
    # ==========================================================

    def create_entry(self, parent, placeholder):

        entry = ctk.CTkEntry(
            parent,
            width=500,
            height=45,
            placeholder_text=placeholder,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        entry.pack(pady=8)

        return entry

    # ==========================================================
    # SELECT PHOTO
    # ==========================================================

    def select_photo(self):

        path = filedialog.askopenfilename(
            title="Select Resident Photo",
            filetypes=[
                ("Images", "*.png *.jpg *.jpeg")
            ]
        )

        if path:

            self.photo_path = path

            self.photo_label.configure(
                text=os.path.basename(path)
            )

            image = ctk.CTkImage(
                light_image=Image.open(path),
                dark_image=Image.open(path),
                size=(160, 160)
            )

            self.preview.configure(
                image=image,
                text=""
            )

            self.preview.image = image

    # ==========================================================
    # SELECT FACE FOLDER
    # ==========================================================

    def select_folder(self):

        path = filedialog.askdirectory(
            title="Select Face Dataset Folder"
        )

        if path:

            self.face_folder = path

            self.folder_label.configure(
                text=os.path.basename(path)
            )

    # ==========================================================
    # RESOLVE SAVED PHOTO PATH
    # ==========================================================

    def resolve_photo_path(self, photo_path):
        if not photo_path:
            return None

        if os.path.isabs(photo_path):
            resolved_path = photo_path
        else:
            resolved_path = os.path.join(
                BASE_DIR,
                photo_path
            )

        if os.path.isfile(resolved_path):
            return resolved_path

        return None

    # ==========================================================
    # COUNT HOUSEHOLD MEMBERS CURRENTLY INSIDE
    # ==========================================================

    def household_inside_count(self):
        conn = get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute(
                """
                SELECT COUNT(*)
                FROM face_logs
                WHERE status = 'IN'
                  AND (
                        (
                            person_type = 'Resident'
                            AND person_id = ?
                        )
                        OR (
                            person_type = 'Family Member'
                            AND person_id IN (
                                SELECT id
                                FROM family_members
                                WHERE resident_id = ?
                            )
                        )
                      )
                """,
                (
                    self.resident_id,
                    self.resident_id
                )
            )

            return cursor.fetchone()[0]

        finally:
            conn.close()

    # ==========================================================
    # LOAD RESIDENT
    # ==========================================================

    def load_resident(self):

        resident = get_resident_by_id(self.resident_id)

        if resident is None:

            messagebox.showerror(
                "Error",
                "Resident not found."
            )

            self.destroy()

            return

        self.name_entry.delete(0, "end")
        self.name_entry.insert(0, resident[1])

        self.block_combo.set(resident[5])

        self.flat_entry.delete(0, "end")
        self.flat_entry.insert(0, resident[2])

        self.phone_entry.delete(0, "end")
        self.phone_entry.insert(0, resident[3])

        self.email_entry.delete(0, "end")
        self.email_entry.insert(0, resident[4])

        self.vehicle_entry.delete(0, "end")
        self.vehicle_entry.insert(0, resident[6])

        self.emergency_entry.delete(0, "end")
        self.emergency_entry.insert(0, resident[7])

        self.family_entry.configure(
            state="normal"
        )
        self.family_entry.delete(0, "end")
        self.family_entry.insert(0, str(resident[8]))
        self.family_entry.configure(
            state="disabled"
        )

        self.status_combo.set(resident[11])

        self.photo_path = resident[9]
        self.face_folder = resident[10]

        # Photo preview

        resolved_photo_path = self.resolve_photo_path(
            self.photo_path
        )

        if resolved_photo_path:

            image = ctk.CTkImage(
                light_image=Image.open(resolved_photo_path),
                dark_image=Image.open(resolved_photo_path),
                size=(160, 160)
            )

            self.preview.configure(
                image=image,
                text=""
            )

            self.preview.image = image

            self.photo_label.configure(
                text=os.path.basename(self.photo_path)
            )

        else:

            self.preview.configure(
                image=None,
                text="📷\nNo Photo"
            )

            self.photo_label.configure(
                text="No Photo Selected"
            )

        if self.face_folder:

            self.folder_label.configure(
                text=os.path.basename(self.face_folder)
            )

        else:

            self.folder_label.configure(
                text="No Folder Selected"
            )

    # ==========================================================
    # UPDATE RESIDENT
    # ==========================================================

    def update_resident_data(self):

        name = self.name_entry.get().strip()
        block = self.block_combo.get().strip()
        flat = self.flat_entry.get().strip()
        phone = self.phone_entry.get().strip()
        email = self.email_entry.get().strip()

        vehicle = self.vehicle_entry.get().strip()
        emergency = self.emergency_entry.get().strip()
        family = self.family_entry.get().strip()
        status = self.status_combo.get()

        # ---------------- Validation ----------------

        if name == "":
            messagebox.showerror(
                "Validation",
                "Resident Name is required."
            )
            return

        if flat == "":
            messagebox.showerror(
                "Validation",
                "Flat Number is required."
            )
            return

        if phone:

            if not phone.isdigit():

                messagebox.showerror(
                    "Validation",
                    "Phone number must contain only digits."
                )
                return

            if len(phone) != 10:

                messagebox.showerror(
                    "Validation",
                    "Phone number must be 10 digits."
                )
                return

        if email:

            pattern = r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"

            if re.match(pattern, email) is None:

                messagebox.showerror(
                    "Validation",
                    "Invalid Email Address."
                )
                return

        try:

            family = int(family) if family else 1

        except:

            messagebox.showerror(
                "Validation",
                "Family Members must be numeric."
            )
            return

        if family < 0:
            messagebox.showerror(
                "Validation",
                "Family Members cannot be negative."
            )
            return

        # A household cannot be disabled while the resident or one
        # of their family members is recorded inside the society.
        if status.strip().lower() == "inactive":
            try:
                inside_count = self.household_inside_count()
            except Exception as error:
                messagebox.showerror(
                    "Database Error",
                    (
                        "Unable to verify household entry status.\n\n"
                        f"{error}"
                    )
                )
                return

            if inside_count > 0:
                messagebox.showerror(
                    "Resident Still Inside",
                    (
                        "This resident cannot be marked Inactive while "
                        f"{inside_count} household member(s) are recorded "
                        "inside the society. Record their exit first."
                    )
                )
                return

        try:

            updated = update_resident(

                resident_id=self.resident_id,

                name=name,
                block=block,
                flat_number=flat,
                phone=phone,
                email=email,
                vehicle_number=vehicle,
                emergency_contact=emergency,
                family_members=family,
                photo=self.photo_path,
                face_folder=self.face_folder,
                status=status

            )

            if not updated:
                messagebox.showerror(
                    "Update Failed",
                    "Resident was not found or no record was updated."
                )
                return

            messagebox.showinfo(
                "Success",
                "Resident Updated Successfully!"
            )

            self.destroy()

        except Exception as e:

            messagebox.showerror(
                "Database Error",
                str(e)
            )


# ==========================================================
# MAIN
# ==========================================================

if __name__ == "__main__":

    if len(sys.argv) < 2:

        print("Resident ID Missing")

    else:

        resident_id = int(sys.argv[1])

        app = EditResidentApp(resident_id)

        app.mainloop()
