import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from tkinter import filedialog, messagebox
from PIL import Image

import os
import re
import sys
import subprocess

from database.create_database import get_connection

from database.visitor_db import (
    add_visitor,
    update_visitor_face_folder
)

from database.face_registry_db import save_face_registry


# ==========================================================
# PROJECT PATH
# ==========================================================

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

CAPTURE_SCRIPT = os.path.join(
    BASE_DIR,
    "capture_faces.py"
)

TRAIN_SCRIPT = os.path.join(
    BASE_DIR,
    "train_model.py"
)


# ==========================================================
# THEME
# ==========================================================

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


# ==========================================================
# REGISTER VISITOR
# ==========================================================

class RegisterVisitorApp(ctk.CTk):

    def __init__(self):

        super().__init__(fg_color=COLORS["app_bg"])

        self.title("Sentinel AI - Register Visitor")
        self.geometry("1100x750")
        self.minsize(
            900,
            650
        )
        self.resizable(
            True,
            True
        )
        try:
            self.state("zoomed")
        except Exception:
            pass

        self.photo_path = ""

        # ==================================================
        # HEADER
        # ==================================================

        ctk.CTkLabel(
            self,
            text="👤 Register New Visitor",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=(20, 10))

        ctk.CTkLabel(
            self,
            text="Sentinel AI Smart Society Management System",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack()

        # ==================================================
        # SCROLL BODY
        # ==================================================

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

        content = ctk.CTkFrame(
            self.body,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        content.pack(
            fill="both",
            expand=True
        )

        # ==================================================
        # LEFT SIDE
        # ==================================================

        left = ctk.CTkFrame(
            content,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        left.pack(
            side="left",
            fill="both",
            expand=True,
            padx=(0, 20)
        )

        # ==================================================
        # RIGHT SIDE
        # ==================================================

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

        # ==================================================
        # VISITOR INFORMATION
        # ==================================================

        self.section_title(
            "👤 Visitor Information",
            left
        )

        self.name_entry = self.create_entry(
            left,
            "Visitor Name *"
        )

        self.phone_entry = self.create_entry(
            left,
            "Phone Number"
        )

        self.company_entry = self.create_entry(
            left,
            "Company"
        )

        self.purpose_entry = self.create_entry(
            left,
            "Purpose of Visit"
        )

        # ==================================================
        # VISIT INFORMATION
        # ==================================================

        self.section_title(
            "🏠 Visit Information",
            left
        )

        self.flat_entry = self.create_entry(
            left,
            "Visiting Flat Number *"
        )

        ctk.CTkLabel(
            left,
            text="Visitor Type",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(anchor="w")

        self.type_combo = ctk.CTkComboBox(
            left,
            width=300,
            values=[
                "Guest",
                "Delivery",
                "Courier",
                "Electrician",
                "Plumber",
                "Maid",
                "Other"
            ],
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
            button_color=COLORS["primary"],
            button_hover_color=COLORS["primary_hover"],
        )

        self.type_combo.pack(
            anchor="w",
            pady=(5, 15)
        )

        self.type_combo.set("Guest")

        # ==================================================
        # ADDITIONAL INFORMATION
        # ==================================================

        self.section_title(
            "🚗 Additional Information",
            left
        )

        self.vehicle_entry = self.create_entry(
            left,
            "Vehicle Number"
        )

        self.idproof_entry = self.create_entry(
            left,
            "ID Proof (Aadhar / PAN / DL)"
        )

        # ==================================================
        # STATUS
        # ==================================================

        self.section_title(
            "⚙ Registration Status",
            left
        )

        self.status_label = ctk.CTkLabel(
            left,
            text="🟡 Face registration required",
            font=FONTS["body_bold"],
            text_color=COLORS["warning"]
        )

        self.status_label.pack(
            anchor="w",
            pady=(5, 15)
        )

        # ==================================================
        # VISITOR PHOTO
        # ==================================================

        ctk.CTkLabel(
            right,
            text="Visitor Photo",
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

        # ==================================================
        # FACE REGISTRATION INFO
        # ==================================================

        ctk.CTkLabel(
            right,
            text="Face Registration",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(
            pady=(30, 10)
        )

        ctk.CTkLabel(
            right,
            text=(
                "Camera will start automatically\n"
                "after visitor details are saved."
            ),
            justify="center",
            text_color=COLORS["text_muted"],
            font=FONTS["body"],
        ).pack()

        # ==================================================
        # BUTTONS
        # ==================================================

        button_frame = ctk.CTkFrame(
            self.body,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        button_frame.pack(pady=30)

        self.save_btn = ctk.CTkButton(
            button_frame,
            text="✅ Register Visitor",
            width=190,
            height=48,
            command=self.save_visitor,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        )

        self.save_btn.grid(
            row=0,
            column=0,
            padx=10
        )

        ctk.CTkButton(
            button_frame,
            text="🧹 Clear",
            width=190,
            height=48,
            fg_color=COLORS["warning"],
            hover_color=COLORS["warning_hover"],
            command=self.clear_form,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).grid(
            row=0,
            column=1,
            padx=10
        )

        ctk.CTkButton(
            button_frame,
            text="❌ Cancel",
            width=190,
            height=48,
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            command=self.destroy,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).grid(
            row=0,
            column=2,
            padx=10
        )

        # ==================================================
        # FOOTER
        # ==================================================

        ctk.CTkLabel(
            self,
            text="Sentinel AI Security System v2.0",
            text_color=COLORS["text_muted"],
            font=FONTS["body"]
        ).pack(pady=8)

        self.name_entry.focus()

    # ======================================================
    # SECTION TITLE
    # ======================================================

    def section_title(self, text, parent):

        frame = ctk.CTkFrame(
            parent,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        frame.pack(
            fill="x",
            pady=(20, 10)
        )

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
        ).pack(
            fill="x",
            pady=(6, 0)
        )

    # ======================================================
    # CREATE ENTRY
    # ======================================================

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

    # ======================================================
    # SELECT PHOTO
    # ======================================================

    def select_photo(self):

        path = filedialog.askopenfilename(
            title="Select Visitor Photo",
            filetypes=[
                ("Images", "*.png *.jpg *.jpeg")
            ]
        )

        if not path:
            return

        self.photo_path = path

        self.photo_label.configure(
            text=os.path.basename(path)
        )

        try:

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

        except Exception as e:

            messagebox.showerror(
                "Image Error",
                f"Unable to load image:\n\n{e}"
            )

    # ======================================================
    # CHECK VISITING FLAT
    # ======================================================

    def get_resident_for_flat(self, visiting_flat):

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
                WHERE LOWER(TRIM(flat_number))
                    = LOWER(TRIM(?))
                  AND LOWER(status) = 'active'
                LIMIT 1
                """,
                (visiting_flat,)
            )

            return cursor.fetchone()

        finally:
            conn.close()

    # ======================================================
    # CHECK DUPLICATE VISITOR IDENTITY
    # ======================================================

    def find_duplicate_visitor(
        self,
        phone,
        idproof
    ):
        if not phone and not idproof:
            return None

        conditions = []
        parameters = []

        if phone:
            conditions.append("TRIM(phone) = TRIM(?)")
            parameters.append(phone)

        if idproof:
            conditions.append(
                "LOWER(TRIM(id_proof)) = LOWER(TRIM(?))"
            )
            parameters.append(idproof)

        conn = get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute(
                f"""
                SELECT
                    id,
                    name,
                    phone,
                    id_proof,
                    status
                FROM visitors
                WHERE {' OR '.join(conditions)}
                ORDER BY id DESC
                LIMIT 1
                """,
                tuple(parameters)
            )

            return cursor.fetchone()

        finally:
            conn.close()

    # ======================================================
    # UPDATE REGISTRATION STATUS
    # ======================================================

    def update_registration_status(
        self,
        visitor_id,
        status
    ):
        conn = get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute(
                """
                UPDATE visitors
                SET status = ?
                WHERE id = ?
                """,
                (
                    status,
                    visitor_id
                )
            )

            updated = cursor.rowcount
            conn.commit()

            return updated

        except Exception:
            conn.rollback()
            raise

        finally:
            conn.close()

    # ======================================================
    # SAVE VISITOR
    # ======================================================

    def save_visitor(self):

        name = self.name_entry.get().strip()
        phone = self.phone_entry.get().strip()
        company = self.company_entry.get().strip()
        purpose = self.purpose_entry.get().strip()

        visiting_flat = (
            self.flat_entry
            .get()
            .strip()
        )

        visitor_type = self.type_combo.get()

        vehicle = (
            self.vehicle_entry
            .get()
            .strip()
        )

        idproof = (
            self.idproof_entry
            .get()
            .strip()
        )

        # ==================================================
        # VALIDATION
        # ==================================================

        if not name:

            messagebox.showerror(
                "Validation",
                "Visitor Name is required."
            )

            self.name_entry.focus()

            return

        if not visiting_flat:

            messagebox.showerror(
                "Validation",
                "Visiting Flat Number is required."
            )

            self.flat_entry.focus()

            return

        if phone:

            if not re.fullmatch(
                r"\d{10}",
                phone
            ):

                messagebox.showerror(
                    "Validation",
                    "Phone Number must contain exactly 10 digits."
                )

                self.phone_entry.focus()

                return

        if not self.photo_path or not os.path.isfile(
            self.photo_path
        ):

            messagebox.showerror(
                "Validation",
                (
                    "A visitor profile photo is required.\n\n"
                    "Please click Select Photo and choose "
                    "a valid image."
                )
            )

            return

        if not os.path.isfile(CAPTURE_SCRIPT):

            messagebox.showerror(
                "Missing File",
                f"Face capture script was not found:\n\n{CAPTURE_SCRIPT}"
            )

            return

        if not os.path.isfile(TRAIN_SCRIPT):

            messagebox.showerror(
                "Missing File",
                f"Training script was not found:\n\n{TRAIN_SCRIPT}"
            )

            return

        duplicate = self.find_duplicate_visitor(
            phone,
            idproof
        )

        if duplicate:
            duplicate_id = duplicate[0]
            duplicate_name = duplicate[1]

            messagebox.showerror(
                "Visitor Already Registered",
                (
                    "A visitor with this phone number or "
                    "ID proof already exists.\n\n"
                    f"Visitor ID: {duplicate_id}\n"
                    f"Visitor Name: {duplicate_name}\n\n"
                    "Please edit or re-enrol the existing "
                    "visitor instead of creating a duplicate."
                )
            )

            return

        # ==================================================
        # CHECK FLAT
        # ==================================================

        resident = self.get_resident_for_flat(
            visiting_flat
        )

        if not resident:

            messagebox.showerror(
                "Invalid Flat",
                (
                    f"No active resident was found "
                    f"for Flat {visiting_flat}."
                )
            )

            self.flat_entry.focus()

            return

        resident_id = resident[0]
        resident_name = resident[1]

        # ==================================================
        # CONFIRM
        # ==================================================

        confirm = messagebox.askyesno(
            "Confirm Visitor",
            (
                f"Visitor: {name}\n"
                f"Type: {visitor_type}\n"
                f"Visiting Flat: {visiting_flat}\n"
                f"Resident: {resident_name}\n\n"
                "Continue with visitor registration?"
            )
        )

        if not confirm:
            return

        self.save_btn.configure(
            state="disabled",
            text="Registering..."
        )

        try:

            self.start_registration_workflow(
                name=name,
                phone=phone,
                company=company,
                purpose=purpose,
                visiting_flat=visiting_flat,
                visitor_type=visitor_type,
                vehicle=vehicle,
                idproof=idproof,
                resident_id=resident_id,
                resident_name=resident_name
            )

        finally:

            self.save_btn.configure(
                state="normal",
                text="✅ Register Visitor"
            )

    # ======================================================
    # VISITOR REGISTRATION WORKFLOW
    # ======================================================

    def start_registration_workflow(
        self,
        name,
        phone,
        company,
        purpose,
        visiting_flat,
        visitor_type,
        vehicle,
        idproof,
        resident_id,
        resident_name
    ):

        visitor_id = None

        try:

            # ==================================================
            # STEP 1 - SAVE VISITOR
            # ==================================================

            visitor_id = add_visitor(
                name=name,
                phone=phone,
                company=company,
                visitor_type=visitor_type,
                image_path=self.photo_path,
                purpose=purpose,
                visiting_flat=visiting_flat,
                vehicle_number=vehicle,
                id_proof=idproof,
                face_folder="",
                status="Pending"
            )

            if not visitor_id:

                raise RuntimeError(
                    "Visitor ID was not generated."
                )

            print(
                "Visitor created:",
                visitor_id
            )

            # ==================================================
            # STEP 2 - FACE CAPTURE
            # ==================================================

            messagebox.showinfo(
                "Face Registration",
                (
                    "Visitor details saved.\n\n"
                    f"Visitor: {name}\n"
                    f"Visitor ID: {visitor_id}\n"
                    f"Visiting: {resident_name} "
                    f"(Flat {visiting_flat})\n\n"
                    "The camera will now open."
                )
            )

            face_ok = self.capture_visitor_face(
                visitor_id,
                name
            )

            if not face_ok:

                self.update_registration_status(
                    visitor_id,
                    "Pending"
                )

                self.status_label.configure(
                    text="🟠 Registration Pending",
                    text_color=COLORS["warning"]
                )

                messagebox.showwarning(
                    "Registration Incomplete",
                    (
                        "Visitor details were saved, "
                        "but face registration was not completed.\n\n"
                        f"Visitor ID: {visitor_id}"
                    )
                )

                return

            # ==================================================
            # STEP 3 - DATASET PATH
            # ==================================================

            dataset_path = os.path.join(
                "dataset",
                f"Visitor_{visitor_id}"
            )

            # ==================================================
            # STEP 4 - FACE REGISTRY
            # ==================================================

            save_face_registry(
                person_name=name,
                person_type="Visitor",
                person_id=visitor_id,
                dataset_path=dataset_path
            )

            # ==================================================
            # STEP 5 - UPDATE VISITOR
            # ==================================================

            face_folder_updated = update_visitor_face_folder(
                visitor_id,
                dataset_path
            )

            if not face_folder_updated:
                raise RuntimeError(
                    "Visitor face-folder record was not updated."
                )

            # ==================================================
            # STEP 6 - TRAIN MODEL
            # ==================================================

            messagebox.showinfo(
                "Training Model",
                (
                    "Visitor face captured successfully.\n\n"
                    "Updating Sentinel AI face recognition model..."
                )
            )

            if not self.train_face_model():

                self.update_registration_status(
                    visitor_id,
                    "Pending"
                )

                self.status_label.configure(
                    text="🟠 Registration Pending",
                    text_color=COLORS["warning"]
                )

                messagebox.showerror(
                    "Training Failed",
                    (
                        "Visitor details and face were saved, "
                        "but model training failed."
                    )
                )

                return

            status_updated = self.update_registration_status(
                visitor_id,
                "Registered"
            )

            if not status_updated:
                raise RuntimeError(
                    "Visitor registration status was not updated."
                )

            # ==================================================
            # COMPLETE
            # ==================================================

            self.status_label.configure(
                text="🟢 Visitor Registered",
                text_color=COLORS["success"]
            )

            messagebox.showinfo(
                "Visitor Registered",
                (
                    "✅ Visitor registration completed!\n\n"
                    f"Visitor: {name}\n"
                    f"Visitor ID: {visitor_id}\n"
                    f"Type: {visitor_type}\n"
                    f"Visiting Flat: {visiting_flat}\n"
                    f"Resident: {resident_name}\n"
                    f"Face Registration: Complete\n"
                    f"Model Training: Complete\n\n"
                    "Gate entry has NOT been marked yet.\n"
                    "Entry will be recorded when the visitor "
                    "is recognized at the gate."
                )
            )

            self.clear_form()

        except Exception as e:

            if visitor_id is not None:
                try:
                    self.update_registration_status(
                        visitor_id,
                        "Pending"
                    )
                except Exception as status_error:
                    print(
                        "Unable to preserve Pending status:",
                        status_error
                    )

            self.status_label.configure(
                text="🔴 Registration Incomplete",
                text_color=COLORS["danger"]
            )

            messagebox.showerror(
                "Registration Error",
                (
                    "Visitor registration could not "
                    f"be completed.\n\n{e}"
                )
            )

    # ======================================================
    # CAPTURE VISITOR FACE
    # ======================================================

    def capture_visitor_face(
        self,
        visitor_id,
        visitor_name
    ):

        try:

            result = subprocess.run(
                [
                    sys.executable,
                    CAPTURE_SCRIPT,
                    "Visitor",
                    str(visitor_id),
                    visitor_name
                ],
                cwd=BASE_DIR
            )

            return (
                result.returncode == 0
            )

        except Exception as e:

            messagebox.showerror(
                "Face Capture Error",
                (
                    f"Unable to capture face for "
                    f"{visitor_name}:\n\n{e}"
                )
            )

            return False

    # ======================================================
    # TRAIN MODEL
    # ======================================================

    def train_face_model(self):

        try:

            result = subprocess.run(
                [
                    sys.executable,
                    TRAIN_SCRIPT
                ],
                cwd=BASE_DIR
            )

            return (
                result.returncode == 0
            )

        except Exception as e:

            messagebox.showerror(
                "Training Error",
                (
                    "Unable to start model training:\n\n"
                    f"{e}"
                )
            )

            return False

    # ======================================================
    # CLEAR FORM
    # ======================================================

    def clear_form(self):

        self.name_entry.delete(
            0,
            "end"
        )

        self.phone_entry.delete(
            0,
            "end"
        )

        self.company_entry.delete(
            0,
            "end"
        )

        self.purpose_entry.delete(
            0,
            "end"
        )

        self.flat_entry.delete(
            0,
            "end"
        )

        self.vehicle_entry.delete(
            0,
            "end"
        )

        self.idproof_entry.delete(
            0,
            "end"
        )

        self.type_combo.set(
            "Guest"
        )

        self.photo_path = ""

        self.photo_label.configure(
            text="No Photo Selected"
        )

        self.preview.configure(
            image=None,
            text="📷\nNo Photo"
        )

        self.preview.image = None

        self.status_label.configure(
            text="🟡 Face registration required",
            text_color=COLORS["warning"]
        )

        self.name_entry.focus()


# ==========================================================
# DIRECT RUN
# ==========================================================

if __name__ == "__main__":

    app = RegisterVisitorApp()

    app.mainloop()
