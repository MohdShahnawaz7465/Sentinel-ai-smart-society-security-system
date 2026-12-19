"""Society Manager document publishing and audit interface."""

import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import customtkinter as ctk
from tkinter import filedialog, messagebox, simpledialog

from database.society_admin_account_db import log_admin_activity
from database.society_document_db import (
    ALLOWED_EXTENSIONS,
    DOCUMENT_AUDIENCES,
    DOCUMENT_CATEGORIES,
    DOCUMENT_STATUSES,
    archive_document,
    create_society_document,
    delete_draft_document,
    get_all_society_documents,
    get_society_document_by_id,
    get_manager_document_file,
    get_document_upload_directory,
    validate_document_upload_source,
    remove_unused_document_file,
    get_document_history,
    get_document_receipts,
    publish_document,
    replace_document_version,
    society_document_counts,
    update_document_metadata,
)
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DOCUMENT_STORAGE = PROJECT_ROOT / "society_documents"

STATUS_COLORS = {
    "DRAFT": COLORS["text_disabled"],
    "PUBLISHED": COLORS["success"],
    "ARCHIVED": "#F97316",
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


def _absolute_project_path(value):
    path = Path(_clean(value, ""))
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    return path.resolve()


def _open_local_file(path):
    path = _absolute_project_path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Document file was not found:\n{path}")
    if os.name == "nt":
        os.startfile(str(path))
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class SocietyDocumentManagementPage(ctk.CTkFrame):
    """Manager-controlled document library and compliance dashboard."""

    def __init__(self, parent, admin_session=None, back_callback=None):
        super().__init__(parent, fg_color="transparent")

        self.parent_frame = parent
        self.admin_session = admin_session
        self.manager_id = int(admin_session[0]) if admin_session else 0
        self.manager_name = (
            _clean(admin_session[1], "Society Manager")
            if admin_session else "Society Manager"
        )
        self.back_callback = back_callback
        self.search_value = ctk.StringVar(value="")
        self.status_value = ctk.StringVar(value="ALL")
        self.audience_value = ctk.StringVar(value="ALL_FILTER")
        self.category_value = ctk.StringVar(value="ALL")

        self.pack(fill="both", expand=True)
        self._build_header()
        self._build_summary()
        self._build_filters()
        self._build_container()
        self.refresh()
        apply_button_consistency(self)

    def _build_header(self):
        header = ctk.CTkFrame(self, **frame_style("card"))
        header.pack(fill="x", padx=22, pady=(18, 8))
        left = ctk.CTkFrame(header, fg_color="transparent")
        left.pack(side="left", fill="x", expand=True, padx=18, pady=14)
        ctk.CTkLabel(
            left,
            text="Society Documents",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            left,
            text="Manager-controlled publishing, audiences, versions and acknowledgements",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(3, 0))

        ctk.CTkButton(
            header,
            text="＋ Upload Document",
            width=160,
            height=42,
            fg_color=COLORS["manager"],
            text_color="#FFFFFF",
            hover_color=COLORS["manager_hover"],
            command=self.open_upload_form,
        ).pack(side="right", padx=(5, 18))
        ctk.CTkButton(
            header,
            text="← Dashboard",
            width=125,
            command=self.go_back,
        ).pack(side="right", padx=5)

    def _build_summary(self):
        self.summary = ctk.CTkFrame(self, fg_color="transparent")
        self.summary.pack(fill="x", padx=17, pady=4)
        self.all_label = self._summary_card("All", "0", "#4F46E5")
        self.draft_label = self._summary_card("Draft", "0", "#94A3B8")
        self.published_label = self._summary_card("Published", "0", "#22C55E")
        self.archived_label = self._summary_card("Archived", "0", "#F97316")
        self.ack_label = self._summary_card("Require Ack", "0", "#4F46E5")

    def _summary_card(self, title, value, color):
        card = ctk.CTkFrame(self.summary, **frame_style("card"))
        card.pack(side="left", fill="x", expand=True, padx=5, pady=4)
        ctk.CTkLabel(card, text=title, font=("Segoe UI", 12, "bold")).pack(
            pady=(10, 1)
        )
        label = ctk.CTkLabel(
            card, text=value, font=("Segoe UI", 22, "bold"), text_color=color
        )
        label.pack(pady=(0, 10))
        return label

    def _build_filters(self):
        row = ctk.CTkFrame(self, **frame_style("card"))
        row.pack(fill="x", padx=22, pady=8)
        search = ctk.CTkEntry(
            row,
            textvariable=self.search_value,
            placeholder_text="Search title, number, description or filename",
            width=315,
        )
        search.pack(side="left", padx=(14, 6), pady=11)
        search.bind("<Return>", lambda _event: self.refresh())

        ctk.CTkOptionMenu(
            row,
            variable=self.status_value,
            values=["ALL", *DOCUMENT_STATUSES],
            width=125,
            command=lambda _value: self.refresh(),
        ).pack(side="left", padx=4)
        ctk.CTkOptionMenu(
            row,
            variable=self.audience_value,
            values=["ALL_FILTER", *DOCUMENT_AUDIENCES],
            width=145,
            command=lambda _value: self.refresh(),
        ).pack(side="left", padx=4)
        ctk.CTkOptionMenu(
            row,
            variable=self.category_value,
            values=["ALL", *DOCUMENT_CATEGORIES],
            width=165,
            command=lambda _value: self.refresh(),
        ).pack(side="left", padx=4)
        ctk.CTkButton(row, text="Search", width=80, command=self.refresh).pack(
            side="left", padx=4
        )
        ctk.CTkButton(row, text="↻", width=42, command=self.refresh).pack(
            side="right", padx=14
        )

    def _build_container(self):
        self.document_container = ctk.CTkScrollableFrame(self, **frame_style("card"))
        self.document_container.pack(
            fill="both", expand=True, padx=22, pady=(0, 18)
        )

    def go_back(self):
        if callable(self.back_callback):
            self.back_callback()

    def refresh(self):
        for widget in self.document_container.winfo_children():
            widget.destroy()
        try:
            counts = society_document_counts()
            documents = get_all_society_documents(
                status=self.status_value.get(),
                audience=self.audience_value.get(),
                category=self.category_value.get(),
                keyword=self.search_value.get(),
            )
        except Exception as error:
            messagebox.showerror("Documents Error", str(error))
            return

        self.all_label.configure(text=str(counts["ALL"]))
        self.draft_label.configure(text=str(counts["DRAFT"]))
        self.published_label.configure(text=str(counts["PUBLISHED"]))
        self.archived_label.configure(text=str(counts["ARCHIVED"]))
        self.ack_label.configure(text=str(counts["ACK_REQUIRED"]))

        if not documents:
            ctk.CTkLabel(
                self.document_container,
                text="\n\nNo Society Documents match these filters.",
                font=("Segoe UI", 16),
                justify="center",
            ).pack(pady=70)
            return

        for document in documents:
            self._document_card(document)

    def _document_card(self, document):
        status = document["status"]
        color = STATUS_COLORS.get(status, COLORS["text_disabled"])
        card = ctk.CTkFrame(self.document_container, **frame_style("card"))
        card.pack(fill="x", padx=7, pady=7)
        accent = ctk.CTkFrame(card, width=7, fg_color=color, corner_radius=4)
        accent.pack(side="left", fill="y")
        accent.pack_propagate(False)

        info = ctk.CTkFrame(card, fg_color="transparent")
        info.pack(side="left", fill="both", expand=True, padx=15, pady=11)
        top = ctk.CTkFrame(info, fg_color="transparent")
        top.pack(fill="x")
        ctk.CTkLabel(
            top,
            text=f"{document['title']} • {document['document_number']}",
            font=("Segoe UI", 16, "bold"),
        ).pack(side="left")
        ctk.CTkLabel(
            top,
            text=status,
            text_color=color,
            font=("Segoe UI", 12, "bold"),
        ).pack(side="right")

        ack_text = " • Acknowledgement Required" if document["requires_acknowledgement"] else ""
        ctk.CTkLabel(
            info,
            text=(
                f"{_friendly(document['category'])} • Audience: {_friendly(document['audience'])}"
                f" • Version {document['version_number']}{ack_text}\n"
                f"File: {document['original_filename']} ({_size_text(document['file_size'])})\n"
                f"Effective: {_clean(document['effective_date'])} • "
                f"Expires: {_clean(document['expiry_date'])}"
            ),
            justify="left",
            anchor="w",
            font=("Segoe UI", 13),
        ).pack(fill="x", pady=(6, 0))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(side="right", padx=12, pady=8)
        self._button(actions, "Open", "#475569", lambda item=document: self.open_file(item))
        self._button(actions, "Details & Audit", "#0F172A", lambda item=document: self.show_details(item))

        if status != "ARCHIVED":
            self._button(actions, "Edit Metadata", "#0F172A", lambda item=document: self.open_metadata_form(item))
            self._button(actions, "New Version", "#0F766E", lambda item=document: self.replace_version(item))
        if status == "DRAFT":
            self._button(actions, "Publish", "#16A34A", lambda item=document: self.publish(item))
            self._button(actions, "Delete Draft", "#DC2626", lambda item=document: self.delete_draft(item))
        elif status == "PUBLISHED":
            self._button(actions, "Archive", "#D97706", lambda item=document: self.archive(item))

    @staticmethod
    def _button(parent, text, color, command):
        ctk.CTkButton(
            parent, text=text, width=120, height=29, fg_color=color, command=command
        ).pack(pady=2)

    def open_upload_form(self):
        self._document_form()

    def open_metadata_form(self, document):
        self._document_form(document)

    def _document_form(self, document=None):
        editing = document is not None
        window = ctk.CTkToplevel(self)
        window.title("Edit Society Document" if editing else "Upload Society Document")
        window.geometry("700x780")
        window.minsize(650, 650)
        window.transient(self.winfo_toplevel())
        window.grab_set()

        ctk.CTkLabel(
            window,
            text="Edit Document Metadata" if editing else "Upload Society Document",
            font=("Segoe UI", 24, "bold"),
        ).pack(pady=(18, 8))
        form = ctk.CTkScrollableFrame(window)
        form.pack(fill="both", expand=True, padx=28, pady=(0, 14))

        title = self._entry(form, "Title *", document["title"] if editing else "")
        self._label(form, "Description")
        description = ctk.CTkTextbox(form, width=570, height=105)
        description.pack(pady=(0, 7))
        if editing and document["description"]:
            description.insert("1.0", document["description"])

        self._label(form, "Category *")
        category = ctk.StringVar(
            value=document["category"] if editing else "CIRCULAR"
        )
        ctk.CTkOptionMenu(
            form, variable=category, values=list(DOCUMENT_CATEGORIES), width=570
        ).pack(pady=(0, 7))

        self._label(form, "Audience *")
        audience = ctk.StringVar(
            value=document["audience"] if editing else "ALL"
        )
        ctk.CTkOptionMenu(
            form, variable=audience, values=list(DOCUMENT_AUDIENCES), width=570
        ).pack(pady=(0, 7))

        effective = self._entry(
            form, "Effective Date (YYYY-MM-DD)",
            document["effective_date"] if editing else "",
        )
        expiry = self._entry(
            form, "Expiry Date (YYYY-MM-DD)",
            document["expiry_date"] if editing else "",
        )

        requires_ack = ctk.BooleanVar(
            value=bool(document["requires_acknowledgement"]) if editing else False
        )
        ctk.CTkCheckBox(
            form,
            text="Require recipients to acknowledge this document",
            variable=requires_ack,
        ).pack(anchor="w", padx=12, pady=10)

        file_value = ctk.StringVar(value="")
        if not editing:
            self._label(form, "Document File *")
            file_row = ctk.CTkFrame(form, fg_color="transparent")
            file_row.pack(fill="x", padx=12, pady=(0, 8))
            ctk.CTkEntry(
                file_row, textvariable=file_value, state="readonly"
            ).pack(side="left", fill="x", expand=True, padx=(0, 8))

            def browse():
                path = filedialog.askopenfilename(
                    parent=window,
                    title="Select Society Document",
                    filetypes=[
                        ("Supported documents", "*.pdf *.doc *.docx *.xls *.xlsx *.csv *.txt *.jpg *.jpeg *.png"),
                        ("All files", "*.*"),
                    ],
                )
                if path:
                    file_value.set(path)

            ctk.CTkButton(file_row, text="Browse", width=90, command=browse).pack(
                side="right"
            )

        publish_now = ctk.BooleanVar(value=False)
        if not editing:
            ctk.CTkCheckBox(
                form,
                text="Publish immediately (otherwise save as Draft)",
                variable=publish_now,
            ).pack(anchor="w", padx=12, pady=8)

        submit_button = ctk.CTkButton(
            form,
            text="Save Changes" if editing else "Upload Document",
            height=43,
        )
        submit_button.pack(fill="x", padx=12, pady=18)

        def submit():
            copied_path = ""
            submit_button.configure(state="disabled", text="Saving...")
            try:
                if editing:
                    update_document_metadata(
                        document["id"], title.get(), description.get("1.0", "end"),
                        category.get(), audience.get(), requires_ack.get(),
                        effective.get(), expiry.get(), self.manager_id, self.manager_name,
                    )
                    document_id = document["id"]
                    action = "DOCUMENT_METADATA_UPDATED"
                else:
                    source = Path(file_value.get().strip())
                    copied_path = self._copy_document(source)
                    document_id = create_society_document(
                        title.get(), description.get("1.0", "end"), category.get(),
                        audience.get(), copied_path, source.name, source.suffix,
                        source.stat().st_size, self.manager_id, self.manager_name,
                        requires_ack.get(), effective.get(), expiry.get(), publish_now.get(),
                    )
                    action = "DOCUMENT_UPLOADED"
                self._audit(action, f"Saved Society Document: {title.get().strip()}.", document_id)
                messagebox.showinfo("Document Saved", "Society Document saved successfully.", parent=window)
                window.destroy()
                self.refresh()
            except Exception as error:
                if copied_path:
                    self._remove_project_file(copied_path)
                messagebox.showerror("Document Save Failed", str(error), parent=window)
                submit_button.configure(
                    state="normal",
                    text="Save Changes" if editing else "Upload Document",
                )

        submit_button.configure(command=submit)

    @staticmethod
    def _label(parent, text):
        ctk.CTkLabel(parent, text=text, font=("Segoe UI", 13, "bold")).pack(
            anchor="w", padx=12, pady=(9, 4)
        )

    def _entry(self, parent, label, default=""):
        self._label(parent, label)
        entry = ctk.CTkEntry(parent, width=570, height=37)
        entry.pack(pady=(0, 6))
        if default:
            entry.insert(0, str(default))
        return entry

    def _copy_document(self, source):
        source = validate_document_upload_source(source, self.manager_id)
        if not source.is_file():
            raise ValueError("Select a valid document file.")
        if source.suffix.lower() not in ALLOWED_EXTENSIONS:
            raise ValueError("The selected file type is not supported.")
        storage = get_document_upload_directory(self.manager_id)
        storage.mkdir(parents=True, exist_ok=True)
        safe_stem = "".join(
            character if character.isalnum() or character in "-_" else "_"
            for character in source.stem
        )[:80] or "document"
        destination = storage / (
            f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{safe_stem}"
            f"{source.suffix.lower()}"
        )
        shutil.copy2(source, destination)
        return os.path.relpath(destination, PROJECT_ROOT)

    @staticmethod
    def _remove_project_file(path):
        try:
            remove_unused_document_file(path)
        except (OSError, PermissionError, ValueError) as error:
            print("Document cleanup error:", error)

    def open_file(self, document):
        try:
            path = get_manager_document_file(document["id"], self.manager_id)
            _open_local_file(path)
        except Exception as error:
            messagebox.showerror("Open Document Failed", str(error))

    def replace_version(self, document):
        source_value = filedialog.askopenfilename(
            parent=self,
            title="Select New Document Version",
            filetypes=[
                ("Supported documents", "*.pdf *.doc *.docx *.xls *.xlsx *.csv *.txt *.jpg *.jpeg *.png"),
                ("All files", "*.*"),
            ],
        )
        if not source_value:
            return
        source = Path(source_value)
        copied = ""
        try:
            copied = self._copy_document(source)
            version = replace_document_version(
                document["id"], copied, source.name, source.suffix,
                source.stat().st_size, self.manager_id, self.manager_name,
            )
            self._audit(
                "DOCUMENT_VERSION_UPDATED",
                f"Uploaded version {version} for {document['document_number']}.",
                document["id"],
            )
            messagebox.showinfo("Version Updated", f"Document version {version} uploaded.")
            self.refresh()
        except Exception as error:
            if copied:
                self._remove_project_file(copied)
            messagebox.showerror("Version Update Failed", str(error))

    def publish(self, document):
        if not messagebox.askyesno(
            "Publish Document",
            f"Publish {document['title']} to {_friendly(document['audience'])}?",
            parent=self,
        ):
            return
        try:
            publish_document(document["id"], self.manager_id, self.manager_name)
            self._audit("DOCUMENT_PUBLISHED", f"Published {document['document_number']}.", document["id"])
            self.refresh()
        except Exception as error:
            messagebox.showerror("Publish Failed", str(error))

    def archive(self, document):
        reason = simpledialog.askstring(
            "Archive Document",
            f"Why are you archiving {document['document_number']}?",
            parent=self,
        )
        if not reason or not reason.strip():
            return
        try:
            archive_document(
                document["id"], self.manager_id, self.manager_name, reason.strip()
            )
            self._audit("DOCUMENT_ARCHIVED", f"Archived {document['document_number']}.", document["id"])
            self.refresh()
        except Exception as error:
            messagebox.showerror("Archive Failed", str(error))

    def delete_draft(self, document):
        if not messagebox.askyesno(
            "Delete Draft",
            "Permanently delete this draft and its stored file?",
            icon="warning",
            parent=self,
        ):
            return
        try:
            path = delete_draft_document(
                document["id"], self.manager_id, self.manager_name
            )
            self._remove_project_file(path)
            self._audit("DOCUMENT_DRAFT_DELETED", f"Deleted {document['document_number']}.", document["id"])
            self.refresh()
        except Exception as error:
            messagebox.showerror("Delete Failed", str(error))

    def show_details(self, document):
        try:
            document = get_society_document_by_id(document['id'])
        except (ValueError, PermissionError) as error:
            messagebox.showerror('Document Audit', str(error))
            return
        window = ctk.CTkToplevel(self)
        window.title(f"Document Audit - {document['document_number']}")
        window.geometry("820x750")
        window.transient(self.winfo_toplevel())
        window.grab_set()
        body = ctk.CTkScrollableFrame(window)
        body.pack(fill="both", expand=True, padx=18, pady=18)

        ctk.CTkLabel(
            body, text=f"{document['title']}", font=("Segoe UI", 24, "bold")
        ).pack(pady=(5, 3))
        ctk.CTkLabel(
            body,
            text=(
                f"{document['document_number']} • {document['status']} • Version {document['version_number']}\n"
                f"{_friendly(document['category'])} • Audience: {_friendly(document['audience'])}\n"
                f"{_clean(document['description'])}\n\n"
                f"File: {document['original_filename']} ({_size_text(document['file_size'])})\n"
                f"Effective: {_clean(document['effective_date'])} • Expiry: {_clean(document['expiry_date'])}"
            ),
            justify="center",
            wraplength=740,
        ).pack(pady=(0, 15))

        receipts = get_document_receipts(document["id"])
        viewed = sum(1 for item in receipts if item["first_viewed_time"])
        acknowledged = sum(1 for item in receipts if item["acknowledged"])
        downloads = sum(int(item["download_count"] or 0) for item in receipts)
        ctk.CTkLabel(
            body,
            text=f"Viewed: {viewed}  •  Acknowledged: {acknowledged}  •  Downloads: {downloads}",
            font=("Segoe UI", 15, "bold"),
        ).pack(pady=8)

        ctk.CTkLabel(body, text="Lifecycle History", font=("Segoe UI", 18, "bold")).pack(
            anchor="w", padx=10, pady=(15, 5)
        )
        for event in get_document_history(document["id"]):
            ctk.CTkLabel(
                body,
                text=(
                    f"• {_clean(event['event_time'])} • {_friendly(event['action_type'])}\n"
                    f"  {_clean(event['action_details'])}"
                ),
                justify="left",
                anchor="w",
                wraplength=730,
            ).pack(fill="x", padx=15, pady=4)

        ctk.CTkLabel(body, text="Recipient Activity", font=("Segoe UI", 18, "bold")).pack(
            anchor="w", padx=10, pady=(18, 5)
        )
        if not receipts:
            ctk.CTkLabel(body, text="No recipient activity yet.").pack(anchor="w", padx=15)
        for receipt in receipts:
            ctk.CTkLabel(
                body,
                text=(
                    f"• {_friendly(receipt['recipient_type'])}: {_clean(receipt['recipient_name'])}\n"
                    f"  Viewed: {_clean(receipt['last_viewed_time'])} • "
                    f"Acknowledged: {'Yes' if receipt['acknowledged'] else 'No'} • "
                    f"Downloads: {receipt['download_count']}"
                ),
                justify="left",
                anchor="w",
            ).pack(fill="x", padx=15, pady=4)

        ctk.CTkButton(body, text="Close", command=window.destroy).pack(pady=18)

    def _audit(self, action, details, target_id=None):
        try:
            log_admin_activity(
                self.manager_id, action, details, "SOCIETY_DOCUMENT",
                target_id, "SUCCESS", self.manager_name,
            )
        except Exception as error:
            print("Manager document audit error:", error)


def show_society_document_management(main_frame, admin_session=None, back_callback=None):
    for widget in main_frame.winfo_children():
        widget.destroy()
    return SocietyDocumentManagementPage(
        main_frame,
        admin_session=admin_session,
        back_callback=back_callback,
    )


show_document_management = show_society_document_management
