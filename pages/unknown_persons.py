"""Unknown Persons review page for Sentinel AI."""

import os
import subprocess
import sys

import customtkinter as ctk
from PIL import Image
from tkinter import messagebox

from database.create_database import get_connection
from database.unknown_log_scope import (
    unknown_condition as _unknown_condition, begin_unknown_record,
    snapshot_available_on,
)
from pages.register_unknown_visitor import register_unknown_popup
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


# ==========================================================
# PAGE SETTINGS
# ==========================================================

BLUE = COLORS["primary"]
BLUE_HOVER = COLORS["primary_hover"]
GREEN = COLORS["success"]
GREEN_HOVER = COLORS["staff_hover"]
ORANGE = COLORS["warning"]
ORANGE_HOVER = COLORS["warning_hover"]
RED = COLORS["danger"]
RED_HOVER = COLORS["danger_hover"]
MUTED_TEXT = COLORS["text_muted"]


# ==========================================================
# DATABASE HELPERS
# ==========================================================

def _get_unknown_logs(status_filter="ALL", keyword="", limit=200):
    """Return unknown logs using an explicit, stable column order."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("PRAGMA table_info(unknown_logs)")
        columns = {row[1] for row in cursor.fetchall()}

        def column_or_default(name, default="NULL"):
            return name if name in columns else f"{default} AS {name}"

        conditions = [_unknown_condition()]
        parameters = []

        if status_filter and status_filter.upper() != "ALL":
            conditions.append("UPPER(COALESCE(status, 'PENDING')) = ?")
            parameters.append(status_filter.upper())

        if keyword:
            search_value = f"%{keyword.strip()}%"
            searchable = [name for name in ('image_path', 'date', 'time', 'gate', 'status', 'notes') if name in columns]
            if searchable:
                conditions.append('(' + ' OR '.join(name + ' LIKE ?' for name in searchable) + ')')
                parameters.extend([search_value] * len(searchable))

        where_sql = (
            "WHERE " + " AND ".join(conditions)
            if conditions
            else ""
        )

        try:
            safe_limit = max(1, min(int(limit), 500))
        except (TypeError, ValueError):
            safe_limit = 200

        parameters.append(safe_limit)

        cursor.execute(f"""
            SELECT
                id,
                image_path,
                date,
                time,
                {column_or_default('gate', "'Main Gate'")},
                {column_or_default('status', "'Pending'")},
                {column_or_default('reviewed_by')},
                {column_or_default('reviewed_time')},
                {column_or_default('notes')}
            FROM unknown_logs
            {where_sql}
            ORDER BY date DESC, time DESC, id DESC
            LIMIT ?
        """, tuple(parameters))

        return cursor.fetchall()

    finally:
        conn.close()


def _get_unknown_status_counts():
    """Return summary counts without depending on filtered UI results."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT
                COUNT(*),
                SUM(
                    CASE
                        WHEN UPPER(COALESCE(status, 'PENDING')) = 'PENDING'
                        THEN 1 ELSE 0
                    END
                ),
                SUM(
                    CASE
                        WHEN UPPER(status) = 'REVIEWED'
                        THEN 1 ELSE 0
                    END
                ),
                SUM(
                    CASE
                        WHEN UPPER(status) = 'REGISTERED'
                        THEN 1 ELSE 0
                    END
                ),
                SUM(
                    CASE
                        WHEN UPPER(status) = 'DISMISSED'
                        THEN 1 ELSE 0
                    END
                )
            FROM unknown_logs
            WHERE {_unknown_condition()}
        """)

        row = cursor.fetchone() or (0, 0, 0, 0, 0)

        return {
            "ALL": row[0] or 0,
            "PENDING": row[1] or 0,
            "REVIEWED": row[2] or 0,
            "REGISTERED": row[3] or 0,
            "DISMISSED": row[4] or 0,
        }

    finally:
        conn.close()


def _update_unknown_log(
    log_id,
    status,
    notes=None,
    reviewed_by="Security Admin"
):
    """Update one unknown event while preserving its audit record."""

    allowed = ("PENDING", "REVIEWED", "REGISTERED", "DISMISSED")
    normalized_status = str(status or "").strip().upper()

    if normalized_status not in allowed:
        raise ValueError("Invalid unknown-person status")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        if begin_unknown_record(conn, log_id) is None:
            return False
        cursor.execute("PRAGMA table_info(unknown_logs)")
        columns = {row[1] for row in cursor.fetchall()}

        assignments = ["status = ?"]
        parameters = [normalized_status.title()]

        if "reviewed_by" in columns:
            assignments.append("reviewed_by = ?")
            parameters.append(reviewed_by)

        if "reviewed_time" in columns:
            assignments.append(
                "reviewed_time = datetime('now', 'localtime')"
            )

        if "notes" in columns and notes is not None:
            assignments.append("notes = ?")
            parameters.append(notes.strip() or None)

        parameters.append(log_id)

        cursor.execute(f"""
            UPDATE unknown_logs
            SET {', '.join(assignments)}
            WHERE id = ? AND {_unknown_condition()}
        """, tuple(parameters))

        changed = cursor.rowcount > 0
        conn.commit()
        return changed

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def _delete_unknown_log(log_id):
    """Delete only the database audit row; never delete an image implicitly."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_unknown_record(conn, log_id)
        if society_id is None:
            return False
        cursor.execute(
            f"DELETE FROM unknown_logs WHERE id = ? AND {_unknown_condition()}",
            (log_id,)
        )

        deleted = cursor.rowcount > 0
        if deleted:
            cursor.execute("DELETE FROM sentinel_society_records WHERE table_name='unknown_logs' AND record_key=? AND society_id=?",
                           (str(log_id), society_id))
        conn.commit()
        return deleted

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# UNKNOWN PERSONS PAGE
# ==========================================================

