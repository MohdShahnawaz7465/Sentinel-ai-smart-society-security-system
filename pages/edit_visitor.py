import customtkinter as ctk
from tkinter import filedialog, messagebox
from PIL import Image
import os
import sys
import subprocess

from database.visitor_db import (
    get_visitor_by_id,
    update_visitor,
    update_visitor_face_folder,
    update_visitor_status,
    reset_visitor_approval
)


# ==========================================================
# PROJECT PATHS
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


from ui.theme import COLORS, FONTS, SIZES, configure_root, initialize_theme

# ==========================================================
# THEME
# ==========================================================

initialize_theme()


# ==========================================================
# EDIT VISITOR APP
# ==========================================================

class EditVisitorApp(ctk.CTk):

    def __init__(self, visitor_id):

        super().__init__()
        configure_root(self)

        self.visitor_id = visitor_id

        self.title("Edit Visitor")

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

        # ==================================================
        # VARIABLES
        # ==================================================

        self.image_path = ""
        self.face_folder = ""
        self.id_proof_path = ""
        self.original_visitor = None
        self.registration_busy = False

        # ==================================================
        # HEADER
        # ==================================================

        ctk.CTkLabel(
            self,
            text="Edit Visitor",
            font=("Segoe UI", 28, "bold")
        ).pack(pady=(20, 10))

        ctk.CTkLabel(
            self,
            text="Sentinel AI Smart Society Management System",
            font=("Segoe UI", 14)
        ).pack()

        # ==================================================
        # SCROLLABLE BODY
        # ==================================================

        self.body = ctk.CTkScrollableFrame(
            self,
            width=860,
            height=650
        )

        self.body.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=20
        )

        # ==================================================
        # TWO COLUMN LAYOUT
        # ==================================================

        content = ctk.CTkFrame(
            self.body,
            fg_color="transparent"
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
            fg_color="transparent"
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
            fg_color="transparent"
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
            "Visitor Name"
        )

        self.phone_entry = self.create_entry(
            left,
            "Phone Number"
        )

        self.company_entry = self.create_entry(
            left,
            "Company"
        )

        self.email_entry = self.create_entry(
            left,
            "Email Address"
        )

        # ==================================================
        # VISITOR TYPE
        # ==================================================

        ctk.CTkLabel(
            left,
            text="Visitor Type"
        ).pack(anchor="w")

        self.type_combo = ctk.CTkComboBox(
            left,
            width=300,
            values=[
                "Guest",
                "Delivery",
                "Service",
                "Maintenance",
                "Other"
            ]
        )

        self.type_combo.pack(
            anchor="w",
            pady=(5, 15)
        )

        self.type_combo.set("Guest")

        # ==================================================
        # VISIT DETAILS
        # ==================================================

        self.section_title(
            "🏠 Visit Details",
            left
        )

        self.purpose_entry = self.create_entry(
            left,
            "Purpose of Visit"
        )

        self.flat_entry = self.create_entry(
            left,
            "Visiting Flat Number"
        )

        self.vehicle_entry = self.create_entry(
            left,
            "Vehicle Number"
        )

        self.idproof_entry = self.create_entry(
            left,
            "ID Proof Number or File Path"
        )

        # ==================================================
        # STATUS
        # ==================================================

        self.section_title(
            "⚙ Visitor Status",
            left
        )

        self.status_combo = ctk.CTkComboBox(
            left,
            width=300,
            values=[
                "Pending",
                "Registered",
                "Inactive",
                "Blocked"
            ]
        )

        self.status_combo.pack(
            anchor="w",
            pady=(5, 15)
        )

        self.status_combo.set("Registered")

        self.approval_label = ctk.CTkLabel(
            left,
            text="Resident Approval: PENDING",
            font=("Segoe UI", 14, "bold"),
            text_color="#F39C12"
        )

        self.approval_label.pack(
            anchor="w",
            pady=(0, 15)
        )

        # ==================================================
        # RIGHT SIDE - PHOTO
        # ==================================================

        ctk.CTkLabel(
            right,
            text="Visitor Photo",
            font=("Segoe UI", 20, "bold")
        ).pack(pady=15)

        self.preview = ctk.CTkLabel(
            right,
            text="\nNo Photo",
            width=220,
            height=220,
            font=("Segoe UI", 18),
            corner_radius=15
        )

        self.preview.pack(pady=10)

        ctk.CTkButton(
            right,
            text="Browse Photo",
            width=180,
            height=42,
            command=self.select_image
        ).pack(pady=10)

        self.image_label = ctk.CTkLabel(
            right,
            text="No Photo Selected",
            wraplength=200
        )

        self.image_label.pack()

        # ==================================================
        # ID PROOF
        # ==================================================

        ctk.CTkLabel(
            right,
            text="ID Proof",
            font=("Segoe UI", 18, "bold")
        ).pack(pady=(25, 10))

        ctk.CTkButton(
            right,
            text="Browse ID Proof",
            width=180,
            command=self.select_id_proof
        ).pack()

        self.id_proof_label = ctk.CTkLabel(
            right,
            text="No ID Proof Selected",
            wraplength=200
        )

        self.id_proof_label.pack(pady=8)

        # ==================================================
        # FACE DATASET
        # ==================================================

        ctk.CTkLabel(
            right,
            text="Face Dataset",
            font=("Segoe UI", 18, "bold")
        ).pack(pady=(25, 10))

        ctk.CTkButton(
            right,
            text="Re-enrol Face",
            width=180,
            command=self.re_enrol_face
        ).pack()

        self.folder_label = ctk.CTkLabel(
            right,
            text="No Folder Selected",
            wraplength=200
        )

        self.folder_label.pack(pady=8)

        self.face_help_label = ctk.CTkLabel(
            right,
            text=(
                "Face folders are controlled automatically "
                "by Sentinel AI."
            ),
            wraplength=210,
            text_color="gray"
        )

        self.face_help_label.pack(pady=(0, 8))

        # ==================================================
        # ACTION BUTTONS
        # ==================================================

        button_frame = ctk.CTkFrame(
            self.body,
            fg_color="transparent"
        )

        button_frame.pack(
            pady=30
        )

        self.update_btn = ctk.CTkButton(
            button_frame,
            text="Update Visitor",
            width=190,
            height=48,
            font=("Segoe UI", 15, "bold"),
            command=self.update_visitor_data
        )

        self.update_btn.grid(
            row=0,
            column=0,
            padx=10
        )

        ctk.CTkButton(
            button_frame,
            text="Reset",
            width=190,
            height=48,
            font=("Segoe UI", 15, "bold"),
            fg_color="#d97706",
            hover_color="#b45309",
            command=self.load_visitor
        ).grid(
            row=0,
            column=1,
            padx=10
        )

        ctk.CTkButton(
            button_frame,
            text="Cancel",
            width=190,
            height=48,
            font=("Segoe UI", 15, "bold"),
            fg_color="#dc2626",
            hover_color="#b91c1c",
            command=self.destroy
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
            text_color="gray",
            font=("Segoe UI", 12)
        ).pack(pady=8)

        # ==================================================
        # LOAD EXISTING VISITOR
        # ==================================================

        self.load_visitor()

    # ==========================================================
    # SECTION TITLE
    # ==========================================================

    def section_title(self, text, parent):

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
        ).pack(anchor="w")

        ctk.CTkFrame(
            frame,
            height=2,
            fg_color="#3f3f3f"
        ).pack(
            fill="x",
            pady=(6, 0)
        )

    # ==========================================================
    # CREATE ENTRY
    # ==========================================================

    def create_entry(self, parent, placeholder):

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

    # ==========================================================
    # SELECT IMAGE
    # ==========================================================

    def select_image(self):

        path = filedialog.askopenfilename(
            title="Select Visitor Photo",
            filetypes=[
                ("Images", "*.png *.jpg *.jpeg")
            ]
        )

        if not path:
            return

        try:

            # Check image before changing path
            pil_image = Image.open(path)
            pil_image.load()

            self.image_path = path

            image = ctk.CTkImage(
                light_image=pil_image,
                dark_image=pil_image,
                size=(160, 160)
            )

            self.preview.configure(
                image=image,
                text=""
            )

            self.preview.image = image

            self.image_label.configure(
                text=os.path.basename(path)
            )

        except Exception as e:

            messagebox.showerror(
                "Image Error",
                f"Unable to load image:\n{e}"
            )

    # ==========================================================
    # SELECT ID PROOF
    # ==========================================================

    def select_id_proof(self):

        path = filedialog.askopenfilename(
            title="Select ID Proof",
            filetypes=[
                ("PDF Files", "*.pdf"),
                ("Images", "*.png *.jpg *.jpeg"),
                ("All Files", "*.*")
            ]
        )

        if not path:
            return

        self.id_proof_path = path

        self.idproof_entry.delete(
            0,
            "end"
        )

        self.idproof_entry.insert(
            0,
            path
        )

        self.id_proof_label.configure(
            text=os.path.basename(path)
        )

    # ==========================================================
    # SELECT FACE DATASET
    # ==========================================================

    def select_folder(self):
        messagebox.showinfo(
            "Managed Automatically",
            (
                "The face dataset folder cannot be selected manually.\n\n"
                "Use Re-enrol Face so Sentinel AI creates and links "
                "the correct Visitor_<ID> dataset safely."
            )
        )

    # ==========================================================
    # LOAD VISITOR
    # ==========================================================

    def load_visitor(self):

        visitor = get_visitor_by_id(
            self.visitor_id
        )

        if visitor is None:

            messagebox.showerror(
                "Error",
                "Visitor not found."
            )

            self.destroy()

            return

        self.original_visitor = visitor

        # ------------------------------------------------------
        # Basic Information
        # ------------------------------------------------------

        self.name_entry.delete(
            0,
            "end"
        )

        self.name_entry.insert(
            0,
            visitor[1] or ""
        )

        self.phone_entry.delete(
            0,
            "end"
        )

        self.phone_entry.insert(
            0,
            visitor[2] or ""
        )

        self.company_entry.delete(
            0,
            "end"
        )

        self.company_entry.insert(
            0,
            visitor[3] or ""
        )

        self.email_entry.delete(
            0,
            "end"
        )

        self.email_entry.insert(
            0,
            visitor[15] or ""
        )

        # ------------------------------------------------------
        # Visitor Type
        # ------------------------------------------------------

        visitor_type = visitor[4] or "Guest"

        self.type_combo.set(
            visitor_type
        )

        # ------------------------------------------------------
        # Visit Details
        # ------------------------------------------------------

        self.purpose_entry.delete(
            0,
            "end"
        )

        self.purpose_entry.insert(
            0,
            visitor[6] or ""
        )

        self.flat_entry.delete(
            0,
            "end"
        )

        self.flat_entry.insert(
            0,
            visitor[7] or ""
        )

        self.vehicle_entry.delete(
            0,
            "end"
        )

        self.vehicle_entry.insert(
            0,
            visitor[8] or ""
        )

        # ------------------------------------------------------
        # Status
        # ------------------------------------------------------

        status = visitor[11] or "Pending"

        allowed_statuses = (
            "Pending",
            "Registered",
            "Inactive",
            "Blocked"
        )

        if status not in allowed_statuses:
            status = "Registered"

        self.status_combo.set(
            status
        )

        # ------------------------------------------------------
        # IMAGE
        # ------------------------------------------------------

        self.image_path = visitor[5] or ""

        self.show_existing_image()

        # ------------------------------------------------------
        # ID PROOF
        # ------------------------------------------------------

        self.id_proof_path = visitor[9] or ""

        self.idproof_entry.delete(
            0,
            "end"
        )

        self.idproof_entry.insert(
            0,
            self.id_proof_path
        )

        if self.id_proof_path:

            self.id_proof_label.configure(
                text=os.path.basename(
                    self.id_proof_path
                )
            )

        else:

            self.id_proof_label.configure(
                text="No ID Proof Selected"
            )

        # ------------------------------------------------------
        # FACE FOLDER
        # ------------------------------------------------------

        self.face_folder = visitor[10] or ""

        if self.face_folder:

            self.folder_label.configure(
                text=os.path.basename(
                    self.face_folder
                )
            )

        else:

            self.folder_label.configure(
                text="No Folder Selected"
            )

        approval_status = visitor[12] or "PENDING"

        approval_colors = {
            "APPROVED": "#2ECC71",
            "REJECTED": "#E74C3C",
            "PENDING": "#F39C12"
        }

        self.approval_label.configure(
            text=f"Resident Approval: {approval_status}",
            text_color=approval_colors.get(
                str(approval_status).upper(),
                "#F39C12"
            )
        )

    # ==========================================================
    # SHOW EXISTING IMAGE
    # ==========================================================

    def show_existing_image(self):

        if (
            self.image_path
            and os.path.exists(self.image_path)
        ):

            try:

                pil_image = Image.open(
                    self.image_path
                )

                pil_image.load()

                image = ctk.CTkImage(
                    light_image=pil_image,
                    dark_image=pil_image,
                    size=(160, 160)
                )

                self.preview.configure(
                    image=image,
                    text=""
                )

                self.preview.image = image

                self.image_label.configure(
                    text=os.path.basename(
                        self.image_path
                    )
                )

                return

            except Exception:
                pass

        self.preview.configure(
            image=None,
            text="\nNo Photo"
        )

        self.preview.image = None

        self.image_label.configure(
            text="No Photo Selected"
        )

    # ==========================================================
    # CHECK ACTIVE RESIDENT FLAT
    # ==========================================================

    def active_resident_exists(self, flat_number):

        from database.create_database import get_connection

        conn = get_connection()
        cursor = conn.cursor()

        try:
            cursor.execute(
                """
                SELECT id
                FROM residents
                WHERE LOWER(TRIM(flat_number)) = LOWER(TRIM(?))
                  AND LOWER(status) = 'active'
                LIMIT 1
                """,
                (flat_number,)
            )

            return cursor.fetchone() is not None

        finally:
            conn.close()

    # ==========================================================
    # RE-ENROL VISITOR FACE
    # ==========================================================

    def re_enrol_face(self):

        if self.registration_busy:
            return

        visitor = get_visitor_by_id(
            self.visitor_id
        )

        if visitor is None:
            messagebox.showerror(
                "Visitor Missing",
                "This visitor no longer exists."
            )
            return

        visitor_name = self.name_entry.get().strip()

        if not visitor_name:
            messagebox.showerror(
                "Validation",
                "Visitor Name is required before face re-enrolment."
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

        confirm = messagebox.askyesno(
            "Re-enrol Visitor Face",
            (
                f"Capture a new face dataset for {visitor_name}?\n\n"
                "The camera will collect 100 valid face images and "
                "the recognition model will then be retrained."
            )
        )

        if not confirm:
            return

        previous_status = visitor[11] or "Registered"
        self.registration_busy = True
        self.update_btn.configure(state="disabled")

        try:
            update_visitor_status(
                self.visitor_id,
                "Pending"
            )

            capture_result = subprocess.run(
                [
                    sys.executable,
                    CAPTURE_SCRIPT,
                    "Visitor",
                    str(self.visitor_id),
                    visitor_name
                ],
                cwd=BASE_DIR
            )

            if capture_result.returncode != 0:
                update_visitor_status(
                    self.visitor_id,
                    previous_status
                )

                messagebox.showwarning(
                    "Face Capture Incomplete",
                    (
                        "The new face dataset was not completed.\n\n"
                        "The visitor's previous registration status "
                        "has been restored."
                    )
                )
                return

            dataset_path = os.path.join(
                "dataset",
                f"Visitor_{self.visitor_id}"
            )

            updated = update_visitor_face_folder(
                self.visitor_id,
                dataset_path
            )

            if not updated:
                raise RuntimeError(
                    "Visitor face-folder record was not updated."
                )

            training_result = subprocess.run(
                [
                    sys.executable,
                    TRAIN_SCRIPT
                ],
                cwd=BASE_DIR
            )

            if training_result.returncode != 0:
                update_visitor_status(
                    self.visitor_id,
                    "Pending"
                )

                messagebox.showerror(
                    "Training Failed",
                    (
                        "The face images were captured, but model "
                        "training failed.\n\n"
                        "The visitor remains Pending until training "
                        "is completed successfully."
                    )
                )
                return

            completed_status = (
                previous_status
                if previous_status in ("Inactive", "Blocked")
                else "Registered"
            )

            update_visitor_status(
                self.visitor_id,
                completed_status
            )

            messagebox.showinfo(
                "Face Re-enrolled",
                (
                    "Visitor face re-enrolment completed successfully.\n\n"
                    "100 images were captured and the recognition "
                    "model was retrained."
                )
            )

            self.load_visitor()

        except Exception as error:
            messagebox.showerror(
                "Face Re-enrolment Error",
                str(error)
            )

        finally:
            self.registration_busy = False
            self.update_btn.configure(state="normal")

    # ==========================================================
    # UPDATE VISITOR
    # ==========================================================

    def update_visitor_data(self):

        # ------------------------------------------------------
        # Get values
        # ------------------------------------------------------

        name = self.name_entry.get().strip()

        phone = self.phone_entry.get().strip()

        company = self.company_entry.get().strip()

        email = self.email_entry.get().strip()

        visitor_type = self.type_combo.get().strip()

        purpose = self.purpose_entry.get().strip()

        visiting_flat = self.flat_entry.get().strip()

        vehicle_number = self.vehicle_entry.get().strip()

        id_proof = self.idproof_entry.get().strip()

        status = self.status_combo.get().strip()

        # ------------------------------------------------------
        # Validation
        # ------------------------------------------------------

        if name == "":

            messagebox.showerror(
                "Validation",
                "Visitor Name is required."
            )

            return

        # ------------------------------------------------------
        # Phone validation
        # ------------------------------------------------------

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

        if email and (
            "@" not in email
            or "." not in email.rsplit("@", 1)[-1]
        ):

            messagebox.showerror(
                "Validation",
                "Please enter a valid email address."
            )

            self.email_entry.focus()

            return

        # ------------------------------------------------------
        # Visiting flat validation
        # ------------------------------------------------------

        if visiting_flat == "":

            messagebox.showerror(
                "Validation",
                "Visiting Flat Number is required."
            )

            return

        if not self.active_resident_exists(
            visiting_flat
        ):

            messagebox.showerror(
                "Invalid Flat",
                (
                    "No active resident was found for "
                    f"Flat {visiting_flat}."
                )
            )

            self.flat_entry.focus()

            return

        # ------------------------------------------------------
        # Visitor type validation
        # ------------------------------------------------------

        if visitor_type == "":

            messagebox.showerror(
                "Validation",
                "Please select Visitor Type."
            )

            return

        # ------------------------------------------------------
        # Status validation
        # ------------------------------------------------------

        if status == "":

            status = "Pending"

        if (
            status == "Registered"
            and not self.face_folder
        ):

            messagebox.showerror(
                "Face Registration Required",
                (
                    "A visitor cannot be marked Registered without "
                    "a completed face dataset.\n\n"
                    "Use Re-enrol Face first."
                )
            )

            return

        # ------------------------------------------------------
        # Check paths
        # ------------------------------------------------------

        if self.image_path:

            if not os.path.exists(
                self.image_path
            ):

                messagebox.showwarning(
                    "Warning",
                    "Selected visitor photo does not exist.\n"
                    "The database will keep the selected path."
                )

                return

        else:

            messagebox.showerror(
                "Validation",
                "A valid visitor profile photo is required."
            )

            return

        if self.face_folder:

            if not os.path.exists(
                self.face_folder
            ):

                messagebox.showwarning(
                    "Warning",
                    "Selected face dataset folder does not exist."
                )

                if status == "Registered":
                    return

        # ------------------------------------------------------
        # Confirm
        # ------------------------------------------------------

        confirm = messagebox.askyesno(
            "Update Visitor",
            (
                f"Update information for {name}?\n\n"
                "If the visiting flat, purpose, or visitor type "
                "changed, resident approval will return to PENDING."
            )
        )

        if not confirm:
            return

        # ------------------------------------------------------
        # Database Update
        # ------------------------------------------------------

        try:

            current_visitor = get_visitor_by_id(
                self.visitor_id
            )

            if current_visitor is None:
                raise ValueError(
                    "Visitor record no longer exists."
                )

            approval_details_changed = any((
                (current_visitor[1] or "").strip() != name,
                (current_visitor[4] or "").strip() != visitor_type,
                (current_visitor[6] or "").strip() != purpose,
                (current_visitor[7] or "").strip().lower()
                    != visiting_flat.lower()
            ))

            updated = update_visitor(

                visitor_id=self.visitor_id,

                name=name,

                phone=phone,

                company=company,

                visitor_type=visitor_type,

                image_path=self.image_path,

                purpose=purpose,

                visiting_flat=visiting_flat,

                vehicle_number=vehicle_number,

                id_proof=id_proof,

                face_folder=self.face_folder,

                status=status,

                email=email

            )

            if not updated:
                raise RuntimeError(
                    "Visitor record was not updated."
                )

            if approval_details_changed:
                reset_visitor_approval(
                    self.visitor_id
                )

            messagebox.showinfo(
                "Success",
                (
                    "Visitor Updated Successfully!"
                    + (
                        "\n\nResident approval was reset to PENDING "
                        "because important visit details changed."
                        if approval_details_changed
                        else ""
                    )
                )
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

        print(
            "Visitor ID Missing"
        )

    else:

        try:

            visitor_id = int(
                sys.argv[1]
            )

            app = EditVisitorApp(
                visitor_id
            )

            app.mainloop()

        except ValueError:

            print(
                "Invalid Visitor ID"
            )

        except Exception as e:

            print(
                f"Application Error: {e}"
            )
