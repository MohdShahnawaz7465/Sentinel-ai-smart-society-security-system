"""Society Manager interface for announcements and meeting schedules."""

from datetime import datetime
import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from database.communication_db import (
    announcement_counts,
    archive_announcement,
    cancel_meeting,
    complete_meeting,
    create_announcement,
    create_meeting,
    delete_announcement,
    delete_meeting,
    get_all_announcements,
    get_all_meetings,
    get_announcement_by_id,
    get_meeting_by_id,
    get_meeting_participants,
    meeting_counts,
    publish_announcement,
    update_announcement,
    update_meeting,
)
from database.society_admin_account_db import (
    get_active_admin_session,
    safe_log_current_admin_activity,
)
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


BACKGROUND = COLORS["app_bg"]
SURFACE = COLORS["surface"]
SURFACE_ALT = COLORS["surface_alt"]
TEXT = COLORS["text"]
MUTED = COLORS["text_muted"]
BLUE = COLORS["primary"]
BLUE_HOVER = COLORS["primary_hover"]
GREEN = COLORS["success"]
GREEN_HOVER = COLORS["staff_hover"]
RED = COLORS["danger"]
RED_HOVER = COLORS["danger_hover"]
AMBER = COLORS["warning"]
PURPLE = COLORS["manager"]


AUDIENCE_OPTIONS = {
    "Everyone": "EVERYONE",
    "All Residents": "ALL_RESIDENTS",
    "Resident Block": "BLOCK",
    "Resident Flat": "FLAT",
    "Individual Resident ID": "RESIDENT",
    "All Security Staff": "ALL_SECURITY_STAFF",
    "Individual Staff ID": "SECURITY_STAFF",
}


def _manager_id():
    session = get_active_admin_session() or {}

    if isinstance(session, dict):
        return session.get("admin_id") or session.get("id")

    if isinstance(session, (tuple, list)) and session:
        return session[0]

    return None


def _audit(action, details, target_type, target_id, result="SUCCESS"):
    try:
        safe_log_current_admin_activity(
            action_type=action,
            action_details=details,
            target_type=target_type,
            target_id=target_id,
            result=result,
        )
    except TypeError:
        # Compatibility with an older positional implementation.
        safe_log_current_admin_activity(
            action,
            details,
            target_type,
            target_id,
            result,
        )
    except Exception as error:
        print("Manager communication audit error:", error)


def _label(parent, text, **kwargs):
    options = {
        "text": text,
        "text_color": TEXT,
        "font": ("Segoe UI", 13),
    }
    options.update(kwargs)
    return ctk.CTkLabel(parent, **options)


def _entry(parent, placeholder="", **kwargs):
    options = {
        "height": 40,
        "placeholder_text": placeholder,
        "fg_color": SURFACE_ALT,
        "border_color": "#485365",
    }
    options.update(kwargs)
    return ctk.CTkEntry(parent, **options)


def _set_entry(entry, value):
    entry.delete(0, "end")
    entry.insert(0, "" if value is None else str(value))


