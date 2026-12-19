import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
import os
from tkinter import messagebox

from database.create_database import get_connection


# ==========================================================
# LOAD PEOPLE
# ==========================================================

def load_people(choice):

    conn = get_connection()
    cursor = conn.cursor()

    if choice == "Resident":

        cursor.execute(
            """
            SELECT id, name, flat_number
            FROM residents
            WHERE status='Active'
            ORDER BY name
            """
        )

        data = cursor.fetchall()

        people = [
            f"{row[0]} | {row[1]} | Flat {row[2]}"
            for row in data
        ]

    elif choice == "Visitor":

        cursor.execute(
            """
            SELECT id, name
            FROM visitors
            ORDER BY name
            """
        )

        data = cursor.fetchall()

        people = [
            f"{row[0]} | {row[1]}"
            for row in data
        ]

    else:

        # ==============================================
        # FAMILY MEMBERS
        # ==============================================

        cursor.execute(
            """
            SELECT
                fm.id,
                fm.name,
                fm.relation,
                fm.resident_id,
                r.name
            FROM family_members fm
            LEFT JOIN residents r
                ON fm.resident_id = r.id
            WHERE fm.status='Active'
            ORDER BY fm.name
            """
        )

        data = cursor.fetchall()

        people = [
            f"{row[0]} | {row[1]} | {row[2]} | Resident: {row[4]}"
            for row in data
        ]

    conn.close()

    person_menu.configure(values=people)

    if people:

        person_menu.set(people[0])

    else:

        person_menu.set("")


# ==========================================================
# REGISTER FACE
# ==========================================================

def register_face():

    person_type = type_menu.get()
    selected = person_menu.get()

    if selected == "":

        messagebox.showerror(
            "Error",
            "Please select a person."
        )

        return

    # ======================================================
    # PARSE SELECTED PERSON
    # ======================================================

    parts = selected.split("|")

    try:

        person_id = int(parts[0].strip())

    except ValueError:

        messagebox.showerror(
            "Error",
            "Invalid person selection."
        )

        return

    person_name = parts[1].strip()

    # ======================================================
    # CHECK DATASET PATH
    # ======================================================

    dataset_path = os.path.join(
        "dataset",
        person_name
    )

    # ======================================================
    # CAPTURE FACE
    # ======================================================

    print(
        "Selected Person:",
        person_name
    )

    print(
        "Person Type:",
        person_type
    )

    print(
        "Person ID:",
        person_id
    )

    result = os.system(
        f'python capture_faces.py "{person_name}"'
    )

    print(
        "Capture Result:",
        result
    )

    # ======================================================
    # SAVE FACE REGISTRY
    # ======================================================

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT id
        FROM face_registry
        WHERE person_type=?
        AND person_id=?
        """,
        (
            person_type,
            person_id
        )
    )

    existing = cursor.fetchone()

    if existing:

        cursor.execute(
            """
            UPDATE face_registry
            SET
                person_name=?,
                dataset_path=?
            WHERE person_type=?
            AND person_id=?
            """,
            (
                person_name,
                dataset_path,
                person_type,
                person_id
            )
        )

    else:

        cursor.execute(
            """
            INSERT INTO face_registry
            (
                person_name,
                person_type,
                person_id,
                dataset_path
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                person_name,
                person_type,
                person_id,
                dataset_path
            )
        )

    conn.commit()
    conn.close()

    messagebox.showinfo(
        "Success",
        f"Face registration completed for {person_name}."
    )


# ==========================================================
# GUI
# ==========================================================

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")


app = ctk.CTk(fg_color=COLORS["app_bg"])

app.title(
    "Register Face"
)

app.geometry(
    "550x450"
)

app.resizable(
    False,
    False
)


# ==========================================================
# TITLE
# ==========================================================

title = ctk.CTkLabel(
    app,
    text="📷 Register Face",
    font=FONTS["page_title"],
    text_color=COLORS["text"],
)

title.pack(
    pady=(25, 5)
)


subtitle = ctk.CTkLabel(
    app,
    text="Register Resident, Visitor or Family Member",
    font=FONTS["body"],
    text_color=COLORS["text"],
)

subtitle.pack(
    pady=(0, 20)
)


# ==========================================================
# PERSON TYPE
# ==========================================================

type_label = ctk.CTkLabel(
    app,
    text="Person Type",
    font=FONTS["body_bold"],
    text_color=COLORS["text"],
)

type_label.pack(
    pady=(5, 5)
)


type_menu = ctk.CTkOptionMenu(
    app,
    values=[
        "Resident",
        "Visitor",
        "Family Member"
    ],
    command=load_people,
    fg_color=COLORS["primary"],
    button_color=COLORS["primary_hover"],
    button_hover_color=COLORS["primary"],
    font=FONTS["body"],
    height=SIZES["button_height"],
    dropdown_fg_color=COLORS["surface"],
    dropdown_hover_color=COLORS["card_hover"],
    dropdown_text_color=COLORS["text"],
    dropdown_font=FONTS["body"],
)

type_menu.pack(
    pady=5
)


# ==========================================================
# PERSON
# ==========================================================

person_label = ctk.CTkLabel(
    app,
    text="Select Person",
    font=FONTS["body_bold"],
    text_color=COLORS["text"],
)

person_label.pack(
    pady=(15, 5)
)


person_menu = ctk.CTkOptionMenu(
    app,
    values=[""],
    fg_color=COLORS["primary"],
    button_color=COLORS["primary_hover"],
    button_hover_color=COLORS["primary"],
    font=FONTS["body"],
    height=SIZES["button_height"],
    dropdown_fg_color=COLORS["surface"],
    dropdown_hover_color=COLORS["card_hover"],
    dropdown_text_color=COLORS["text"],
    dropdown_font=FONTS["body"],
)

person_menu.pack(
    pady=5
)


# ==========================================================
# CAPTURE BUTTON
# ==========================================================

register_btn = ctk.CTkButton(
    app,
    text="📷 Capture Face",
    width=250,
    height=50,
    font=FONTS["button"],
    command=register_face,
    fg_color=COLORS["primary"],
    hover_color=COLORS["primary_hover"],
    text_color=COLORS["text"],
    corner_radius=10,
)

register_btn.pack(
    pady=25
)


# ==========================================================
# INITIAL LOAD
# ==========================================================

type_menu.set(
    "Resident"
)

load_people(
    "Resident"
)


# ==========================================================
# START
# ==========================================================

app.mainloop()
