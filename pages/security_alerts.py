"""Security Alerts page for the Sentinel AI administration dashboard."""

import os

import customtkinter as ctk
from PIL import Image
from tkinter import messagebox

from database.security_event_db import (
    delete_security_event,
    get_alert_status_counts,
    get_recent_security_alerts_detailed,
    update_alert_status,
    update_security_event_notes,
)
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


# ==========================================================
# PAGE CONSTANTS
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
# SECURITY ALERTS FRAME
# ==========================================================

class SecurityAlerts(ctk.CTkFrame):
    """Display, search, review and resolve security alerts."""

    def __init__(self, parent):
        super().__init__(parent)

        self.current_filter = "ALL"
        self.search_after_id = None
        self.filter_buttons = {}
        self.loaded_images = []

        self._build_header()
        self._build_controls()
        self._build_summary()
        self._build_alert_container()

        self.load_alerts()
        apply_button_consistency(self)

    # ======================================================
    # BUILD HEADER
    # ======================================================

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=28, pady=(20, 8))

        heading_group = ctk.CTkFrame(header, fg_color="transparent")
        heading_group.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            heading_group,
            text="🚨 Security Alerts",
            font=FONTS["page_title"],
            text_color=COLORS["text"]
        ).pack(anchor="w")

        ctk.CTkLabel(
            heading_group,
            text=(
                "Review and manage Unknown and Blacklisted "
                "security events"
            ),
            font=FONTS["body"],
            text_color=MUTED_TEXT
        ).pack(anchor="w", pady=(4, 0))

        ctk.CTkButton(
            header,
            text="↻ Refresh",
            width=105,
            height=36,
            command=self.load_alerts
        ).pack(side="right", padx=(10, 0))

    # ======================================================
    # BUILD SEARCH AND FILTER CONTROLS
    # ======================================================

    def _build_controls(self):
        controls = ctk.CTkFrame(self, **frame_style("card"))
        controls.pack(fill="x", padx=28, pady=(5, 10))

        search_group = ctk.CTkFrame(controls, fg_color="transparent")
        search_group.pack(side="left", padx=12, pady=12)

        self.search_entry = ctk.CTkEntry(
            search_group,
            width=260,
            height=36,
            placeholder_text=(
                "Search name, type, gate, flat or notes"
            )
        )
        self.search_entry.pack(side="left", padx=(0, 6))
        self.search_entry.bind("<Return>", lambda _event: self.load_alerts())
        self.search_entry.bind("<KeyRelease>", self._schedule_search)

        ctk.CTkButton(
            search_group,
            text="Search",
            width=80,
            height=36,
            command=self.load_alerts
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            search_group,
            text="Clear",
            width=70,
            height=36,
            fg_color="transparent",
            border_width=1,
            border_color=BLUE,
            command=self.clear_search
        ).pack(side="left", padx=3)

        filter_group = ctk.CTkFrame(controls, fg_color="transparent")
        filter_group.pack(side="right", padx=12, pady=12)

        for filter_value, label in (
            ("ALL", "All"),
            ("NEW", "New"),
            ("REVIEWED", "Reviewed"),
            ("RESOLVED", "Resolved"),
        ):
            button = ctk.CTkButton(
                filter_group,
                text=label,
                width=92,
                height=36,
                border_width=1,
                border_color=BLUE,
                command=lambda value=filter_value: self.set_filter(value)
            )
            button.pack(side="left", padx=3)
            self.filter_buttons[filter_value] = button

        self._update_filter_button_colours()

    # ======================================================
    # BUILD SUMMARY
    # ======================================================

    def _build_summary(self):
        summary_frame = ctk.CTkFrame(self, fg_color="transparent")
        summary_frame.pack(fill="x", padx=28, pady=(0, 8))

        self.total_label = self._create_summary_card(
            summary_frame,
            "All Alerts",
            "0",
            BLUE
        )
        self.new_label = self._create_summary_card(
            summary_frame,
            "New",
            "0",
            RED
        )
        self.reviewed_label = self._create_summary_card(
            summary_frame,
            "Reviewed",
            "0",
            ORANGE
        )
        self.resolved_label = self._create_summary_card(
            summary_frame,
            "Resolved",
            "0",
            GREEN
        )

    def _create_summary_card(self, parent, title, value, colour):
        card = ctk.CTkFrame(
            parent,
            fg_color=COLORS["card"],
            corner_radius=12,
            border_width=1,
            border_color=colour
        )
        card.pack(side="left", fill="x", expand=True, padx=5)

        ctk.CTkLabel(
            card,
            text=title,
            font=("Segoe UI", 12),
            text_color=MUTED_TEXT
        ).pack(pady=(9, 0))

        value_label = ctk.CTkLabel(
            card,
            text=value,
            font=("Segoe UI", 21, "bold"),
            text_color=colour
        )
        value_label.pack(pady=(1, 9))

        return value_label

    # ======================================================
    # BUILD SCROLLABLE CONTAINER
    # ======================================================

    def _build_alert_container(self):
        self.alert_container = ctk.CTkScrollableFrame(
            self,
            corner_radius=14,
            label_text="Recent Security Events",
            label_font=("Segoe UI", 15, "bold")
        )
        self.alert_container.pack(
            fill="both",
            expand=True,
            padx=28,
            pady=(4, 20)
        )

    # ======================================================
    # FILTER AND SEARCH
    # ======================================================

    def set_filter(self, filter_value):
        self.current_filter = filter_value
        self._update_filter_button_colours()
        self.load_alerts()

    def _update_filter_button_colours(self):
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

    def _schedule_search(self, _event=None):
        if self.search_after_id is not None:
            self.after_cancel(self.search_after_id)

        self.search_after_id = self.after(350, self.load_alerts)

    def clear_search(self):
        self.search_entry.delete(0, "end")
        self.load_alerts()

    # ======================================================
    # SUMMARY COUNTS
    # ======================================================

    def update_summary(self):
        try:
            counts = get_alert_status_counts()

            self.total_label.configure(text=str(counts.get("ALL", 0)))
            self.new_label.configure(text=str(counts.get("NEW", 0)))
            self.reviewed_label.configure(
                text=str(counts.get("REVIEWED", 0))
            )
            self.resolved_label.configure(
                text=str(counts.get("RESOLVED", 0))
            )

        except Exception as error:
            print("Security alert summary error:", error)

    # ======================================================
    # LOAD ALERTS
    # ======================================================

    def load_alerts(self):
        self.search_after_id = None

        for widget in self.alert_container.winfo_children():
            widget.destroy()

        # Keep CTkImage references alive only for the current cards.
        self.loaded_images.clear()

        self.update_summary()
        self._update_filter_button_colours()

        keyword = self.search_entry.get().strip()
        review_status = (
            None if self.current_filter == "ALL"
            else self.current_filter
        )

        try:
            alerts = get_recent_security_alerts_detailed(
                limit=100,
                review_status=review_status,
                keyword=keyword or None
            )

        except Exception as error:
            messagebox.showerror(
                "Security Alerts",
                f"Unable to load security alerts.\n\n{error}"
            )
            self._show_empty_state("Unable to load security alerts.")
            return

        if not alerts:
            if keyword:
                text = f'No security alerts match "{keyword}".'
            elif self.current_filter != "ALL":
                text = (
                    f"No {self.current_filter.lower()} "
                    "security alerts found."
                )
            else:
                text = "No security alerts found."

            self._show_empty_state(text)
            return

        for alert in alerts:
            self._create_alert_card(alert)

    # ======================================================
    # EMPTY STATE
    # ======================================================

    def _show_empty_state(self, message):
        frame = ctk.CTkFrame(
            self.alert_container,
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
            text=message,
            font=("Segoe UI", 16, "bold")
        ).pack()

        ctk.CTkLabel(
            frame,
            text="New Unknown and Blacklisted events will appear here.",
            font=("Segoe UI", 13),
            text_color=MUTED_TEXT
        ).pack(pady=(7, 0))

    # ======================================================
    # CREATE ALERT CARD
    # ======================================================

    def _create_alert_card(self, alert):
        """
        Detailed row order from security_event_db.py:
        0 id, 1 name, 2 type, 3 person_id, 4 flat, 5 confidence,
        6 event_type, 7 status, 8 gate, 9 snapshot, 10 image,
        11 event_time, 12 review_status, 13 notes.
        """

        (
            event_id,
            person_name,
            person_type,
            person_id,
            flat_number,
            confidence,
            event_type,
            detection_status,
            gate,
            snapshot_path,
            image_path,
            event_time,
            review_status,
            notes,
        ) = alert

        review_status = str(review_status or "NEW").upper()
        person_type = person_type or "Unknown"

        border_colour = {
            "NEW": RED,
            "REVIEWED": ORANGE,
            "RESOLVED": GREEN,
        }.get(review_status, BLUE)

        row = ctk.CTkFrame(
            self.alert_container,
            fg_color=COLORS["card"],
            corner_radius=14,
            border_width=1,
            border_color=border_colour
        )
        row.pack(fill="x", padx=10, pady=8)

        self._add_snapshot(
            row,
            snapshot_path or image_path,
            person_type
        )

        content = ctk.CTkFrame(row, fg_color="transparent")
        content.pack(
            side="left",
            fill="both",
            expand=True,
            padx=12,
            pady=12
        )

        top_line = ctk.CTkFrame(content, fg_color="transparent")
        top_line.pack(fill="x")

        icon = "⛔" if person_type.lower() == "blacklisted" else "❓"

        ctk.CTkLabel(
            top_line,
            text=f"{icon} {person_name or 'Unknown Person'}",
            font=("Segoe UI", 17, "bold"),
            anchor="w"
        ).pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            top_line,
            text=review_status,
            width=88,
            height=26,
            corner_radius=13,
            fg_color=border_colour,
            text_color="white",
            font=("Segoe UI", 11, "bold")
        ).pack(side="right", padx=(8, 0))

        confidence_text = self._format_confidence(confidence)

        details = (
            f"Type: {person_type}"
            f"  •  Person ID: {person_id if person_id is not None else '-'}\n"
            f"Event: {event_type or '-'}"
            f"  •  Detection: {detection_status or '-'}\n"
            f"Gate: {gate or 'Main Gate'}"
            f"  •  Flat: {flat_number or '-'}"
            f"  •  Confidence: {confidence_text}\n"
            f"Detected: {event_time or '-'}"
        )

        ctk.CTkLabel(
            content,
            text=details,
            justify="left",
            anchor="w",
            font=("Segoe UI", 13)
        ).pack(fill="x", pady=(7, 3))

        notes_text = notes.strip() if isinstance(notes, str) else ""

        if notes_text:
            ctk.CTkLabel(
                content,
                text=f"Notes: {notes_text}",
                justify="left",
                anchor="w",
                wraplength=650,
                font=("Segoe UI", 12),
                text_color=MUTED_TEXT
            ).pack(fill="x", pady=(4, 0))

        button_frame = ctk.CTkFrame(row, fg_color="transparent")
        button_frame.pack(side="right", padx=12, pady=12)

        if review_status == "NEW":
            ctk.CTkButton(
                button_frame,
                text="Mark Reviewed",
                width=125,
                height=34,
                fg_color=ORANGE,
                hover_color=ORANGE_HOVER,
                command=lambda eid=event_id: self.change_status(
                    eid,
                    "REVIEWED"
                )
            ).pack(pady=3)

        if review_status != "RESOLVED":
            ctk.CTkButton(
                button_frame,
                text="✓ Resolve",
                width=125,
                height=34,
                fg_color=GREEN,
                hover_color=GREEN_HOVER,
                command=lambda eid=event_id: self.change_status(
                    eid,
                    "RESOLVED"
                )
            ).pack(pady=3)

        ctk.CTkButton(
            button_frame,
            text="📝 Notes",
            width=125,
            height=34,
            command=lambda eid=event_id, current=notes_text: (
                self.open_notes_dialog(eid, current)
            )
        ).pack(pady=3)

        ctk.CTkButton(
            button_frame,
            text="🗑 Delete",
            width=125,
            height=34,
            fg_color=RED,
            hover_color=RED_HOVER,
            command=lambda eid=event_id: self.remove_alert(eid)
        ).pack(pady=3)

    # ======================================================
    # SNAPSHOT
    # ======================================================

    def _add_snapshot(self, parent, image_path, person_type):
        image_frame = ctk.CTkFrame(
            parent,
            width=125,
            height=120,
            corner_radius=10
        )
        image_frame.pack(side="left", padx=(12, 2), pady=12)
        image_frame.pack_propagate(False)

        if image_path and os.path.exists(image_path):
            try:
                with Image.open(image_path) as source:
                    image = source.convert("RGB").copy()

                alert_image = ctk.CTkImage(
                    light_image=image,
                    dark_image=image,
                    size=(115, 105)
                )

                self.loaded_images.append(alert_image)

                ctk.CTkLabel(
                    image_frame,
                    image=alert_image,
                    text=""
                ).pack(expand=True)

                return

            except Exception as error:
                print("Snapshot load error:", error)

        placeholder = "⛔" if str(person_type).lower() == "blacklisted" else "👤"

        ctk.CTkLabel(
            image_frame,
            text=f"{placeholder}\nNo Snapshot",
            font=("Segoe UI", 14, "bold"),
            text_color=MUTED_TEXT
        ).pack(expand=True)

    @staticmethod
    def _format_confidence(confidence):
        if confidence is None:
            return "-"

        try:
            return f"{float(confidence):.1f}%"
        except (TypeError, ValueError):
            return str(confidence)

    # ======================================================
    # CHANGE REVIEW STATUS
    # ======================================================

    def change_status(self, event_id, new_status):
        action = "resolve" if new_status == "RESOLVED" else "mark as reviewed"

        confirm = messagebox.askyesno(
            "Update Security Alert",
            f"Do you want to {action} this security alert?"
        )

        if not confirm:
            return

        try:
            changed = update_alert_status(event_id, new_status)

            if changed:
                messagebox.showinfo(
                    "Security Alert Updated",
                    f"Alert status changed to {new_status}."
                )
            else:
                messagebox.showwarning(
                    "Alert Not Found",
                    "The security alert no longer exists."
                )

            self.load_alerts()

        except Exception as error:
            messagebox.showerror(
                "Update Failed",
                f"Unable to update the security alert.\n\n{error}"
            )

    # ======================================================
    # NOTES DIALOG
    # ======================================================

    def open_notes_dialog(self, event_id, current_notes=""):
        dialog = ctk.CTkToplevel(self)
        dialog.title("Security Event Notes")
        dialog.geometry("520x350")
        dialog.resizable(False, False)
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()

        ctk.CTkLabel(
            dialog,
            text="📝 Security Event Notes",
            font=("Segoe UI", 21, "bold")
        ).pack(pady=(22, 8))

        ctk.CTkLabel(
            dialog,
            text=(
                "Add investigation details, guard observations or "
                "resolution information."
            ),
            font=("Segoe UI", 12),
            text_color=MUTED_TEXT,
            wraplength=450
        ).pack(pady=(0, 10))

        notes_box = ctk.CTkTextbox(
            dialog,
            width=460,
            height=155,
            wrap="word"
        )
        notes_box.pack(padx=25, pady=8)
        notes_box.insert("1.0", current_notes)
        notes_box.focus_set()

        buttons = ctk.CTkFrame(dialog, fg_color="transparent")
        buttons.pack(fill="x", padx=30, pady=12)

        def save_notes():
            notes = notes_box.get("1.0", "end").strip()

            try:
                changed = update_security_event_notes(event_id, notes)

                if not changed:
                    messagebox.showwarning(
                        "Alert Not Found",
                        "The security event no longer exists.",
                        parent=dialog
                    )
                    return

                dialog.destroy()
                self.load_alerts()

            except Exception as error:
                messagebox.showerror(
                    "Save Failed",
                    f"Unable to save notes.\n\n{error}",
                    parent=dialog
                )

        ctk.CTkButton(
            buttons,
            text="Cancel",
            width=110,
            fg_color="transparent",
            border_width=1,
            border_color=BLUE,
            command=dialog.destroy
        ).pack(side="right", padx=5)

        ctk.CTkButton(
            buttons,
            text="Save Notes",
            width=120,
            command=save_notes
        ).pack(side="right", padx=5)

    # ======================================================
    # DELETE ALERT
    # ======================================================

    def remove_alert(self, event_id):
        confirm = messagebox.askyesno(
            "Delete Security Alert",
            (
                "Permanently delete this security event?\n\n"
                "This action cannot be undone."
            )
        )

        if not confirm:
            return

        try:
            deleted = delete_security_event(event_id)

            if deleted:
                messagebox.showinfo(
                    "Security Alert Deleted",
                    "The security event was deleted."
                )
            else:
                messagebox.showwarning(
                    "Alert Not Found",
                    "The security event no longer exists."
                )

            self.load_alerts()

        except Exception as error:
            messagebox.showerror(
                "Delete Failed",
                f"Unable to delete the security event.\n\n{error}"
            )


# ==========================================================
# OPEN SECURITY ALERTS PAGE
# ==========================================================

def show_security_alerts(parent):
    """Clear the main content area and open Security Alerts."""

    for widget in parent.winfo_children():
        widget.destroy()

    page = SecurityAlerts(parent)
    page.pack(fill="both", expand=True)