class AnnouncementEditor(ctk.CTkToplevel):
    """Create or edit one announcement."""

    def __init__(self, parent, on_saved, announcement_id=None):
        super().__init__(parent)

        self.on_saved = on_saved
        self.announcement_id = announcement_id
        self.existing = None

        self.title(
            "Edit Announcement"
            if announcement_id
            else "Create Announcement"
        )
        self.geometry("760x790")
        self.minsize(680, 680)
        self.configure(fg_color=BACKGROUND)
        self.transient(parent.winfo_toplevel())
        self.grab_set()

        wrapper = ctk.CTkScrollableFrame(
            self,
            fg_color=BACKGROUND,
        )
        wrapper.pack(fill="both", expand=True, padx=18, pady=18)

        _label(
            wrapper,
            "📢 " + (
                "Edit Announcement"
                if announcement_id
                else "Create Announcement"
            ),
            font=("Segoe UI", 25, "bold"),
        ).pack(anchor="w", pady=(5, 18))

        self.title_entry = self._field(
            wrapper,
            "Title *",
            "Announcement title",
        )

        _label(wrapper, "Message *", font=("Segoe UI", 13, "bold")).pack(
            anchor="w",
            pady=(12, 5),
        )
        self.message_box = ctk.CTkTextbox(
            wrapper,
            height=145,
            fg_color=SURFACE_ALT,
            border_width=1,
            border_color="#485365",
            wrap="word",
        )
        self.message_box.pack(fill="x")

        row = ctk.CTkFrame(wrapper, fg_color="transparent")
        row.pack(fill="x", pady=(12, 0))
        row.grid_columnconfigure((0, 1), weight=1)

        category_box = ctk.CTkFrame(row, fg_color="transparent")
        category_box.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        _label(category_box, "Category", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        self.category_menu = ctk.CTkOptionMenu(
            category_box,
            values=[
                "GENERAL",
                "MAINTENANCE",
                "SECURITY",
                "EVENT",
                "EMERGENCY",
                "PAYMENT",
            ],
            fg_color=BLUE,
        )
        self.category_menu.pack(fill="x", pady=(5, 0))

        priority_box = ctk.CTkFrame(row, fg_color="transparent")
        priority_box.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        _label(priority_box, "Priority", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        self.priority_menu = ctk.CTkOptionMenu(
            priority_box,
            values=["LOW", "NORMAL", "HIGH", "URGENT"],
            fg_color=PURPLE,
        )
        self.priority_menu.set("NORMAL")
        self.priority_menu.pack(fill="x", pady=(5, 0))

        _label(wrapper, "Audience", font=("Segoe UI", 13, "bold")).pack(
            anchor="w",
            pady=(14, 5),
        )
        self.audience_menu = ctk.CTkOptionMenu(
            wrapper,
            values=list(AUDIENCE_OPTIONS),
            command=self._audience_changed,
            fg_color=BLUE,
        )
        self.audience_menu.set("Everyone")
        self.audience_menu.pack(fill="x")

        self.target_label = _label(
            wrapper,
            "Audience Target",
            font=("Segoe UI", 13, "bold"),
        )
        self.target_entry = _entry(
            wrapper,
            "Block, flat number, resident ID or staff ID",
        )

        date_row = ctk.CTkFrame(wrapper, fg_color="transparent")
        date_row.pack(fill="x", pady=(14, 0))
        date_row.grid_columnconfigure((0, 1), weight=1)

        publish_box = ctk.CTkFrame(date_row, fg_color="transparent")
        publish_box.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        _label(
            publish_box,
            "Publish Time (optional)",
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w")
        self.publish_entry = _entry(
            publish_box,
            "YYYY-MM-DD HH:MM:SS",
        )
        self.publish_entry.pack(fill="x", pady=(5, 0))

        expiry_box = ctk.CTkFrame(date_row, fg_color="transparent")
        expiry_box.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        _label(
            expiry_box,
            "Expiry Time (optional)",
            font=("Segoe UI", 13, "bold"),
        ).pack(anchor="w")
        self.expiry_entry = _entry(
            expiry_box,
            "YYYY-MM-DD HH:MM:SS",
        )
        self.expiry_entry.pack(fill="x", pady=(5, 0))

        button_row = ctk.CTkFrame(wrapper, fg_color="transparent")
        button_row.pack(fill="x", pady=(25, 10))

        ctk.CTkButton(
            button_row,
            text="Cancel",
            fg_color="#475569",
            command=self.destroy,
        ).pack(side="right", padx=(8, 0))

        self.publish_button = ctk.CTkButton(
            button_row,
            text="Publish Now",
            fg_color=GREEN,
            hover_color=GREEN_HOVER,
            command=lambda: self._save(True),
        )
        self.publish_button.pack(side="right", padx=8)

        ctk.CTkButton(
            button_row,
            text="Save Draft" if not announcement_id else "Save Changes",
            fg_color=BLUE,
            hover_color=BLUE_HOVER,
            command=lambda: self._save(False),
        ).pack(side="right")

        self._audience_changed("Everyone")

        if announcement_id:
            self._load_existing()

        self.after(150, self.title_entry.focus_set)

    def _field(self, parent, label, placeholder):
        _label(parent, label, font=("Segoe UI", 13, "bold")).pack(
            anchor="w",
            pady=(8, 5),
        )
        widget = _entry(parent, placeholder)
        widget.pack(fill="x")
        return widget

    def _audience_changed(self, selected):
        targeted = AUDIENCE_OPTIONS[selected] in {
            "BLOCK",
            "FLAT",
            "RESIDENT",
            "SECURITY_STAFF",
        }

        if targeted:
            self.target_label.pack(anchor="w", pady=(14, 5))
            self.target_entry.pack(fill="x")
        else:
            self.target_label.pack_forget()
            self.target_entry.pack_forget()

    def _load_existing(self):
        self.existing = get_announcement_by_id(self.announcement_id)

        if not self.existing:
            messagebox.showerror("Not Found", "Announcement no longer exists.", parent=self)
            self.destroy()
            return

        row = self.existing
        _set_entry(self.title_entry, row[1])
        self.message_box.insert("1.0", row[2] or "")
        self.category_menu.set(row[3] or "GENERAL")
        self.priority_menu.set(row[4] or "NORMAL")

        reverse_audience = {
            value: label
            for label, value in AUDIENCE_OPTIONS.items()
        }
        audience_label = reverse_audience.get(row[5], "Everyone")
        self.audience_menu.set(audience_label)
        self._audience_changed(audience_label)
        _set_entry(self.target_entry, row[6])
        _set_entry(self.publish_entry, row[7])
        _set_entry(self.expiry_entry, row[8])

        if row[9] == "PUBLISHED":
            self.publish_button.configure(text="Save & Republish")

    def _save(self, publish_now):
        audience_type = AUDIENCE_OPTIONS[self.audience_menu.get()]
        target_value = self.target_entry.get().strip() or None
        title = self.title_entry.get().strip()
        message = self.message_box.get("1.0", "end").strip()

        try:
            if self.announcement_id:
                updated = update_announcement(
                    self.announcement_id,
                    title,
                    message,
                    self.category_menu.get(),
                    self.priority_menu.get(),
                    audience_type,
                    target_value,
                    self.publish_entry.get().strip() or None,
                    self.expiry_entry.get().strip() or None,
                )

                if not updated:
                    raise ValueError("Announcement no longer exists.")

                recipient_count = None

                if publish_now:
                    _, recipient_count = publish_announcement(
                        self.announcement_id
                    )

                _audit(
                    "ANNOUNCEMENT_UPDATED",
                    f"Updated announcement: {title}",
                    "ANNOUNCEMENT",
                    self.announcement_id,
                )

                text = "Announcement updated successfully."

                if recipient_count is not None:
                    text += f"\nDelivered to {recipient_count} recipient(s)."

            else:
                status = "PUBLISHED" if publish_now else "DRAFT"
                announcement_id, recipient_count = create_announcement(
                    title,
                    message,
                    self.category_menu.get(),
                    self.priority_menu.get(),
                    audience_type,
                    target_value,
                    self.publish_entry.get().strip() or None,
                    self.expiry_entry.get().strip() or None,
                    status,
                    _manager_id(),
                )

                _audit(
                    "ANNOUNCEMENT_PUBLISHED" if publish_now else "ANNOUNCEMENT_CREATED",
                    f"{status.title()} announcement: {title}",
                    "ANNOUNCEMENT",
                    announcement_id,
                )

                text = (
                    f"Announcement published to {recipient_count} recipient(s)."
                    if publish_now
                    else "Announcement saved as a draft."
                )

            messagebox.showinfo("Success", text, parent=self)
            self.on_saved()
            self.destroy()

        except Exception as error:
            messagebox.showerror("Unable to Save", str(error), parent=self)


class MeetingEditor(ctk.CTkToplevel):
    """Create or edit one society meeting."""

    def __init__(self, parent, on_saved, meeting_id=None):
        super().__init__(parent)

        self.on_saved = on_saved
        self.meeting_id = meeting_id

        self.title("Edit Meeting" if meeting_id else "Schedule Meeting")
        self.geometry("780x850")
        self.minsize(700, 700)
        self.configure(fg_color=BACKGROUND)
        self.transient(parent.winfo_toplevel())
        self.grab_set()

        wrapper = ctk.CTkScrollableFrame(self, fg_color=BACKGROUND)
        wrapper.pack(fill="both", expand=True, padx=18, pady=18)

        _label(
            wrapper,
            "📅 " + ("Edit Meeting" if meeting_id else "Schedule Meeting"),
            font=("Segoe UI", 25, "bold"),
        ).pack(anchor="w", pady=(5, 18))

        self.title_entry = self._field(wrapper, "Meeting Title *", "Meeting title")

        _label(wrapper, "Agenda", font=("Segoe UI", 13, "bold")).pack(
            anchor="w", pady=(12, 5)
        )
        self.agenda_box = ctk.CTkTextbox(
            wrapper,
            height=120,
            fg_color=SURFACE_ALT,
            border_width=1,
            border_color="#485365",
            wrap="word",
        )
        self.agenda_box.pack(fill="x")

        timing = ctk.CTkFrame(wrapper, fg_color="transparent")
        timing.pack(fill="x", pady=(12, 0))
        timing.grid_columnconfigure((0, 1, 2), weight=1)

        self.date_entry = self._grid_field(
            timing, 0, "Date *", "YYYY-MM-DD"
        )
        self.start_entry = self._grid_field(
            timing, 1, "Start Time *", "HH:MM"
        )
        self.end_entry = self._grid_field(
            timing, 2, "End Time", "HH:MM"
        )

        location = ctk.CTkFrame(wrapper, fg_color="transparent")
        location.pack(fill="x", pady=(12, 0))
        location.grid_columnconfigure((0, 1), weight=1)
        self.venue_entry = self._grid_field(
            location, 0, "Venue", "Club House"
        )
        self.link_entry = self._grid_field(
            location, 1, "Online Link", "https://..."
        )

        row = ctk.CTkFrame(wrapper, fg_color="transparent")
        row.pack(fill="x", pady=(14, 0))
        row.grid_columnconfigure((0, 1), weight=1)

        audience_box = ctk.CTkFrame(row, fg_color="transparent")
        audience_box.grid(row=0, column=0, sticky="ew", padx=(0, 6))
        _label(audience_box, "Audience", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        self.audience_menu = ctk.CTkOptionMenu(
            audience_box,
            values=list(AUDIENCE_OPTIONS),
            command=self._audience_changed,
            fg_color=BLUE,
        )
        self.audience_menu.set("Everyone")
        self.audience_menu.pack(fill="x", pady=(5, 0))

        priority_box = ctk.CTkFrame(row, fg_color="transparent")
        priority_box.grid(row=0, column=1, sticky="ew", padx=(6, 0))
        _label(priority_box, "Priority", font=("Segoe UI", 13, "bold")).pack(anchor="w")
        self.priority_menu = ctk.CTkOptionMenu(
            priority_box,
            values=["LOW", "NORMAL", "HIGH", "URGENT"],
            fg_color=PURPLE,
        )
        self.priority_menu.set("NORMAL")
        self.priority_menu.pack(fill="x", pady=(5, 0))

        self.target_label = _label(
            wrapper,
            "Audience Target",
            font=("Segoe UI", 13, "bold"),
        )
        self.target_entry = _entry(
            wrapper,
            "Block, flat number, resident ID or staff ID",
        )

        button_row = ctk.CTkFrame(wrapper, fg_color="transparent")
        button_row.pack(fill="x", pady=(25, 10))
        ctk.CTkButton(
            button_row,
            text="Cancel",
            fg_color="#475569",
            command=self.destroy,
        ).pack(side="right", padx=(8, 0))
        ctk.CTkButton(
            button_row,
            text="Save Meeting",
            fg_color=GREEN,
            hover_color=GREEN_HOVER,
            command=self._save,
        ).pack(side="right")

        self._audience_changed("Everyone")

        if meeting_id:
            self._load_existing()
        else:
            _set_entry(self.date_entry, datetime.now().strftime("%Y-%m-%d"))

        self.after(150, self.title_entry.focus_set)

    def _field(self, parent, label, placeholder):
        _label(parent, label, font=("Segoe UI", 13, "bold")).pack(
            anchor="w", pady=(8, 5)
        )
        widget = _entry(parent, placeholder)
        widget.pack(fill="x")
        return widget

    def _grid_field(self, parent, column, label, placeholder):
        box = ctk.CTkFrame(parent, fg_color="transparent")
        box.grid(row=0, column=column, sticky="ew", padx=6)
        _label(box, label, font=("Segoe UI", 13, "bold")).pack(anchor="w")
        widget = _entry(box, placeholder)
        widget.pack(fill="x", pady=(5, 0))
        return widget

    def _audience_changed(self, selected):
        targeted = AUDIENCE_OPTIONS[selected] in {
            "BLOCK", "FLAT", "RESIDENT", "SECURITY_STAFF"
        }
        if targeted:
            self.target_label.pack(anchor="w", pady=(14, 5))
            self.target_entry.pack(fill="x")
        else:
            self.target_label.pack_forget()
            self.target_entry.pack_forget()

    def _load_existing(self):
        row = get_meeting_by_id(self.meeting_id)

        if not row:
            messagebox.showerror("Not Found", "Meeting no longer exists.", parent=self)
            self.destroy()
            return

        _set_entry(self.title_entry, row[1])
        self.agenda_box.insert("1.0", row[2] or "")
        _set_entry(self.date_entry, row[3])
        _set_entry(self.start_entry, row[4])
        _set_entry(self.end_entry, row[5])
        _set_entry(self.venue_entry, row[6])
        _set_entry(self.link_entry, row[7])
        reverse = {value: label for label, value in AUDIENCE_OPTIONS.items()}
        audience_label = reverse.get(row[8], "Everyone")
        self.audience_menu.set(audience_label)
        self._audience_changed(audience_label)
        _set_entry(self.target_entry, row[9])
        self.priority_menu.set(row[10] or "NORMAL")

    def _save(self):
        audience = AUDIENCE_OPTIONS[self.audience_menu.get()]
        title = self.title_entry.get().strip()

        try:
            values = (
                title,
                self.agenda_box.get("1.0", "end").strip(),
                self.date_entry.get().strip(),
                self.start_entry.get().strip(),
                self.end_entry.get().strip() or None,
                self.venue_entry.get().strip() or None,
                self.link_entry.get().strip() or None,
                audience,
                self.target_entry.get().strip() or None,
                self.priority_menu.get(),
            )

            if self.meeting_id:
                changed, participants = update_meeting(
                    self.meeting_id,
                    *values,
                )
                if not changed:
                    raise ValueError("Meeting no longer exists.")
                meeting_id = self.meeting_id
                action = "MEETING_UPDATED"
            else:
                meeting_id, participants = create_meeting(
                    *values,
                    created_by=_manager_id(),
                )
                action = "MEETING_SCHEDULED"

            _audit(
                action,
                f"{action.replace('_', ' ').title()}: {title}",
                "MEETING",
                meeting_id,
            )
            messagebox.showinfo(
                "Meeting Saved",
                f"Meeting saved and {participants} participant(s) invited.",
                parent=self,
            )
            self.on_saved()
            self.destroy()

        except Exception as error:
            messagebox.showerror("Unable to Save", str(error), parent=self)


class CommunicationManagement(ctk.CTkFrame):
    """Manager communication dashboard embedded in the main content frame."""

    def __init__(self, parent):
        super().__init__(parent, fg_color=BACKGROUND)

        self.announcement_status = "ALL"
        self.meeting_status = "ALL"

        self._build_header()

        self.tabs = ctk.CTkTabview(
            self,
            fg_color=SURFACE,
            segmented_button_selected_color=BLUE,
            segmented_button_selected_hover_color=BLUE_HOVER,
        )
        self.tabs.pack(fill="both", expand=True, padx=22, pady=(0, 22))

        self.announcement_tab = self.tabs.add("📢 Announcements")
        self.meeting_tab = self.tabs.add("📅 Meetings")

        self._build_announcement_tab()
        self._build_meeting_tab()
        self.refresh_all()
        apply_button_consistency(self)

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=25, pady=(20, 14))

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left")
        _label(
            title_box,
            "📣 Society Communication Center",
            font=FONTS["page_title"],
        ).pack(anchor="w")
        _label(
            title_box,
            "Create announcements and schedule meetings for residents and security staff.",
            text_color=MUTED,
            font=FONTS["body"],
        ).pack(anchor="w", pady=(4, 0))

        ctk.CTkButton(
            header,
            text="↻ Refresh",
            width=110,
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["card_hover"],
            command=self.refresh_all,
        ).pack(side="right", pady=8)

    def _build_announcement_tab(self):
        controls = ctk.CTkFrame(self.announcement_tab, fg_color="transparent")
        controls.pack(fill="x", padx=12, pady=(12, 8))

        self.announcement_search = _entry(
            controls,
            "Search announcements...",
            width=280,
        )
        self.announcement_search.pack(side="left", padx=(0, 8))
        self.announcement_search.bind(
            "<Return>",
            lambda event: self.load_announcements(),
        )

        ctk.CTkButton(
            controls,
            text="Search",
            width=85,
            command=self.load_announcements,
        ).pack(side="left", padx=(0, 8))

        self.announcement_filter = ctk.CTkOptionMenu(
            controls,
            values=["ALL", "DRAFT", "PUBLISHED", "ARCHIVED"],
            width=140,
            command=lambda value: self.load_announcements(),
        )
        self.announcement_filter.set("ALL")
        self.announcement_filter.pack(side="left")

        ctk.CTkButton(
            controls,
            text="＋ New Announcement",
            width=170,
            fg_color=GREEN,
            hover_color=GREEN_HOVER,
            command=lambda: AnnouncementEditor(
                self,
                self.refresh_all,
            ),
        ).pack(side="right")

        self.announcement_summary = _label(
            self.announcement_tab,
            "All: 0  •  Draft: 0  •  Published: 0  •  Archived: 0",
            text_color=MUTED,
            font=("Segoe UI", 13, "bold"),
        )
        self.announcement_summary.pack(anchor="w", padx=16, pady=(2, 8))

        self.announcement_list = ctk.CTkScrollableFrame(
            self.announcement_tab,
            fg_color="transparent",
        )
        self.announcement_list.pack(
            fill="both",
            expand=True,
            padx=10,
            pady=(0, 10),
        )

    def _build_meeting_tab(self):
        controls = ctk.CTkFrame(self.meeting_tab, fg_color="transparent")
        controls.pack(fill="x", padx=12, pady=(12, 8))

        self.meeting_search = _entry(
            controls,
            "Search meetings...",
            width=280,
        )
        self.meeting_search.pack(side="left", padx=(0, 8))
        self.meeting_search.bind(
            "<Return>",
            lambda event: self.load_meetings(),
        )

        ctk.CTkButton(
            controls,
            text="Search",
            width=85,
            command=self.load_meetings,
        ).pack(side="left", padx=(0, 8))

        self.meeting_filter = ctk.CTkOptionMenu(
            controls,
            values=["ALL", "SCHEDULED", "CANCELLED", "COMPLETED"],
            width=140,
            command=lambda value: self.load_meetings(),
        )
        self.meeting_filter.set("ALL")
        self.meeting_filter.pack(side="left")

        ctk.CTkButton(
            controls,
            text="＋ Schedule Meeting",
            width=170,
            fg_color=GREEN,
            hover_color=GREEN_HOVER,
            command=lambda: MeetingEditor(
                self,
                self.refresh_all,
            ),
        ).pack(side="right")

        self.meeting_summary = _label(
            self.meeting_tab,
            "All: 0  •  Scheduled: 0  •  Today: 0  •  Completed: 0  •  Cancelled: 0",
            text_color=MUTED,
            font=("Segoe UI", 13, "bold"),
        )
        self.meeting_summary.pack(anchor="w", padx=16, pady=(2, 8))

        self.meeting_list = ctk.CTkScrollableFrame(
            self.meeting_tab,
            fg_color="transparent",
        )
        self.meeting_list.pack(
            fill="both",
            expand=True,
            padx=10,
            pady=(0, 10),
        )

    def refresh_all(self):
        self.load_announcements()
        self.load_meetings()

    def load_announcements(self):
        for widget in self.announcement_list.winfo_children():
            widget.destroy()

        try:
            counts = announcement_counts()
            self.announcement_summary.configure(
                text=(
                    f"All: {counts['ALL']}  •  Draft: {counts['DRAFT']}  •  "
                    f"Published: {counts['PUBLISHED']}  •  Archived: {counts['ARCHIVED']}"
                )
            )
            rows = get_all_announcements(
                self.announcement_filter.get(),
                self.announcement_search.get().strip(),
            )
        except Exception as error:
            messagebox.showerror("Database Error", str(error))
            return

        if not rows:
            self._empty(self.announcement_list, "No announcements found.")
            return

        for row in rows:
            self._announcement_card(row)

    def _announcement_card(self, row):
        (
            announcement_id, title, category, priority, audience,
            target, publish_time, expiry_time, status, created_time,
            manager_name, recipients, reads,
        ) = row

        card = ctk.CTkFrame(self.announcement_list, **frame_style("card"))
        card.pack(fill="x", padx=8, pady=7)

        accent_color = {
            "URGENT": RED,
            "HIGH": AMBER,
            "NORMAL": BLUE,
            "LOW": "#64748B",
        }.get(priority, BLUE)
        ctk.CTkFrame(card, width=7, fg_color=accent_color).pack(
            side="left", fill="y"
        )

        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(side="left", fill="both", expand=True, padx=15, pady=12)
        _label(body, f"📢 {title}", font=("Segoe UI", 17, "bold")).pack(anchor="w")
        target_text = f" • Target: {target}" if target else ""
        _label(
            body,
            f"{category} • {priority} • {audience}{target_text}",
            text_color=MUTED,
        ).pack(anchor="w", pady=(4, 0))
        _label(
            body,
            f"Status: {status} • Recipients: {recipients} • Read: {reads} • By: {manager_name}",
            text_color="#CBD5E1",
        ).pack(anchor="w", pady=(3, 0))
        _label(
            body,
            f"Published: {publish_time or '-'} • Expires: {expiry_time or '-'} • Created: {created_time or '-'}",
            text_color=MUTED,
            font=("Segoe UI", 11),
        ).pack(anchor="w", pady=(3, 0))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(side="right", padx=12, pady=10)

        if status != "ARCHIVED":
            ctk.CTkButton(
                actions,
                text="Edit",
                width=82,
                command=lambda: AnnouncementEditor(
                    self,
                    self.refresh_all,
                    announcement_id,
                ),
            ).pack(pady=3)

        if status == "DRAFT":
            ctk.CTkButton(
                actions,
                text="Publish",
                width=82,
                fg_color=GREEN,
                command=lambda: self._publish(announcement_id, title),
            ).pack(pady=3)

        if status == "PUBLISHED":
            ctk.CTkButton(
                actions,
                text="Archive",
                width=82,
                fg_color=AMBER,
                command=lambda: self._archive(announcement_id, title),
            ).pack(pady=3)

        ctk.CTkButton(
            actions,
            text="Delete",
            width=82,
            fg_color=RED,
            hover_color=RED_HOVER,
            command=lambda: self._delete_announcement(announcement_id, title),
        ).pack(pady=3)

    def _publish(self, announcement_id, title):
        try:
            changed, recipients = publish_announcement(announcement_id)
            if not changed:
                raise ValueError("Announcement no longer exists.")
            _audit(
                "ANNOUNCEMENT_PUBLISHED",
                f"Published announcement: {title}",
                "ANNOUNCEMENT",
                announcement_id,
            )
            messagebox.showinfo(
                "Published",
                f"Announcement delivered to {recipients} recipient(s).",
            )
            self.refresh_all()
        except Exception as error:
            messagebox.showerror("Publish Failed", str(error))

    def _archive(self, announcement_id, title):
        if not messagebox.askyesno("Archive", f"Archive '{title}'?"):
            return
        try:
            archive_announcement(announcement_id)
            _audit(
                "ANNOUNCEMENT_ARCHIVED",
                f"Archived announcement: {title}",
                "ANNOUNCEMENT",
                announcement_id,
            )
            self.refresh_all()
        except Exception as error:
            messagebox.showerror("Archive Failed", str(error))

    def _delete_announcement(self, announcement_id, title):
        if not messagebox.askyesno(
            "Delete Announcement",
            f"Permanently delete '{title}'?",
        ):
            return
        try:
            if delete_announcement(announcement_id):
                _audit(
                    "ANNOUNCEMENT_DELETED",
                    f"Deleted announcement: {title}",
                    "ANNOUNCEMENT",
                    announcement_id,
                )
            self.refresh_all()
        except Exception as error:
            messagebox.showerror("Delete Failed", str(error))

    def load_meetings(self):
        for widget in self.meeting_list.winfo_children():
            widget.destroy()

        try:
            counts = meeting_counts()
            self.meeting_summary.configure(
                text=(
                    f"All: {counts['ALL']}  •  Scheduled: {counts['SCHEDULED']}  •  "
                    f"Today: {counts['TODAY']}  •  Completed: {counts['COMPLETED']}  •  "
                    f"Cancelled: {counts['CANCELLED']}"
                )
            )
            rows = get_all_meetings(
                self.meeting_filter.get(),
                self.meeting_search.get().strip(),
            )
        except Exception as error:
            messagebox.showerror("Database Error", str(error))
            return

        if not rows:
            self._empty(self.meeting_list, "No meetings found.")
            return

        for row in rows:
            self._meeting_card(row)

    def _meeting_card(self, row):
        (
            meeting_id, title, meeting_date, start_time, end_time,
            venue, audience, target, priority, status, created_time,
            manager_name, participants, accepted, declined, pending,
        ) = row

        card = ctk.CTkFrame(self.meeting_list, **frame_style("card"))
        card.pack(fill="x", padx=8, pady=7)

        accent = {
            "SCHEDULED": GREEN,
            "COMPLETED": BLUE,
            "CANCELLED": RED,
        }.get(status, BLUE)
        ctk.CTkFrame(card, width=7, fg_color=accent).pack(
            side="left", fill="y"
        )

        body = ctk.CTkFrame(card, fg_color="transparent")
        body.pack(side="left", fill="both", expand=True, padx=15, pady=12)
        _label(body, f"📅 {title}", font=("Segoe UI", 17, "bold")).pack(anchor="w")
        _label(
            body,
            f"{meeting_date} • {start_time} - {end_time or '-'} • {venue or 'Online'}",
            text_color="#CBD5E1",
        ).pack(anchor="w", pady=(4, 0))
        target_text = f" • Target: {target}" if target else ""
        _label(
            body,
            f"{priority} • {audience}{target_text} • Status: {status}",
            text_color=MUTED,
        ).pack(anchor="w", pady=(3, 0))
        _label(
            body,
            f"Invited: {participants or 0} • Accepted: {accepted or 0} • "
            f"Declined: {declined or 0} • Pending: {pending or 0} • By: {manager_name}",
            text_color=MUTED,
            font=("Segoe UI", 12),
        ).pack(anchor="w", pady=(3, 0))

        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(side="right", padx=12, pady=10)

        ctk.CTkButton(
            actions,
            text="Participants",
            width=105,
            fg_color=PURPLE,
            command=lambda: self._show_participants(meeting_id, title),
        ).pack(pady=3)

        if status == "SCHEDULED":
            ctk.CTkButton(
                actions,
                text="Edit",
                width=105,
                command=lambda: MeetingEditor(
                    self,
                    self.refresh_all,
                    meeting_id,
                ),
            ).pack(pady=3)
            ctk.CTkButton(
                actions,
                text="Complete",
                width=105,
                fg_color=GREEN,
                command=lambda: self._complete(meeting_id, title),
            ).pack(pady=3)
            ctk.CTkButton(
                actions,
                text="Cancel",
                width=105,
                fg_color=AMBER,
                command=lambda: self._cancel(meeting_id, title),
            ).pack(pady=3)

        ctk.CTkButton(
            actions,
            text="Delete",
            width=105,
            fg_color=RED,
            hover_color=RED_HOVER,
            command=lambda: self._delete_meeting(meeting_id, title),
        ).pack(pady=3)

    def _show_participants(self, meeting_id, title):
        try:
            rows = get_meeting_participants(meeting_id)
        except Exception as error:
            messagebox.showerror("Unable to Load", str(error))
            return

        window = ctk.CTkToplevel(self)
        window.title(f"Meeting Participants - {title}")
        window.geometry("760x580")
        window.configure(fg_color=BACKGROUND)
        window.transient(self.winfo_toplevel())

        _label(
            window,
            f"👥 Participants — {title}",
            font=("Segoe UI", 22, "bold"),
        ).pack(anchor="w", padx=22, pady=(20, 10))

        container = ctk.CTkScrollableFrame(window, fg_color=SURFACE)
        container.pack(fill="both", expand=True, padx=20, pady=(0, 20))

        if not rows:
            self._empty(container, "No participants were invited.")
            return

        for row in rows:
            (
                participant_row_id, participant_type, participant_id,
                name, flat, response, note, invitation_read, responded_time,
            ) = row
            card = ctk.CTkFrame(container, fg_color=SURFACE_ALT)
            card.pack(fill="x", padx=7, pady=6)
            _label(
                card,
                f"{name} • {participant_type.replace('_', ' ').title()} • ID {participant_id}",
                font=("Segoe UI", 14, "bold"),
            ).pack(anchor="w", padx=14, pady=(10, 2))
            _label(
                card,
                f"Flat: {flat} • Response: {response} • Invitation read: "
                f"{'Yes' if invitation_read else 'No'} • Responded: {responded_time or '-'}",
                text_color=MUTED,
            ).pack(anchor="w", padx=14, pady=(0, 2))
            if note:
                _label(card, f"Note: {note}", text_color=MUTED).pack(
                    anchor="w", padx=14, pady=(0, 10)
                )
            else:
                ctk.CTkFrame(card, height=7, fg_color="transparent").pack()

    def _cancel(self, meeting_id, title):
        dialog = ctk.CTkInputDialog(
            text="Reason for cancellation (optional):",
            title="Cancel Meeting",
        )
        reason = dialog.get_input()
        if reason is None:
            return
        try:
            if not cancel_meeting(meeting_id, reason):
                raise ValueError("Only scheduled meetings can be cancelled.")
            _audit(
                "MEETING_CANCELLED",
                f"Cancelled meeting: {title}. Reason: {reason or '-'}",
                "MEETING",
                meeting_id,
            )
            self.refresh_all()
        except Exception as error:
            messagebox.showerror("Cancellation Failed", str(error))

    def _complete(self, meeting_id, title):
        dialog = ctk.CTkInputDialog(
            text="Completion notes (optional):",
            title="Complete Meeting",
        )
        notes = dialog.get_input()
        if notes is None:
            return
        try:
            if not complete_meeting(meeting_id, notes):
                raise ValueError("Only scheduled meetings can be completed.")
            _audit(
                "MEETING_COMPLETED",
                f"Completed meeting: {title}",
                "MEETING",
                meeting_id,
            )
            self.refresh_all()
        except Exception as error:
            messagebox.showerror("Completion Failed", str(error))

    def _delete_meeting(self, meeting_id, title):
        if not messagebox.askyesno(
            "Delete Meeting",
            f"Permanently delete '{title}' and all responses?",
        ):
            return
        try:
            if delete_meeting(meeting_id):
                _audit(
                    "MEETING_DELETED",
                    f"Deleted meeting: {title}",
                    "MEETING",
                    meeting_id,
                )
            self.refresh_all()
        except Exception as error:
            messagebox.showerror("Delete Failed", str(error))

    @staticmethod
    def _empty(parent, text):
        _label(
            parent,
            text,
            text_color=MUTED,
            font=("Segoe UI", 16),
        ).pack(pady=45)


def show_communication_management(parent):
    """Clear the manager content frame and open Communication Center."""

    for widget in parent.winfo_children():
        widget.destroy()

    page = CommunicationManagement(parent)
    page.pack(fill="both", expand=True)


# Compatibility aliases for existing sidebar naming styles.
show_society_communications = show_communication_management
show_announcement_meeting_management = show_communication_management


if __name__ == "__main__":
    app = ctk.CTk()
    app.title("Sentinel AI - Society Communication Center")
    app.geometry("1280x820")
    show_communication_management(app)
    app.mainloop()
