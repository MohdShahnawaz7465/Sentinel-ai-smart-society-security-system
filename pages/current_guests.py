import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES

from database.create_database import get_connection


# =========================================================
# BACK TO RESIDENT PORTAL
# =========================================================
def go_back_to_resident_portal(main_frame, resident):
    # Local import avoids circular import
    from pages.resident_portal import show_resident_portal

    show_resident_portal(
        main_frame,
        resident
    )


# =========================================================
# CURRENT GUESTS
# =========================================================
def show_current_guests(
    main_frame,
    flat_number,
    resident
):

    # Clear current page
    for widget in main_frame.winfo_children():
        widget.destroy()

    title = ctk.CTkLabel(
        main_frame,
        text="👤 Current Guests",
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    )
    title.pack(pady=(30, 5))

    subtitle = ctk.CTkLabel(
        main_frame,
        text=f"Guests currently inside • Flat {flat_number}",
        font=FONTS["body"],
        text_color=COLORS["text_secondary"],
    )
    subtitle.pack(pady=(0, 10))

    # -------------------------------------------------
    # BACK BUTTON
    # -------------------------------------------------
    back_btn = ctk.CTkButton(
        main_frame,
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
    back_btn.pack(pady=(0, 15))

    # -------------------------------------------------
    # GUEST CONTAINER
    # -------------------------------------------------
    container = ctk.CTkScrollableFrame(
        main_frame,
        width=750,
        height=450,
        fg_color=COLORS["surface_alt"],
        corner_radius=SIZES["corner"],
        border_width=1,
        border_color=COLORS["border_soft"],
    )

    container.pack(
        pady=10,
        padx=20,
        fill="both",
        expand=True
    )

    # -------------------------------------------------
    # LOAD CURRENT GUESTS
    # -------------------------------------------------
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT
            v.name,
            v.phone,
            v.email,
            v.company,
            l.entry_time
        FROM visit_logs l

        JOIN visitors v
            ON l.visitor_id = v.id

        WHERE l.flat_number = ?
          AND l.status = 'IN'
          AND l.exit_time IS NULL
          AND v.visitor_type = 'Guest'

        ORDER BY l.entry_time DESC
        """,
        (flat_number,)
    )

    guests = cursor.fetchall()

    conn.close()

    # -------------------------------------------------
    # NO CURRENT GUESTS
    # -------------------------------------------------
    if not guests:

        ctk.CTkLabel(
            container,
            text="No guests are currently inside.",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(pady=40)

        return

    # -------------------------------------------------
    # DISPLAY CURRENT GUESTS
    # -------------------------------------------------
    for guest in guests:

        name, phone, email, purpose, entry_time = guest

        card = ctk.CTkFrame(
            container,
            fg_color=COLORS["surface"],
            corner_radius=SIZES["corner"],
        )

        card.pack(
            fill="x",
            padx=10,
            pady=8
        )

        ctk.CTkLabel(
            card,
            text=f"👤 {name}",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=15,
            pady=(12, 3)
        )

        details = (
            f"Phone: {phone or '-'}\n"
            f"Email: {email or '-'}\n"
            f"Purpose: {purpose or '-'}\n"
            f"Entry Time: {entry_time or '-'}\n"
            f"Status: INSIDE"
        )

        ctk.CTkLabel(
            card,
            text=details,
            justify="left",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w",
            padx=15,
            pady=(0, 12)
        )
