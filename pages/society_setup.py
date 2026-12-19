"""Sentinel society profile/PIN setup. Run: python -m pages.society_setup.

A standalone configuration screen during the multi-society rollout. It does
not unlock existing portals or start recognition. Importing it opens no window.
"""
import sqlite3
from tkinter import messagebox
import customtkinter as ctk
from database.society_db import find_societies, get_society
from database.society_configuration_db import configure_society
from ui.theme import COLORS, FONTS, button_style, initialize_theme, configure_root


class SocietySetup(ctk.CTkFrame):
    """Clean, centered card modal for configuring society details and PINs."""

    def __init__(self, parent, back_callback=None, database_path=None):
        super().__init__(parent, fg_color=COLORS['app_bg'])
        self.database_path = database_path
        self.back_callback = back_callback
        self.society_id = None
        self.societies = {}
        self.entries = {}

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Centered container frame
        container = ctk.CTkFrame(self, fg_color="transparent")
        container.grid(row=0, column=0, padx=20, pady=16)

        # Sleek, bounded card
        card = ctk.CTkFrame(
            container,
            fg_color=COLORS["surface"],
            corner_radius=20,
            border_width=1,
            border_color=COLORS["border"],
            width=620,
        )
        card.pack()

        # Card Header with Back button and badge
        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=28, pady=(20, 8))

        if callable(back_callback):
            ctk.CTkButton(
                header,
                text="← Back to Society Selection",
                command=back_callback,
                height=32,
                font=("Segoe UI", 11, "bold"),
                fg_color=COLORS["surface_alt"],
                hover_color=COLORS["card_hover"],
                border_width=1,
                border_color=COLORS["border"],
                text_color=COLORS["text"],
                corner_radius=8,
            ).pack(side="left")

        badge = ctk.CTkFrame(
            header,
            fg_color=COLORS["surface_alt"],
            corner_radius=10,
            border_width=1,
            border_color=COLORS["border"],
        )
        badge.pack(side="right")
        ctk.CTkLabel(
            badge,
            text=" MANAGER CONFIG ",
            font=("Segoe UI", 9, "bold"),
            text_color=COLORS["primary_soft"],
        ).pack(padx=8, pady=2)

        # Title & Subtitle inside card
        ctk.CTkLabel(
            card,
            text="Society Details & Access PINs",
            font=("Segoe UI", 19, "bold"),
            text_color=COLORS["text"],
        ).pack(padx=28, pady=(4, 2))

        ctk.CTkLabel(
            card,
            text="Verify Manager credentials to update society profile and operational PINs",
            font=("Segoe UI", 11),
            text_color=COLORS["text_secondary"],
        ).pack(padx=28, pady=(0, 10))

        # Compact Scrollable form container
        body = ctk.CTkScrollableFrame(
            card,
            fg_color="transparent",
            width=540,
            height=490,
        )
        body.pack(padx=24, pady=(0, 20))
        body.grid_columnconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)

        # Society Selector
        ctk.CTkLabel(
            body,
            text="SELECT RESIDENTIAL SOCIETY",
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["primary_soft"],
            anchor="w",
        ).grid(row=0, column=0, columnspan=2, sticky="w", padx=10, pady=(4, 4))

        self.selector = ctk.CTkOptionMenu(
            body,
            values=["Loading…"],
            command=self._select,
            height=36,
            font=("Segoe UI", 12),
            fg_color=COLORS["surface_alt"],
            button_color=COLORS["border"],
            button_hover_color=COLORS["card_hover"],
        )
        self.selector.grid(row=1, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 10))

        # Society profile fields
        ctk.CTkLabel(
            body,
            text="Society Name *",
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=2, column=0, columnspan=2, sticky="w", padx=10, pady=(2, 1))

        self.entries["name"] = ctk.CTkEntry(
            body, height=36, font=("Segoe UI", 12),
            fg_color=COLORS["surface_alt"], border_color=COLORS["border"],
        )
        self.entries["name"].grid(row=3, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 6))

        ctk.CTkLabel(
            body,
            text="Postal Address",
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=4, column=0, columnspan=2, sticky="w", padx=10, pady=(2, 1))

        self.entries["address"] = ctk.CTkEntry(
            body, height=36, font=("Segoe UI", 12),
            fg_color=COLORS["surface_alt"], border_color=COLORS["border"],
        )
        self.entries["address"].grid(row=5, column=0, columnspan=2, sticky="ew", padx=10, pady=(0, 10))

        # Manager Credentials for authorization
        ctk.CTkLabel(
            body,
            text="MANAGER AUTHORIZATION",
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["primary_soft"],
            anchor="w",
        ).grid(row=6, column=0, columnspan=2, sticky="w", padx=10, pady=(8, 4))

        # Login and password side by side
        ctk.CTkLabel(
            body,
            text="Manager Username/Email *",
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=7, column=0, sticky="w", padx=(10, 6), pady=(2, 1))

        ctk.CTkLabel(
            body,
            text="Manager Password *",
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=7, column=1, sticky="w", padx=(6, 10), pady=(2, 1))

        self.entries["login"] = ctk.CTkEntry(
            body, height=36, font=("Segoe UI", 12),
            placeholder_text="e.g. rahul_admin",
            fg_color=COLORS["surface_alt"], border_color=COLORS["border"],
        )
        self.entries["login"].grid(row=8, column=0, sticky="ew", padx=(10, 6), pady=(0, 10))

        self.entries["password"] = ctk.CTkEntry(
            body, height=36, font=("Segoe UI", 12), show="•",
            placeholder_text="••••••••",
            fg_color=COLORS["surface_alt"], border_color=COLORS["border"],
        )
        self.entries["password"].grid(row=8, column=1, sticky="ew", padx=(6, 10), pady=(0, 10))

        # Security Access PINs
        ctk.CTkLabel(
            body,
            text="SECURITY ACCESS PINS",
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["primary_soft"],
            anchor="w",
        ).grid(row=9, column=0, columnspan=2, sticky="w", padx=10, pady=(8, 4))

        # Society PIN row
        ctk.CTkLabel(
            body,
            text="Society PIN * (6 digits)",
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=10, column=0, sticky="w", padx=(10, 6), pady=(2, 1))

        ctk.CTkLabel(
            body,
            text="Confirm Society PIN *",
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=10, column=1, sticky="w", padx=(6, 10), pady=(2, 1))

        self.entries["society_pin"] = ctk.CTkEntry(
            body, height=36, font=("Segoe UI", 12), show="•",
            placeholder_text="••••••",
            fg_color=COLORS["surface_alt"], border_color=COLORS["border"],
        )
        self.entries["society_pin"].grid(row=11, column=0, sticky="ew", padx=(10, 6), pady=(0, 6))

        self.entries["society_confirm"] = ctk.CTkEntry(
            body, height=36, font=("Segoe UI", 12), show="•",
            placeholder_text="••••••",
            fg_color=COLORS["surface_alt"], border_color=COLORS["border"],
        )
        self.entries["society_confirm"].grid(row=11, column=1, sticky="ew", padx=(6, 10), pady=(0, 6))

        # Gate Camera PIN row
        ctk.CTkLabel(
            body,
            text="Gate Camera PIN * (Diff 6 digits)",
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=12, column=0, sticky="w", padx=(10, 6), pady=(2, 1))

        ctk.CTkLabel(
            body,
            text="Confirm Gate PIN *",
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).grid(row=12, column=1, sticky="w", padx=(6, 10), pady=(2, 1))

        self.entries["camera_pin"] = ctk.CTkEntry(
            body, height=36, font=("Segoe UI", 12), show="•",
            placeholder_text="••••••",
            fg_color=COLORS["surface_alt"], border_color=COLORS["border"],
        )
        self.entries["camera_pin"].grid(row=13, column=0, sticky="ew", padx=(10, 6), pady=(0, 10))

        self.entries["camera_confirm"] = ctk.CTkEntry(
            body, height=36, font=("Segoe UI", 12), show="•",
            placeholder_text="••••••",
            fg_color=COLORS["surface_alt"], border_color=COLORS["border"],
        )
        self.entries["camera_confirm"].grid(row=13, column=1, sticky="ew", padx=(6, 10), pady=(0, 10))

        # Notice
        ctk.CTkLabel(
            body,
            text="Share the Society PIN with authorized staff.\nKeep the Gate Camera PIN confidential for gate launchers.",
            font=("Segoe UI", 11),
            text_color=COLORS["text_secondary"],
            wraplength=500,
            justify="left",
        ).grid(row=14, column=0, columnspan=2, sticky="w", padx=10, pady=(4, 10))

        # Status Message
        self.status = ctk.CTkLabel(
            body,
            text="",
            wraplength=500,
            font=("Segoe UI", 11),
            text_color=COLORS["danger"],
        )
        self.status.grid(row=15, column=0, columnspan=2, padx=10, pady=4)

        # Save Button
        self.save_button = ctk.CTkButton(
            body,
            text="Save Society Details & Access PINs",
            command=self._save,
            height=42,
            font=("Segoe UI", 13, "bold"),
            fg_color=COLORS["manager"],
            text_color="#FFFFFF",
            hover_color=COLORS["manager_hover"],
            corner_radius=10,
        )
        self.save_button.grid(row=16, column=0, columnspan=2, sticky="ew", padx=10, pady=(6, 16))

        self._load()

    def _load(self):
        try:
            societies = find_societies(database_path=self.database_path)
            self.societies = {f"{s['name']} | {s['society_code']}": s['id'] for s in societies}
            if not self.societies:
                raise ValueError('No active society found. Run the society foundation migration first.')
            labels = list(self.societies)
            self.selector.configure(values=labels)
            self.selector.set(labels[0])
            self._select(labels[0])
        except (sqlite3.Error, OSError, ValueError) as error:
            self.save_button.configure(state='disabled')
            self.status.configure(text=str(error), text_color=COLORS['danger'])

    def _clear_secrets(self):
        for key in ('password', 'society_pin', 'society_confirm', 'camera_pin', 'camera_confirm'):
            self.entries[key].delete(0, 'end')

    def _select(self, label):
        self.society_id = self.societies.get(label)
        self._clear_secrets()
        try:
            society = get_society(self.society_id, self.database_path)
            if not society or society['status'] != 'ACTIVE':
                raise ValueError('Selected society is unavailable.')
            for key in ('name', 'address'):
                self.entries[key].delete(0, 'end')
                self.entries[key].insert(0, society[key])
            self.status.configure(text=f"Society Code: {society['society_code']}",
                                   text_color=COLORS['text_secondary'])
        except (sqlite3.Error, OSError, ValueError) as error:
            self.society_id = None
            self.status.configure(text=str(error), text_color=COLORS['danger'])

    def _save(self):
        values = {key: entry.get().strip() for key, entry in self.entries.items()}
        try:
            if self.society_id is None:
                raise ValueError('Choose an active society first.')
            if not values['login'] or not values['password']:
                raise ValueError('Enter your Manager username and password to authorize changes.')
            if not values['society_pin'] or not values['camera_pin']:
                raise ValueError('Both Society PIN and Gate Camera PIN are required.')
            if values['society_pin'] != values['society_confirm']:
                raise ValueError('Society PIN confirmation does not match.')
            if values['camera_pin'] != values['camera_confirm']:
                raise ValueError('Gate Camera PIN confirmation does not match.')
            if len(values['society_pin']) != 6 or not values['society_pin'].isdigit():
                raise ValueError('Society PIN must contain exactly 6 digits.')
            if len(values['camera_pin']) != 6 or not values['camera_pin'].isdigit():
                raise ValueError('Gate Camera PIN must contain exactly 6 digits.')
            if values['society_pin'] == values['camera_pin']:
                raise ValueError('Society PIN and Gate Camera PIN must be different.')

            self.save_button.configure(state='disabled')
            result = configure_society(self.society_id, values['login'], values['password'],
                                       values['name'], values['address'], values['society_pin'],
                                       values['camera_pin'], self.database_path)
            if result['status'] == 'UPDATED':
                self._clear_secrets()
                self._load()
                messagebox.showinfo('Saved Successfully', 'Society details and both access PINs updated.\n'
                                    'Existing Manager credentials remain unchanged.', parent=self)
            else:
                self._clear_secrets()
                messages = {'DENIED': 'Manager credentials rejected for this society.',
                            'LOCKED': 'Too many failed attempts. Wait five minutes and try again.',
                            'UNAVAILABLE': 'Selected society is unavailable.'}
                self.status.configure(text=messages.get(result['status'], 'Save failed.'),
                                       text_color=COLORS['danger'])
        except (sqlite3.Error, OSError, ValueError) as error:
            self.status.configure(text=str(error), text_color=COLORS['danger'])
        finally:
            if self.society_id is not None:
                self.save_button.configure(state='normal')
            values.clear()


def show_society_setup(parent, back_callback=None, database_path=None):
    frame = SocietySetup(parent, back_callback, database_path)
    frame.pack(fill='both', expand=True)
    return frame


def main():
    initialize_theme()
    root = ctk.CTk()
    configure_root(root)
    root.title('Sentinel AI — Society Configuration')
    root.geometry('800x850')
    root.minsize(680, 600)
    show_society_setup(root, root.destroy)
    root.mainloop()


if __name__ == '__main__':
    main()
