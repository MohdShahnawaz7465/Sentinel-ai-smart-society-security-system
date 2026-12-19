import customtkinter as ctk
import os
from tkinter import messagebox

from ui.layout import create_page
from ui.theme import *

from database.security_event_db import (
    get_all_security_events,
    search_security_events,
    security_event_snapshot_is_scoped,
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
                text="View",
                width=90,
                command=lambda eid=event_id, p=snapshot: open_snapshot(eid, p)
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


def open_snapshot(event_id, path):
    """Open an event snapshot only when its file path is owned by this society."""
    if not path or not security_event_snapshot_is_scoped(event_id, path):
        messagebox.showwarning(
            "Snapshot Unavailable",
            "This snapshot has unverified or shared society ownership and cannot be opened.",
        )
        return

    resolved_path = path if os.path.isabs(path) else os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), path
    )
    if not os.path.isfile(resolved_path):
        messagebox.showwarning(
            "Snapshot Missing", "The security-event snapshot file was not found."
        )
        return

    try:
        os.startfile(resolved_path)
    except Exception as error:
        messagebox.showerror("Snapshot Error", str(error))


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