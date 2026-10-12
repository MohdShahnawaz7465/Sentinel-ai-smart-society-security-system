import os

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from PIL import Image
from tkinter import messagebox

from database.create_database import get_connection
from pages.resident_profile import (
    add_family_member_from_profile,
    delete_family_member_from_profile,
    edit_family_member_from_profile,
    enroll_family_member_face_from_profile,
)


# ==========================================================
# PROJECT PATH
# ==========================================================

BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)


# ==========================================================
# RETURN TO RESIDENT PORTAL
# ==========================================================

def go_back_to_resident_portal(
    main_frame,
    resident
):
    from pages.resident_portal import show_resident_portal

    show_resident_portal(
        main_frame,
        resident
    )


# ==========================================================
# VERIFY RESIDENT OWNER
# ==========================================================

def get_verified_resident(resident_id):
    """Load the authoritative active resident record by ID."""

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
                block,
                vehicle_number,
                emergency_contact,
                status
            FROM residents
            WHERE id = ?
              AND LOWER(status) = 'active'
            LIMIT 1
            """,
            (resident_id,)
        )

        return cursor.fetchone()

    finally:
        conn.close()


# ==========================================================
# LOAD OWNER'S FAMILY MEMBERS
# ==========================================================

def get_owned_family_members(resident_id):
    """Return only family members owned by this resident."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(
            """
            SELECT
                id,
                name,
                relation,
                phone,
                age,
                gender,
                photo,
                face_folder,
                status
            FROM family_members
            WHERE resident_id = ?
            ORDER BY id
            """,
            (resident_id,)
        )

        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# RESOLVE FAMILY PHOTO PATH
# ==========================================================

def resolve_photo_path(photo_path):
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
# MY FAMILY MEMBERS PAGE
# ==========================================================

