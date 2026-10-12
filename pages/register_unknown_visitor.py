"""Register an Unknown Persons snapshot as a Sentinel AI visitor."""

import os
import subprocess
import sys
import threading
from contextvars import copy_context

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from PIL import Image
from tkinter import messagebox

from database.create_database import get_connection
from database.society_session import get_current_society
from database.unknown_registration_scope import (
    begin_unknown_registration, require_snapshot, require_visitor, require_face_rows,
)
from database.visitor_scope import guard_visitor_delete, cleanup_deleted_visitor_maps
from pages.helpers.image_utils import (
    copy_unknown_to_visitor_profile,
    count_dataset_images,
    move_unknown_to_visitor,
    remove_visitor_dataset,
    visitor_dataset_folder,
)


# ==========================================================
# SETTINGS
# ==========================================================

BLUE = COLORS["primary"]
GREEN = COLORS["success"]
RED = COLORS["danger"]
MUTED_TEXT = (COLORS["text_muted"], COLORS["text_muted"])


# ==========================================================
# DATABASE HELPERS
# ==========================================================

def _create_visitor_record(
    name,
    phone,
    company,
    visitor_type,
    purpose,
    visiting_flat,
    vehicle_number,
    email,
    image_path
):
    """Create a pending visitor and return the new visitor ID."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_unknown_registration(conn)
        require_snapshot(conn, society_id, image_path, bind=True)
        if cursor.execute("""SELECT 1 FROM visitors
                JOIN sentinel_society_records owner ON owner.table_name='visitors'
                 AND owner.record_key=CAST(visitors.id AS TEXT)
                WHERE visitors.image_path=? AND owner.society_id=? LIMIT 1""",
                (image_path, society_id)).fetchone():
            raise ValueError("This snapshot already has a visitor registration in progress.")
        cursor.execute("""
            INSERT INTO visitors(
                name,
                phone,
                company,
                visitor_type,
                image_path,
                purpose,
                visiting_flat,
                vehicle_number,
                id_proof,
                face_folder,
                status,
                approval_status,
                approved_by,
                approval_time,
                email
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            name,
            phone or None,
            company or None,
            visitor_type,
            image_path,
            purpose or None,
            visiting_flat or None,
            vehicle_number or None,
            None,
            None,
            "Active",
            "PENDING",
            None,
            None,
            email or None,
        ))

        visitor_id = cursor.lastrowid
        cursor.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)',
                       ('visitors', str(visitor_id), society_id))
        conn.commit()
        return visitor_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def _complete_visitor_registration(
    visitor_id,
    profile_path,
    face_folder
):
    """Save final image paths and add/update the face registry."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_unknown_registration(conn)
        require_visitor(conn, society_id, visitor_id)
        require_face_rows(conn, society_id, visitor_id)
        cursor.execute("""
            UPDATE visitors
            SET image_path = ?,
                face_folder = ?
            WHERE id = ?
        """, (
            profile_path,
            face_folder,
            visitor_id
        ))

        cursor.execute("""
            SELECT name
            FROM visitors
            WHERE id = ?
        """, (visitor_id,))

        visitor = cursor.fetchone()

        if visitor is None:
            raise ValueError("The new visitor record was not found")

        cursor.execute("""
            INSERT INTO face_registry(
                person_name,
                person_type,
                person_id,
                dataset_path
            )
            VALUES (?, ?, ?, ?)
            ON CONFLICT(person_type, person_id)
            DO UPDATE SET
                person_name = excluded.person_name,
                dataset_path = excluded.dataset_path
        """, (
            visitor[0],
            "Visitor",
            visitor_id,
            face_folder
        ))

        face_id = cursor.execute("SELECT id FROM face_registry WHERE person_type='Visitor' AND person_id=?", (visitor_id,)).fetchone()[0]
        cursor.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('face_registry',?,?)",
                       (str(face_id), society_id))
        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def _mark_unknown_registered(image_path, visitor_id):
    """Keep the audit row but remove it from the Pending unknown queue."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_unknown_registration(conn)
        require_visitor(conn, society_id, visitor_id)
        require_snapshot(conn, society_id, image_path, bind=True)
        cursor.execute("PRAGMA table_info(unknown_logs)")
        columns = {row[1] for row in cursor.fetchall()}

        assignments = ["status = 'Registered'"]
        parameters = []

        if "reviewed_by" in columns:
            assignments.append("reviewed_by = 'Security Admin'")

        if "reviewed_time" in columns:
            assignments.append(
                "reviewed_time = datetime('now', 'localtime')"
            )

        if "notes" in columns:
            assignments.append("notes = ?")
            parameters.append(
                f"Registered as Visitor ID {visitor_id}"
            )

        parameters.extend((image_path, society_id))

        cursor.execute(f"""
            UPDATE unknown_logs
            SET {', '.join(assignments)}
            WHERE image_path = ?
              AND EXISTS (SELECT 1 FROM sentinel_society_records owner
                  WHERE owner.table_name='unknown_logs' AND owner.record_key=CAST(unknown_logs.id AS TEXT)
                    AND owner.society_id=?)
        """, tuple(parameters))

        conn.commit()
        return cursor.rowcount > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def _delete_incomplete_visitor(visitor_id):
    """Remove a partially created visitor if image processing fails."""

    if visitor_id is None:
        return

    conn = get_connection()
    cursor = conn.cursor()

    deleted = False
    try:
        society_id = begin_unknown_registration(conn)
        require_visitor(conn, society_id, visitor_id)
        face_ids = require_face_rows(conn, society_id, visitor_id)
        guard_visitor_delete(conn, society_id, visitor_id)
        cursor.execute(
            "DELETE FROM face_registry "
            "WHERE person_type = 'Visitor' AND person_id = ?",
            (visitor_id,)
        )
        cursor.execute(
            "DELETE FROM visitors WHERE id = ?",
            (visitor_id,)
        )
        cleanup_deleted_visitor_maps(conn, society_id, visitor_id, face_ids)
        conn.commit()
        deleted = True

    except Exception:
        conn.rollback()

    finally:
        conn.close()

    if not deleted:
        return

    try:
        remove_visitor_dataset(visitor_id)
    except Exception:
        pass


