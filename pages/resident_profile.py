import sqlite3
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from PIL import Image
from tkinter import filedialog, messagebox
from database.create_database import get_connection
from database.resident_db import get_resident_by_id
from database.profile_update_scope import submit_profile_request, REQUEST_CONDITION, request_scope
from database.resident_account_db import hash_password
from database.resident_activity_db import (
    log_face_activity,
    log_family_activity,
    log_profile_activity,
)
from database.family_member_db import (
    delete_family_member,
    get_family_member_by_id,
    update_family_member,
    update_family_member_face_folder
)
from pages.register_family_members import RegisterFamilyMembers

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)


def go_back_to_resident_portal(main_frame, resident):
    from pages.resident_portal import show_resident_portal

    show_resident_portal(
        main_frame,
        resident
    )


def _set_family_member_status(
    member_id,
    status,
    resident_id
):
    """Update member status and synchronize the resident's family count."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT resident_id
            FROM family_members
            WHERE id = ?
              AND resident_id = ?
        """, (
            member_id,
            resident_id
        ))

        member = cursor.fetchone()

        if member is None:
            return False

        owner_id = member[0]

        cursor.execute("""
            UPDATE family_members
            SET status = ?
            WHERE id = ?
              AND resident_id = ?
        """, (
            status,
            member_id,
            owner_id
        ))

        cursor.execute("""
            SELECT COUNT(*)
            FROM family_members
            WHERE resident_id = ?
              AND LOWER(status) = 'active'
        """, (owner_id,))

        active_count = cursor.fetchone()[0]

        cursor.execute("""
            UPDATE residents
            SET family_members = ?
            WHERE id = ?
        """, (
            active_count,
            owner_id
        ))

        conn.commit()

        return True

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def _capture_new_family_face(parent, member_id, member_name):
    """Capture the mandatory 100-image dataset for a new member."""

    capture_script = os.path.join(
        BASE_DIR,
        "capture_faces.py"
    )

    if not os.path.exists(capture_script):
        messagebox.showerror(
            "Face Capture Error",
            "capture_faces.py was not found.",
            parent=parent
        )
        return None

    messagebox.showinfo(
        "Family Face Enrollment",
        (
            f"Face enrollment will now start for:\n\n"
            f"Name: {member_name}\n"
            "Type: Family Member\n\n"
            "The camera must capture all 100 face images."
        ),
        parent=parent
    )

    result = subprocess.run(
        [
            sys.executable,
            capture_script,
            "Family Member",
            str(member_id),
            member_name
        ],
        cwd=BASE_DIR
    )

    if result.returncode != 0:
        return None

    return os.path.join(
        "dataset",
        f"FamilyMember_{member_id}"
    )


def _train_updated_face_model(parent):
    """Retrain LBPH after the new family dataset is complete."""

    train_script = os.path.join(
        BASE_DIR,
        "train_model.py"
    )

    if not os.path.exists(train_script):
        messagebox.showerror(
            "Training Error",
            "train_model.py was not found.",
            parent=parent
        )
        return False

    result = subprocess.run(
        [
            sys.executable,
            train_script
        ],
        cwd=BASE_DIR
    )

    return result.returncode == 0


def add_family_member_from_profile(
    main_frame,
    resident_id,
    resident
):
    """Add one family member with mandatory face enrollment."""

    parent = main_frame.winfo_toplevel()

    family_window = RegisterFamilyMembers(
        parent,
        resident_id,
        family_count=1
    )

    family_window.grab_set()
    parent.wait_window(family_window)

    if (
        not family_window.completed
        or not family_window.created_member_ids
    ):
        return

    member_id = family_window.created_member_ids[0]
    member = get_family_member_by_id(
        member_id,
        resident_id=resident_id
    )

    if member is None:
        messagebox.showerror(
            "Family Member Error",
            "The new family member could not be loaded.",
            parent=parent
        )
        return

    member_name = member[2]

    # The member remains pending until capture and training both succeed.
    _set_family_member_status(
        member_id,
        "Pending",
        resident_id
    )

    face_folder = _capture_new_family_face(
        parent,
        member_id,
        member_name
    )

    if not face_folder:
        # Mandatory enrollment was cancelled or incomplete, so roll back
        # the newly added member instead of leaving an unusable record.
        delete_family_member(
            member_id,
            resident_id=resident_id
        )

        messagebox.showwarning(
            "Family Member Not Added",
            (
                f"Face enrollment was not completed for {member_name}.\n\n"
                "The new family-member record was cancelled."
            ),
            parent=parent
        )

        show_resident_profile(
            main_frame,
            resident_id,
            resident
        )
        return

    update_family_member_face_folder(
        member_id,
        face_folder,
        resident_id=resident_id
    )

    if not _train_updated_face_model(parent):
        messagebox.showerror(
            "Training Failed",
            (
                "The face images were saved, but LBPH training failed.\n\n"
                f"{member_name} will remain Pending."
            ),
            parent=parent
        )

        show_resident_profile(
            main_frame,
            resident_id,
            resident
        )
        return

    _set_family_member_status(
        member_id,
        "Active",
        resident_id
    )

    log_family_activity(
        resident_id,
        "ADDED",
        member_id,
        details=(
            f"Family member {member_name} was added with completed "
            "face enrollment and LBPH training."
        )
    )

    log_face_activity(
        resident_id,
        "FAMILY_MEMBER",
        member_id,
        details=(
            f"Face recognition was registered for family member "
            f"{member_name}."
        )
    )

    messagebox.showinfo(
        "Family Member Added",
        (
            f"{member_name} was added successfully.\n\n"
            "Face enrollment: Complete\n"
            "LBPH training: Complete"
        ),
        parent=parent
    )

    show_resident_profile(
        main_frame,
        resident_id,
        resident
    )


def enroll_family_member_face_from_profile(
    main_frame,
    resident_id,
    resident,
    member_id
):
    """Enroll or replace a family face owned by the logged-in resident."""

    parent = main_frame.winfo_toplevel()

    member = get_family_member_by_id(
        member_id,
        resident_id=resident_id
    )

    if member is None:
        messagebox.showerror(
            "Access Denied",
            "This family member does not belong to the logged-in resident.",
            parent=parent
        )
        return

    # Confirmed family_members column order:
    # id, resident_id, name, relation, phone, age, gender,
    # photo, face_folder, status, created_time
    member_name = member[2]
    old_face_folder = member[8] or ""
    old_status = member[9] or "Active"
    is_re_enrollment = bool(old_face_folder)

    if is_re_enrollment:
        confirmed = messagebox.askyesno(
            "Re-enroll Face",
            (
                f"Replace the existing face enrollment for {member_name}?\n\n"
                "The camera must capture all 100 face images again."
            ),
            parent=parent
        )

        if not confirmed:
            return
    else:
        _set_family_member_status(
            member_id,
            "Pending",
            resident_id
        )

    face_folder = _capture_new_family_face(
        parent,
        member_id,
        member_name
    )

    if not face_folder:
        if is_re_enrollment:
            _set_family_member_status(
                member_id,
                old_status,
                resident_id
            )

        messagebox.showwarning(
            "Face Enrollment Incomplete",
            (
                f"Face enrollment was not completed for {member_name}.\n\n"
                + (
                    "The previous enrollment remains registered."
                    if is_re_enrollment
                    else "The family member will remain Pending."
                )
            ),
            parent=parent
        )
        return

    updated = update_family_member_face_folder(
        member_id,
        face_folder,
        resident_id=resident_id
    )

    if not updated:
        messagebox.showerror(
            "Access Denied",
            "The face folder was not updated because ownership verification failed.",
            parent=parent
        )
        return

    if not _train_updated_face_model(parent):
        _set_family_member_status(
            member_id,
            "Pending",
            resident_id
        )

        messagebox.showerror(
            "Training Failed",
            (
                "The 100 face images were captured, but LBPH training failed.\n\n"
                f"{member_name} will remain Pending until training succeeds."
            ),
            parent=parent
        )

        show_resident_profile(
            main_frame,
            resident_id,
            resident
        )
        return

    _set_family_member_status(
        member_id,
        "Active",
        resident_id
    )

    face_action = (
        "re-enrolled"
        if is_re_enrollment
        else "enrolled"
    )

    log_face_activity(
        resident_id,
        "FAMILY_MEMBER",
        member_id,
        details=(
            f"Face recognition was {face_action} for family member "
            f"{member_name}; 100 images were captured and the LBPH "
            "model was updated."
        )
    )

    messagebox.showinfo(
        "Face Enrollment Complete",
        (
            f"Face recognition is ready for {member_name}.\n\n"
            "Images captured: 100\n"
            "LBPH model: Updated"
        ),
        parent=parent
    )

    show_resident_profile(
        main_frame,
        resident_id,
        resident
    )


