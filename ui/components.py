import customtkinter as ctk
from ui.theme import *

# ==========================================
# Dashboard Card
# ==========================================

def create_dashboard_card(parent, title, value, color):

    card = ctk.CTkFrame(
        parent,
        fg_color=CARD_COLOR,
        corner_radius=CARD_RADIUS,
        width=190,
        height=140
    )

    card.pack_propagate(False)

    ctk.CTkLabel(
        card,
        text=title,
        font=CARD_TITLE_FONT,
        text_color=TEXT_COLOR
    ).pack(pady=(18,5))

    ctk.CTkLabel(
        card,
        text=str(value),
        font=CARD_NUMBER_FONT,
        text_color=color
    ).pack()

    return card


# ==========================================
# Sidebar Button
# ==========================================

def create_sidebar_button(parent, text, command):

    button = ctk.CTkButton(
        parent,
        text=text,
        command=command,
        fg_color=PRIMARY_COLOR,
        hover_color=PRIMARY_HOVER,
        corner_radius=BUTTON_RADIUS,
        height=BUTTON_HEIGHT,
        font=BUTTON_FONT
    )

    return button