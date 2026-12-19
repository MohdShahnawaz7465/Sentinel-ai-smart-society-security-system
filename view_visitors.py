import customtkinter as ctk

from database.create_database import get_connection

# ---------------- LOAD VISITORS ----------------

def load_visitors():
    textbox.delete("1.0", "end")

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, name, phone, company, visitor_type
        FROM visitors
    """)

    visitors = cursor.fetchall()
    conn.close()

    textbox.insert(
        "end",
        f"{'ID':<5}{'Name':<20}{'Company':<20}{'Type':<15}\n"
    )

    textbox.insert(
        "end",
        "-" * 70 + "\n"
    )

    for visitor in visitors:
        textbox.insert(
            "end",
            f"{visitor[0]:<5}{visitor[1]:<20}{visitor[3]:<20}{visitor[4]:<15}\n"
        )

# ---------------- GUI ----------------

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

app = ctk.CTk()
app.title("View Visitors")
app.geometry("800x500")

title = ctk.CTkLabel(
    app,
    text="Registered Visitors",
    font=("Arial", 24, "bold")
)
title.pack(pady=20)

textbox = ctk.CTkTextbox(
    app,
    width=700,
    height=350
)
textbox.pack(pady=10)

refresh_btn = ctk.CTkButton(
    app,
    text="Refresh",
    command=load_visitors
)
refresh_btn.pack(pady=10)

load_visitors()
app.mainloop()
