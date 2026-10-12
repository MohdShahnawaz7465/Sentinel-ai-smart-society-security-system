import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES

popup = None


def show_notification(title, message, color):

    global popup

    # Close previous popup
    if popup is not None:
        try:
            popup.destroy()
        except:
            pass

    popup = ctk.CTkToplevel(
                fg_color=COLORS["app_bg"],
            )

    popup.geometry("340x120+1450+50")
    popup.overrideredirect(True)
    popup.attributes("-topmost", True)

    frame = ctk.CTkFrame(
        popup,
        fg_color=color,
        corner_radius=15
    )
    frame.pack(fill="both", expand=True, padx=2, pady=2)

    title_label = ctk.CTkLabel(
        frame,
        text=title,
        font=FONTS["section_title"],
        text_color=COLORS["text"]
    )
    title_label.pack(pady=(15, 5))

    msg_label = ctk.CTkLabel(
        frame,
        text=message,
        font=FONTS["body"],
        text_color=COLORS["text"]
    )
    msg_label.pack()

    popup.after(3000, popup.destroy)