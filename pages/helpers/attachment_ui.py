"""Small UI adapters for opening society-owned attachment files safely."""

from tkinter import messagebox

from database.attachment_scope import (
    open_society_attachment,
    resolve_society_attachment,
)


def attachment_available(stored_path, category):
    """Return whether a stored attachment resolves safely for this society."""
    if not str(stored_path or "").strip():
        return False
    try:
        resolve_society_attachment(stored_path, category, require_exists=True)
        return True
    except (FileNotFoundError, PermissionError, ValueError, OSError):
        return False


def open_attachment(stored_path, category, parent=None, title="Attachment"):
    """Open a validated attachment, reporting failures in the existing UI."""
    try:
        return open_society_attachment(stored_path, category)
    except Exception as error:
        messagebox.showerror(f"{title} Unavailable", str(error), parent=parent)
        return None
