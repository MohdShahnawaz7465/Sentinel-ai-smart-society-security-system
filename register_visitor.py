import customtkinter as ctk
from tkinter import messagebox

from database.create_database import get_connection

# ---------------- REGISTER VISITOR ----------------

def register_visitor():
    name = name_entry.get().strip()
    phone = phone_entry.get().strip()
    company = company_entry.get().strip()
    visitor_type = type_menu.get()

    if name == "":
        messagebox.showerror(
            "Error",
            "Visitor Name is required!"
        )
        return

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        INSERT INTO visitors
        (name, phone, company, visitor_type)
        VALUES (?, ?, ?, ?)
        """,
        (name, phone, company, visitor_type)
    )

    conn.commit()
    conn.close()

    messagebox.showinfo(
        "Success",
        "Visitor Registered Successfully!"
    )

    name_entry.delete(0, "end")
    phone_entry.delete(0, "end")
    company_entry.delete(0, "end")

# ---------------- GUI ----------------

ctk.set_appearance_mode("light")
ctk.set_default_color_theme("blue")

app = ctk.CTk()
app.title("Register Visitor")
app.geometry("500x550")

title = ctk.CTkLabel(
    app,
    text="Register Visitor",
    font=("Arial", 24, "bold")
)
title.pack(pady=20)

name_entry = ctk.CTkEntry(
    app,
    width=300,
    placeholder_text="Visitor Name"
)
name_entry.pack(pady=10)

phone_entry = ctk.CTkEntry(
    app,
    width=300,
    placeholder_text="Phone Number"
)
phone_entry.pack(pady=10)

company_entry = ctk.CTkEntry(
    app,
    width=300,
    placeholder_text="Company"
)
company_entry.pack(pady=10)

type_menu = ctk.CTkOptionMenu(
    app,
    values=[
        "Delivery",
        "Guest",
        "Technician",
        "Maid",
        "Driver"
    ]
)
type_menu.pack(pady=10)

register_btn = ctk.CTkButton(
    app,
    text="Register Visitor",
    command=register_visitor
)
register_btn.pack(pady=20)

app.mainloop()
