import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES

from database.create_database import get_connection


def get_resident_flats():

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT DISTINCT flat_number
        FROM residents
        WHERE flat_number IS NOT NULL
        AND TRIM(flat_number) != ''
        ORDER BY flat_number
    """)

    flats = [
        str(row[0])
        for row in cursor.fetchall()
    ]

    conn.close()

    return flats


def show_returning_visitor_popup(
    visitor_name,
    phone,
    company,
    visitor_type
):

    selected_flat = {
        "value": None
    }

    window = ctk.CTkToplevel(
                 fg_color=COLORS["app_bg"],
             )

    window.title(
        "Returning Visitor"
    )

    window.geometry(
        "430x500"
    )

    window.resizable(
        False,
        False
    )

    # Keep popup in front
    window.attributes(
        "-topmost",
        True
    )

    # ---------------- TITLE ----------------

    title_label = ctk.CTkLabel(
        window,
        text="Returning Visitor",
        font=ctk.CTkFont(
            size=24,
            weight="bold"
        ),
        text_color=COLORS["text"],
    )

    title_label.pack(
        pady=(25, 20)
    )

    # ---------------- DETAILS ----------------

    details_frame = ctk.CTkFrame(
        window,
        fg_color=COLORS["surface"],
        corner_radius=SIZES["corner"],
    )

    details_frame.pack(
        padx=30,
        fill="x"
    )

    details = [
        ("Name", visitor_name),
        ("Phone", phone or "N/A"),
        ("Company", company or "N/A"),
        ("Type", visitor_type or "N/A")
    ]

    for label, value in details:

        row = ctk.CTkFrame(
            details_frame,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        row.pack(
            fill="x",
            padx=15,
            pady=7
        )

        ctk.CTkLabel(
            row,
            text=f"{label}:",
            width=100,
            anchor="w",
            font=ctk.CTkFont(
                weight="bold"
            ),
            text_color=COLORS["text"],
        ).pack(
            side="left"
        )

        ctk.CTkLabel(
            row,
            text=str(value),
            anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            side="left"
        )

    # ---------------- FLAT ----------------

    flat_label = ctk.CTkLabel(
        window,
        text="Select Flat",
        font=ctk.CTkFont(
            size=16,
            weight="bold"
        ),
        text_color=COLORS["text"],
    )

    flat_label.pack(
        pady=(25, 8)
    )

    flats = get_resident_flats()

    if flats:

        flat_menu = ctk.CTkOptionMenu(
            window,
            values=flats,
            width=220,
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

        flat_menu.set(
            flats[0]
        )

    else:

        flat_menu = ctk.CTkOptionMenu(
            window,
            values=["No Flats Available"],
            width=220,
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

        flat_menu.set(
            "No Flats Available"
        )

        flat_menu.configure(
            state="disabled"
        )

    flat_menu.pack(
        pady=5
    )

    # ---------------- BUTTON ACTIONS ----------------

    def submit():

        if not flats:
            return

        selected_flat["value"] = (
            flat_menu.get()
        )

        window.destroy()

    def cancel():

        selected_flat["value"] = None

        window.destroy()

    submit_button = ctk.CTkButton(
        window,
        text="Send Approval Request",
        width=220,
        height=SIZES["button_height"],
        command=submit,
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    )

    submit_button.pack(
        pady=(30, 10)
    )

    cancel_button = ctk.CTkButton(
        window,
        text="Cancel",
        width=220,
        height=SIZES["button_height"],
        fg_color=COLORS["text_muted"],
        command=cancel,
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    )

    cancel_button.pack(
        pady=5
    )

    # Closing X = Cancel
    window.protocol(
        "WM_DELETE_WINDOW",
        cancel
    )

    # Wait until security chooses/cancels
    window.grab_set()
    window.wait_window()

    return selected_flat["value"]
