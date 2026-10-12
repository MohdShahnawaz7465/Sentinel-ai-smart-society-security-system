import customtkinter as ctk
from ui.theme import COLORS, FONTS


def create_page(parent, title):

    # ===========================
    # Clear Previous Page
    # ===========================

    for widget in parent.winfo_children():
        widget.destroy()

    # ===========================
    # Main Container
    # ===========================

    page = ctk.CTkFrame(
        parent,
        fg_color=COLORS["app_bg"],
        corner_radius=0
    )

    page.pack(fill="both", expand=True)

    # ===========================
    # Header
    # ===========================

    header = ctk.CTkFrame(
        page,
        height=70,
        fg_color=COLORS["surface"],
        corner_radius=0
    )

    header.pack(fill="x")

    ctk.CTkLabel(
        header,
        text=title,
        font=FONTS["page_title"],
        text_color=COLORS["text"]
    ).pack(side="left", padx=25, pady=15)

    status = ctk.CTkLabel(
        header,
        text="🟢 System Online",
        font=FONTS["button"],
        text_color=COLORS["success"]
    )

    status.pack(side="right", padx=25)

    # ===========================
    # Body
    # ===========================

    body = ctk.CTkFrame(
        page,
        fg_color=COLORS["app_bg"]
    )

    body.pack(fill="both", expand=True, padx=20, pady=20)

    return body
