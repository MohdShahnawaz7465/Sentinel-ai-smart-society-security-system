"""Audience-filtered Society Documents page for Residents and Society Staff."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from tkinter import filedialog, messagebox

from database.resident_activity_db import safe_log_resident_activity
from database.security_staff_activity_db import log_security_staff_activity
from database.society_document_db import (
    DOCUMENT_CATEGORIES,
    acknowledge_document,
    get_accessible_documents,
    get_recipient_document_file,
    record_document_download,
    record_document_view,
    society_document_counts,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent

CATEGORY_ICONS = {
    "CIRCULAR": "📢",
    "SOCIETY_RULES": "📜",
    "POLICY": "📘",
    "FORM": "📝",
    "MEETING_MINUTES": "📅",
    "MAINTENANCE_NOTICE": "🛠",
    "EMERGENCY_GUIDE": "🚨",
    "FINANCIAL_REPORT": "📊",
    "LEGAL": "⚖",
    "OTHER": "📄",
}


def _clean(value, fallback="-"):
    value = str(value or "").strip()
    return value if value else fallback


def _friendly(value):
    return _clean(value).replace("_", " ").title()


def _size_text(value):
    size = float(value or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def _project_path(value):
    path = Path(_clean(value, ""))
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def _open_file(path):
    path = _project_path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Document file was not found:\n{path}")
    if os.name == "nt":
        os.startfile(str(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


def _identity(recipient_type, session):
    recipient_type = _clean(recipient_type).upper()
    if recipient_type == "RESIDENT":
        if not isinstance(session, (tuple, list)) or len(session) < 2:
            raise ValueError("A valid Resident session is required.")
        return {
            "recipient_type": "RESIDENT",
            "recipient_id": int(session[0]),
            "name": _clean(session[1], "Resident"),
            "subtitle": f"Flat {_clean(session[2] if len(session) > 2 else '')}",
            "staff_group": None,
        }

    if recipient_type == "SOCIETY_STAFF":
        if isinstance(session, dict):
            staff_id = session.get("staff_id") or session.get("id")
            name = session.get("name") or session.get("staff_name")
            group = _clean(session.get("staff_group"), "SECURITY").upper()
            receipt_type = (
                "SERVICE_STAFF"
                if group == "SERVICE_STAFF"
                else "SECURITY_STAFF"
            )
            return {
                "recipient_type": receipt_type,
                "recipient_id": int(staff_id),
                "name": _clean(name, "Society Staff"),
                "subtitle": _friendly(session.get("staff_type") or group),
                "staff_group": group,
            }
        if isinstance(session, (tuple, list)) and len(session) >= 2:
            return {
                "recipient_type": "SECURITY_STAFF",
                "recipient_id": int(session[0]),
                "name": _clean(session[1], "Society Staff"),
                "subtitle": "Security Staff",
                "staff_group": "SECURITY",
            }
        raise ValueError("A valid Society Staff session is required.")

    raise ValueError("Documents are available only to Resident or Society Staff portals.")


class SocietyDocumentsPage(ctk.CTkFrame):
    """Secure recipient document library."""

    def __init__(self, parent, recipient_type, session, back_callback=None):
        super().__init__(parent, fg_color="transparent")

        self.parent_frame = parent
        self.identity = _identity(recipient_type, session)
        self.recipient_type = self.identity["recipient_type"]
        self.recipient_id = self.identity["recipient_id"]
        self.recipient_name = self.identity["name"]
        self.back_callback = back_callback
        self.search_value = ctk.StringVar(value="")
        self.category_value = ctk.StringVar(value="ALL")
        self.pending_only_value = ctk.BooleanVar(value=False)

        self.pack(fill="both", expand=True)
        self._build_header()
        self._build_summary()
        self._build_filters()
        self._build_container()
        self.refresh()

    def _build_header(self):
        header = ctk.CTkFrame(self, corner_radius=16,
                     fg_color=COLORS["surface"],
                 )
        header.pack(fill="x", padx=24, pady=(20, 9))
        left = ctk.CTkFrame(header, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        left.pack(side="left", fill="x", expand=True, padx=19, pady=15)
        ctk.CTkLabel(
            left, text="📚 Society Documents", font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            left,
            text=(
                f"{self.recipient_name} • {self.identity['subtitle']}\n"
                "Published documents approved for your portal"
            ),
            justify="left",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(anchor="w", pady=(3, 0))
        ctk.CTkButton(
            header, text="← Back to Portal", width=155, command=self.go_back,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right", padx=19)

    def _build_summary(self):
        self.summary = ctk.CTkFrame(self, fg_color="transparent",
                           corner_radius=SIZES["corner"],
                       )
        self.summary.pack(fill="x", padx=19, pady=4)
        self.all_label = self._summary_card("Available", "0", COLORS["primary"])
        self.unread_label = self._summary_card("Unread", "0", COLORS["warning"])
        self.required_label = self._summary_card("Ack Required", "0", COLORS["danger"])
        self.ack_label = self._summary_card("Acknowledged", "0", COLORS["success"])

    def _summary_card(self, title, value, color):
        card = ctk.CTkFrame(self.summary, corner_radius=13,
                   fg_color=COLORS["surface"],
               )
        card.pack(side="left", fill="x", expand=True, padx=5, pady=4)
        ctk.CTkLabel(card, text=title, font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            pady=(10, 1)
        )
        label = ctk.CTkLabel(
            card, text=value, font=FONTS["section_title"], text_color=color
        )
        label.pack(pady=(0, 10))
        return label

    def _build_filters(self):
        row = ctk.CTkFrame(self, corner_radius=14,
                  fg_color=COLORS["surface"],
              )
        row.pack(fill="x", padx=24, pady=8)
        search = ctk.CTkEntry(
            row,
            textvariable=self.search_value,
            placeholder_text="Search documents",
            width=340,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            placeholder_text_color=COLORS["text_muted"],
        )
        search.pack(side="left", padx=(15, 7), pady=11)
        search.bind("<Return>", lambda _event: self.refresh())
        ctk.CTkOptionMenu(
            row,
            variable=self.category_value,
            values=["ALL", *DOCUMENT_CATEGORIES],
            width=190,
            command=lambda _value: self.refresh(),
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        ).pack(side="left", padx=5)
        ctk.CTkCheckBox(
            row,
            text="Only pending acknowledgement",
            variable=self.pending_only_value,
            command=self.refresh,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            font=FONTS["body"],
        ).pack(side="left", padx=10)
        ctk.CTkButton(row, text="Search", width=85, command=self.refresh,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(
            side="left", padx=5
        )
        ctk.CTkButton(row, text="↻", width=42, command=self.refresh,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(
            side="right", padx=15
        )

    def _build_container(self):
        self.document_container = ctk.CTkScrollableFrame(self, corner_radius=15,
                                      fg_color=COLORS["surface_alt"],
                                      border_width=1,
                                      border_color=COLORS["border_soft"],
                                  )
        self.document_container.pack(
            fill="both", expand=True, padx=24, pady=(0, 20)
        )

    def go_back(self):
        if callable(self.back_callback):
            self.back_callback()

    def refresh(self):
        for widget in self.document_container.winfo_children():
            widget.destroy()
        try:
            counts = society_document_counts(
                self.recipient_type, self.recipient_id
            )
            documents = get_accessible_documents(
                self.recipient_type,
                self.recipient_id,
                category=self.category_value.get(),
                keyword=self.search_value.get(),
            )
        except Exception as error:
            messagebox.showerror("Society Documents Error", str(error))
            return

        self.all_label.configure(text=str(counts["ALL"]))
        self.unread_label.configure(text=str(counts["UNREAD"]))
        self.required_label.configure(text=str(counts["ACK_REQUIRED"]))
        self.ack_label.configure(text=str(counts["ACKNOWLEDGED"]))

        if self.pending_only_value.get():
            documents = [
                item
                for item in documents
                if item["requires_acknowledgement"]
                and not item["recipient_acknowledged"]
            ]

        if not documents:
            ctk.CTkLabel(
                self.document_container,
                text="📚\n\nNo published documents match this view.",
                font=FONTS["body"],
                justify="center",
                text_color=COLORS["text"],
            ).pack(pady=70)
            return

        for document in documents:
            self._document_card(document)

    def _document_card(self, document):
        unread = not document["first_viewed_time"]
        ack_pending = (
            document["requires_acknowledgement"]
            and not document["recipient_acknowledged"]
        )
        color = COLORS["danger"] if ack_pending else COLORS["primary"] if unread else COLORS["success"]
        card = ctk.CTkFrame(self.document_container, corner_radius=14,
                   fg_color=COLORS["surface"],
               )
        card.pack(fill="x", padx=7, pady=7)
        accent = ctk.CTkFrame(card, width=7, fg_color=color, corner_radius=4)
        accent.pack(side="left", fill="y")
        accent.pack_propagate(False)

        info = ctk.CTkFrame(card, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        info.pack(side="left", fill="both", expand=True, padx=15, pady=11)
        icon = CATEGORY_ICONS.get(document["category"], "📄")
        badge = "  🔵 NEW" if unread else ""
        if ack_pending:
            badge += "  ⚠ ACKNOWLEDGEMENT REQUIRED"
        ctk.CTkLabel(
            info,
            text=f"{icon} {document['title']}{badge}",
            font=FONTS["card_title"],
            text_color=color,
        ).pack(anchor="w")
        ctk.CTkLabel(
            info,
            text=(
                f"{document['document_number']} • {_friendly(document['category'])} "
                f"• Version {document['version_number']}\n"
                f"{_clean(document['description'])}\n"
                f"File: {document['original_filename']} ({_size_text(document['file_size'])}) "
                f"• Effective: {_clean(document['effective_date'])} "
                f"• Expires: {_clean(document['expiry_date'])}"
            ),
            justify="left",
            anchor="w",
            wraplength=760,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(fill="x", pady=(5, 0))

        actions = ctk.CTkFrame(card, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        actions.pack(side="right", padx=13, pady=9)
        ctk.CTkButton(
            actions,
            text="👁 Open",
            width=125,
            command=lambda item=document: self.open_document(item),
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(pady=3)
        ctk.CTkButton(
            actions,
            text="⬇ Save Copy",
            width=125,
            fg_color=COLORS["staff"],
            hover_color=COLORS["staff_hover"],
            command=lambda item=document: self.download_document(item),
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(pady=3)
        if ack_pending:
            ctk.CTkButton(
                actions,
                text="✓ Acknowledge",
                width=125,
                fg_color=COLORS["danger"],
                hover_color=COLORS["danger_hover"],
                command=lambda item=document: self.acknowledge(item),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(pady=3)

    def open_document(self, document):
        try:
            path = record_document_view(
                document["id"], self.recipient_type, self.recipient_id,
                self.recipient_name,
            )
            _open_file(path)
            self._log_action(
                "SOCIETY_DOCUMENT_VIEWED",
                f"Viewed {document['document_number']}: {document['title']}.",
                document["id"],
            )
            self.refresh()
        except Exception as error:
            messagebox.showerror("Open Document Failed", str(error))

    def download_document(self, document):
        try:
            source = _project_path(get_recipient_document_file(
                document['id'], self.recipient_type, self.recipient_id))
        except (ValueError, PermissionError, OSError) as error:
            messagebox.showerror('Download Failed', str(error))
            return
        if not source.is_file():
            messagebox.showerror("Download Failed", "The stored document file was not found.")
            return
        destination = filedialog.asksaveasfilename(
            parent=self,
            title="Save Society Document",
            initialfile=document["original_filename"],
            defaultextension=document["file_extension"],
        )
        if not destination:
            return
        try:
            path = record_document_download(
                document["id"], self.recipient_type, self.recipient_id,
                self.recipient_name,
            )
            shutil.copy2(_project_path(path), destination)
            self._log_action(
                "SOCIETY_DOCUMENT_DOWNLOADED",
                f"Downloaded {document['document_number']}: {document['title']}.",
                document["id"],
            )
            messagebox.showinfo("Document Saved", "A copy was saved successfully.")
            self.refresh()
        except Exception as error:
            messagebox.showerror("Download Failed", str(error))

    def acknowledge(self, document):
        if not messagebox.askyesno(
            "Acknowledge Document",
            (
                "Confirm that you have read and understood:\n\n"
                f"{document['title']}"
            ),
            parent=self,
        ):
            return
        try:
            acknowledge_document(
                document["id"], self.recipient_type, self.recipient_id,
                self.recipient_name,
            )
            self._log_action(
                "SOCIETY_DOCUMENT_ACKNOWLEDGED",
                f"Acknowledged {document['document_number']}: {document['title']}.",
                document["id"],
            )
            messagebox.showinfo("Acknowledged", "Your acknowledgement was recorded.")
            self.refresh()
        except Exception as error:
            messagebox.showerror("Acknowledgement Failed", str(error))

    def _log_action(self, action, details, document_id):
        try:
            if self.recipient_type == "RESIDENT":
                safe_log_resident_activity(
                    self.recipient_id,
                    action,
                    details,
                    "SOCIETY_DOCUMENT",
                    document_id,
                    "SUCCESS",
                )
            elif self.recipient_type == "SECURITY_STAFF":
                log_security_staff_activity(
                    staff_id=self.recipient_id,
                    staff_name=self.recipient_name,
                    action_type=action,
                    action_details=details,
                    target_type="SOCIETY_DOCUMENT",
                    target_id=document_id,
                    result="SUCCESS",
                )
        except Exception as error:
            print("Society Document activity error:", error)


def show_society_documents(
    main_frame,
    recipient_type,
    session,
    back_callback=None,
):
    for widget in main_frame.winfo_children():
        widget.destroy()
    return SocietyDocumentsPage(
        main_frame,
        recipient_type,
        session,
        back_callback=back_callback,
    )


def show_resident_documents(main_frame, resident, back_callback=None):
    return show_society_documents(
        main_frame, "RESIDENT", resident, back_callback=back_callback
    )


def show_staff_documents(main_frame, staff_session, back_callback=None):
    return show_society_documents(
        main_frame, "SOCIETY_STAFF", staff_session, back_callback=back_callback
    )