def show_resident_family_members(
    main_frame,
    resident_id,
    flat_number,
    resident
):
    """
    Show family members belonging to the logged-in resident.

    flat_number and resident are accepted for compatibility with
    existing portal callbacks, but authoritative values are always
    reloaded using resident_id.
    """

    try:
        resident_id = int(resident_id)
    except (TypeError, ValueError):
        messagebox.showerror(
            "Resident Session Error",
            "The resident session is invalid. Please log in again."
        )

        from pages.resident_login import show_resident_login
        show_resident_login(main_frame)
        return

    verified_resident = get_verified_resident(
        resident_id
    )

    if verified_resident is None:
        messagebox.showerror(
            "Access Denied",
            "The resident account is missing or inactive."
        )

        from pages.resident_login import show_resident_login
        show_resident_login(main_frame)
        return

    # Ignore values supplied by another page and use database values.
    resident = verified_resident
    resident_id = verified_resident[0]
    resident_name = verified_resident[1]
    flat_number = verified_resident[2]

    members = get_owned_family_members(
        resident_id
    )

    # ------------------------------------------------------
    # REFRESH THIS PAGE AFTER AN OWNER ACTION
    # ------------------------------------------------------

    def refresh_family_page():
        if main_frame.winfo_exists():
            show_resident_family_members(
                main_frame,
                resident_id,
                flat_number,
                resident
            )

    def add_member():
        add_family_member_from_profile(
            main_frame,
            resident_id,
            resident
        )
        refresh_family_page()

    def edit_member(member_id):
        edit_family_member_from_profile(
            main_frame,
            resident_id,
            resident,
            member_id
        )
        refresh_family_page()

    def delete_member(member_id):
        delete_family_member_from_profile(
            main_frame,
            resident_id,
            resident,
            member_id
        )
        refresh_family_page()

    def enroll_member_face(member_id):
        enroll_family_member_face_from_profile(
            main_frame,
            resident_id,
            resident,
            member_id
        )
        refresh_family_page()

    # ------------------------------------------------------
    # CLEAR CURRENT PAGE
    # ------------------------------------------------------

    for widget in main_frame.winfo_children():
        widget.destroy()

    # ------------------------------------------------------
    # TITLE
    # ------------------------------------------------------

    title = ctk.CTkLabel(
        main_frame,
        text="👨‍👩‍👧 My Family Members",
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    )

    title.pack(pady=(25, 5))

    subtitle = ctk.CTkLabel(
        main_frame,
        text=(
            f"{resident_name} • Registered family members "
            f"• Flat {flat_number}"
        ),
        font=FONTS["body"],
        text_color=COLORS["text_secondary"],
    )

    subtitle.pack(pady=(0, 10))

    # ------------------------------------------------------
    # PAGE ACTIONS
    # ------------------------------------------------------

    page_actions = ctk.CTkFrame(
        main_frame,
        fg_color="transparent",
        corner_radius=SIZES["corner"],
    )

    page_actions.pack(pady=(0, 15))

    back_btn = ctk.CTkButton(
        page_actions,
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

    back_btn.pack(
        side="left",
        padx=6
    )

    add_btn = ctk.CTkButton(
        page_actions,
        text="➕ Add Family Member",
        width=210,
        height=SIZES["button_height"],
        fg_color=COLORS["success"],
        hover_color=COLORS["success"],
        command=add_member,
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    )

    add_btn.pack(
        side="left",
        padx=6
    )

    # ------------------------------------------------------
    # SCROLLABLE CONTAINER
    # ------------------------------------------------------

    container = ctk.CTkScrollableFrame(
        main_frame,
        fg_color=COLORS["surface_alt"],
        corner_radius=SIZES["corner"],
        border_width=1,
        border_color=COLORS["border_soft"],
    )

    container.pack(
        fill="both",
        expand=True,
        padx=30,
        pady=10
    )

    # ------------------------------------------------------
    # NO FAMILY MEMBERS
    # ------------------------------------------------------

    if not members:
        ctk.CTkLabel(
            container,
            text=(
                f"No family members are registered for "
                f"Flat {flat_number}.\n\n"
                "Use Add Family Member to create the first record."
            ),
            justify="center",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(pady=50)

        return

    # ------------------------------------------------------
    # DISPLAY FAMILY MEMBERS
    # ------------------------------------------------------

    for member in members:
        (
            member_id,
            name,
            relation,
            phone,
            age,
            gender,
            photo,
            face_folder,
            status
        ) = member

        card = ctk.CTkFrame(
            container,
            corner_radius=12,
            fg_color=COLORS["surface"],
        )

        card.pack(
            fill="x",
            padx=10,
            pady=8
        )

        # --------------------------------------------------
        # FAMILY MEMBER PHOTO
        # --------------------------------------------------

        photo_frame = ctk.CTkFrame(
            card,
            fg_color="transparent",
            width=140,
            corner_radius=SIZES["corner"],
        )

        photo_frame.pack(
            side="left",
            padx=18,
            pady=15
        )

        resolved_photo = resolve_photo_path(photo)

        if resolved_photo:
            try:
                source_image = Image.open(
                    resolved_photo
                )

                member_image = ctk.CTkImage(
                    light_image=source_image,
                    dark_image=source_image,
                    size=(110, 110)
                )

                photo_label = ctk.CTkLabel(
                    photo_frame,
                    text="",
                    image=member_image,
                    font=FONTS["body"],
                    text_color=COLORS["text"],
                )

                photo_label.image = member_image
                photo_label.pack()

            except Exception as error:
                print("Family photo error:", error)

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

        # --------------------------------------------------
        # FAMILY MEMBER DETAILS
        # --------------------------------------------------

        info_frame = ctk.CTkFrame(
            card,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        info_frame.pack(
            side="left",
            fill="both",
            expand=True,
            padx=5,
            pady=15
        )

        ctk.CTkLabel(
            info_frame,
            text=f"👤 {name}",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            pady=(0, 6)
        )

        details = (
            f"Relation: {relation or '-'}\n"
            f"Phone: {phone or '-'}\n"
            f"Age: {age if age is not None else '-'}\n"
            f"Gender: {gender or '-'}\n"
            f"Status: {status or '-'}"
        )

        ctk.CTkLabel(
            info_frame,
            text=details,
            justify="left",
            anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            fill="x",
            anchor="w"
        )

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
            font=FONTS["body_bold"]
        ).pack(
            anchor="w",
            pady=(7, 0)
        )

        # --------------------------------------------------
        # OWNER-ONLY ACTION BUTTONS
        # --------------------------------------------------

        actions_frame = ctk.CTkFrame(
            card,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        actions_frame.pack(
            side="right",
            padx=18,
            pady=15
        )

        ctk.CTkButton(
            actions_frame,
            text="✏️ Edit",
            width=155,
            height=SIZES["button_height"],
            command=lambda selected_id=member_id: (
                edit_member(selected_id)
            ),
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(pady=4)

        ctk.CTkButton(
            actions_frame,
            text=(
                "🔄 Re-enroll Face"
                if face_folder
                else "📸 Enroll Face"
            ),
            width=155,
            height=SIZES["button_height"],
            fg_color=COLORS["resident"],
            hover_color=COLORS["resident_hover"],
            command=lambda selected_id=member_id: (
                enroll_member_face(selected_id)
            ),
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(pady=4)

        ctk.CTkButton(
            actions_frame,
            text="🗑️ Delete",
            width=155,
            height=SIZES["button_height"],
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            command=lambda selected_id=member_id: (
                delete_member(selected_id)
            ),
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(pady=4)