class UnknownPersonsPage(ctk.CTkFrame):
    """Review Unknown detections and register legitimate visitors."""

    def __init__(self, parent):
        super().__init__(parent)

        self.current_filter = "PENDING"
        self.filter_buttons = {}
        self.summary_labels = {}
        self.loaded_images = []
        self.search_after_id = None

        self._build_header()
        self._build_toolbar()
        self._build_summary()
        self._build_container()
        self.load_unknown_persons()
        apply_button_consistency(self)

    # ======================================================
    # HEADER
    # ======================================================

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=28, pady=(20, 8))

        title_group = ctk.CTkFrame(header, fg_color="transparent")
        title_group.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            title_group,
            text="🚨 Unknown Persons",
            font=FONTS["page_title"],
            text_color=COLORS["text"]
        ).pack(anchor="w")

        ctk.CTkLabel(
            title_group,
            text=(
                "Review unrecognized faces captured by Sentinel AI cameras"
            ),
            font=FONTS["body"],
            text_color=MUTED_TEXT
        ).pack(anchor="w", pady=(4, 0))

        ctk.CTkButton(
            header,
            text="↻ Refresh",
            width=105,
            height=36,
            command=self.load_unknown_persons
        ).pack(side="right", padx=(10, 0))

    # ======================================================
    # TOOLBAR
    # ======================================================

    def _build_toolbar(self):
        toolbar = ctk.CTkFrame(self, **frame_style("card"))
        toolbar.pack(fill="x", padx=28, pady=(5, 10))

        search_group = ctk.CTkFrame(toolbar, fg_color="transparent")
        search_group.pack(side="left", padx=12, pady=12)

        self.search_entry = ctk.CTkEntry(
            search_group,
            width=260,
            height=36,
            placeholder_text="Search date, gate, status or notes"
        )
        self.search_entry.pack(side="left", padx=(0, 6))
        self.search_entry.bind("<Return>", self._search_now)
        self.search_entry.bind("<KeyRelease>", self._schedule_search)

        ctk.CTkButton(
            search_group,
            text="Search",
            width=78,
            height=36,
            command=self.load_unknown_persons
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            search_group,
            text="Clear",
            width=68,
            height=36,
            fg_color="transparent",
            border_width=1,
            border_color=BLUE,
            command=self.clear_search
        ).pack(side="left", padx=3)

        filters = ctk.CTkFrame(toolbar, fg_color="transparent")
        filters.pack(side="right", padx=12, pady=12)

        for value, text in (
            ("ALL", "All"),
            ("PENDING", "Pending"),
            ("REVIEWED", "Reviewed"),
            ("REGISTERED", "Registered"),
            ("DISMISSED", "Dismissed"),
        ):
            button = ctk.CTkButton(
                filters,
                text=text,
                width=88,
                height=36,
                border_width=1,
                border_color=BLUE,
                command=lambda selected=value: self.set_filter(selected)
            )
            button.pack(side="left", padx=3)
            self.filter_buttons[value] = button

        self._update_filter_colours()

    # ======================================================
    # SUMMARY
    # ======================================================

    def _build_summary(self):
        summary = ctk.CTkFrame(self, fg_color="transparent")
        summary.pack(fill="x", padx=28, pady=(0, 8))

        for key, title, colour in (
            ("ALL", "Total", BLUE),
            ("PENDING", "Pending", RED),
            ("REVIEWED", "Reviewed", ORANGE),
            ("REGISTERED", "Registered", GREEN),
            ("DISMISSED", "Dismissed", MUTED_TEXT),
        ):
            card = ctk.CTkFrame(
                summary,
                fg_color=COLORS["card"],
                corner_radius=10,
                border_width=1,
                border_color=colour
            )
            card.pack(side="left", fill="x", expand=True, padx=4)

            ctk.CTkLabel(
                card,
                text=title,
                font=("Segoe UI", 11),
                text_color=MUTED_TEXT
            ).pack(pady=(7, 0))

            label = ctk.CTkLabel(
                card,
                text="0",
                font=("Segoe UI", 19, "bold"),
                text_color=colour
            )
            label.pack(pady=(0, 7))
            self.summary_labels[key] = label

    # ======================================================
    # RESULT CONTAINER
    # ======================================================

    def _build_container(self):
        self.unknown_container = ctk.CTkScrollableFrame(
            self,
            corner_radius=14,
            label_text="Unknown Detection History",
            label_font=("Segoe UI", 15, "bold")
        )
        self.unknown_container.pack(
            fill="both",
            expand=True,
            padx=28,
            pady=(4, 20)
        )

    # ======================================================
    # FILTER AND SEARCH ACTIONS
    # ======================================================

    def set_filter(self, value):
        self.current_filter = value
        self._update_filter_colours()
        self.load_unknown_persons()

    def _update_filter_colours(self):
        for value, button in self.filter_buttons.items():
            selected = value == self.current_filter

            button.configure(
                fg_color=BLUE if selected else "transparent",
                hover_color=BLUE_HOVER,
                text_color=(
                    "white"
                    if selected
                    else ("#1F2937", "#E5E7EB")
                )
            )

    def _search_now(self, _event=None):
        self.load_unknown_persons()

    def _schedule_search(self, _event=None):
        if self.search_after_id is not None:
            self.after_cancel(self.search_after_id)

        self.search_after_id = self.after(
            350,
            self.load_unknown_persons
        )

    def clear_search(self):
        self.search_entry.delete(0, "end")
        self.load_unknown_persons()

    # ======================================================
    # LOAD DATA
    # ======================================================

    def load_unknown_persons(self):
        self.search_after_id = None

        for widget in self.unknown_container.winfo_children():
            widget.destroy()

        self.loaded_images.clear()
        self._update_filter_colours()

        try:
            counts = _get_unknown_status_counts()

            for key, label in self.summary_labels.items():
                label.configure(text=str(counts.get(key, 0)))

            keyword = self.search_entry.get().strip()

            logs = _get_unknown_logs(
                status_filter=self.current_filter,
                keyword=keyword,
                limit=200
            )

        except Exception as error:
            messagebox.showerror(
                "Unknown Persons",
                f"Unable to load unknown detections.\n\n{error}"
            )
            self._show_empty("Unable to load unknown detections.")
            return

        if not logs:
            keyword = self.search_entry.get().strip()

            if keyword:
                text = f'No unknown detections match "{keyword}".'
            elif self.current_filter == "PENDING":
                text = "No unknown detections require review."
            else:
                text = (
                    f"No {self.current_filter.lower()} "
                    "unknown detections found."
                )

            self._show_empty(text)
            return

        for log in logs:
            self._create_unknown_card(log)

    # ======================================================
    # EMPTY STATE
    # ======================================================

    def _show_empty(self, text):
        frame = ctk.CTkFrame(
            self.unknown_container,
            fg_color="transparent"
        )
        frame.pack(fill="both", expand=True, pady=60)

        ctk.CTkLabel(
            frame,
            text="🛡️",
            font=("Segoe UI Emoji", 42)
        ).pack(pady=(0, 10))

        ctk.CTkLabel(
            frame,
            text=text,
            font=("Segoe UI", 16, "bold")
        ).pack()

        ctk.CTkLabel(
            frame,
            text="New unrecognized faces will appear here automatically.",
            font=("Segoe UI", 13),
            text_color=MUTED_TEXT
        ).pack(pady=(7, 0))

    # ======================================================
    # CREATE CARD
    # ======================================================

    def _create_unknown_card(self, log):
        (
            log_id,
            image_path,
            detected_date,
            detected_time,
            gate,
            status,
            reviewed_by,
            reviewed_time,
            notes,
        ) = log

        normalized_status = str(status or "Pending").upper()

        colour = {
            "PENDING": RED,
            "REVIEWED": ORANGE,
            "REGISTERED": GREEN,
            "DISMISSED": "#6B7280",
        }.get(normalized_status, BLUE)

        card = ctk.CTkFrame(
            self.unknown_container,
            fg_color=COLORS["card"],
            corner_radius=14,
            border_width=1,
            border_color=colour
        )
        card.pack(fill="x", padx=10, pady=8)

        self._add_thumbnail(card, image_path)

        content = ctk.CTkFrame(card, fg_color="transparent")
        content.pack(
            side="left",
            fill="both",
            expand=True,
            padx=12,
            pady=12
        )

        title_row = ctk.CTkFrame(content, fg_color="transparent")
        title_row.pack(fill="x")

        ctk.CTkLabel(
            title_row,
            text=f"👤 Unknown Person #{log_id}",
            font=("Segoe UI", 17, "bold")
        ).pack(side="left")

        ctk.CTkLabel(
            title_row,
            text=normalized_status,
            width=90,
            height=26,
            corner_radius=13,
            fg_color=colour,
            text_color="white",
            font=("Segoe UI", 11, "bold")
        ).pack(side="right")

        details = (
            f"Detected: {detected_date or '-'}  {detected_time or '-'}\n"
            f"Gate: {gate or 'Main Gate'}\n"
            f"Reviewed by: {reviewed_by or '-'}  •  "
            f"Review time: {reviewed_time or '-'}"
        )

        ctk.CTkLabel(
            content,
            text=details,
            justify="left",
            anchor="w",
            font=("Segoe UI", 13)
        ).pack(fill="x", pady=(7, 3))

        if notes:
            ctk.CTkLabel(
                content,
                text=f"Notes: {notes}",
                justify="left",
                anchor="w",
                wraplength=620,
                font=("Segoe UI", 12),
                text_color=MUTED_TEXT
            ).pack(fill="x", pady=(3, 0))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(side="right", padx=12, pady=12)

        ctk.CTkButton(
            actions,
            text="👁 View",
            width=135,
            height=34,
            command=lambda path=image_path: self.open_image(path)
        ).pack(pady=3)

        if normalized_status in ("PENDING", "REVIEWED"):
            ctk.CTkButton(
                actions,
                text="✅ Register Visitor",
                width=135,
                height=34,
                fg_color=GREEN,
                hover_color=GREEN_HOVER,
                command=lambda path=image_path: self.open_registration(path)
            ).pack(pady=3)

        if normalized_status == "PENDING":
            ctk.CTkButton(
                actions,
                text="Mark Reviewed",
                width=135,
                height=34,
                fg_color=ORANGE,
                hover_color=ORANGE_HOVER,
                command=lambda lid=log_id, current=notes or "": (
                    self.open_review_dialog(lid, current)
                )
            ).pack(pady=3)

        if normalized_status not in ("REGISTERED", "DISMISSED"):
            ctk.CTkButton(
                actions,
                text="Dismiss",
                width=135,
                height=34,
                fg_color=RED,
                hover_color=RED_HOVER,
                command=lambda lid=log_id: self.dismiss_unknown(lid)
            ).pack(pady=3)

        if normalized_status in ("REGISTERED", "DISMISSED"):
            ctk.CTkButton(
                actions,
                text="🗑 Delete Record",
                width=135,
                height=34,
                fg_color=RED,
                hover_color=RED_HOVER,
                command=lambda lid=log_id: self.delete_record(lid)
            ).pack(pady=3)

    # ======================================================
    # THUMBNAIL
    # ======================================================

    def _add_thumbnail(self, parent, image_path):
        frame = ctk.CTkFrame(
            parent,
            width=140,
            height=130,
            corner_radius=10
        )
        frame.pack(side="left", padx=(12, 2), pady=12)
        frame.pack_propagate(False)

        if image_path and _unknown_snapshot_available(image_path) and os.path.isfile(image_path):
            try:
                with Image.open(image_path) as source:
                    image = source.convert("RGB").copy()

                thumbnail = ctk.CTkImage(
                    light_image=image,
                    dark_image=image,
                    size=(128, 116)
                )
                self.loaded_images.append(thumbnail)

                ctk.CTkLabel(
                    frame,
                    text="",
                    image=thumbnail
                ).pack(expand=True)
                return

            except Exception as error:
                print("Unknown image load error:", error)

        ctk.CTkLabel(
            frame,
            text="👤\nImage unavailable",
            font=("Segoe UI", 13, "bold"),
            text_color=MUTED_TEXT
        ).pack(expand=True)

    # ======================================================
    # VIEW FULL IMAGE
    # ======================================================

    def open_image(self, image_path):
        if not _unknown_snapshot_available(image_path):
            messagebox.showwarning("Snapshot Unavailable", "This snapshot is unavailable in the selected society.")
            return
        if not image_path or not os.path.isfile(image_path):
            messagebox.showerror(
                "Snapshot Missing",
                "The unknown-person snapshot could not be found."
            )
            return

        try:
            viewer = ctk.CTkToplevel(self)
            viewer.title("Unknown Person Snapshot")
            viewer.geometry("760x650")
            viewer.transient(self.winfo_toplevel())
            viewer.grab_set()

            with Image.open(image_path) as source:
                display_source = source.convert("RGB").copy()

            display_image = ctk.CTkImage(
                light_image=display_source,
                dark_image=display_source,
                size=(680, 500)
            )

            label = ctk.CTkLabel(
                viewer,
                text="",
                image=display_image
            )
            label.image = display_image
            label.pack(padx=25, pady=(25, 12))

            ctk.CTkLabel(
                viewer,
                text=os.path.basename(image_path),
                font=("Segoe UI", 11),
                text_color=MUTED_TEXT
            ).pack(pady=(0, 10))

            buttons = ctk.CTkFrame(viewer, fg_color="transparent")
            buttons.pack(pady=8)

            ctk.CTkButton(
                buttons,
                text="Open Original",
                width=130,
                command=lambda: self.open_original_file(image_path)
            ).pack(side="left", padx=5)

            ctk.CTkButton(
                buttons,
                text="Close",
                width=100,
                command=viewer.destroy
            ).pack(side="left", padx=5)

        except Exception as error:
            messagebox.showerror(
                "Image Error",
                f"Unable to open the snapshot.\n\n{error}"
            )

    @staticmethod
    def open_original_file(image_path):
        if not _unknown_snapshot_available(image_path):
            messagebox.showwarning("Snapshot Unavailable", "This snapshot is unavailable in the selected society.")
            return
        try:
            if os.name == "nt":
                os.startfile(os.path.abspath(image_path))
            elif sys.platform == "darwin":
                subprocess.Popen(["open", os.path.abspath(image_path)])
            else:
                subprocess.Popen(["xdg-open", os.path.abspath(image_path)])
        except Exception as error:
            messagebox.showerror(
                "Open Image",
                f"Unable to open the original image.\n\n{error}"
            )

    # ======================================================
    # REGISTER VISITOR
    # ======================================================

    def open_registration(self, image_path):
        if not _unknown_snapshot_available(image_path):
            messagebox.showwarning("Snapshot Unavailable", "This snapshot is unavailable in the selected society.")
            return
        if not image_path or not os.path.isfile(image_path):
            messagebox.showerror(
                "Snapshot Missing",
                "This snapshot is missing and cannot be registered."
            )
            return

        register_unknown_popup(
            image_path,
            parent=self,
            on_registered=lambda _visitor_id=None: (
                self.load_unknown_persons()
            )
        )

    # ======================================================
    # REVIEW DIALOG
    # ======================================================

    def open_review_dialog(self, log_id, current_notes=""):
        if not _unknown_record_available(log_id):
            messagebox.showwarning("Record Unavailable", "This record is unavailable in the selected society.")
            return
        dialog = ctk.CTkToplevel(self)
        dialog.title("Review Unknown Detection")
        dialog.geometry("520x350")
        dialog.resizable(False, False)
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()

        ctk.CTkLabel(
            dialog,
            text="👁 Review Unknown Detection",
            font=("Segoe UI", 21, "bold")
        ).pack(pady=(22, 8))

        ctk.CTkLabel(
            dialog,
            text="Add guard observations or investigation notes.",
            font=("Segoe UI", 12),
            text_color=MUTED_TEXT
        ).pack(pady=(0, 10))

        notes_box = ctk.CTkTextbox(
            dialog,
            width=460,
            height=160,
            wrap="word"
        )
        notes_box.pack(padx=25, pady=8)
        notes_box.insert("1.0", current_notes)
        notes_box.focus_set()

        buttons = ctk.CTkFrame(dialog, fg_color="transparent")
        buttons.pack(fill="x", padx=30, pady=12)

        def save_review():
            try:
                changed = _update_unknown_log(
                    log_id,
                    "REVIEWED",
                    notes_box.get("1.0", "end").strip()
                )

                if not changed:
                    messagebox.showwarning(
                        "Record Missing",
                        "The unknown record no longer exists.",
                        parent=dialog
                    )
                    return

                dialog.destroy()
                self.load_unknown_persons()

            except Exception as error:
                messagebox.showerror(
                    "Review Failed",
                    str(error),
                    parent=dialog
                )

        ctk.CTkButton(
            buttons,
            text="Cancel",
            width=100,
            fg_color="transparent",
            border_width=1,
            border_color=BLUE,
            command=dialog.destroy
        ).pack(side="right", padx=5)

        ctk.CTkButton(
            buttons,
            text="Save Review",
            width=120,
            command=save_review
        ).pack(side="right", padx=5)

    # ======================================================
    # DISMISS UNKNOWN DETECTION
    # ======================================================

    def dismiss_unknown(self, log_id):
        confirm = messagebox.askyesno(
            "Dismiss Detection",
            (
                "Mark this unknown detection as dismissed?\n\n"
                "The record and snapshot will remain in the audit history."
            )
        )

        if not confirm:
            return

        try:
            changed = _update_unknown_log(
                log_id,
                "DISMISSED",
                "Dismissed by security review"
            )

            if not changed:
                messagebox.showwarning(
                    "Record Missing",
                    "The unknown record no longer exists."
                )

            self.load_unknown_persons()

        except Exception as error:
            messagebox.showerror(
                "Dismiss Failed",
                f"Unable to dismiss the detection.\n\n{error}"
            )

    # ======================================================
    # DELETE COMPLETED AUDIT RECORD
    # ======================================================

    def delete_record(self, log_id):
        confirm = messagebox.askyesno(
            "Delete Audit Record",
            (
                "Permanently delete this completed unknown-person record?\n\n"
                "The associated image file will not be deleted."
            )
        )

        if not confirm:
            return

        try:
            deleted = _delete_unknown_log(log_id)

            if not deleted:
                messagebox.showwarning(
                    "Record Missing",
                    "The unknown record no longer exists."
                )

            self.load_unknown_persons()

        except Exception as error:
            messagebox.showerror(
                "Delete Failed",
                f"Unable to delete the record.\n\n{error}"
            )


# ==========================================================
# OPEN PAGE
# ==========================================================

def show_unknown_persons(main_frame):
    """Clear the main content area and show Unknown Persons."""

    for widget in main_frame.winfo_children():
        widget.destroy()

    page = UnknownPersonsPage(main_frame)
    page.pack(fill="both", expand=True)



def _unknown_snapshot_available(image_path):
    """Recheck ownership before opening a file referenced by a loaded UI card."""
    conn = None
    try:
        conn = get_connection()
        return snapshot_available_on(conn, image_path)
    except Exception:
        return False
    finally:
        if conn is not None:
            conn.close()


def _unknown_record_available(log_id):
    conn = None
    try:
        conn = get_connection()
        return conn.execute('SELECT 1 FROM unknown_logs WHERE id=? AND '+_unknown_condition(), (log_id,)).fetchone() is not None
    except Exception:
        return False
    finally:
        if conn is not None:
            conn.close()
