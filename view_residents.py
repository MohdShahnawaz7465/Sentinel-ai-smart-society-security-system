import customtkinter as ctk

from database.create_database import get_connection

# ---------------- DATABASE ----------------

def load_residents():
    textbox.delete("1.0", "end")

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, name, flat_number, phone, email
        FROM residents
    """)

    residents = cursor.fetchall()
    conn.close()

    textbox.insert(
        "end",
        f"{'ID':<5}{'Name':<20}{'Flat':<10}\n"
    )

    textbox.insert(
        "end",
        "-" * 40 + "\n"
    )

    for resident in residents:
        textbox.insert(
            "end",
            f"{resident[0]:<5}{resident[1]:<20}{resident[2]:<10}\n"
        )

# ---------------- GUI ----------------

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

app = ctk.CTk()
app.title("View Residents")
app.geometry("700x500")

title = ctk.CTkLabel(
    app,
    text="Registered Residents",
    font=("Arial", 24, "bold")
)
title.pack(pady=20)

textbox = ctk.CTkTextbox(
    app,
    width=600,
    height=300
)
textbox.pack(pady=10)

refresh_btn = ctk.CTkButton(
    app,
    text="Refresh",
    command=load_residents
)
refresh_btn.pack(pady=10)

load_residents()
app.mainloop()
