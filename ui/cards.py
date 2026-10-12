import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES


class DashboardCards(ctk.CTkFrame):

    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")

        self.cards = []

        titles = [
            ("🏠 Residents", COLORS["primary"]),
            ("🚶 Visitors", COLORS["success"]),
            ("📋 Events", COLORS["resident"]),
            ("🟢 Recognized", COLORS["success"]),
            ("🚨 Unknown", COLORS["warning"]),
            ("🚫 Blacklisted", COLORS["danger"])
        ]

        for i, (title, color) in enumerate(titles):
            card = ctk.CTkFrame(
                self,
                width=180,
                height=110,
                corner_radius=15,
                fg_color=COLORS["surface"],
            )

            row = i // 3
            col = i % 3

            card.grid(row=row, column=col, padx=15, pady=15, sticky="nsew")
            card.grid_propagate(False)

            title_lbl = ctk.CTkLabel(
                card,
                text=title,
                font=FONTS["card_title"],
                text_color=COLORS["text"],
            )
            title_lbl.pack(pady=(12, 5))

            value_lbl = ctk.CTkLabel(
                card,
                text="0",
                font=FONTS["page_title"],
                text_color=color
            )
            value_lbl.pack()

            self.cards.append(value_lbl)

    def update_cards(
        self,
        residents,
        visitors,
        events,
        recognized,
        unknown,
        blacklisted
    ):
        values = [
            residents,
            visitors,
            events,
            recognized,
            unknown,
            blacklisted
        ]

        for lbl, value in zip(self.cards, values):
            lbl.configure(text=str(value))