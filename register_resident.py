import customtkinter as ctk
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

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


# ==========================================================
# THEME
# ==========================================================

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")


# ==========================================================
# REGISTER RESIDENT
# ==========================================================

class RegisterResidentApp(ctk.CTk):

    def __init__(self):

        super().__init__()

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
            font=("Segoe UI", 28, "bold")
        )

        title.pack(
            pady=(20, 10)
        )

        subtitle = ctk.CTkLabel(
            self,
            text="Sentinel AI Smart Society Management System",
            font=("Segoe UI", 14)
        )

        subtitle.pack()

        # ==================================================
        # SCROLLABLE BODY
        # ==================================================

        self.body = ctk.CTkScrollableFrame(
            self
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
            fg_color="transparent"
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
            fg_color="transparent"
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
            fg_color="transparent"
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
            text="🏢 Block"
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
            ]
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
            show="*"
        )

        self.password_entry.pack(
            pady=8
        )

        self.confirm_password_entry = ctk.CTkEntry(
            left_frame,
            width=500,
            height=45,
            placeholder_text="Confirm Password *",
            show="*"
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
            font=("Segoe UI", 14, "bold"),
            text_color="#F1C40F"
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
            font=("Segoe UI", 20, "bold")
        ).pack(
            pady=15
        )

        self.preview = ctk.CTkLabel(
            right_frame,
            text="📷\nNo Photo",
            width=220,
            height=220,
            font=("Segoe UI", 18),
            corner_radius=15
        )

        self.preview.pack(
            pady=10
        )

        ctk.CTkButton(
            right_frame,
            text="Browse Photo",
            command=self.select_photo,
            width=180,
            height=42
        ).pack(
            pady=10
        )

        self.photo_label = ctk.CTkLabel(
            right_frame,
            text="No Photo Selected",
            wraplength=200
        )

        self.photo_label.pack()

        # ==================================================
        # FACE REGISTRATION INFO
        # ==================================================

        ctk.CTkLabel(
            right_frame,
            text="Face Registration",
            font=("Segoe UI", 18, "bold")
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
            text_color="#A0A0A0"
        ).pack(
            pady=5
        )

        # ==================================================
        # BUTTON AREA
        # ==================================================

        button_frame = ctk.CTkFrame(
            self.body,
            fg_color="transparent"
        )

        button_frame.pack(
            pady=30
        )

        self.save_btn = ctk.CTkButton(
            button_frame,
            text="✅ Start Registration",
            width=210,
            height=48,
            font=("Segoe UI", 15, "bold"),
            command=self.save_resident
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
            font=("Segoe UI", 15, "bold"),
            fg_color="#d97706",
            hover_color="#b45309",
            command=self.clear_form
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
            font=("Segoe UI", 15, "bold"),
            fg_color="#dc2626",
            hover_color="#b91c1c",
            command=self.cancel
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
            text_color="gray",
            font=("Segoe UI", 12)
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
            fg_color="transparent"
        )

        frame.pack(
            fill="x",
            pady=(20, 10)
        )

        ctk.CTkLabel(
            frame,
            text=text,
            font=("Segoe UI", 22, "bold")
        ).pack(
            anchor="w"
        )

        ctk.CTkFrame(
            frame,
            height=2,
            fg_color="#3f3f3f"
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
            placeholder_text=placeholder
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
                    text_color="#E74C3C"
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
                    member_id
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
                        text_color="#E74C3C"
                    )

                    return

                update_family_member_face_folder(
                    member_id,
                    family_face_folder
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
                    text_color="#E74C3C"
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
                text_color="#2ECC71"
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
            text_color="#F1C40F"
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