def edit_family_member_from_profile(
    main_frame,
    resident_id,
    resident,
    member_id
):
    """Edit family details without replacing the enrolled face dataset."""

    member = get_family_member_by_id(
        member_id,
        resident_id=resident_id
    )

    if member is None:
        messagebox.showerror(
            "Family Member Error",
            "Family member record was not found."
        )
        return

    # Confirmed family_members column order:
    # id, resident_id, name, relation, phone, age, gender,
    # photo, face_folder, status
    member_name = member[2] or ""
    relation = member[3] or ""
    phone = member[4] or ""
    age = "" if member[5] is None else str(member[5])
    gender = member[6] or ""
    photo = member[7] or ""
    face_folder = member[8] or ""
    status = member[9] or "Active"

    parent = main_frame.winfo_toplevel()

    window = ctk.CTkToplevel(
        parent,
        fg_color=COLORS["app_bg"],
    )
    window.title("Edit Family Member")
    window.geometry("560x690")
    window.resizable(False, False)
    window.transient(parent)
    window.grab_set()

    ctk.CTkLabel(
        window,
        text="✏️ Edit Family Member",
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    ).pack(pady=(25, 5))

    ctk.CTkLabel(
        window,
        text="Update personal details and profile photo",
        font=FONTS["body"],
        text_color=COLORS["text_muted"]
    ).pack(pady=(0, 20))

    form_frame = ctk.CTkFrame(
        window,
        fg_color=COLORS["surface"],
        corner_radius=SIZES["corner"],
    )
    form_frame.pack(
        fill="both",
        expand=True,
        padx=30,
        pady=(0, 15)
    )

    def create_field(label, value=""):
        ctk.CTkLabel(
            form_frame,
            text=label,
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=25,
            pady=(12, 3)
        )

        field = ctk.CTkEntry(
            form_frame,
            width=440,
            height=38,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        field.pack(padx=25)

        if value:
            field.insert(0, value)

        return field

    name_entry = create_field("Name *", member_name)
    relation_entry = create_field("Relation *", relation)
    phone_entry = create_field("Phone", phone)
    age_entry = create_field("Age", age)
    gender_entry = create_field("Gender", gender)

    selected_photo = {
        "path": photo
    }

    photo_name = (
        os.path.basename(photo)
        if photo
        else "No photo selected"
    )

    photo_label = ctk.CTkLabel(
        form_frame,
        text=photo_name,
        font=FONTS["body"],
        text_color=COLORS["text_muted"]
    )
    photo_label.pack(pady=(15, 5))

    def select_new_photo():
        file_path = filedialog.askopenfilename(
            parent=window,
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

        selected_photo["path"] = file_path

        photo_label.configure(
            text=os.path.basename(file_path),
            text_color=COLORS["success"]
        )

    ctk.CTkButton(
        form_frame,
        text="📷 Change Profile Photo",
        width=220,
        height=SIZES["button_height"],
        command=select_new_photo,
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    ).pack(pady=(0, 12))

    def save_changes():
        new_name = name_entry.get().strip()
        new_relation = relation_entry.get().strip()
        new_phone = phone_entry.get().strip()
        new_age_text = age_entry.get().strip()
        new_gender = gender_entry.get().strip()
        new_photo = selected_photo["path"]

        if not new_name:
            messagebox.showwarning(
                "Missing Name",
                "Please enter the family member's name.",
                parent=window
            )
            name_entry.focus()
            return

        if not new_relation:
            messagebox.showwarning(
                "Missing Relation",
                "Please enter the relationship.",
                parent=window
            )
            relation_entry.focus()
            return

        if (
            new_phone
            and (
                not new_phone.isdigit()
                or len(new_phone) != 10
            )
        ):
            messagebox.showwarning(
                "Invalid Phone",
                "Phone number must contain exactly 10 digits.",
                parent=window
            )
            phone_entry.focus()
            return

        if new_age_text:
            try:
                new_age = int(new_age_text)

                if new_age < 0 or new_age > 120:
                    raise ValueError

            except ValueError:
                messagebox.showwarning(
                    "Invalid Age",
                    "Age must be between 0 and 120.",
                    parent=window
                )
                age_entry.focus()
                return

        else:
            new_age = None

        if new_photo and not os.path.exists(new_photo):
            messagebox.showwarning(
                "Photo Not Found",
                "The selected profile photo could not be found.",
                parent=window
            )
            return

        try:
            updated = update_family_member(
                member_id=member_id,
                name=new_name,
                relation=new_relation,
                phone=new_phone,
                age=new_age,
                gender=new_gender,
                photo=new_photo,
                face_folder=face_folder,
                status=status,
                resident_id=resident_id
            )

            if not updated:
                messagebox.showwarning(
                    "No Update",
                    "Family member record was not updated.",
                    parent=window
                )
                return

            change_description = (
                f"Family member details updated: "
                f"{member_name} → {new_name}; "
                f"relation {relation or '-'} → {new_relation or '-'}; "
                f"phone {phone or '-'} → {new_phone or '-'}; "
                f"age {age or '-'} → "
                f"{new_age if new_age is not None else '-'}; "
                f"gender {gender or '-'} → {new_gender or '-'}."
            )

            log_family_activity(
                resident_id,
                "UPDATED",
                member_id,
                details=change_description
            )

            messagebox.showinfo(
                "Family Member Updated",
                f"{new_name}'s details were updated successfully.",
                parent=window
            )

            window.destroy()

            show_resident_profile(
                main_frame,
                resident_id,
                resident
            )

        except Exception as error:
            messagebox.showerror(
                "Update Error",
                f"Unable to update family member:\n\n{error}",
                parent=window
            )

    button_frame = ctk.CTkFrame(
        window,
        fg_color="transparent",
        corner_radius=SIZES["corner"],
    )
    button_frame.pack(pady=(0, 20))

    ctk.CTkButton(
        button_frame,
        text="💾 Save Changes",
        width=190,
        height=SIZES["button_height"],
        command=save_changes,
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    ).pack(side="left", padx=8)

    ctk.CTkButton(
        button_frame,
        text="Cancel",
        width=130,
        height=SIZES["button_height"],
        fg_color=COLORS["border"],
        hover_color=COLORS["card_hover"],
        command=window.destroy,
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    ).pack(side="left", padx=8)


def delete_family_member_from_profile(
    main_frame,
    resident_id,
    resident,
    member_id
):
    """Delete one member and archive their dataset before retraining."""

    member = get_family_member_by_id(
        member_id,
        resident_id=resident_id
    )

    if member is None:
        messagebox.showerror(
            "Family Member Error",
            "Family member record was not found."
        )
        return

    member_name = member[2] or "Family Member"
    face_folder = member[8] or ""

    parent = main_frame.winfo_toplevel()

    confirmed = messagebox.askyesno(
        "Delete Family Member",
        (
            f"Delete {member_name} from this household?\n\n"
            "This will:\n"
            "• Remove the family-member record\n"
            "• Remove the active Face Registry mapping\n"
            "• Archive the captured face dataset\n"
            "• Retrain the LBPH model\n\n"
            "Historical security logs will be retained."
        ),
        parent=parent
    )

    if not confirmed:
        return

    try:
        deleted = delete_family_member(
            member_id,
            resident_id=resident_id
        )

        if not deleted:
            messagebox.showwarning(
                "Not Deleted",
                "Family member record was not deleted.",
                parent=parent
            )
            return

        # The database deletion has already committed at this point. Log it
        # before optional dataset archiving and model retraining so a later
        # filesystem/training error cannot hide the completed deletion.
        log_family_activity(
            resident_id,
            "DELETED",
            member_id,
            details=(
                f"Family member {member_name} was deleted from the "
                "resident household. Historical activity was retained."
            )
        )

        archive_message = "No face dataset was linked."

        if face_folder:
            dataset_path = face_folder

            if not os.path.isabs(dataset_path):
                dataset_path = os.path.join(
                    BASE_DIR,
                    dataset_path
                )

            dataset_path = os.path.abspath(dataset_path)
            allowed_dataset_root = os.path.abspath(
                os.path.join(BASE_DIR, "dataset")
            )

            try:
                inside_dataset = (
                    os.path.commonpath([
                        dataset_path,
                        allowed_dataset_root
                    ])
                    == allowed_dataset_root
                )
            except ValueError:
                inside_dataset = False

            if (
                inside_dataset
                and os.path.isdir(dataset_path)
            ):
                archive_root = os.path.join(
                    BASE_DIR,
                    "deleted_family_datasets"
                )

                os.makedirs(
                    archive_root,
                    exist_ok=True
                )

                timestamp = datetime.now().strftime(
                    "%Y%m%d_%H%M%S"
                )

                archive_path = os.path.join(
                    archive_root,
                    f"FamilyMember_{member_id}_{timestamp}"
                )

                shutil.move(
                    dataset_path,
                    archive_path
                )

                archive_message = (
                    "Face dataset archived successfully."
                )

            elif os.path.exists(dataset_path):
                archive_message = (
                    "The linked face path was outside the project dataset "
                    "folder, so it was not moved."
                )

            else:
                archive_message = (
                    "The linked face dataset was not found."
                )

        training_success = _train_updated_face_model(parent)

        if training_success:
            training_message = "LBPH model retrained successfully."
        else:
            training_message = (
                "LBPH retraining failed and must be completed later."
            )

        messagebox.showinfo(
            "Family Member Deleted",
            (
                f"{member_name} was removed successfully.\n\n"
                f"{archive_message}\n"
                f"{training_message}"
            ),
            parent=parent
        )

        show_resident_profile(
            main_frame,
            resident_id,
            resident
        )

    except Exception as error:
        messagebox.showerror(
            "Delete Error",
            f"Unable to delete family member:\n\n{error}",
            parent=parent
        )


def change_resident_password(resident_id):

    # -------------------------------------------------
    # PASSWORD WINDOW
    # -------------------------------------------------
    window = ctk.CTkToplevel(
                 fg_color=COLORS["app_bg"],
             )
    window.title("Change Password")
    window.geometry("450x540")
    window.resizable(False, False)

    window.grab_set()

    ctk.CTkLabel(
        window,
        text="🔐 Change Password",
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    ).pack(
        pady=(30, 10)
    )

    ctk.CTkLabel(
        window,
        text="Update your Resident Portal password",
        font=FONTS["body"],
        text_color=COLORS["text"],
    ).pack(
        pady=(0, 25)
    )

    # Current Password
    ctk.CTkLabel(
        window,
        text="Current Password",
        font=FONTS["body"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=50
    )

    current_entry = ctk.CTkEntry(
        window,
        width=350,
        show="*",
        fg_color=COLORS["surface_alt"],
        text_color=COLORS["text"],
        border_color=COLORS["border"],
        font=FONTS["body"],
        height=SIZES["button_height"],
        placeholder_text_color=COLORS["text_muted"],
    )

    current_entry.pack(
        pady=(5, 15)
    )

    # New Password
    ctk.CTkLabel(
        window,
        text="New Password",
        font=FONTS["body"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=50
    )

    new_entry = ctk.CTkEntry(
        window,
        width=350,
        show="*",
        fg_color=COLORS["surface_alt"],
        text_color=COLORS["text"],
        border_color=COLORS["border"],
        font=FONTS["body"],
        height=SIZES["button_height"],
        placeholder_text_color=COLORS["text_muted"],
    )

    new_entry.pack(
        pady=(5, 15)
    )

    # Confirm Password
    ctk.CTkLabel(
        window,
        text="Confirm New Password",
        font=FONTS["body"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=50
    )

    confirm_entry = ctk.CTkEntry(
        window,
        width=350,
        show="*",
        fg_color=COLORS["surface_alt"],
        text_color=COLORS["text"],
        border_color=COLORS["border"],
        font=FONTS["body"],
        height=SIZES["button_height"],
        placeholder_text_color=COLORS["text_muted"],
    )

    confirm_entry.pack(
        pady=(5, 20)
    )

    # -------------------------------------------------
    # UPDATE PASSWORD
    # -------------------------------------------------
    def update_password():

        current_password = (
            current_entry.get().strip()
        )

        new_password = (
            new_entry.get().strip()
        )

        confirm_password = (
            confirm_entry.get().strip()
        )

        if (
            not current_password
            or not new_password
            or not confirm_password
        ):

            messagebox.showwarning(
                "Missing Information",
                "Please complete all password fields."
            )

            return

        if len(new_password) < 8:

            messagebox.showwarning(
                "Weak Password",
                "New password must contain at least 8 characters."
            )

            return

        if new_password != confirm_password:

            messagebox.showerror(
                "Password Mismatch",
                "New password and confirmation do not match."
            )

            return

        conn = get_connection()
        cursor = conn.cursor()

        try:

            # Verify current password
            cursor.execute(
                """
                SELECT password_hash
                FROM resident_accounts
                WHERE resident_id = ?
                AND account_status = 'ACTIVE'
                """,
                (resident_id,)
            )

            account = cursor.fetchone()

            if not account:

                messagebox.showerror(
                    "Account Error",
                    "Active Resident Portal account was not found."
                )

                return

            current_hash = hash_password(
                current_password
            )

            if current_hash != account[0]:

                messagebox.showerror(
                    "Incorrect Password",
                    "Current password is incorrect."
                )

                return

            # Prevent same password
            new_hash = hash_password(
                new_password
            )

            if new_hash == account[0]:

                messagebox.showwarning(
                    "Password Not Changed",
                    "New password must be different from your current password."
                )

                return

            # Update password
            cursor.execute(
                """
                UPDATE resident_accounts
                SET password_hash = ?
                WHERE resident_id = ?
                """,
                (
                    new_hash,
                    resident_id
                )
            )

            conn.commit()

            messagebox.showinfo(
                "Password Updated",
                "Your Resident Portal password was changed successfully."
            )

            window.destroy()

        except Exception as e:

            conn.rollback()

            messagebox.showerror(
                "Password Update Failed",
                f"Could not update password.\n\n{e}"
            )

        finally:

            conn.close()

    ctk.CTkButton(
        window,
        text="Update Password",
        width=350,
        height=SIZES["button_height"],
        command=update_password,
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    ).pack(
        pady=(5, 10)
    )

    ctk.CTkButton(
        window,
        text="Cancel",
        width=350,
        height=SIZES["button_height"],
        fg_color=COLORS["border"],
        command=window.destroy,
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    ).pack()


def request_profile_update(
    resident_id,
    current_phone,
    current_email,
    current_vehicle,
    current_emergency
):

    if get_resident_by_id(resident_id) is None:
        messagebox.showerror('Access Denied','Resident is unavailable in the selected society.')
        return

    window = ctk.CTkToplevel(
                 fg_color=COLORS["app_bg"],
             )
    window.title("Request Profile Update")
    window.geometry("520x650")
    window.resizable(False, False)
    window.grab_set()

    ctk.CTkLabel(
        window,
        text="✏️ Request Profile Update",
        font=FONTS["section_title"],
        text_color=COLORS["text"],
    ).pack(
        pady=(25, 5)
    )

    ctk.CTkLabel(
        window,
        text="Submit changes for society/admin approval",
        font=FONTS["body"],
        text_color=COLORS["text"],
    ).pack(
        pady=(0, 20)
    )

    # -----------------------------
    # Helper
    # -----------------------------
    def create_field(label, value):

        ctk.CTkLabel(
            window,
            text=label,
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=60
        )

        entry = ctk.CTkEntry(
            window,
            width=400,
            height=38,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        entry.pack(
            pady=(5, 15)
        )

        if value:
            entry.insert(0, str(value))

        return entry

    phone_entry = create_field(
        "Phone Number",
        current_phone
    )

    email_entry = create_field(
        "Email Address",
        current_email
    )

    vehicle_entry = create_field(
        "Vehicle Number",
        current_vehicle
    )

    emergency_entry = create_field(
        "Emergency Contact",
        current_emergency
    )

    ctk.CTkLabel(
        window,
        text="Reason for Update",
        font=FONTS["body_bold"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=60
    )

    reason_entry = ctk.CTkTextbox(
        window,
        width=400,
        height=80,
        fg_color=COLORS["surface_alt"],
        text_color=COLORS["text"],
        border_color=COLORS["border"],
        font=FONTS["body"],
    )

    reason_entry.pack(
        pady=(5, 20)
    )

    # -------------------------------------------------
    # SUBMIT REQUEST
    # -------------------------------------------------
    def submit_request():

        new_phone = phone_entry.get().strip()
        new_email = email_entry.get().strip()
        new_vehicle = vehicle_entry.get().strip()
        new_emergency = emergency_entry.get().strip()

        reason = reason_entry.get(
            "1.0",
            "end"
        ).strip()

        # Phone validation
        if new_phone:

            if not new_phone.isdigit() or len(new_phone) != 10:

                messagebox.showerror(
                    "Invalid Phone",
                    "Phone number must contain exactly 10 digits."
                )

                return

        # Email validation
        if new_email:

            pattern = (
                r"^[A-Za-z0-9._%+-]+@"
                r"[A-Za-z0-9.-]+\."
                r"[A-Za-z]{2,}$"
            )

            if re.match(pattern, new_email) is None:

                messagebox.showerror(
                    "Invalid Email",
                    "Please enter a valid email address."
                )

                return

        if not reason:

            messagebox.showwarning(
                "Reason Required",
                "Please provide a reason for the profile update."
            )

            return

        # No changes
        if (
            new_phone == (current_phone or "")
            and new_email == (current_email or "")
            and new_vehicle == (current_vehicle or "")
            and new_emergency == (current_emergency or "")
        ):

            messagebox.showwarning(
                "No Changes",
                "You have not changed any profile information."
            )

            return

        changed_fields = []

        if new_phone != (current_phone or ""):
            changed_fields.append("phone number")

        if new_email != (current_email or ""):
            changed_fields.append("email address")

        if new_vehicle != (current_vehicle or ""):
            changed_fields.append("vehicle number")

        if new_emergency != (current_emergency or ""):
            changed_fields.append("emergency contact")

        conn = get_connection()
        cursor = conn.cursor()

        try:

            request_id=submit_profile_request(conn,resident_id,new_phone,new_email,new_vehicle,new_emergency,reason)
            if request_id is None:
                messagebox.showwarning('Request Already Pending','You already have a profile update request waiting for approval.')
                return

            conn.commit()

            log_profile_activity(
                resident_id=resident_id,
                action_type="PROFILE_UPDATE_REQUEST",
                request_id=request_id,
                details=(
                    f"Submitted profile update request #{request_id} "
                    f"for: {', '.join(changed_fields)}."
                )
            )

            messagebox.showinfo(
                "Request Submitted",
                "Your profile update request has been submitted for approval."
            )

            window.destroy()

        except Exception as e:

            conn.rollback()

            messagebox.showerror(
                "Request Failed",
                f"Could not submit your request.\n\n{e}"
            )

        finally:
            conn.close()

    ctk.CTkButton(
        window,
        text="📨 Submit Request",
        width=400,
        height=SIZES["button_height"],
        command=submit_request,
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    ).pack(
        pady=(0, 10)
    )

    ctk.CTkButton(
        window,
        text="Cancel",
        width=400,
        height=SIZES["button_height"],
        fg_color=COLORS["border"],
        command=window.destroy,
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    ).pack()


def show_resident_profile(
    main_frame,
    resident_id,
    resident
):

    # Clear current page
    if get_resident_by_id(resident_id) is None:
        messagebox.showerror('Access Denied','Resident is unavailable in the selected society.')
        return

    for widget in main_frame.winfo_children():
        widget.destroy()

    # -------------------------------------------------
    # SCROLLABLE PROFILE PAGE
    # -------------------------------------------------
    profile_page = ctk.CTkScrollableFrame(
        main_frame,
        fg_color="transparent",
        corner_radius=SIZES["corner"],
        border_width=1,
        border_color=COLORS["border_soft"],
    )

    profile_page.pack(
        fill="both",
        expand=True
    )

    # -------------------------------------------------
    # LOAD RESIDENT DETAILS
    # -------------------------------------------------
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT
            name,
            flat_number,
            phone,
            email,
            block,
            vehicle_number,
            emergency_contact,
            family_members,
            photo,
            status,
            face_folder
        FROM residents
        WHERE id = ?
        """,
        (resident_id,)
    )

    details = cursor.fetchone()
    conn.close()

    # -------------------------------------------------
    # TITLE
    # -------------------------------------------------
    title = ctk.CTkLabel(
        profile_page,
        text="👤 My Profile",
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    )
    title.pack(pady=(30, 5))

    subtitle = ctk.CTkLabel(
        profile_page,
        text="Resident account information",
        font=FONTS["body"],
        text_color=COLORS["text"],
    )
    subtitle.pack(pady=(0, 10))

    # -------------------------------------------------
    # BACK BUTTON
    # -------------------------------------------------
    back_btn = ctk.CTkButton(
        profile_page,
        text="← Back to Resident Portal",
        width=220,
        height=SIZES["button_height"],
        command=lambda: go_back_to_resident_portal(
            main_frame,
            resident
        ),
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    )
    back_btn.pack(pady=(0, 20))

    if not details:

        profile_card = ctk.CTkFrame(
            profile_page,
            width=650,
            fg_color=COLORS["surface"],
            corner_radius=SIZES["corner"],
        )
        profile_card.pack(
            padx=40,
            pady=15,
            fill="x"
        )

        ctk.CTkLabel(
            profile_card,
            text="Resident profile not found.",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(pady=40)

        return

    (
        name,
        flat_number,
        phone,
        email,
        block,
        vehicle_number,
        emergency_contact,
        family_members,
        photo,
        status,
        face_folder
    ) = details

    # -------------------------------------------------
    # LOAD FAMILY MEMBERS
    # -------------------------------------------------
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT
            id,
            name,
            relation,
            phone,
            photo,
            face_folder,
            status
        FROM family_members
        WHERE resident_id = ?
        ORDER BY id DESC
        """,
        (resident_id,)
    )

    family_records = cursor.fetchall()

    conn.close()

    # -------------------------------------------------
    # LOAD RECENT HOUSEHOLD ACCESS ACTIVITY
    # -------------------------------------------------
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT
            person_name,
            person_type,
            entry_time,
            exit_time,
            status
        FROM face_logs
        WHERE
            (person_type = 'Resident' AND person_id = ?)

            OR

            (
                person_type = 'Family Member'
                AND person_id IN (
                    SELECT id
                    FROM family_members
                    WHERE resident_id = ?
                )
            )

        ORDER BY entry_time DESC
        LIMIT 8
        """,
        (
            resident_id,
            resident_id
        )
    )

    access_records = cursor.fetchall()

    conn.close()

    # -------------------------------------------------
    # LOAD VISITOR HISTORY
    # -------------------------------------------------
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT
            v.name,
            v.visitor_type,
            v.phone,
            v.company,
            vl.entry_time,
            vl.exit_time,
            vl.status
        FROM visit_logs vl

        JOIN visitors v
            ON vl.visitor_id = v.id

        WHERE vl.flat_number = ?

        ORDER BY vl.entry_time DESC
        LIMIT 10
        """,
        (flat_number,)
    )

    visitor_records = cursor.fetchall()

    # -------------------------------------------------
    # LOAD GUEST PASS HISTORY
    # -------------------------------------------------
    cursor.execute(
        """
        SELECT
            v.name,
            v.phone,
            v.company,
            g.created_time,
            g.pass_status
        FROM guest_pass_history g

        JOIN visitors v
            ON g.visitor_id = v.id

        WHERE g.flat_number = ?

        ORDER BY g.created_time DESC
        LIMIT 10
        """,
        (flat_number,)
    )

    guest_records = cursor.fetchall()

    conn.close()

    # -------------------------------------------------
    # LOAD LATEST PROFILE UPDATE REQUEST
    # -------------------------------------------------
    conn = get_connection()
    cursor = conn.cursor()

    society_id=request_scope(conn)
    cursor.execute(
        f"""
        SELECT
            request_status,
            created_time,
            reviewed_time,
            reason
        FROM resident_update_requests ur
        WHERE resident_id = ? AND {REQUEST_CONDITION}
        ORDER BY id DESC
        LIMIT 1
        """,
        (resident_id,society_id,society_id)
    )

    latest_update_request = cursor.fetchone()

    conn.close()

    # -------------------------------------------------
    # ACCURATE PROFILE SUMMARY STATISTICS
    # -------------------------------------------------

    total_family = len(family_records)

    conn = get_connection()
    cursor = conn.cursor()

    try:

        # ---------------------------------------------
        # TOTAL VISITOR VISITS TO THIS FLAT
        # ---------------------------------------------
        cursor.execute(
            """
            SELECT COUNT(*)
            FROM visit_logs
            WHERE flat_number = ?
            """,
            (flat_number,)
        )

        total_visitors = cursor.fetchone()[0]

        # ---------------------------------------------
        # TOTAL GUEST PASSES CREATED FOR THIS FLAT
        # ---------------------------------------------
        cursor.execute(
            """
            SELECT COUNT(*)
            FROM guest_pass_history
            WHERE flat_number = ?
            """,
            (flat_number,)
        )

        total_guest_passes = cursor.fetchone()[0]

        # ---------------------------------------------
        # HOUSEHOLD MEMBERS CURRENTLY INSIDE
        # Resident + Family Members
        # ---------------------------------------------
        cursor.execute(
            """
            SELECT COUNT(*)
            FROM face_logs
            WHERE status = 'IN'
            AND
            (
                (
                    person_type = 'Resident'
                    AND person_id = ?
                )

                OR

                (
                    person_type = 'Family Member'
                    AND person_id IN
                    (
                        SELECT id
                        FROM family_members
                        WHERE resident_id = ?
                    )
                )
            )
            """,
            (
                resident_id,
                resident_id
            )
        )

        household_inside = cursor.fetchone()[0]

    except sqlite3.Error as e:

        print(
            "Profile statistics database error:",
            e
        )

        total_visitors = len(visitor_records)
        total_guest_passes = len(guest_records)

        household_inside = sum(
            1
            for record in access_records
            if record[4] == "IN"
        )

    finally:

        conn.close()

    # -------------------------------------------------
    # DIGITAL RESIDENT IDENTITY CARD
    # -------------------------------------------------
    identity_card = ctk.CTkFrame(
        profile_page,
        corner_radius=15,
        fg_color=COLORS["surface"],
    )
    identity_card.pack(
        padx=40,
        pady=15,
        fill="x"
    )

    # Left side - Photo
    photo_frame = ctk.CTkFrame(
        identity_card,
        fg_color="transparent",
        corner_radius=SIZES["corner"],
    )
    photo_frame.pack(
        side="left",
        padx=30,
        pady=25
    )

    if photo and os.path.exists(photo):

        try:
            image = Image.open(photo)

            resident_image = ctk.CTkImage(
                light_image=image,
                dark_image=image,
                size=(140, 140)
            )

            photo_label = ctk.CTkLabel(
                photo_frame,
                text="",
                image=resident_image,
                font=FONTS["body"],
                text_color=COLORS["text"],
            )

            photo_label.image = resident_image
            photo_label.pack()

        except Exception as e:
            print(
                "Resident photo error:",
                e
            )

            ctk.CTkLabel(
                photo_frame,
                text="👤",
                font=FONTS["page_title"],
                text_color=COLORS["text"],
            ).pack()

    else:

        ctk.CTkLabel(
            photo_frame,
            text="👤",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack()

    # Right side - Identity information
    info_frame = ctk.CTkFrame(
        identity_card,
        fg_color="transparent",
        corner_radius=SIZES["corner"],
    )
    info_frame.pack(
        side="left",
        fill="both",
        expand=True,
        padx=(10, 30),
        pady=25
    )

    # Resident Name
    ctk.CTkLabel(
        info_frame,
        text=name,
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        pady=(0, 5)
    )

    # Resident ID
    ctk.CTkLabel(
        info_frame,
        text=f"Resident ID: RES-{resident_id:04d}",
        font=FONTS["body"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        pady=3
    )

    # Block / Flat
    ctk.CTkLabel(
        info_frame,
        text=f"🏠 Block {block or '-'}  •  Flat {flat_number or '-'}",
        font=FONTS["body"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        pady=3
    )

    # Account Status
    if status == "Active":
        status_text = "🟢 Active Resident"
        status_color = COLORS["success"]
    else:
        status_text = f"🔴 {status or 'Pending'}"
        status_color = COLORS["danger"]

    ctk.CTkLabel(
        info_frame,
        text=status_text,
        text_color=status_color,
        font=FONTS["card_title"]
    ).pack(
        anchor="w",
        pady=(8, 3)
    )

    # Face Recognition Status
    if face_folder:
        face_text = "✅ Face Recognition Enrolled"
        face_color = COLORS["success"]
    else:
        face_text = "❌ Face Recognition Not Enrolled"
        face_color = COLORS["danger"]

    ctk.CTkLabel(
        info_frame,
        text=face_text,
        text_color=face_color,
        font=FONTS["card_title"]
    ).pack(
        anchor="w",
        pady=3
    )

    # -------------------------------------------------
    # DETAILS CONTAINER
    # -------------------------------------------------
    details_container = ctk.CTkFrame(
        profile_page,
        fg_color="transparent",
        corner_radius=SIZES["corner"],
    )
    details_container.pack(
        padx=40,
        pady=15,
        fill="x"
    )

    details_container.grid_columnconfigure(
        0,
        weight=1
    )

    details_container.grid_columnconfigure(
        1,
        weight=1
    )

    # =================================================
    # PERSONAL INFORMATION
    # =================================================
    personal_card = ctk.CTkFrame(
        details_container,
        corner_radius=15,
        fg_color=COLORS["surface"],
    )

    personal_card.grid(
        row=0,
        column=0,
        padx=(0, 10),
        sticky="nsew"
    )

    ctk.CTkLabel(
        personal_card,
        text="📋 Personal Information",
        font=FONTS["section_title"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=25,
        pady=(20, 15)
    )

    personal_info = (
        f"📞 Phone\n"
        f"{phone or '-'}\n\n"

        f"✉ Email\n"
        f"{email or '-'}\n\n"

        f"🚗 Vehicle Number\n"
        f"{vehicle_number or 'Not Registered'}\n\n"

        f"🚨 Emergency Contact\n"
        f"{emergency_contact or '-'}"
    )

    ctk.CTkLabel(
        personal_card,
        text=personal_info,
        justify="left",
        anchor="w",
        font=FONTS["body"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=25,
        pady=(0, 25)
    )

    # =================================================
    # SOCIETY & SECURITY INFORMATION
    # =================================================
    security_card = ctk.CTkFrame(
        details_container,
        corner_radius=15,
        fg_color=COLORS["surface"],
    )

    security_card.grid(
        row=0,
        column=1,
        padx=(10, 0),
        sticky="nsew"
    )

    ctk.CTkLabel(
        security_card,
        text="🔐 Society & Security",
        font=FONTS["section_title"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=25,
        pady=(20, 15)
    )

    if face_folder:
        security_face_status = "✅ Enrolled"
    else:
        security_face_status = "❌ Not Enrolled"

    security_info = (
        f"🏠 Residence\n"
        f"Block {block or '-'} • Flat {flat_number or '-'}\n\n"

        f"👨👩👧 Registered Family Members\n"
        f"{family_members if family_members is not None else 0}\n\n"

        f"🤖 Face Recognition\n"
        f"{security_face_status}\n\n"

        f"🔑 Portal Account\n"
        f"{'Active' if status == 'Active' else 'Restricted'}"
    )

    ctk.CTkLabel(
        security_card,
        text=security_info,
        justify="left",
        anchor="w",
        font=FONTS["body"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=25,
        pady=(0, 25)
    )

    # -------------------------------------------------
    # FAMILY MEMBERS SUMMARY
    # -------------------------------------------------
    family_card = ctk.CTkFrame(
        profile_page,
        corner_radius=15,
        fg_color=COLORS["surface"],
    )

    family_card.pack(
        padx=40,
        pady=15,
        fill="x"
    )

    family_header = ctk.CTkFrame(
        family_card,
        fg_color="transparent",
        corner_radius=SIZES["corner"],
    )

    family_header.pack(
        fill="x",
        padx=25,
        pady=(20, 10)
    )

    ctk.CTkLabel(
        family_header,
        text="👨👩👧 Family Members",
        font=FONTS["section_title"],
        text_color=COLORS["text"],
    ).pack(
        side="left"
    )

    ctk.CTkButton(
        family_header,
        text="➕ Add Family Member",
        width=190,
        height=SIZES["button_height"],
        font=FONTS["button"],
        command=lambda: add_family_member_from_profile(
            main_frame,
            resident_id,
            resident
        ),
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        corner_radius=10,
    ).pack(
        side="right"
    )

    if not family_records:

        ctk.CTkLabel(
            family_card,
            text="No family members registered.",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=25,
            pady=(0, 20)
        )

    else:

        for member in family_records:

            (
                member_id,
                member_name,
                relation,
                member_phone,
                member_photo,
                member_face_folder,
                member_status
            ) = member

            member_frame = ctk.CTkFrame(
                family_card,
                corner_radius=10,
                fg_color=COLORS["surface"],
            )

            member_frame.pack(
                padx=20,
                pady=8,
                fill="x"
            )

            # -----------------------------------------
            # MEMBER PHOTO
            # -----------------------------------------
            image_frame = ctk.CTkFrame(
                member_frame,
                fg_color="transparent",
                corner_radius=SIZES["corner"],
            )

            image_frame.pack(
                side="left",
                padx=15,
                pady=15
            )

            if (
                member_photo
                and os.path.exists(member_photo)
            ):

                try:

                    img = Image.open(
                        member_photo
                    )

                    member_image = ctk.CTkImage(
                        light_image=img,
                        dark_image=img,
                        size=(75, 75)
                    )

                    image_label = ctk.CTkLabel(
                        image_frame,
                        text="",
                        image=member_image,
                        font=FONTS["body"],
                        text_color=COLORS["text"],
                    )

                    image_label.image = member_image

                    image_label.pack()

                except Exception as e:

                    print(
                        "Family photo error:",
                        e
                    )

                    ctk.CTkLabel(
                        image_frame,
                        text="👤",
                        font=FONTS["page_title"],
                        text_color=COLORS["text"],
                    ).pack()

            else:

                ctk.CTkLabel(
                    image_frame,
                    text="👤",
                    font=FONTS["page_title"],
                    text_color=COLORS["text"],
                ).pack()

            # -----------------------------------------
            # MEMBER DETAILS
            # -----------------------------------------
            member_info = ctk.CTkFrame(
                member_frame,
                fg_color="transparent",
                corner_radius=SIZES["corner"],
            )

            member_info.pack(
                side="left",
                fill="both",
                expand=True,
                padx=10,
                pady=15
            )

            ctk.CTkLabel(
                member_info,
                text=member_name,
                font=FONTS["card_title"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w"
            )

            ctk.CTkLabel(
                member_info,
                text=(
                    f"{relation or 'Family Member'}"
                    f"  •  {member_phone or '-'}"
                ),
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w",
                pady=(4, 4)
            )

            if member_face_folder:

                face_text = (
                    "✅ Face Recognition Enrolled"
                )

                face_color = COLORS["success"]

            else:

                face_text = (
                    "❌ Face Recognition Not Enrolled"
                )

                face_color = COLORS["danger"]

            ctk.CTkLabel(
                member_info,
                text=face_text,
                text_color=face_color,
                font=FONTS["body_bold"]
            ).pack(
                anchor="w"
            )

            member_actions = ctk.CTkFrame(
                member_frame,
                fg_color="transparent",
                corner_radius=SIZES["corner"],
            )

            member_actions.pack(
                side="right",
                padx=15,
                pady=15
            )

            ctk.CTkButton(
                member_actions,
                text="✏️ Edit",
                width=105,
                height=SIZES["button_height"],
                command=lambda selected_id=member_id: (
                    edit_family_member_from_profile(
                        main_frame,
                        resident_id,
                        resident,
                        selected_id
                    )
                ),
                fg_color=COLORS["primary"],
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
            ).pack(pady=4)

            ctk.CTkButton(
                member_actions,
                text=(
                    "🔄 Re-enroll Face"
                    if member_face_folder
                    else "📸 Enroll Face"
                ),
                width=145,
                height=SIZES["button_height"],
                fg_color=COLORS["resident"],
                hover_color=COLORS["resident_hover"],
                command=lambda selected_id=member_id: (
                    enroll_family_member_face_from_profile(
                        main_frame,
                        resident_id,
                        resident,
                        selected_id
                    )
                ),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
            ).pack(pady=4)

            ctk.CTkButton(
                member_actions,
                text="🗑️ Delete",
                width=105,
                height=SIZES["button_height"],
                fg_color=COLORS["danger"],
                hover_color=COLORS["danger_hover"],
                command=lambda selected_id=member_id: (
                    delete_family_member_from_profile(
                        main_frame,
                        resident_id,
                        resident,
                        selected_id
                    )
                ),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
            ).pack(pady=4)

    # -------------------------------------------------
    # PROFILE SUMMARY
    # -------------------------------------------------
    summary_frame = ctk.CTkFrame(
        profile_page,
        fg_color="transparent",
        corner_radius=SIZES["corner"],
    )

    summary_frame.pack(
        padx=40,
        pady=15,
        fill="x"
    )

    for column in range(4):
        summary_frame.grid_columnconfigure(
            column,
            weight=1
        )

    summary_items = [
        (
            "👨👩👧 Family Members",
            total_family
        ),
        (
            "🚪 Total Visits",
            total_visitors
        ),
        (
            "🎫 Guest Passes",
            total_guest_passes
        ),
        (
            "🏠 Inside Now",
            household_inside
        )
    ]

    for index, (label, value) in enumerate(
        summary_items
    ):

        card = ctk.CTkFrame(
            summary_frame,
            corner_radius=12,
            fg_color=COLORS["surface"],
        )

        card.grid(
            row=0,
            column=index,
            padx=6,
            sticky="nsew"
        )

        ctk.CTkLabel(
            card,
            text=str(value),
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(
            pady=(18, 3)
        )

        ctk.CTkLabel(
            card,
            text=label,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            pady=(0, 18)
        )

    # -------------------------------------------------
    # RECENT ACCESS ACTIVITY
    # -------------------------------------------------
    access_card = ctk.CTkFrame(
        profile_page,
        corner_radius=15,
        fg_color=COLORS["surface"],
    )

    access_card.pack(
        padx=40,
        pady=15,
        fill="x"
    )

    ctk.CTkLabel(
        access_card,
        text="🕐 Recent Access Activity",
        font=FONTS["section_title"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=25,
        pady=(20, 5)
    )

    ctk.CTkLabel(
        access_card,
        text="Recent face-recognition activity for your household",
        font=FONTS["body"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=25,
        pady=(0, 15)
    )

    if not access_records:

        ctk.CTkLabel(
            access_card,
            text="No recent access activity.",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=25,
            pady=(0, 20)
        )

    else:

        for record in access_records:

            (
                person_name,
                person_type,
                entry_time,
                exit_time,
                access_status
            ) = record

            activity_row = ctk.CTkFrame(
                access_card,
                corner_radius=10,
                fg_color=COLORS["surface"],
            )

            activity_row.pack(
                padx=20,
                pady=6,
                fill="x"
            )

            # Person
            left_frame = ctk.CTkFrame(
                activity_row,
                fg_color="transparent",
                corner_radius=SIZES["corner"],
            )

            left_frame.pack(
                side="left",
                padx=15,
                pady=12,
                fill="x",
                expand=True
            )

            ctk.CTkLabel(
                left_frame,
                text=person_name,
                font=FONTS["card_title"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w"
            )

            # --- STEP 16D: BETTER RESIDENT VS FAMILY MEMBER DISPLAY ---
            if person_type == "Resident":
                person_type_text = "🏠 Resident"

            elif person_type == "Family Member":
                person_type_text = "👨👩👧 Family Member"

            else:
                person_type_text = person_type

            ctk.CTkLabel(
                left_frame,
                text=person_type_text,
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w"
            )

            # Entry / Exit information
            time_frame = ctk.CTkFrame(
                activity_row,
                fg_color="transparent",
                corner_radius=SIZES["corner"],
            )

            time_frame.pack(
                side="left",
                padx=15,
                pady=12
            )

            ctk.CTkLabel(
                time_frame,
                text=f"IN  •  {entry_time or '-'}",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w"
            )

            if exit_time:

                ctk.CTkLabel(
                    time_frame,
                    text=f"OUT •  {exit_time}",
                    font=FONTS["body"],
                    text_color=COLORS["text"],
                ).pack(
                    anchor="w",
                    pady=(3, 0)
                )

            # Current status
            if access_status == "IN":

                status_text = "🟢 INSIDE"
                status_color = COLORS["success"]

            else:

                status_text = "⚪ OUTSIDE"
                status_color = COLORS["text_muted"]

            ctk.CTkLabel(
                activity_row,
                text=status_text,
                text_color=status_color,
                font=FONTS["body_bold"]
            ).pack(
                side="right",
                padx=20,
                pady=12
            )

    # -------------------------------------------------
    # VISITOR & GUEST HISTORY
    # -------------------------------------------------
    history_card = ctk.CTkFrame(
        profile_page,
        corner_radius=15,
        fg_color=COLORS["surface"],
    )

    history_card.pack(
        padx=40,
        pady=15,
        fill="x"
    )

    ctk.CTkLabel(
        history_card,
        text="👥 Visitor & Guest History",
        font=FONTS["section_title"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=25,
        pady=(20, 5)
    )

    ctk.CTkLabel(
        history_card,
        text=f"Recent visitor and guest activity for Flat {flat_number}",
        font=FONTS["body"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=25,
        pady=(0, 15)
    )

    # -------------------------------------------------
    # HISTORY FILTERS
    # -------------------------------------------------
    filter_frame = ctk.CTkFrame(
        history_card,
        fg_color="transparent",
        corner_radius=SIZES["corner"],
    )

    filter_frame.pack(
        anchor="w",
        padx=25,
        pady=(0, 15)
    )

    history_content = ctk.CTkFrame(
        history_card,
        fg_color="transparent",
        corner_radius=SIZES["corner"],
    )

    history_content.pack(
        fill="x",
        padx=5,
        pady=(0, 20)
    )

    def clear_history():

        for widget in history_content.winfo_children():
            widget.destroy()

    def show_visitors():

        clear_history()

        ctk.CTkLabel(
            history_content,
            text="🚪 Visitors",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=20,
            pady=(5, 8)
        )

        if not visitor_records:

            ctk.CTkLabel(
                history_content,
                text="No visitor history found.",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w",
                padx=20,
                pady=15
            )

            return

        for record in visitor_records:

            (
                visitor_name,
                visitor_type,
                visitor_phone,
                visitor_company,
                visitor_entry,
                visitor_exit,
                visitor_status
            ) = record

            row = ctk.CTkFrame(
                history_content,
                corner_radius=10,
                fg_color=COLORS["surface"],
            )

            row.pack(
                fill="x",
                padx=20,
                pady=5
            )

            info = ctk.CTkFrame(
                row,
                fg_color="transparent",
                corner_radius=SIZES["corner"],
            )

            info.pack(
                side="left",
                fill="x",
                expand=True,
                padx=15,
                pady=12
            )

            ctk.CTkLabel(
                info,
                text=visitor_name,
                font=FONTS["card_title"],
                text_color=COLORS["text"],
            ).pack(anchor="w")

            ctk.CTkLabel(
                info,
                text=(
                    f"{visitor_type or 'Visitor'}"
                    f" • {visitor_phone or '-'}"
                ),
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w",
                pady=2
            )

            if visitor_company:

                ctk.CTkLabel(
                    info,
                    text=f"Purpose / Company: {visitor_company}",
                    font=FONTS["body"],
                    text_color=COLORS["text"],
                ).pack(anchor="w")

            time_text = f"IN: {visitor_entry or '-'}"

            if visitor_exit:
                time_text += f"\nOUT: {visitor_exit}"

            ctk.CTkLabel(
                row,
                text=time_text,
                justify="left",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                side="left",
                padx=15
            )

            if visitor_status == "IN":
                text = "🟢 INSIDE"
                color = COLORS["success"]
            else:
                text = "⚪ COMPLETED"
                color = COLORS["text_muted"]

            ctk.CTkLabel(
                row,
                text=text,
                text_color=color,
                font=FONTS["body_bold"]
            ).pack(
                side="right",
                padx=20
            )

    def show_guests():

        clear_history()

        ctk.CTkLabel(
            history_content,
            text="🎫 Guests",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=20,
            pady=(5, 8)
        )

        if not guest_records:

            ctk.CTkLabel(
                history_content,
                text="No guest pass history found.",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w",
                padx=20,
                pady=15
            )

            return

        for record in guest_records:

            (
                guest_name,
                guest_phone,
                guest_purpose,
                guest_created,
                guest_status
            ) = record

            row = ctk.CTkFrame(
                history_content,
                corner_radius=10,
                fg_color=COLORS["surface"],
            )

            row.pack(
                fill="x",
                padx=20,
                pady=5
            )

            info = ctk.CTkFrame(
                row,
                fg_color="transparent",
                corner_radius=SIZES["corner"],
            )

            info.pack(
                side="left",
                fill="x",
                expand=True,
                padx=15,
                pady=12
            )

            ctk.CTkLabel(
                info,
                text=guest_name,
                font=FONTS["card_title"],
                text_color=COLORS["text"],
            ).pack(anchor="w")

            ctk.CTkLabel(
                info,
                text=f"Guest Pass • {guest_phone or '-'}",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w",
                pady=2
            )

            ctk.CTkLabel(
                info,
                text=f"Purpose: {guest_purpose or '-'}",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(anchor="w")

            ctk.CTkLabel(
                row,
                text=f"Created:\n{guest_created or '-'}",
                justify="left",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                side="left",
                padx=15
            )

            if guest_status == "ACTIVE":
                text = "🟢 ACTIVE"
                color = COLORS["success"]

            elif guest_status == "USED":
                text = "✅ USED"
                color = COLORS["info"]

            elif guest_status == "REVOKED":
                text = "🔴 REVOKED"
                color = COLORS["danger"]

            else:
                text = guest_status or "-"
                color = COLORS["text_muted"]

            ctk.CTkLabel(
                row,
                text=text,
                text_color=color,
                font=FONTS["body_bold"]
            ).pack(
                side="right",
                padx=20
            )

    def show_all_history():

        clear_history()

        # Visitors
        visitor_title = ctk.CTkLabel(
            history_content,
            text="🚪 Visitors",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        )

        visitor_title.pack(
            anchor="w",
            padx=20,
            pady=(5, 8)
        )

        if visitor_records:

            for record in visitor_records[:5]:

                name = record[0]
                visitor_type = record[1]
                entry_time = record[4]
                status = record[6]

                row = ctk.CTkFrame(
                    history_content,
                    fg_color=COLORS["surface"],
                    corner_radius=SIZES["corner"],
                )

                row.pack(
                    fill="x",
                    padx=20,
                    pady=4
                )

                ctk.CTkLabel(
                    row,
                    text=(
                        f"🚪 {name}  •  "
                        f"{visitor_type or 'Visitor'}"
                    ),
                    font=FONTS["body_bold"],
                    text_color=COLORS["text"],
                ).pack(
                    side="left",
                    padx=15,
                    pady=12
                )

                ctk.CTkLabel(
                    row,
                    text=(
                        f"{entry_time or '-'}  •  "
                        f"{status or '-'}"
                    ),
                    font=FONTS["body"],
                    text_color=COLORS["text"],
                ).pack(
                    side="right",
                    padx=15
                )

        else:

            ctk.CTkLabel(
                history_content,
                text="No visitor history.",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w",
                padx=20
            )

        # Guests
        ctk.CTkLabel(
            history_content,
            text="🎫 Guests",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=20,
            pady=(20, 8)
        )

        if guest_records:

            for record in guest_records[:5]:

                name = record[0]
                created = record[3]
                status = record[4]

                row = ctk.CTkFrame(
                    history_content,
                    fg_color=COLORS["surface"],
                    corner_radius=SIZES["corner"],
                )

                row.pack(
                    fill="x",
                    padx=20,
                    pady=4
                )

                ctk.CTkLabel(
                    row,
                    text=f"🎫 {name} • Guest",
                    font=FONTS["body_bold"],
                    text_color=COLORS["text"],
                ).pack(
                    side="left",
                    padx=15,
                    pady=12
                )

                ctk.CTkLabel(
                    row,
                    text=(
                        f"{created or '-'}  •  "
                        f"{status or '-'}"
                    ),
                    font=FONTS["body"],
                    text_color=COLORS["text"],
                ).pack(
                    side="right",
                    padx=15
                )

        else:

            ctk.CTkLabel(
                history_content,
                text="No guest history.",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w",
                padx=20
            )

    ctk.CTkButton(
        filter_frame,
        text="All",
        width=100,
        command=show_all_history,
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
        height=SIZES["button_height"],
    ).pack(
        side="left",
        padx=(0, 8)
    )

    ctk.CTkButton(
        filter_frame,
        text="Visitors",
        width=100,
        command=show_visitors,
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
        height=SIZES["button_height"],
    ).pack(
        side="left",
        padx=8
    )

    ctk.CTkButton(
        filter_frame,
        text="Guests",
        width=100,
        command=show_guests,
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
        height=SIZES["button_height"],
    ).pack(
        side="left",
        padx=8
    )

    # Default view
    show_all_history()

    # -------------------------------------------------
    # ACCOUNT & SECURITY
    # -------------------------------------------------
    account_card = ctk.CTkFrame(
        profile_page,
        corner_radius=15,
        fg_color=COLORS["surface"],
    )

    account_card.pack(
        padx=40,
        pady=(15, 40),
        fill="x"
    )

    ctk.CTkLabel(
        account_card,
        text="🔐 Account & Security",
        font=FONTS["section_title"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=25,
        pady=(20, 15)
    )

    portal_status = (
        "✅ Active"
        if status == "Active"
        else "❌ Restricted"
    )

    face_status = (
        "✅ Enrolled"
        if face_folder
        else "❌ Not Enrolled"
    )

    security_text = (
        f"Portal Account        {portal_status}\n\n"
        f"Resident Status       {status or '-'}\n\n"
        f"Face Recognition      {face_status}\n\n"
        f"Password              ••••••••"
    )

    ctk.CTkLabel(
        account_card,
        text=security_text,
        justify="left",
        font=FONTS["body"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=25,
        pady=(0, 20)
    )

    ctk.CTkButton(
        account_card,
        text="🔑 Change Password",
        width=200,
        height=SIZES["button_height"],
        command=lambda: change_resident_password(
            resident_id
        ),
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    ).pack(
        anchor="w",
        padx=25,
        pady=(0, 25)
    )

    # -------------------------------------------------
    # PROFILE UPDATE REQUEST
    # -------------------------------------------------
    update_card = ctk.CTkFrame(
        profile_page,
        corner_radius=15,
        fg_color=COLORS["surface"],
    )

    update_card.pack(
        padx=40,
        pady=(0, 40),
        fill="x"
    )

    ctk.CTkLabel(
        update_card,
        text="✏️ Profile Update",
        font=FONTS["section_title"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=25,
        pady=(20, 5)
    )

    ctk.CTkLabel(
        update_card,
        text=(
            "Request changes to your phone, email, "
            "vehicle number or emergency contact."
        ),
        font=FONTS["body"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=25,
        pady=(0, 15)
    )

    # -------------------------------------------------
    # LATEST REQUEST STATUS
    # -------------------------------------------------
    if latest_update_request:

        (
            update_status,
            update_created,
            update_reviewed,
            update_reason
        ) = latest_update_request

        status_frame = ctk.CTkFrame(
            update_card,
            corner_radius=10,
            fg_color=COLORS["surface"],
        )

        status_frame.pack(
            fill="x",
            padx=25,
            pady=(0, 15)
        )

        if update_status == "PENDING":

            status_text = "🟡 PENDING"
            status_color = COLORS["warning"]

        elif update_status == "APPROVED":

            status_text = "🟢 APPROVED"
            status_color = COLORS["success"]

        elif update_status == "REJECTED":

            status_text = "🔴 REJECTED"
            status_color = COLORS["danger"]

        else:

            status_text = update_status or "-"
            status_color = COLORS["text_muted"]

        ctk.CTkLabel(
            status_frame,
            text="Latest Request",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=15,
            pady=(12, 3)
        )

        ctk.CTkLabel(
            status_frame,
            text=status_text,
            text_color=status_color,
            font=FONTS["body_bold"]
        ).pack(
            anchor="w",
            padx=15
        )

        ctk.CTkLabel(
            status_frame,
            text=f"Submitted: {update_created or '-'}",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=15,
            pady=(5, 2)
        )

        if update_reviewed:

            ctk.CTkLabel(
                status_frame,
                text=f"Reviewed: {update_reviewed}",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w",
                padx=15,
                pady=2
            )

        if update_reason:

            ctk.CTkLabel(
                status_frame,
                text=f"Reason: {update_reason}",
                wraplength=800,
                justify="left",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(
                anchor="w",
                padx=15,
                pady=(5, 12)
            )

    request_pending = (
        latest_update_request
        and latest_update_request[0] == "PENDING"
    )

    request_button = ctk.CTkButton(
        update_card,
        text=(
            "⏳ Request Pending"
            if request_pending
            else "📝 Request Profile Update"
        ),
        width=220,
        height=SIZES["button_height"],
        state=(
            "disabled"
            if request_pending
            else "normal"
        ),
        command=lambda: request_profile_update(
            resident_id,
            phone,
            email,
            vehicle_number,
            emergency_contact
        ),
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    )

    request_button.pack(
        anchor="w",
        padx=25,
        pady=(0, 25)
    )
