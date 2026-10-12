"""Security Staff announcement inbox and meeting invitation page."""

from tkinter import messagebox

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES

from database.communication_db import (
    SECURITY_STAFF,
    communication_counts_for_recipient,
    get_recipient_announcements,
    get_recipient_meetings,
    mark_all_announcements_read,
    mark_announcement_read,
    mark_meeting_invitation_read,
    respond_to_meeting,
)


BACKGROUND = COLORS["app_bg"]
SURFACE = COLORS["surface"]
CARD = COLORS["surface_alt"]
TEXT = COLORS["text"]
MUTED = COLORS["text_muted"]
BLUE = COLORS["primary"]
GREEN = COLORS["success"]
RED = COLORS["danger"]
AMBER = COLORS["warning"]
PURPLE = COLORS["resident"]


def _label(parent, text, **kwargs):
    options = {
        "text": text,
        "text_color": TEXT,
        "font": ("Segoe UI", 13),
    }
    options.update(kwargs)
    return ctk.CTkLabel(parent, **options)


def _session_value(session, keys, tuple_index=None, default=None):
    if isinstance(session, dict):
        for key in keys:
            value = session.get(key)
            if value is not None:
                return value

    if (
        tuple_index is not None
        and isinstance(session, (tuple, list))
        and len(session) > tuple_index
    ):
        value = session[tuple_index]
        if value is not None:
            return value

    return default


def _log_staff_activity(
    staff_session,
    action_type,
    details,
    target_type=None,
    target_id=None,
    result="SUCCESS",
):
    """Write staff activity while supporting existing logger signatures."""

    try:
        from database import security_staff_activity_db

        logger = getattr(
            security_staff_activity_db,
            "log_security_staff_activity",
            None,
        )

        if logger is None:
            return

        staff_id = _session_value(
            staff_session,
            ("staff_id", "id"),
            0,
        )
        staff_name = _session_value(
            staff_session,
            ("staff_name", "name", "full_name"),
            1,
            "Security Staff",
        )
        gate = _session_value(
            staff_session,
            ("gate", "gate_name", "assigned_gate"),
            None,
            "Main Gate",
        )

        try:
            logger(
                staff_id=staff_id,
                staff_name=staff_name,
                action_type=action_type,
                action_details=details,
                gate=gate,
                target_type=target_type,
                target_id=target_id,
                result=result,
            )
            return
        except TypeError:
            pass

        logger(
            staff_id,
            staff_name,
            action_type,
            details,
            gate,
            target_type,
            target_id,
            result,
        )

    except Exception as error:
        print("Security staff communication activity error:", error)


