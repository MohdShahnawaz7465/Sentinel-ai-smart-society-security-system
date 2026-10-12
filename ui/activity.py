import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES


class LiveActivity(ctk.CTkFrame):

    def __init__(self, parent):
        super().__init__(parent, fg_color=COLORS["app_bg"])

        title = ctk.CTkLabel(
            self,
            text="📢 Live Activity",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        )

        title.pack(anchor="w", padx=15, pady=10)

        self.scroll = ctk.CTkScrollableFrame(
            self,
            width=900,
            height=280,
            fg_color=COLORS["surface_alt"],
            corner_radius=SIZES["corner"],
            border_width=1,
            border_color=COLORS["border_soft"],
        )

        self.scroll.pack(
            fill="both",
            expand=True,
            padx=10,
            pady=10
        )

    def load_data(self, rows):

        # Remove old cards
        for widget in self.scroll.winfo_children():
            widget.destroy()

        if len(rows) == 0:

            lbl = ctk.CTkLabel(
                self.scroll,
                text="No Activity Yet",
                font=FONTS["body"],
                text_color=COLORS["text"],
            )

            lbl.pack(pady=40)

            return

        for person_name, person_type, status, activity_time in rows:

            color = COLORS["success"] if status == "IN" else COLORS["danger"]

            icon = "🟢" if status == "IN" else "🔴"

            card = ctk.CTkFrame(
                self.scroll,
                corner_radius=12,
                fg_color=COLORS["surface"],
            )

            card.pack(
                fill="x",
                padx=5,
                pady=5
            )

            left = ctk.CTkFrame(
                card,
                width=8,
                fg_color=color,
                corner_radius=SIZES["corner"],
            )

            left.pack(
                side="left",
                fill="y"
            )

            info = f"""
{icon}  {person_name}

👤 {person_type}

📌 {status}

🕒 {activity_time}
"""

            label = ctk.CTkLabel(
                card,
                text=info,
                justify="left",
                font=FONTS["body"],
                text_color=COLORS["text"],
            )

            label.pack(
                anchor="w",
                padx=15,
                pady=10
            )