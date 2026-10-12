import customtkinter as ctk
import os

from ui.layout import create_page
from ui.theme import *

from database.security_event_db import (
    get_all_security_events,
    search_security_events
)

table = None
search_entry = None


def load_events(events):

    global table

    for widget in table.winfo_children():
        widget.destroy()

    headers = [
        "Time",
        "Name",
        "Type",
        "Confidence",
        "Status",
        "Snapshot"
    ]

    header = ctk.CTkFrame(table)
    header.pack(fill="x", pady=5)

    for h in headers:

        ctk.CTkLabel(
            header,
            text=h,
            width=150,
            font=("Arial", 15, "bold")
        ).pack(side="left", padx=5)

    if not events:

        ctk.CTkLabel(
            table,
            text="No Events Found",
            font=("Arial", 18)
        ).pack(pady=30)

        return

    for row in events:

        (
            event_id,
            name,
            person_type,
            confidence,
            status,
            snapshot,
            event_time
        ) = row

        line = ctk.CTkFrame(table)
        line.pack(fill="x", pady=3)

        columns = [
            event_time,
            name,
            person_type,
            confidence,
            status
        ]

        for value in columns:

            ctk.CTkLabel(
                line,
                text=str(value),
                width=150,
                anchor="w"
            ).pack(side="left", padx=5)

        if snapshot:

            ctk.CTkButton(
                line,
                text="👁 View",
                width=90,
                command=lambda p=snapshot: open_snapshot(p)
            ).pack(side="left", padx=5)

        else:

            ctk.CTkLabel(
                line,
                text="No Image",
                width=90
            ).pack(side="left", padx=5)


def search():

    keyword = search_entry.get()

    if keyword.strip() == "":
        events = get_all_security_events()
    else:
        events = search_security_events(keyword)

    load_events(events)


def clear_search():

    search_entry.delete(0, "end")

    load_events(get_all_security_events())


def open_snapshot(path):

    if path and os.path.exists(path):

        os.startfile(path)


def show_security_logs(main_frame):

    global search_entry
    global table

    body = create_page(
        main_frame,
        "📋 Security Event Logs"
    )

    title = ctk.CTkLabel(
        body,
        text="All Security Events",
        font=TITLE_FONT
    )
    title.pack(pady=15)

    top = ctk.CTkFrame(body)
    top.pack(fill="x", padx=20, pady=10)

    search_entry = ctk.CTkEntry(
        top,
        width=300,
        placeholder_text="Search Name / Type / Status..."
    )

    search_entry.pack(side="left", padx=10)

    ctk.CTkButton(
        top,
        text="Search",
        command=search
    ).pack(side="left", padx=5)

    ctk.CTkButton(
        top,
        text="Clear",
        command=clear_search
    ).pack(side="left", padx=5)

    table = ctk.CTkScrollableFrame(
        body,
        width=1100,
        height=600
    )

    table.pack(fill="both", expand=True, padx=20, pady=20)

    load_events(get_all_security_events())