class StaffResponseDialog(ctk.CTkToplevel):

    def __init__(self, parent, title, response, callback):
        super().__init__(parent, fg_color=COLORS["app_bg"])

        self.response = response
        self.callback = callback
        color = {
            "ACCEPTED": GREEN,
            "DECLINED": RED,
            "TENTATIVE": AMBER,
        }.get(response, BLUE)

        self.title("Meeting Response")
        self.geometry("500x440")
        self.resizable(False, False)
        self.configure(fg_color=BACKGROUND)
        self.transient(parent.winfo_toplevel())
        self.grab_set()

        _label(
            self,
            response.title(),
            font=FONTS["section_title"],
            text_color=color,
        ).pack(pady=(24, 7))
        _label(
            self,
            title,
            font=FONTS["card_title"],
            wraplength=430,
        ).pack(padx=25, pady=(0, 17))
        _label(
            self,
            "Optional response note",
            font=FONTS["body_bold"],
        ).pack(anchor="w", padx=30, pady=(0, 5))

        self.note = ctk.CTkTextbox(
            self,
            height=110,
            fg_color=CARD,
            border_width=1,
            border_color=COLORS["border"],
            wrap="word",
            text_color=COLORS["text"],
            font=FONTS["body"],
        )
        self.note.pack(fill="x", padx=30)

        buttons = ctk.CTkFrame(self, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        buttons.pack(fill="x", padx=30, pady=20)
        ctk.CTkButton(
            buttons,
            text="Cancel",
            width=105,
            fg_color=COLORS["border"],
            command=self.destroy,
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right", padx=(8, 0))
        ctk.CTkButton(
            buttons,
            text="Confirm",
            width=130,
            fg_color=color,
            command=self._confirm,
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right")

    def _confirm(self):
        self.callback(
            self.response,
            self.note.get("1.0", "end").strip(),
        )
        self.destroy()


class SecurityStaffCommunications(ctk.CTkFrame):

    def __init__(self, parent, staff_session, back_callback=None):
        super().__init__(parent, fg_color=BACKGROUND)

        self.parent_frame = parent
        self.staff_session = staff_session
        self.back_callback = back_callback
        self.staff_id = _session_value(
            staff_session,
            ("staff_id", "id"),
            0,
        )
        self.staff_name = _session_value(
            staff_session,
            ("staff_name", "name", "full_name"),
            1,
            "Security Staff",
        )
        self.gate = _session_value(
            staff_session,
            ("gate", "gate_name", "assigned_gate"),
            None,
            "Main Gate",
        )

        if self.staff_id is None:
            raise ValueError("Security staff session is invalid.")

        self.unread_only = ctk.BooleanVar(value=False)
        self.upcoming_only = ctk.BooleanVar(value=False)

        self._build_header()

        self.tabs = ctk.CTkTabview(
            self,
            fg_color=SURFACE,
            segmented_button_selected_color=BLUE,
            text_color=COLORS["text"],
            segmented_button_fg_color=COLORS["surface_alt"],
            segmented_button_unselected_color=COLORS["surface_alt"],
            segmented_button_unselected_hover_color=COLORS["card_hover"],
        )
        self.tabs.pack(fill="both", expand=True, padx=24, pady=(0, 22))

        self.announcement_tab = self.tabs.add("📢 Announcements")
        self.meeting_tab = self.tabs.add("📅 Meetings")
        self._build_announcement_tab()
        self._build_meeting_tab()
        self.refresh_all()

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent",
                     corner_radius=SIZES["corner"],
                 )
        header.pack(fill="x", padx=26, pady=(20, 14))

        text = ctk.CTkFrame(header, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        text.pack(side="left")
        _label(
            text,
            "🛡 Staff Communications",
            font=FONTS["page_title"],
        ).pack(anchor="w")
        _label(
            text,
            f"{self.staff_name} • {self.gate}",
            text_color=MUTED,
            font=FONTS["body"],
        ).pack(anchor="w", pady=(4, 0))

        ctk.CTkButton(
            header,
            text="← Back to Staff Portal",
            width=190,
            fg_color=COLORS["border"],
            command=self.go_back,
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right", padx=(8, 0), pady=8)
        ctk.CTkButton(
            header,
            text="↻ Refresh",
            width=105,
            command=self.refresh_all,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right", pady=8)

    def _build_announcement_tab(self):
        bar = ctk.CTkFrame(self.announcement_tab, fg_color="transparent",
                  corner_radius=SIZES["corner"],
              )
        bar.pack(fill="x", padx=12, pady=(12, 8))
        self.announcement_badge = _label(
            bar,
            "0 unread",
            font=FONTS["body_bold"],
            text_color=COLORS["primary"],
        )
        self.announcement_badge.pack(side="left", padx=(2, 18))
        ctk.CTkCheckBox(
            bar,
            text="Unread only",
            variable=self.unread_only,
            command=self.load_announcements,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            font=FONTS["body"],
        ).pack(side="left")
        ctk.CTkButton(
            bar,
            text="✓ Mark All Read",
            width=145,
            fg_color=GREEN,
            command=self.mark_all_read,
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right")

        self.announcement_list = ctk.CTkScrollableFrame(
            self.announcement_tab,
            fg_color=BACKGROUND,
            corner_radius=SIZES["corner"],
            border_width=1,
            border_color=COLORS["border_soft"],
        )
        self.announcement_list.pack(
            fill="both", expand=True, padx=10, pady=(0, 10)
        )

    def _build_meeting_tab(self):
        bar = ctk.CTkFrame(self.meeting_tab, fg_color="transparent",
                  corner_radius=SIZES["corner"],
              )
        bar.pack(fill="x", padx=12, pady=(12, 8))
        self.meeting_badge = _label(
            bar,
            "0 new invitations",
            font=FONTS["body_bold"],
            text_color=COLORS["resident"],
        )
        self.meeting_badge.pack(side="left", padx=(2, 18))
        ctk.CTkCheckBox(
            bar,
            text="Upcoming only",
            variable=self.upcoming_only,
            command=self.load_meetings,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            font=FONTS["body"],
        ).pack(side="left")

        self.meeting_list = ctk.CTkScrollableFrame(
            self.meeting_tab,
            fg_color=BACKGROUND,
            corner_radius=SIZES["corner"],
            border_width=1,
            border_color=COLORS["border_soft"],
        )
        self.meeting_list.pack(
            fill="both", expand=True, padx=10, pady=(0, 10)
        )

    def refresh_all(self):
        try:
            counts = communication_counts_for_recipient(
                SECURITY_STAFF,
                self.staff_id,
            )
            self.announcement_badge.configure(
                text=f"{counts['UNREAD_ANNOUNCEMENTS']} unread"
            )
            self.meeting_badge.configure(
                text=f"{counts['UNREAD_MEETINGS']} new invitation(s)"
            )
            self.load_announcements(False)
            self.load_meetings(False)
        except Exception as error:
            messagebox.showerror("Communication Error", str(error))

    def load_announcements(self, update_badge=True):
        self._clear(self.announcement_list)
        try:
            rows = get_recipient_announcements(
                SECURITY_STAFF,
                self.staff_id,
                self.unread_only.get(),
            )
            if update_badge:
                count = communication_counts_for_recipient(
                    SECURITY_STAFF, self.staff_id
                )["UNREAD_ANNOUNCEMENTS"]
                self.announcement_badge.configure(text=f"{count} unread")
        except Exception as error:
            messagebox.showerror("Unable to Load", str(error))
            return

        if not rows:
            self._empty(
                self.announcement_list,
                "No unread announcements."
                if self.unread_only.get()
                else "No staff announcements available.",
            )
            return

        for row in rows:
            self._announcement_card(row)

    def _announcement_card(self, row):
        (
            item_id, title, message, category, priority, audience,
            publish_time, expiry_time, is_read, read_time, created_time,
        ) = row
        frame = ctk.CTkFrame(
            self.announcement_list,
            fg_color=CARD,
            corner_radius=14,
            border_width=1 if not is_read else 0,
            border_color=COLORS["primary"],
        )
        frame.pack(fill="x", padx=8, pady=7)
        color = {
            "URGENT": RED,
            "HIGH": AMBER,
            "NORMAL": BLUE,
            "LOW": COLORS["text_muted"],
        }.get(priority, BLUE)
        ctk.CTkFrame(frame, width=7, fg_color=color,
            corner_radius=SIZES["corner"],
        ).pack(
            side="left", fill="y"
        )
        body = ctk.CTkFrame(frame, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        body.pack(side="left", fill="both", expand=True, padx=16, pady=13)
        heading = f"📢 {title}" + ("   🔵 NEW" if not is_read else "")
        _label(body, heading, font=FONTS["card_title"]).pack(anchor="w")
        _label(
            body,
            f"{category} • {priority} • Published: {publish_time or created_time or '-'}",
            text_color=MUTED,
            font=FONTS["body"],
        ).pack(anchor="w", pady=(4, 8))
        _label(
            body,
            message,
            justify="left",
            anchor="w",
            wraplength=760,
            font=FONTS["body"],
        ).pack(anchor="w")
        if expiry_time:
            _label(
                body,
                f"Available until: {expiry_time}",
                text_color=MUTED,
                font=FONTS["caption"],
            ).pack(anchor="w", pady=(7, 0))
        if not is_read:
            ctk.CTkButton(
                frame,
                text="✓ Mark Read",
                width=110,
                fg_color=GREEN,
                command=lambda: self.mark_one_read(item_id, title),
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(side="right", padx=15, pady=15)

    def mark_one_read(self, item_id, title):
        try:
            if mark_announcement_read(
                item_id, SECURITY_STAFF, self.staff_id
            ):
                _log_staff_activity(
                    self.staff_session,
                    "ANNOUNCEMENT_READ",
                    f"Read staff announcement: {title}",
                    "ANNOUNCEMENT",
                    item_id,
                )
            self.refresh_all()
        except Exception as error:
            messagebox.showerror("Unable to Update", str(error))

    def mark_all_read(self):
        try:
            changed = mark_all_announcements_read(
                SECURITY_STAFF, self.staff_id
            )
            if changed:
                _log_staff_activity(
                    self.staff_session,
                    "ANNOUNCEMENTS_READ",
                    f"Marked {changed} staff announcement(s) read",
                    "ANNOUNCEMENT",
                    None,
                )
                messagebox.showinfo(
                    "Announcements",
                    f"{changed} announcement(s) marked as read.",
                )
            self.refresh_all()
        except Exception as error:
            messagebox.showerror("Unable to Update", str(error))

    def load_meetings(self, update_badge=True):
        self._clear(self.meeting_list)
        try:
            rows = get_recipient_meetings(
                SECURITY_STAFF,
                self.staff_id,
                self.upcoming_only.get(),
            )
            if update_badge:
                count = communication_counts_for_recipient(
                    SECURITY_STAFF, self.staff_id
                )["UNREAD_MEETINGS"]
                self.meeting_badge.configure(
                    text=f"{count} new invitation(s)"
                )
        except Exception as error:
            messagebox.showerror("Unable to Load", str(error))
            return

        if not rows:
            self._empty(
                self.meeting_list,
                "No upcoming staff meetings."
                if self.upcoming_only.get()
                else "No meeting invitations available.",
            )
            return

        for row in rows:
            self._meeting_card(row)

    def _meeting_card(self, row):
        (
            meeting_id, title, agenda, date, start, end, venue, link,
            priority, status, cancel_reason, response, response_note,
            is_read, read_time, responded_time,
        ) = row
        frame = ctk.CTkFrame(
            self.meeting_list,
            fg_color=CARD,
            corner_radius=14,
            border_width=1 if not is_read else 0,
            border_color=COLORS["resident"],
        )
        frame.pack(fill="x", padx=8, pady=7)
        color = {
            "SCHEDULED": GREEN,
            "COMPLETED": BLUE,
            "CANCELLED": RED,
        }.get(status, BLUE)
        ctk.CTkFrame(frame, width=7, fg_color=color,
            corner_radius=SIZES["corner"],
        ).pack(
            side="left", fill="y"
        )
        body = ctk.CTkFrame(frame, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        body.pack(side="left", fill="both", expand=True, padx=16, pady=13)
        heading = f"📅 {title}" + ("   🟣 NEW" if not is_read else "")
        _label(body, heading, font=FONTS["card_title"]).pack(anchor="w")
        _label(
            body,
            f"{date} • {start} - {end or '-'} • {venue or 'Online'}",
            text_color=COLORS["text_secondary"],
            font=FONTS["body_bold"],
        ).pack(anchor="w", pady=(5, 3))
        if link:
            _label(body, f"Link: {link}", text_color=COLORS["primary"]).pack(anchor="w")
        if agenda:
            _label(
                body,
                f"Agenda: {agenda}",
                wraplength=720,
                justify="left",
            ).pack(anchor="w", pady=(5, 2))
        response_color = {
            "ACCEPTED": GREEN,
            "DECLINED": RED,
            "TENTATIVE": AMBER,
        }.get(response, MUTED)
        _label(
            body,
            f"Priority: {priority} • Meeting: {status} • Response: {response}",
            text_color=response_color,
            font=FONTS["body_bold"],
        ).pack(anchor="w", pady=(5, 0))
        if cancel_reason:
            _label(
                body,
                f"Cancellation reason: {cancel_reason}",
                text_color=COLORS["danger"],
            ).pack(anchor="w", pady=(4, 0))
        if response_note:
            _label(
                body,
                f"Your note: {response_note}",
                text_color=MUTED,
            ).pack(anchor="w", pady=(4, 0))

        actions = ctk.CTkFrame(frame, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        actions.pack(side="right", padx=13, pady=12)
        if not is_read:
            ctk.CTkButton(
                actions,
                text="Mark Viewed",
                width=112,
                fg_color=PURPLE,
                command=lambda: self.mark_invitation_read(
                    meeting_id, title
                ),
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(pady=3)
        if status == "SCHEDULED":
            for text, response_value, button_color in (
                ("✓ Accept", "ACCEPTED", GREEN),
                ("? Tentative", "TENTATIVE", AMBER),
                ("✕ Decline", "DECLINED", RED),
            ):
                ctk.CTkButton(
                    actions,
                    text=text,
                    width=112,
                    fg_color=button_color,
                    command=lambda value=response_value: self.open_response(
                        meeting_id, title, value
                    ),
                    hover_color=COLORS["primary_hover"],
                    text_color=COLORS["text"],
                    font=FONTS["button"],
                    corner_radius=10,
                    height=SIZES["button_height"],
                ).pack(pady=3)

    def mark_invitation_read(self, meeting_id, title):
        try:
            if mark_meeting_invitation_read(
                meeting_id, SECURITY_STAFF, self.staff_id
            ):
                _log_staff_activity(
                    self.staff_session,
                    "MEETING_INVITATION_READ",
                    f"Viewed staff meeting invitation: {title}",
                    "MEETING",
                    meeting_id,
                )
            self.refresh_all()
        except Exception as error:
            messagebox.showerror("Unable to Update", str(error))

    def open_response(self, meeting_id, title, response):
        StaffResponseDialog(
            self,
            title,
            response,
            lambda value, note: self.submit_response(
                meeting_id, title, value, note
            ),
        )

    def submit_response(self, meeting_id, title, response, note):
        try:
            changed = respond_to_meeting(
                meeting_id,
                SECURITY_STAFF,
                self.staff_id,
                response,
                note,
            )
            if not changed:
                raise ValueError(
                    "The meeting is no longer scheduled or this invitation is unavailable."
                )
            _log_staff_activity(
                self.staff_session,
                "MEETING_RESPONSE",
                f"Responded {response} to staff meeting: {title}",
                "MEETING",
                meeting_id,
            )
            messagebox.showinfo(
                "Response Saved",
                f"Your response is now {response.title()}.",
            )
            self.refresh_all()
        except Exception as error:
            messagebox.showerror("Response Failed", str(error))

    def go_back(self):
        if callable(self.back_callback):
            self.back_callback()
            return

        # Support the project's current portal location and its older alias.
        try:
            from pages.security_staff_login import show_security_staff_portal
        except ImportError:
            from pages.security_staff_portal import show_security_staff_portal

        try:
            show_security_staff_portal(
                self.parent_frame,
                self.staff_session,
                back_callback=self.back_callback,
            )
        except TypeError:
            show_security_staff_portal(
                self.parent_frame,
                self.staff_session,
            )

    @staticmethod
    def _clear(parent):
        for widget in parent.winfo_children():
            widget.destroy()

    @staticmethod
    def _empty(parent, text):
        _label(
            parent,
            text,
            text_color=MUTED,
            font=FONTS["body"],
        ).pack(pady=55)


def show_security_staff_communications(
    main_frame,
    staff_session,
    back_callback=None,
):
    """Open communications for the authenticated security staff member."""

    for widget in main_frame.winfo_children():
        widget.destroy()

    page = SecurityStaffCommunications(
        main_frame,
        staff_session,
        back_callback,
    )
    page.pack(fill="both", expand=True)


show_staff_communications = show_security_staff_communications
show_guard_communications = show_security_staff_communications
