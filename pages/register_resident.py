import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES, initialize_theme, configure_root, page_header
from tkinter import filedialog, messagebox

from PIL import Image

import os
import re
import subprocess
import sys


from database.create_database import get_connection

from database.resident_db import (
    add_resident,
    update_resident_status,
    update_resident_face_folder
)

from database.family_member_db import (
    get_family_member_by_id,
    update_family_member_face_folder
)

from database.resident_account_db import create_resident_account



# ==========================================================
# PROJECT PATH
# ==========================================================

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)


# ==========================================================
# THEME
# ==========================================================

initialize_theme()


# ==========================================================
# REGISTER RESIDENT
# ==========================================================

class RegisterResidentApp(ctk.CTk):

    def __init__(self):

        super().__init__()
        configure_root(self)

        self.title(
            "Sentinel AI - Register Resident"
        )

        # --------------------------------------------------
        # RESPONSIVE WINDOW
        # --------------------------------------------------

        self.geometry("1100x700")
        self.minsize(900, 600)
        self.resizable(True, True)

        self.after(
            150,
            self.maximize_window
        )

        # --------------------------------------------------
        # VARIABLES
        # --------------------------------------------------

        self.photo_path = ""

        # ==================================================
        # HEADER
        # ==================================================

        title = ctk.CTkLabel(
            self,
            text="🏠 Register New Resident",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        )

        title.pack(
            pady=(20, 10)
        )

        subtitle = ctk.CTkLabel(
            self,
            text="Sentinel AI Smart Society Management System",
            font=FONTS["body"],
            text_color=COLORS["text"],
        )

        subtitle.pack()

        # ==================================================
        # SCROLLABLE BODY
        # ==================================================

        self.body = ctk.CTkScrollableFrame(
            self,
            fg_color=COLORS["surface_alt"],
            corner_radius=SIZES["corner"],
            border_width=1,
            border_color=COLORS["border_soft"],
        )

        self.body.pack(
            padx=20,
            pady=20,
            fill="both",
            expand=True
        )

        # ==================================================
        # CONTENT AREA
        # ==================================================

        content_frame = ctk.CTkFrame(
            self.body,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        content_frame.pack(
            fill="both",
            expand=True,
            padx=20
        )

        # --------------------------------------------------
        # LEFT COLUMN
        # --------------------------------------------------

        left_frame = ctk.CTkFrame(
            content_frame,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        left_frame.pack(
            side="left",
            fill="both",
            expand=True,
            padx=(0, 20)
        )

        # --------------------------------------------------
        # RIGHT COLUMN
        # --------------------------------------------------

        right_frame = ctk.CTkFrame(
            content_frame,
            width=260,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        right_frame.pack(
            side="right",
            fill="y"
        )

        right_frame.pack_propagate(
            False
        )

        # ==================================================
        # RESIDENT INFORMATION
        # ==================================================

        self.section_title(
            "🏠 Resident Information",
            left_frame
        )

        self.name_entry = self.create_entry(
            left_frame,
            "👤 Resident Name *"
        )

        # --------------------------------------------------
        # BLOCK
        # --------------------------------------------------

        ctk.CTkLabel(
            left_frame,
            text="🏢 Block",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w"
        )

        self.block_combo = ctk.CTkComboBox(
            left_frame,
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
            pady=(5, 15)
        )

        self.block_combo.set(
            "A"
        )

        # --------------------------------------------------
        # FLAT
        # --------------------------------------------------

        self.flat_entry = self.create_entry(
            left_frame,
            "🚪 Flat Number *"
        )

        # ==================================================
        # CONTACT INFORMATION
        # ==================================================

        self.section_title(
            "📞 Contact Information",
            left_frame
        )

        self.phone_entry = self.create_entry(
            left_frame,
            "📱 Phone Number *"
        )

        self.email_entry = self.create_entry(
            left_frame,
            "📧 Email Address"
        )

        # ==================================================
        # ADDITIONAL INFORMATION
        # ==================================================

        self.section_title(
            "🚗 Additional Details",
            left_frame
        )

        self.vehicle_entry = self.create_entry(
            left_frame,
            "🚗 Vehicle Number"
        )

        self.emergency_entry = self.create_entry(
            left_frame,
            "📞 Emergency Contact"
        )

        self.family_entry = self.create_entry(
            left_frame,
            "👨‍👩‍👧 Number of Family Members *"
        )

        # ==================================================
        # RESIDENT LOGIN PASSWORD
        # ==================================================

        self.section_title(
            "🔐 Resident Portal Account",
            left_frame
        )

        self.password_entry = ctk.CTkEntry(
            left_frame,
            width=500,
            height=45,
            placeholder_text="Create Password *",
            show="*",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.password_entry.pack(
            pady=8
        )

        self.confirm_password_entry = ctk.CTkEntry(
            left_frame,
            width=500,
            height=45,
            placeholder_text="Confirm Password *",
            show="*",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.confirm_password_entry.pack(
            pady=8
        )

        # ==================================================
        # REGISTRATION STATUS
        # ==================================================

        self.section_title(
            "⚙ Registration Status",
            left_frame
        )

        self.status_label = ctk.CTkLabel(
            left_frame,
            text="🟡 Pending until household registration completes",
            font=FONTS["body_bold"],
            text_color=COLORS["warning"]
        )

        self.status_label.pack(
            anchor="w",
            pady=(5, 15)
        )

        # ==================================================
        # PHOTO SECTION
        # ==================================================

        ctk.CTkLabel(
            right_frame,
            text="Resident Photo",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(
            pady=15
        )

        self.preview = ctk.CTkLabel(
            right_frame,
            text="📷\nNo Photo",
            width=220,
            height=220,
            font=FONTS["section_title"],
            corner_radius=15,
            text_color=COLORS["text"],
        )

        self.preview.pack(
            pady=10
        )

        ctk.CTkButton(
            right_frame,
            text="Browse Photo",
            command=self.select_photo,
            width=180,
            height=SIZES["button_height"],
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(
            pady=10
        )

        self.photo_label = ctk.CTkLabel(
            right_frame,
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
            right_frame,
            text="Face Registration",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(
            pady=(30, 10)
        )

        ctk.CTkLabel(
            right_frame,
            text=(
                "Profile photo is required for\n"
                "resident information.\n\n"
                "Face Recognition enrollment is\n"
                "required to complete registration."
            ),
            justify="center",
            text_color=COLORS["text_muted"],
            font=FONTS["body"],
        ).pack(
            pady=5
        )

        # ==================================================
        # BUTTON AREA
        # ==================================================

        button_frame = ctk.CTkFrame(
            self.body,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        button_frame.pack(
            pady=30
        )

        self.save_btn = ctk.CTkButton(
            button_frame,
            text="✅ Start Registration",
            width=210,
            height=48,
            font=FONTS["button"],
            command=self.save_resident,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            corner_radius=10,
        )

        self.save_btn.grid(
            row=0,
            column=0,
            padx=10
        )

        clear_btn = ctk.CTkButton(
            button_frame,
            text="🧹 Clear",
            width=170,
            height=48,
            font=FONTS["button"],
            fg_color=COLORS["warning"],
            hover_color=COLORS["warning_hover"],
            command=self.clear_form,
            text_color=COLORS["text"],
            corner_radius=10,
        )

        clear_btn.grid(
            row=0,
            column=1,
            padx=10
        )

        cancel_btn = ctk.CTkButton(
            button_frame,
            text="❌ Cancel",
            width=170,
            height=48,
            font=FONTS["button"],
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            command=self.cancel,
            text_color=COLORS["text"],
            corner_radius=10,
        )

        cancel_btn.grid(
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
        ).pack(
            pady=8
        )

        self.name_entry.focus()

    # ======================================================
    # MAXIMIZE WINDOW
    # ======================================================

    def maximize_window(self):

        try:
            self.state("zoomed")

        except Exception:

            try:
                screen_width = self.winfo_screenwidth()
                screen_height = self.winfo_screenheight()

                self.geometry(
                    f"{screen_width}x{screen_height}+0+0"
                )

            except Exception:
                pass


    # ======================================================
    # SECTION TITLE
    # ======================================================

    def section_title(
        self,
        text,
        parent=None
    ):

        if parent is None:
            parent = self.body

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
        ).pack(
            anchor="w"
        )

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

    def create_entry(
        self,
        parent,
        placeholder
    ):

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

        entry.pack(
            pady=8
        )

        return entry

    # ======================================================
    # SELECT PHOTO
    # ======================================================

    def select_photo(self):

        path = filedialog.askopenfilename(
            title="Select Resident Photo",
            filetypes=[
                (
                    "Images",
                    "*.png *.jpg *.jpeg"
                )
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
    # VALIDATE PHONE
    # ======================================================

    def valid_phone(
        self,
        phone,
        required=False
    ):

        if not phone:

            return not required

        return bool(
            re.fullmatch(
                r"\d{10}",
                phone
            )
        )

    # ======================================================
    # CHECK FLAT
    # ======================================================

    def flat_already_registered(
        self,
        flat
    ):

        conn = get_connection()

        cursor = conn.cursor()

        cursor.execute(
            """
            SELECT id, name, status
            FROM residents
            WHERE flat_number = ?
            AND status IN ('Active', 'Pending')
            LIMIT 1
            """,
            (flat,)
        )

        row = cursor.fetchone()

        conn.close()

        return row

    # ======================================================
    # CHECK PHONE OR EMAIL
    # ======================================================

    def contact_already_registered(
        self,
        phone,
        email
    ):
        """Find an active or pending resident using this contact."""

        conn = get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute(
                """
                SELECT
                    id,
                    name,
                    flat_number,
                    phone,
                    email,
                    status
                FROM residents
                WHERE status IN ('Active', 'Pending')
                  AND (
                        TRIM(phone) = ?
                        OR (
                            ? != ''
                            AND LOWER(TRIM(email))
                                = LOWER(?)
                        )
                      )
                ORDER BY id
                LIMIT 1
                """,
                (phone, email, email)
            )

            return cursor.fetchone()

        finally:
            conn.close()

    # ======================================================
    # SAVE RESIDENT
    # ======================================================

    def save_resident(self):

        name = (
            self.name_entry
            .get()
            .strip()
        )

        block = (
            self.block_combo
            .get()
            .strip()
        )

        flat = (
            self.flat_entry
            .get()
            .strip()
        )

        phone = (
            self.phone_entry
            .get()
            .strip()
        )

        email = (
            self.email_entry
            .get()
            .strip()
        )

        vehicle = (
            self.vehicle_entry
            .get()
            .strip()
        )

        emergency = (
            self.emergency_entry
            .get()
            .strip()
        )

        family_text = (
            self.family_entry
            .get()
            .strip()
        )

        password = (
            self.password_entry
            .get()
        )

        confirm_password = (
            self.confirm_password_entry
            .get()
        )

        # ==================================================
        # NAME
        # ==================================================

        if not name:

            messagebox.showerror(
                "Validation",
                "Resident Name is required."
            )

            self.name_entry.focus()

            return

        # ==================================================
        # FLAT
        # ==================================================

        if not flat:

            messagebox.showerror(
                "Validation",
                "Flat Number is required."
            )

            self.flat_entry.focus()

            return

        if len(flat) > 10:

            messagebox.showerror(
                "Validation",
                "Invalid Flat Number."
            )

            return

        # ==================================================
        # PHONE
        # ==================================================

        if not self.valid_phone(
            phone,
            required=True
        ):

            messagebox.showerror(
                "Validation",
                "Phone number must contain exactly 10 digits."
            )

            self.phone_entry.focus()

            return

        # ==================================================
        # EMAIL
        # ==================================================

        if email:

            pattern = (
                r"^[A-Za-z0-9._%+-]+@"
                r"[A-Za-z0-9.-]+\."
                r"[A-Za-z]{2,}$"
            )

            if re.match(
                pattern,
                email
            ) is None:

                messagebox.showerror(
                    "Validation",
                    "Invalid Email Address."
                )

                self.email_entry.focus()

                return

        # ==================================================
        # VEHICLE
        # ==================================================

        if vehicle and len(vehicle) < 5:

            messagebox.showerror(
                "Validation",
                "Vehicle number is invalid."
            )

            self.vehicle_entry.focus()

            return

        # ==================================================
        # EMERGENCY CONTACT
        # ==================================================

        if emergency:

            if not self.valid_phone(
                emergency
            ):

                messagebox.showerror(
                    "Validation",
                    (
                        "Emergency contact must "
                        "contain exactly 10 digits."
                    )
                )

                self.emergency_entry.focus()

                return

        # ==================================================
        # FAMILY COUNT
        # ==================================================

        if family_text == "":

            family_count = 0

        else:

            try:

                family_count = int(
                    family_text
                )

                if family_count < 0:

                    raise ValueError

            except ValueError:

                messagebox.showerror(
                    "Validation",
                    (
                        "Family Members must be "
                        "0 or greater."
                    )
                )

                self.family_entry.focus()

                return

        # ==================================================
        # RESIDENT ACCOUNT PASSWORD
        # ==================================================

        if not password:

            messagebox.showerror(
                "Validation",
                "Please create a password for the Resident Portal."
            )

            self.password_entry.focus()
            return

        if len(password) < 6:

            messagebox.showerror(
                "Validation",
                "Password must contain at least 6 characters."
            )

            self.password_entry.focus()
            return

        if password != confirm_password:

            messagebox.showerror(
                "Validation",
                "Password and Confirm Password do not match."
            )

            self.confirm_password_entry.focus()
            return

        # ==================================================
        # PHOTO
        # ==================================================

        if not self.photo_path:

            messagebox.showerror(
                "Validation",
                "Please select a resident photo."
            )

            return

        # ==================================================
        # DUPLICATE FLAT
        # ==================================================

        existing = self.flat_already_registered(
            flat
        )

        if existing:

            messagebox.showerror(
                "Flat Already Registered",
                (
                    f"Flat {flat} already belongs to:\n\n"
                    f"{existing[1]}\n"
                    f"Status: {existing[2]}"
                )
            )

            return

        # ==================================================
        # DUPLICATE PHONE / EMAIL
        # ==================================================

        existing_contact = self.contact_already_registered(
            phone,
            email
        )

        if existing_contact:
            existing_name = existing_contact[1]
            existing_flat = existing_contact[2]
            existing_phone = existing_contact[3]

            if existing_phone == phone:
                duplicate_field = "phone number"
            else:
                duplicate_field = "email address"

            messagebox.showerror(
                "Contact Already Registered",
                (
                    f"This {duplicate_field} is already linked to:\n\n"
                    f"Resident: {existing_name}\n"
                    f"Flat: {existing_flat}\n\n"
                    "Use a unique phone number and email address."
                )
            )

            return

        # ==================================================
        # START WORKFLOW
        # ==================================================

        self.save_btn.configure(
            state="disabled",
            text="Registering..."
        )

        try:

            self.start_registration_workflow(
                name=name,
                block=block,
                flat=flat,
                phone=phone,
                email=email,
                vehicle=vehicle,
                emergency=emergency,
                family_count=family_count,
                password=password
            )

        finally:

            self.save_btn.configure(
                state="normal",
                text="✅ Start Registration"
            )

    # ======================================================
    # CAPTURE FACE DATASET
    # ======================================================

    def capture_face_dataset(
        self,
        person_type,
        person_id,
        person_name
    ):

        capture_script = os.path.join(
            BASE_DIR,
            "capture_faces.py"
        )

        if not os.path.exists(capture_script):
            raise RuntimeError(
                "capture_faces.py was not found."
            )

        messagebox.showinfo(
            "Face Enrollment",
            (
                f"Face enrollment will now start for:\n\n"
                f"Name: {person_name}\n"
                f"Type: {person_type}\n\n"
                "The camera will capture 100 face images.\n"
                "Please complete the full capture."
            )
        )

        result = subprocess.run(
            [
                sys.executable,
                capture_script,
                person_type,
                str(person_id),
                person_name
            ],
            cwd=BASE_DIR
        )

        # capture_faces.py returns:
        # 0 = all 100 images captured
        # 2 = incomplete / user stopped
        if result.returncode != 0:

            messagebox.showwarning(
                "Face Enrollment Incomplete",
                (
                    f"Face enrollment was not completed for "
                    f"{person_name}.\n\n"
                    "The household will remain Pending."
                )
            )

            return None

        safe_type = (
            person_type
            .replace(" ", "")
            .replace("/", "")
            .replace("\\", "")
        )

        face_folder = os.path.join(
            "dataset",
            f"{safe_type}_{person_id}"
        )

        return face_folder

    # ======================================================
    # TRAIN FACE RECOGNITION MODEL
    # ======================================================

    def train_face_model(self):

        train_script = os.path.join(
            BASE_DIR,
            "train_model.py"
        )

        if not os.path.exists(train_script):
            raise RuntimeError(
                "train_model.py was not found."
            )

        messagebox.showinfo(
            "Face Model Training",
            (
                "All household face datasets are complete.\n\n"
                "Sentinel AI will now train the "
                "face recognition model."
            )
        )

        result = subprocess.run(
            [
                sys.executable,
                train_script
            ],
            cwd=BASE_DIR
        )

        if result.returncode != 0:

            messagebox.showerror(
                "Training Failed",
                (
                    "Face model training could not be completed.\n\n"
                    "Resident will remain Pending."
                )
            )

            return False

        return True

    # ======================================================
    # REGISTRATION WORKFLOW
    # ======================================================

    def start_registration_workflow(
        self,
        name,
        block,
        flat,
        phone,
        email,
        vehicle,
        emergency,
        family_count,
        password
    ):

        try:

            # ==================================================
            # STEP 1 - CREATE RESIDENT
            # ==================================================

            resident_id = add_resident(
                name=name,
                block=block,
                flat_number=flat,
                phone=phone,
                email=email,
                vehicle_number=vehicle,
                emergency_contact=emergency,
                family_members=family_count,
                photo=self.photo_path,
                face_folder="",
                status="Pending"
            )

            if not resident_id:

                raise RuntimeError(
                    "Resident ID was not generated."
                )

            print(
                "Resident created:",
                resident_id
            )

            messagebox.showinfo(
                "Step 1 Complete",
                (
                    "Resident details saved.\n\n"
                    f"Resident: {name}\n"
                    f"ID: {resident_id}\n"
                    f"Flat: {flat}\n\n"
                    "Status: Pending"
                )
            )

            # ==================================================
            # STEP 2 - FAMILY REGISTRATION
            # ==================================================

            family_member_ids = []

            if family_count > 0:

                from pages.register_family_members import (
                    RegisterFamilyMembers
                )

                family_window = RegisterFamilyMembers(
                    self,
                    resident_id,
                    family_count
                )

                family_window.grab_set()

                self.wait_window(
                    family_window
                )

                if not family_window.completed:

                    messagebox.showwarning(
                        "Registration Incomplete",
                        (
                            "Family member registration "
                            "was not completed.\n\n"
                            "Resident remains Pending."
                        )
                    )

                    return

                family_member_ids = (
                    family_window.created_member_ids
                )

                if (
                    len(family_member_ids)
                    != family_count
                ):

                    messagebox.showerror(
                        "Registration Incomplete",
                        (
                            f"{family_count} family members "
                            "were declared but only "
                            f"{len(family_member_ids)} "
                            "were registered."
                        )
                    )

                    return

            print(
                "Family IDs:",
                family_member_ids
            )

            # ==================================================
            # STEP 3 - CREATE RESIDENT LOGIN ACCOUNT
            # ==================================================

            account_created = create_resident_account(
                resident_id,
                password
            )

            if not account_created:

                messagebox.showerror(
                    "Account Creation Failed",
                    (
                        "Resident and family details were saved, "
                        "but the Resident Portal account could not be created.\n\n"
                        "Face enrollment has not started.\n"
                        "The resident will remain Pending."
                    )
                )

                return

            # ==================================================
            # STEP 4 - RESIDENT FACE ENROLLMENT
            # ==================================================

            resident_face_folder = self.capture_face_dataset(
                "Resident",
                resident_id,
                name
            )

            if not resident_face_folder:

                update_resident_status(
                    resident_id,
                    "Pending"
                )

                self.status_label.configure(
                    text="🔴 Registration Incomplete - Face Enrollment Required",
                    text_color=COLORS["danger"]
                )

                return

            # Save resident face dataset path only after
            # all 100 images were captured successfully.
            update_resident_face_folder(
                resident_id,
                resident_face_folder
            )

            print(
                "Resident face enrolled:",
                resident_face_folder
            )

            # ==================================================
            # STEP 5 - FAMILY FACE ENROLLMENT
            # ==================================================

            for member_id in family_member_ids:

                member = get_family_member_by_id(
                    member_id,
                    resident_id=resident_id
                )

                if not member:
                    messagebox.showerror(
                        "Family Member Error",
                        (
                            f"Family member ID {member_id} "
                            "could not be found.\n\n"
                            "Resident remains Pending."
                        )
                    )

                    update_resident_status(
                        resident_id,
                        "Pending"
                    )

                    return

                # family_members table:
                # id, resident_id, name, ...
                member_name = member[2]

                family_face_folder = self.capture_face_dataset(
                    "Family Member",
                    member_id,
                    member_name
                )

                if not family_face_folder:

                    update_resident_status(
                        resident_id,
                        "Pending"
                    )

                    self.status_label.configure(
                        text=(
                            "🔴 Registration Incomplete - "
                            f"{member_name} Face Enrollment Required"
                        ),
                        text_color=COLORS["danger"]
                    )

                    return

                update_family_member_face_folder(
                    member_id,
                    family_face_folder,
                    resident_id=resident_id
                )

                print(
                    "Family face enrolled:",
                    member_name,
                    family_face_folder
                )

            # ==================================================
            # STEP 6 - TRAIN FACE RECOGNITION MODEL
            # ==================================================

            training_success = self.train_face_model()

            if not training_success:

                update_resident_status(
                    resident_id,
                    "Pending"
                )

                self.status_label.configure(
                    text="🔴 Registration Incomplete - Model Training Failed",
                    text_color=COLORS["danger"]
                )

                return


            # ==================================================
            # STEP 7 - ACTIVATE RESIDENT
            # ==================================================

            update_resident_status(
                resident_id,
                "Active"
            )

            self.status_label.configure(
                text="🟢 Registration Complete - Active",
                text_color=COLORS["success"]
            )


            # ==================================================
            # FINAL SUCCESS
            # ==================================================

            messagebox.showinfo(
                "Registration Complete",
                (
                    "✅ Household registration completed!\n\n"
                    f"Resident: {name}\n"
                    f"Resident ID: {resident_id}\n"
                    f"Flat: {flat}\n"
                    f"Family Members: {len(family_member_ids)}\n\n"
                    "Resident Profile Photo: Saved ✅\n"
                    "Family Member Photos: Saved ✅\n"
                    "Resident Face: Enrolled ✅\n"
                    "Family Faces: Enrolled ✅\n"
                    "Face Recognition Model: Trained ✅\n"
                    "Resident Portal Account: Created ✅\n"
                    "Status: Active ✅\n\n"
                    "Registration is now fully complete.\n"
                    "You can login using your phone number or email."
                )
            )

            print("=" * 50)

            print(
                "HOUSEHOLD REGISTRATION COMPLETE"
            )

            print(
                "Resident:",
                name
            )

            print(
                "Resident ID:",
                resident_id
            )

            print(
                "Family IDs:",
                family_member_ids
            )

            print("=" * 50)

            self.clear_form()

        except Exception as e:

            messagebox.showerror(
                "Registration Error",
                (
                    "Registration could not be completed.\n\n"
                    f"{e}"
                )
            )

    # ======================================================
    # CLEAR FORM
    # ======================================================

    def clear_form(self):

        self.name_entry.delete(
            0,
            "end"
        )

        self.flat_entry.delete(
            0,
            "end"
        )

        self.phone_entry.delete(
            0,
            "end"
        )

        self.email_entry.delete(
            0,
            "end"
        )

        self.vehicle_entry.delete(
            0,
            "end"
        )

        self.emergency_entry.delete(
            0,
            "end"
        )

        self.family_entry.delete(
            0,
            "end"
        )

        self.password_entry.delete(
            0,
            "end"
        )

        self.confirm_password_entry.delete(
            0,
            "end"
        )

        self.block_combo.set(
            "A"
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
            text=(
                "🟡 Pending until household "
                "registration completes"
            ),
            text_color=COLORS["warning"]
        )

        self.name_entry.focus()

    # ======================================================
    # CANCEL
    # ======================================================

    def cancel(self):

        if messagebox.askyesno(
            "Close",
            "Close Resident Registration?"
        ):

            self.destroy()


# ==========================================================
# DIRECT RUN
# ==========================================================

def main():
    print("Starting Resident Registration...")

    app = RegisterResidentApp()
    app.mainloop()


if __name__ == "__main__":
    main()
