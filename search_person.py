import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES

from database.create_database import get_connection

ctk.set_appearance_mode("light")

app = ctk.CTk(fg_color=COLORS["app_bg"])
app.title("Search Person")
app.geometry("700x500")


def search():

    name = search_entry.get().strip()

    conn = get_connection()
    cursor = conn.cursor()

    # Search Residents
    cursor.execute(
        """
        SELECT name, flat_number, phone
        FROM residents
        WHERE LOWER(name)=LOWER(?)
        """,
        (name,)
    )

    resident = cursor.fetchone()

    if resident:

        result_label.configure(
            text=f"""
Resident Found

Name: {resident[0]}
Flat: {resident[1]}
Phone: {resident[2]}
"""
        )

        conn.close()
        return

    # Search Visitors
    cursor.execute(
        """
        SELECT name, phone, company, purpose
        FROM visitors
        WHERE LOWER(name)=LOWER(?)
        """,
        (name,)
    )

    visitor = cursor.fetchone()

    if visitor:

        result_label.configure(
            text=f"""
Visitor Found

Name: {visitor[0]}
Phone: {visitor[1]}
Company: {visitor[2]}
Purpose: {visitor[3]}
"""
        )

    else:

        result_label.configure(
            text="Person Not Found"
        )

    conn.close()


title = ctk.CTkLabel(
    app,
    text="Search Person",
    font=FONTS["page_title"],
    text_color=COLORS["text"],
)

title.pack(pady=20)

search_entry = ctk.CTkEntry(
    app,
    width=300,
    placeholder_text="Enter Name",
    fg_color=COLORS["surface_alt"],
    text_color=COLORS["text"],
    border_color=COLORS["border"],
    font=FONTS["body"],
    height=SIZES["button_height"],
    placeholder_text_color=COLORS["text_muted"],
)

search_entry.pack(pady=10)

search_btn = ctk.CTkButton(
    app,
    text="Search",
    command=search,
    fg_color=COLORS["primary"],
    hover_color=COLORS["primary_hover"],
    text_color=COLORS["text"],
    font=FONTS["button"],
    corner_radius=10,
    height=SIZES["button_height"],
)

search_btn.pack(pady=10)

result_label = ctk.CTkLabel(
    app,
    text="",
    font=FONTS["body"],
    text_color=COLORS["text"],
)

result_label.pack(pady=20)

app.mainloop()
