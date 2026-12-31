"""Professional Society Portal Selector and PIN Verification Screen."""

import sqlite3
import customtkinter as ctk

from database.society_db import find_societies, get_society
from database.society_access_db import unlock_portals
from ui.theme import COLORS, FONTS, button_style, get_brand_logo


class SocietySelector(ctk.CTkFrame):
    """Modern, centered login card for residential society authentication."""

    def __init__(
        self,
        parent,
        success_callback,
        setup_callback=None,
        exit_callback=None,
        database_path=None,
        create_callback=None,
        demo_callback=None,
    ):
        super().__init__(parent, fg_color=COLORS["app_bg"])

        if not callable(success_callback):
            raise ValueError("A portal success callback is required.")

        self.success_callback = success_callback
        self.database_path = database_path
        self.create_callback = create_callback
        self.demo_callback = demo_callback
        self.societies = {}

        # Scrollable outer wrapper so the card never clips on smaller screens
        scroll_host = ctk.CTkScrollableFrame(
            self,
            fg_color=COLORS["app_bg"],
            corner_radius=0,
        )
        scroll_host.pack(fill="both", expand=True)
        scroll_host.grid_columnconfigure(0, weight=1)

        # Centered container frame
        container = ctk.CTkFrame(scroll_host, fg_color="transparent")
        container.grid(row=0, column=0, padx=20, pady=12)

        # Sleek professional card with fixed modern width
        card = ctk.CTkFrame(
            container,
            fg_color=COLORS["surface"],
            corner_radius=20,
            border_width=1,
            border_color=COLORS["border"],
            width=500,
        )
        card.pack(padx=16, pady=8)

        # Brand header
        header_frame = ctk.CTkFrame(card, fg_color="transparent")
        header_frame.pack(fill="x", padx=32, pady=(20, 12))

        _sel_logo = get_brand_logo((54, 54))
        logo_label = ctk.CTkLabel(
            header_frame,
            text="" if _sel_logo else "",
            image=_sel_logo,
            font=("Segoe UI Emoji", 34),
        )
        logo_label.pack(pady=(0, 6))

        brand_label = ctk.CTkLabel(
            header_frame,
            text="SENTINEL AI",
            font=("Segoe UI", 22, "bold"),
            text_color=COLORS["text"],
        )
        brand_label.pack()

        badge_frame = ctk.CTkFrame(
            header_frame,
            fg_color=COLORS["surface_alt"],
            corner_radius=12,
            border_width=1,
            border_color=COLORS["border"],
        )
        badge_frame.pack(pady=(4, 12))

        badge_text = ctk.CTkLabel(
            badge_frame,
            text="  SMART RESIDENTIAL SECURITY SYSTEM  ",
            font=("Segoe UI", 10, "bold"),
            text_color=COLORS["primary_soft"],
        )
        badge_text.pack(padx=8, pady=3)

        title_label = ctk.CTkLabel(
            header_frame,
            text="Select Your Society",
            font=("Segoe UI", 18, "bold"),
            text_color=COLORS["text"],
        )
        title_label.pack()

        subtitle = ctk.CTkLabel(
            header_frame,
            text="Choose your registered society and enter the 6-digit\nSociety PIN to access operational portals.",
            font=("Segoe UI", 12),
            text_color=COLORS["text_secondary"],
            justify="center",
        )
        subtitle.pack(pady=(4, 0))

        # Form content
        form_frame = ctk.CTkFrame(card, fg_color="transparent")
        form_frame.pack(fill="x", padx=32, pady=(0, 24))

        # 1. Search Bar
        search_lbl = ctk.CTkLabel(
            form_frame,
            text="SEARCH RESIDENTIAL SOCIETY",
            font=("Segoe UI", 10, "bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        search_lbl.pack(fill="x", pady=(0, 4))

        search_row = ctk.CTkFrame(form_frame, fg_color="transparent")
        search_row.pack(fill="x", pady=(0, 10))

        self.search = ctk.CTkEntry(
            search_row,
            placeholder_text="Search by society name or ID...",
            height=42,
            font=("Segoe UI", 12),
            border_width=1,
            border_color=COLORS["border"],
            fg_color=COLORS["surface"],
            text_color=COLORS["text"],
            corner_radius=10,
        )
        self.search.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.search.bind("<Return>", lambda event: self._load())

        search_btn = ctk.CTkButton(
            search_row,
            text="Find",
            width=80,
            height=42,
            font=("Segoe UI", 12, "bold"),
            fg_color=COLORS["surface"],
            hover_color=COLORS["surface_alt"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            corner_radius=10,
            command=self._load,
        )
        search_btn.pack(side="right")

        # 2. Society Dropdown
        dropdown_lbl = ctk.CTkLabel(
            form_frame,
            text="ACTIVE SOCIETY",
            font=("Segoe UI", 10, "bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        dropdown_lbl.pack(fill="x", pady=(0, 4))

        self.selector = ctk.CTkOptionMenu(
            form_frame,
            values=["Loading societies..."],
            command=self._selected,
            height=44,
            font=("Segoe UI", 13),
            dropdown_font=("Segoe UI", 12),
            fg_color=COLORS["surface"],
            button_color=COLORS["surface_alt"],
            button_hover_color=COLORS["border"],
            text_color=COLORS["text"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_text_color=COLORS["text"],
            dropdown_hover_color=COLORS["surface_alt"],
            corner_radius=10,
        )
        self.selector.pack(fill="x", pady=(0, 14))

        # 3. Security PIN Input
        pin_lbl = ctk.CTkLabel(
            form_frame,
            text="SOCIETY SECURITY PIN (6 DIGITS)",
            font=("Segoe UI", 10, "bold"),
            text_color=COLORS["text_muted"],
            anchor="w",
        )
        pin_lbl.pack(fill="x", pady=(0, 4))

        self.pin = ctk.CTkEntry(
            form_frame,
            placeholder_text="••••••",
            show="•",
            height=46,
            font=("Segoe UI", 16, "bold"),
            justify="center",
            border_width=1,
            border_color=COLORS["border"],
            fg_color=COLORS["surface"],
            text_color=COLORS["text"],
            corner_radius=10,
        )
        self.pin.pack(fill="x", pady=(0, 8))
        self.pin.bind("<Return>", lambda event: self._unlock())

        # Status Label
        self.status = ctk.CTkLabel(
            form_frame,
            text="",
            wraplength=420,
            font=("Segoe UI", 12),
            text_color=COLORS["danger"],
            justify="center",
        )
        self.status.pack(pady=(0, 8))

        # 4. Primary Unlock Button
        self.continue_button = ctk.CTkButton(
            form_frame,
            text="Unlock Society Portals",
            command=self._unlock,
            height=44,
            font=("Segoe UI", 14, "bold"),
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color="#FFFFFF",
            corner_radius=10,
        )
        self.continue_button.pack(fill="x", pady=(0, 8))

        # 4b. Interactive Demo Mode (Explore all 3 portals without typing PIN/passwords)
        if callable(demo_callback):
            self.demo_btn = ctk.CTkButton(
                form_frame,
                text="Live Demo Mode (Explore All 3 Portals)",
                command=self._launch_demo,
                height=42,
                font=("Segoe UI", 13, "bold"),
                fg_color=COLORS["surface_alt"],
                hover_color=COLORS["border"],
                border_width=1,
                border_color=COLORS["primary_soft"],
                text_color=COLORS["primary_soft"],
                corner_radius=10,
            )
            self.demo_btn.pack(fill="x", pady=(0, 14))

        # 5. Clean Divider
        divider = ctk.CTkFrame(form_frame, fg_color="transparent")
        divider.pack(fill="x", pady=(0, 12))
        divider.columnconfigure(0, weight=1)
        divider.columnconfigure(1, weight=0)
        divider.columnconfigure(2, weight=1)

        ctk.CTkFrame(divider, height=1, fg_color=COLORS["border"]).grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(
            divider,
            text="  NEW SOCIETY SETUP  ",
            font=("Segoe UI", 10, "bold"),
            text_color=COLORS["text_muted"],
        ).grid(row=0, column=1)
        ctk.CTkFrame(divider, height=1, fg_color=COLORS["border"]).grid(row=0, column=2, sticky="ew")

        # 6. Secondary Action: Create Society + Manager in One Step
        if callable(create_callback):
            self.create_btn = ctk.CTkButton(
                form_frame,
                text="＋  Register New Society + First Manager",
                command=create_callback,
                height=42,
                font=("Segoe UI", 13, "bold"),
                fg_color=COLORS["surface"],
                hover_color=COLORS["surface_alt"],
                border_width=1,
                border_color=COLORS["border"],
                text_color=COLORS["text"],
                corner_radius=10,
            )
            self.create_btn.pack(fill="x", pady=(0, 10))

        # 7. Exit Button
        if callable(exit_callback):
            exit_btn = ctk.CTkButton(
                form_frame,
                text="Exit Application",
                command=exit_callback,
                height=32,
                font=("Segoe UI", 11),
                fg_color="transparent",
                hover_color=COLORS["surface_alt"],
                text_color=COLORS["text_muted"],
            )
            exit_btn.pack(pady=(0, 4))

        # Initial Load
        self._load()

    def _selected(self, label):
        self.pin.delete(0, "end")
        self.status.configure(text="", text_color=COLORS["text_secondary"])

    def _load(self):
        self.pin.delete(0, "end")
        try:
            rows = find_societies(self.search.get(), self.database_path)
            self.societies = {f"{row['name']} | {row['society_code']}": row["id"] for row in rows}
            labels = list(self.societies) or ["No matching active society"]
            self.selector.configure(values=labels)
            self.selector.set(labels[0])
            self.continue_button.configure(state="normal" if rows else "disabled")
            self.status.configure(text="" if rows else "No active society found. Click below to register.")
            self.status.configure(text_color=COLORS["text_muted"] if not rows else COLORS["text_secondary"])
        except (sqlite3.Error, OSError, ValueError) as error:
            self.societies = {}
            self.continue_button.configure(state="disabled")
            self.status.configure(text=str(error), text_color=COLORS["danger"])

    def _launch_demo(self):
        if not callable(self.demo_callback):
            return
        society_id = self.societies.get(self.selector.get())
        society = get_society(society_id, self.database_path) if society_id is not None else None
        self.demo_callback(society)

    def _unlock(self):
        society_id = self.societies.get(self.selector.get())
        pin = self.pin.get()
        self.pin.delete(0, "end")
        if society_id is None:
            return
        try:
            result = unlock_portals(society_id, pin, self.database_path)
            if result["status"] == "VERIFIED":
                society = get_society(society_id, self.database_path)
                self.success_callback(society)
                return

            messages = {
                "SETUP_REQUIRED": "Manager must configure the Society PIN first.",
                "INVALID": "Incorrect Society PIN. Please try again.",
                "LOCKED": "Security lockout: too many failed attempts. Please wait.",
                "UNAVAILABLE": "This society account is currently inactive.",
                "ISOLATION_REQUIRED": "Society requires initial security setup before opening portals.",
            }
            text = messages.get(result["status"], "Unable to unlock society.")
            if result.get("retry_after"):
                text += f" Retry after {result['retry_after']} seconds."
            self.status.configure(text=text, text_color=COLORS["danger"])
        except (sqlite3.Error, OSError, ValueError) as error:
            self.status.configure(text=str(error), text_color=COLORS["danger"])
        finally:
            pin = None


def show_society_selector(
    parent,
    success_callback,
    setup_callback=None,
    exit_callback=None,
    database_path=None,
    create_callback=None,
    demo_callback=None,
):
    frame = SocietySelector(
        parent,
        success_callback,
        setup_callback,
        exit_callback,
        database_path,
        create_callback,
        demo_callback,
    )
    frame.pack(fill="both", expand=True)
    return frame