# ==========================================================
# MODEL TRAINING
# ==========================================================

def train_model_background(on_complete=None):
    """Train with the active virtual-environment Python executable."""

    project_root = os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))
    )
    training_script = os.path.join(project_root, "train_model.py")

    success = False
    detail = ""

    try:
        conn = get_connection()
        try:
            begin_unknown_registration(conn)
        finally:
            conn.close()
        completed = subprocess.run(
            [sys.executable, training_script],
            cwd=project_root,
            capture_output=True,
            text=True,
            check=False
        )

        success = completed.returncode == 0
        detail = completed.stdout if success else completed.stderr

        if detail:
            print(detail)

    except Exception as error:
        detail = str(error)
        print("Training model error:", error)

    if on_complete:
        on_complete(success, detail)


# ==========================================================
# REGISTER UNKNOWN POPUP
# ==========================================================

def register_unknown_popup(
    image_path,
    parent=None,
    on_registered=None
):
    """
    Open the registration popup.

    The original register_unknown_popup(image_path) call remains valid.
    parent and on_registered are optional upgrades used by Unknown Persons.
    """

    try:
        conn = get_connection()
        try:
            society_id = begin_unknown_registration(conn)
            require_snapshot(conn, society_id, image_path)
        finally:
            conn.close()
    except (PermissionError, ValueError) as error:
        messagebox.showerror("Unknown Snapshot", str(error), parent=parent)
        return None

    if not image_path or not os.path.isfile(image_path):
        messagebox.showerror(
            "Unknown Snapshot",
            "The selected unknown-person image could not be found."
        )
        return None

    win = ctk.CTkToplevel(parent,
              fg_color=COLORS["app_bg"],
          ) if parent else ctk.CTkToplevel(
                                                     fg_color=COLORS["app_bg"],
                                                 )
    win.title("Register Unknown Visitor")
    win.geometry("760x690")
    win.minsize(720, 650)

    if parent:
        win.transient(parent.winfo_toplevel())

    win.grab_set()
    win.focus_force()

    # ------------------------------------------------------
    # TITLE
    # ------------------------------------------------------

    ctk.CTkLabel(
        win,
        text="👤 Register Unknown Visitor",
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    ).pack(pady=(18, 4))

    ctk.CTkLabel(
        win,
        text=(
            "Create a visitor record from the selected security snapshot"
        ),
        font=FONTS["body"],
        text_color=MUTED_TEXT
    ).pack(pady=(0, 12))

    body = ctk.CTkFrame(win, fg_color="transparent",
               corner_radius=SIZES["corner"],
           )
    body.pack(fill="both", expand=True, padx=24, pady=8)

    # ------------------------------------------------------
    # SNAPSHOT PREVIEW
    # ------------------------------------------------------

    preview_frame = ctk.CTkFrame(body, width=250, corner_radius=12,
                        fg_color=COLORS["surface"],
                    )
    preview_frame.pack(side="left", fill="y", padx=(0, 12))
    preview_frame.pack_propagate(False)

    ctk.CTkLabel(
        preview_frame,
        text="Unknown Snapshot",
        font=FONTS["card_title"],
        text_color=COLORS["text"],
    ).pack(pady=(18, 10))

    try:
        with Image.open(image_path) as source:
            preview_image = source.convert("RGB").copy()

        display_image = ctk.CTkImage(
            light_image=preview_image,
            dark_image=preview_image,
            size=(210, 210)
        )

        preview_label = ctk.CTkLabel(
            preview_frame,
            text="",
            image=display_image,
            font=FONTS["body"],
            text_color=COLORS["text"],
        )
        preview_label.image = display_image
        preview_label.pack(padx=18, pady=8)

    except Exception as error:
        print("Unknown preview error:", error)

        ctk.CTkLabel(
            preview_frame,
            text="👤\nPreview unavailable",
            font=FONTS["body"],
            text_color=MUTED_TEXT
        ).pack(pady=65)

    ctk.CTkLabel(
        preview_frame,
        text=os.path.basename(image_path),
        font=FONTS["caption"],
        text_color=MUTED_TEXT,
        wraplength=205
    ).pack(padx=14, pady=(5, 12))

    ctk.CTkLabel(
        preview_frame,
        text=(
            "The largest detected face will be added to the visitor's "
            "training dataset."
        ),
        font=FONTS["caption"],
        text_color=MUTED_TEXT,
        wraplength=205,
        justify="center"
    ).pack(padx=14, pady=10)

    # ------------------------------------------------------
    # FORM
    # ------------------------------------------------------

    form = ctk.CTkScrollableFrame(body, corner_radius=12,
               fg_color=COLORS["surface_alt"],
               border_width=1,
               border_color=COLORS["border_soft"],
           )
    form.pack(side="right", fill="both", expand=True)
    form.grid_columnconfigure(0, weight=1)
    form.grid_columnconfigure(1, weight=1)

    entries = {}

    def add_field(label, key, row, column, placeholder):
        group = ctk.CTkFrame(form, fg_color="transparent",
                    corner_radius=SIZES["corner"],
                )
        group.grid(
            row=row,
            column=column,
            sticky="ew",
            padx=8,
            pady=7
        )

        ctk.CTkLabel(
            group,
            text=label,
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(anchor="w", pady=(0, 4))

        entry = ctk.CTkEntry(
            group,
            height=38,
            placeholder_text=placeholder,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        entry.pack(fill="x")
        entries[key] = entry

    add_field("Visitor Name *", "name", 0, 0, "Full name")
    add_field("Phone", "phone", 0, 1, "Phone number")
    add_field("Visitor Type *", "type", 1, 0, "Guest / Delivery / Maid")
    add_field("Company", "company", 1, 1, "Company or organization")
    add_field("Purpose", "purpose", 2, 0, "Reason for visit")
    add_field("Visiting Flat", "flat", 2, 1, "Example: 303")
    add_field("Vehicle Number", "vehicle", 3, 0, "Optional")
    add_field("Email", "email", 3, 1, "Optional")

    self_status = ctk.CTkLabel(
        form,
        text="",
        font=FONTS["body_bold"],
        wraplength=400,
        justify="center",
        text_color=COLORS["text"],
    )
    self_status.grid(
        row=4,
        column=0,
        columnspan=2,
        sticky="ew",
        padx=10,
        pady=(12, 4)
    )

    button_frame = ctk.CTkFrame(form, fg_color="transparent",
                       corner_radius=SIZES["corner"],
                   )
    button_frame.grid(
        row=5,
        column=0,
        columnspan=2,
        sticky="ew",
        padx=8,
        pady=(8, 18)
    )

    save_button = ctk.CTkButton(
        button_frame,
        text="💾 Register Visitor",
        width=180,
        height=SIZES["button_height"],
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    )
    save_button.pack(side="right", padx=5)

    cancel_button = ctk.CTkButton(
        button_frame,
        text="Cancel",
        width=110,
        height=SIZES["button_height"],
        fg_color="transparent",
        border_width=1,
        border_color=BLUE,
        command=win.destroy,
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    )
    cancel_button.pack(side="right", padx=5)

    # ------------------------------------------------------
    # SAVE REGISTRATION
    # ------------------------------------------------------

    def save():
        if get_current_society() != society_id:
            messagebox.showerror("Society Changed", "Reopen registration in the selected society.", parent=win)
            return
        name = entries["name"].get().strip()
        phone = entries["phone"].get().strip()
        company = entries["company"].get().strip()
        visitor_type = entries["type"].get().strip()
        purpose = entries["purpose"].get().strip()
        visiting_flat = entries["flat"].get().strip()
        vehicle_number = entries["vehicle"].get().strip()
        email = entries["email"].get().strip()

        if not name:
            messagebox.showwarning(
                "Missing Name",
                "Please enter the visitor name.",
                parent=win
            )
            entries["name"].focus_set()
            return

        if not visitor_type:
            messagebox.showwarning(
                "Missing Visitor Type",
                "Please enter the visitor type.",
                parent=win
            )
            entries["type"].focus_set()
            return

        if phone and not phone.replace("+", "").replace(" ", "").isdigit():
            messagebox.showwarning(
                "Invalid Phone",
                "Phone number can contain digits, spaces and a leading +.",
                parent=win
            )
            entries["phone"].focus_set()
            return

        if email and ("@" not in email or "." not in email.split("@")[-1]):
            messagebox.showwarning(
                "Invalid Email",
                "Please enter a valid email address.",
                parent=win
            )
            entries["email"].focus_set()
            return

        save_button.configure(state="disabled", text="Registering...")
        cancel_button.configure(state="disabled")
        self_status.configure(
            text="Creating visitor and preparing face dataset...",
            text_color=BLUE
        )

        def registration_worker():
            visitor_id = None

            try:
                visitor_id = _create_visitor_record(
                    name=name,
                    phone=phone,
                    company=company,
                    visitor_type=visitor_type,
                    purpose=purpose,
                    visiting_flat=visiting_flat,
                    vehicle_number=vehicle_number,
                    email=email,
                    image_path=image_path
                )

                # Copy first because move_unknown_to_visitor removes the
                # original snapshot after successful face extraction.
                profile_path = copy_unknown_to_visitor_profile(
                    image_path,
                    name,
                    visitor_id
                )

                training_image = move_unknown_to_visitor(
                    image_path,
                    name,
                    visitor_id=visitor_id,
                    keep_source=False
                )

                if not training_image:
                    raise ValueError(
                        "No clear face was detected in the unknown snapshot. "
                        "Use a clearer image or register the visitor normally."
                    )

                face_folder = visitor_dataset_folder(visitor_id)

                _complete_visitor_registration(
                    visitor_id,
                    profile_path,
                    face_folder
                )

                _mark_unknown_registered(image_path, visitor_id)

                image_count = count_dataset_images(face_folder)

                def training_complete(success, detail):
                    def finish_ui():
                        if success:
                            self_status.configure(
                                text=(
                                    "Visitor registered successfully!\n"
                                    f"Visitor ID: {visitor_id}  •  "
                                    f"Training images: {image_count}"
                                ),
                                text_color=GREEN
                            )
                        else:
                            self_status.configure(
                                text=(
                                    "Visitor saved, but model training failed. "
                                    "You can run Train Model again later."
                                ),
                                text_color=RED
                            )

                        if on_registered and get_current_society() == society_id:
                            try:
                                on_registered(visitor_id)
                            except TypeError:
                                on_registered()

                        win.after(1800, win.destroy)

                    if win.winfo_exists():
                        win.after(0, finish_ui)

                self_status_after = lambda: self_status.configure(
                    text="Visitor saved. Training recognition model...",
                    text_color=GREEN
                )

                if win.winfo_exists():
                    win.after(0, self_status_after)

                train_model_background(training_complete)

            except Exception as error:
                _delete_incomplete_visitor(visitor_id)

                def show_failure(error=error):
                    self_status.configure(
                        text="Registration failed.",
                        text_color=RED
                    )
                    save_button.configure(
                        state="normal",
                        text="💾 Register Visitor"
                    )
                    cancel_button.configure(state="normal")

                    messagebox.showerror(
                        "Registration Failed",
                        str(error),
                        parent=win
                    )

                if win.winfo_exists():
                    win.after(0, show_failure)

        _start_registration_worker(registration_worker)

    save_button.configure(command=save)
    entries["name"].focus_set()

    return win



def _start_registration_worker(worker):
    """Explicitly carry the already-validated society into this worker only."""
    context = copy_context()
    thread = threading.Thread(target=lambda: context.run(worker), daemon=True)
    thread.start()
    return thread
