"""Society directory and Society PIN entry. No camera PIN is requested here."""
import sqlite3
import customtkinter as ctk
from database.society_db import find_societies, get_society
from database.society_access_db import unlock_portals
from ui.theme import COLORS, FONTS, button_style


class SocietySelector(ctk.CTkFrame):
    def __init__(self, parent, success_callback, setup_callback=None, exit_callback=None,
                 database_path=None):
        super().__init__(parent, fg_color=COLORS['app_bg'])
        if not callable(success_callback):
            raise ValueError('A portal success callback is required.')
        self.success_callback = success_callback
        self.database_path = database_path
        self.societies = {}
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)
        card = ctk.CTkFrame(self, fg_color=COLORS['surface'], corner_radius=16)
        card.grid(row=1, column=0, padx=24, pady=24, sticky='ew')
        card.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(card, text='SENTINEL AI', font=FONTS['brand']).grid(row=0, column=0, pady=(24, 6))
        ctk.CTkLabel(card, text='Select Your Society', font=FONTS['page_title']).grid(row=1, column=0, pady=8)
        self.search = ctk.CTkEntry(card, placeholder_text='Search society name or unique society ID', height=44)
        self.search.grid(row=2, column=0, padx=24, pady=8, sticky='ew')
        self.search.bind('<Return>', lambda event: self._load())
        ctk.CTkButton(card, text='Search', command=self._load, **button_style('neutral')).grid(
            row=3, column=0, padx=24, pady=8, sticky='ew')
        self.selector = ctk.CTkOptionMenu(card, values=['Choose society'], command=self._selected)
        self.selector.grid(row=4, column=0, padx=24, pady=8, sticky='ew')
        self.pin = ctk.CTkEntry(card, placeholder_text='Enter Society PIN (6 digits)', show='*', height=44)
        self.pin.grid(row=5, column=0, padx=24, pady=8, sticky='ew')
        self.pin.bind('<Return>', lambda event: self._unlock())
        self.continue_button = ctk.CTkButton(card, text='Open Society Portals', command=self._unlock,
                                            **button_style('primary'))
        self.continue_button.grid(row=6, column=0, padx=24, pady=8, sticky='ew')
        self.status = ctk.CTkLabel(card, text='', wraplength=580, font=FONTS['body'],
                                   text_color=COLORS['text_secondary'])
        self.status.grid(row=7, column=0, padx=24, pady=8)
        if callable(setup_callback):
            ctk.CTkButton(card, text='Manager: Configure Society Details & PINs', command=setup_callback,
                          **button_style('manager')).grid(row=8, column=0, padx=24, pady=8, sticky='ew')
        if callable(exit_callback):
            ctk.CTkButton(card, text='Exit', command=exit_callback, **button_style('neutral')).grid(
                row=9, column=0, padx=24, pady=(8, 24), sticky='ew')
        self._load()

    def _selected(self, label):
        self.pin.delete(0, 'end')
        self.status.configure(text='', text_color=COLORS['text_secondary'])

    def _load(self):
        self.pin.delete(0, 'end')
        try:
            rows = find_societies(self.search.get(), self.database_path)
            self.societies = {f"{row['name']} | {row['society_code']}": row['id'] for row in rows}
            labels = list(self.societies) or ['No matching active society']
            self.selector.configure(values=labels)
            self.selector.set(labels[0])
            self.continue_button.configure(state='normal' if rows else 'disabled')
            self.status.configure(text='' if rows else 'Check the society name or ID.')
        except (sqlite3.Error, OSError, ValueError) as error:
            self.societies = {}
            self.continue_button.configure(state='disabled')
            self.status.configure(text=str(error), text_color=COLORS['danger'])

    def _unlock(self):
        society_id = self.societies.get(self.selector.get())
        pin = self.pin.get()
        self.pin.delete(0, 'end')
        if society_id is None:
            return
        try:
            result = unlock_portals(society_id, pin, self.database_path)
            if result['status'] == 'VERIFIED':
                society = get_society(society_id, self.database_path)
                self.success_callback(society)
                return
            messages = {
                'SETUP_REQUIRED': 'Manager must configure the Society PIN first.',
                'INVALID': 'Incorrect Society PIN.',
                'LOCKED': 'Too many attempts. Please wait before trying again.',
                'UNAVAILABLE': 'This society is unavailable.',
                'ISOLATION_REQUIRED': 'Multiple societies detected. Portal data isolation must be enabled before access.',
            }
            text = messages.get(result['status'], 'Unable to unlock society.')
            if result.get('retry_after'):
                text += f" Retry after {result['retry_after']} seconds."
            self.status.configure(text=text, text_color=COLORS['danger'])
        except (sqlite3.Error, OSError, ValueError) as error:
            self.status.configure(text=str(error), text_color=COLORS['danger'])
        finally:
            pin = None


def show_society_selector(parent, success_callback, setup_callback=None, exit_callback=None,
                          database_path=None):
    frame = SocietySelector(parent, success_callback, setup_callback, exit_callback, database_path)
    frame.pack(fill='both', expand=True)
    return frame
