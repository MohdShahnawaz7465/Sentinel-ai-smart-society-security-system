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
    def __init__(self, parent, back_callback=None, database_path=None):
        super().__init__(parent, fg_color=COLORS['app_bg'])
        self.database_path = database_path
        self.back_callback = back_callback
        self.society_id = None
        self.societies = {}
        self.entries = {}
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(self, text='Society Details & Access PINs',
                     font=FONTS['page_title'], text_color=COLORS['text']).grid(
                         row=0, column=0, padx=24, pady=20)
        body = ctk.CTkScrollableFrame(self, fg_color=COLORS['surface'])
        body.grid(row=1, column=0, sticky='nsew', padx=24, pady=(0, 16))
        body.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(body, text='Choose the society you manage',
                     font=FONTS['section_title']).grid(row=0, column=0, sticky='w', padx=20, pady=12)
        self.selector = ctk.CTkOptionMenu(body, values=['Loading…'], command=self._select)
        self.selector.grid(row=1, column=0, sticky='ew', padx=20, pady=8)
        fields = [('name', 'Society name', False), ('address', 'Address', False),
                  ('login', 'Existing Manager username or email', False),
                  ('password', 'Existing Manager password', True),
                  ('society_pin', 'Society PIN — exactly 6 digits', True),
                  ('society_confirm', 'Confirm Society PIN', True),
                  ('camera_pin', 'Gate Camera PIN — different 6 digits', True),
                  ('camera_confirm', 'Confirm Gate Camera PIN', True)]
        for number, (key, label, secret) in enumerate(fields):
            row = 2 + number * 2
            ctk.CTkLabel(body, text=label, font=FONTS['body_bold']).grid(
                row=row, column=0, sticky='w', padx=20, pady=(10, 2))
            entry = ctk.CTkEntry(body, height=40, show='*' if secret else '')
            entry.grid(row=row+1, column=0, sticky='ew', padx=20, pady=2)
            self.entries[key] = entry
        ctk.CTkLabel(body, text='Share the Society PIN with authorized members.\n'
                     'Share the Gate Camera PIN only with authorized gate operators.',
                     font=FONTS['body'], text_color=COLORS['text_secondary'],
                     wraplength=620, justify='left').grid(row=18, column=0, sticky='w', padx=20, pady=16)
        self.save_button = ctk.CTkButton(body, text='Save Society Details & Both PINs',
                                        command=self._save, **button_style('manager'))
        self.save_button.grid(row=19, column=0, sticky='ew', padx=20, pady=10)
        self.status = ctk.CTkLabel(body, text='', wraplength=620, font=FONTS['body'])
        self.status.grid(row=20, column=0, padx=20, pady=10)
        if callable(back_callback):
            ctk.CTkButton(self, text='Back', command=back_callback,
                          **button_style('neutral')).grid(row=2, column=0, pady=(0, 16))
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
            self.status.configure(text=f"Society ID: {society['society_code']}",
                                   text_color=COLORS['text_secondary'])
        except (sqlite3.Error, OSError, ValueError) as error:
            self.society_id = None
            self.status.configure(text=str(error), text_color=COLORS['danger'])

    def _save(self):
        values = {key: entry.get() for key, entry in self.entries.items()}
        try:
            if self.society_id is None:
                raise ValueError('Choose an active society first.')
            if values['society_pin'] != values['society_confirm']:
                raise ValueError('Society PIN confirmation does not match.')
            if values['camera_pin'] != values['camera_confirm']:
                raise ValueError('Gate Camera PIN confirmation does not match.')
            self.save_button.configure(state='disabled')
            result = configure_society(self.society_id, values['login'], values['password'],
                                       values['name'], values['address'], values['society_pin'],
                                       values['camera_pin'], self.database_path)
            if result['status'] == 'UPDATED':
                self._clear_secrets()
                self._load()
                messagebox.showinfo('Saved', 'Society details and both separate PINs saved.\n'
                                    'Existing Manager password remains the same.', parent=self)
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
