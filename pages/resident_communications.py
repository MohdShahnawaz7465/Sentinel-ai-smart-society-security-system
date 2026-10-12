"""Resident announcement inbox and meeting invitation page."""

from tkinter import messagebox

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES

from database.communication_db import (
    RESIDENT,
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
SURFACE_ALT = COLORS["surface_alt"]
TEXT = COLORS["text"]
MUTED = COLORS["text_muted"]
BLUE = COLORS["primary"]
BLUE_HOVER = COLORS["primary_hover"]
GREEN = COLORS["success"]
GREEN_HOVER = COLORS["success"]
RED = COLORS["danger"]
RED_HOVER = COLORS["danger_hover"]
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


def _resident_value(resident, index, default=""):
    try:
        value = resident[index]
    except (IndexError, KeyError, TypeError):
        return default
    return default if value is None else value


def _log_resident_communication(
    resident,
    action_type,
    details,
    target_type=None,
    target_id=None,
    result="SUCCESS",
):
    """Log activity without breaking older resident_activity_db versions."""

    try:
        from database import resident_activity_db

        logger = getattr(
            resident_activity_db,
            "log_resident_activity",
            None,
        )

        if logger is None:
            return

        resident_id = _resident_value(resident, 0, None)
        resident_name = _resident_value(resident, 1, "Resident")
        flat_number = _resident_value(resident, 2, "")

        try:
            logger(
                resident_id=resident_id,
                resident_name=resident_name,
                flat_number=flat_number,
                action_type=action_type,
                action_details=details,
                target_type=target_type,
                target_id=target_id,
                result=result,
            )
            return
        except TypeError:
            pass

        try:
            logger(
                resident_id,
                resident_name,
                flat_number,
                action_type,
                details,
                target_type,
                target_id,
                result,
            )
            return
        except TypeError:
            pass

        logger(
            resident_id,
            action_type,
            details,
        )

    except Exception as error:
        print("Resident communication activity error:", error)


class ResponseDialog(ctk.CTkToplevel):
    """Optional note form used when responding to a meeting."""

    def __init__(
        self,
        parent,
        meeting_title,
        response_status,
        on_submit,
    ):
        super().__init__(parent, fg_color=COLORS["app_bg"])

        self.response_status = response_status
        self.on_submit = on_submit

        self.title("Meeting Response")
        self.geometry("500x440")
        self.resizable(False, False)
        self.configure(fg_color=BACKGROUND)
        self.transient(parent.winfo_toplevel())
        self.grab_set()

        color = {
            "ACCEPTED": GREEN,
            "DECLINED": RED,
            "TENTATIVE": AMBER,
        }.get(response_status, BLUE)

        _label(
            self,
            f"Meeting Response: {response_status.title()}",
            font=FONTS["section_title"],
            text_color=color,
        ).pack(pady=(24, 8))

        _label(
            self,
            meeting_title,
            font=FONTS["card_title"],
            wraplength=430,
            justify="center",
        ).pack(padx=25, pady=(0, 18))

        _label(
            self,
            "Optional note",
            font=FONTS["body_bold"],
        ).pack(anchor="w", padx=32, pady=(0, 5))

        self.note_box = ctk.CTkTextbox(
            self,
            height=115,
            fg_color=SURFACE_ALT,
            border_width=1,
            border_color=COLORS["border"],
            wrap="word",
            text_color=COLORS["text"],
            font=FONTS["body"],
        )
        self.note_box.pack(fill="x", padx=30)

        buttons = ctk.CTkFrame(self, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        buttons.pack(fill="x", padx=30, pady=22)

        ctk.CTkButton(
            buttons,
            text="Cancel",
            width=110,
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
            text="Confirm Response",
            width=160,
            fg_color=color,
            command=self._submit,
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right")

        self.after(150, self.note_box.focus_set)

    def _submit(self):
        note = self.note_box.get("1.0", "end").strip()
        self.on_submit(self.response_status, note)
        self.destroy()


class ResidentCommunications(ctk.CTkFrame):
    """Communication inbox belonging to one authenticated resident."""

    def __init__(self, parent, resident, back_callback=None):
        super().__init__(parent, fg_color=BACKGROUND)

        self.parent_frame = parent
        self.resident = resident
        self.resident_id = _resident_value(resident, 0, None)
        self.resident_name = _resident_value(
            resident,
            1,
            "Resident",
        )
        self.flat_number = _resident_value(resident, 2, "-")
        self.back_callback = back_callback
        self.unread_only = ctk.BooleanVar(value=False)
        self.upcoming_only = ctk.BooleanVar(value=False)

        if self.resident_id is None:
            raise ValueError("Resident session is invalid.")

        self._build_header()

        self.tabs = ctk.CTkTabview(
            self,
            fg_color=SURFACE,
            segmented_button_selected_color=BLUE,
            segmented_button_selected_hover_color=BLUE_HOVER,
            text_color=COLORS["text"],
            segmented_button_fg_color=COLORS["surface_alt"],
            segmented_button_unselected_color=COLORS["surface_alt"],
            segmented_button_unselected_hover_color=COLORS["card_hover"],
        )
        self.tabs.pack(
            fill="both",
            expand=True,
            padx=24,
            pady=(0, 22),
        )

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

        title_box = ctk.CTkFrame(header, fg_color="transparent",
                        corner_radius=SIZES["corner"],
                    )
        title_box.pack(side="left")

        _label(
            title_box,
            "📬 My Society Communications",
            font=FONTS["page_title"],
        ).pack(anchor="w")

        _label(
            title_box,
            f"{self.resident_name} • Flat {self.flat_number}",
            text_color=MUTED,
            font=FONTS["body"],
        ).pack(anchor="w", pady=(4, 0))

        ctk.CTkButton(
            header,
            text="← Back to Resident Portal",
            width=205,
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
        controls = ctk.CTkFrame(
            self.announcement_tab,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        controls.pack(fill="x", padx=12, pady=(12, 8))

        self.announcement_badge = _label(
            controls,
            "0 unread",
            font=FONTS["body_bold"],
            text_color=COLORS["primary"],
        )
        self.announcement_badge.pack(side="left", padx=(2, 18))

        ctk.CTkCheckBox(
            controls,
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
            controls,
            text="✓ Mark All Read",
            width=145,
            fg_color=GREEN,
            hover_color=GREEN_HOVER,
            command=self.mark_all_read,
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
            fill="both",
            expand=True,
            padx=10,
            pady=(0, 10),
        )

    def _build_meeting_tab(self):
        controls = ctk.CTkFrame(
            self.meeting_tab,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        controls.pack(fill="x", padx=12, pady=(12, 8))

        self.meeting_badge = _label(
            controls,
            "0 new invitations",
            font=FONTS["body_bold"],
            text_color=COLORS["resident"],
        )
        self.meeting_badge.pack(side="left", padx=(2, 18))

        ctk.CTkCheckBox(
            controls,
            text="Upcoming only",
            variable=self.upcoming_only,
            command=self.load_meetings,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            font=FONTS["body"],
        ).pack(side="left")

        _label(
            controls,
            "You can accept, decline or mark an invitation tentative.",
            text_color=MUTED,
            font=FONTS["body"],
        ).pack(side="right")

        self.meeting_list = ctk.CTkScrollableFrame(
            self.meeting_tab,
            fg_color=BACKGROUND,
            corner_radius=SIZES["corner"],
            border_width=1,
            border_color=COLORS["border_soft"],
        )
        self.meeting_list.pack(
            fill="both",
            expand=True,
            padx=10,
            pady=(0, 10),
        )

    def refresh_all(self):
        try:
            counts = communication_counts_for_recipient(
                RESIDENT,
                self.resident_id,
            )
            self.announcement_badge.configure(
                text=f"{counts['UNREAD_ANNOUNCEMENTS']} unread"
            )
            self.meeting_badge.configure(
                text=f"{counts['UNREAD_MEETINGS']} new invitation(s)"
            )
        except Exception as error:
            messagebox.showerror(
                "Communication Error",
                str(error),
            )
            return

        self.load_announcements(update_badge=False)
        self.load_meetings(update_badge=False)

    def load_announcements(self, update_badge=True):
        for widget in self.announcement_list.winfo_children():
            widget.destroy()

        try:
            rows = get_recipient_announcements(
                RESIDENT,
                self.resident_id,
                self.unread_only.get(),
            )

            if update_badge:
                counts = communication_counts_for_recipient(
                    RESIDENT,
                    self.resident_id,
                )
                self.announcement_badge.configure(
                    text=f"{counts['UNREAD_ANNOUNCEMENTS']} unread"
                )

        except Exception as error:
            messagebox.showerror("Unable to Load", str(error))
            return

        if not rows:
            message = (
                "No unread announcements."
                if self.unread_only.get()
                else "No announcements have been sent to you."
            )
            self._empty(self.announcement_list, message)
            return

        for row in rows:
            self._announcement_card(row)

    def _announcement_card(self, row):
        (
            announcement_id,
            title,
            message,
            category,
            priority,
            audience_type,
            publish_time,
            expiry_time,
            is_read,
            read_time,
            created_time,
        ) = row

        card = ctk.CTkFrame(
            self.announcement_list,
            fg_color=SURFACE_ALT,
            corner_radius=14,
            border_width=1 if not is_read else 0,
            border_color=COLORS["primary"],
        )
        card.pack(fill="x", padx=8, pady=7)

        accent = {
            "URGENT": RED,
            "HIGH": AMBER,
            "NORMAL": BLUE,
            "LOW": COLORS["text_muted"],
        }.get(priority, BLUE)
        ctk.CTkFrame(card, width=7, fg_color=accent,
            corner_radius=SIZES["corner"],
        ).pack(
            side="left",
            fill="y",
        )

        body = ctk.CTkFrame(card, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        body.pack(
            side="left",
            fill="both",
            expand=True,
            padx=16,
            pady=13,
        )

        heading = f"📢 {title}"
        if not is_read:
            heading += "   🔵 NEW"

        _label(
            body,
            heading,
            font=(
                "Segoe UI",
                17,
                "bold" if not is_read else "normal",
            ),
        ).pack(anchor="w")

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
            ).pack(anchor="w", pady=(8, 0))

        if not is_read:
            ctk.CTkButton(
                card,
                text="✓ Mark Read",
                width=110,
                fg_color=GREEN,
                hover_color=GREEN_HOVER,
                command=lambda: self.mark_one_read(
                    announcement_id,
                    title,
                ),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(side="right", padx=15, pady=15)

    def mark_one_read(self, announcement_id, title):
        try:
            changed = mark_announcement_read(
                announcement_id,
                RESIDENT,
                self.resident_id,
            )

            if changed:
                _log_resident_communication(
                    self.resident,
                    "ANNOUNCEMENT_READ",
                    f"Read society announcement: {title}",
                    "ANNOUNCEMENT",
                    announcement_id,
                )

            self.refresh_all()

        except Exception as error:
            messagebox.showerror("Unable to Update", str(error))

    def mark_all_read(self):
        try:
            changed = mark_all_announcements_read(
                RESIDENT,
                self.resident_id,
            )

            if changed:
                _log_resident_communication(
                    self.resident,
                    "ANNOUNCEMENTS_READ",
                    f"Marked {changed} announcement(s) as read",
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
        for widget in self.meeting_list.winfo_children():
            widget.destroy()

        try:
            rows = get_recipient_meetings(
                RESIDENT,
                self.resident_id,
                self.upcoming_only.get(),
            )

            if update_badge:
                counts = communication_counts_for_recipient(
                    RESIDENT,
                    self.resident_id,
                )
                self.meeting_badge.configure(
                    text=f"{counts['UNREAD_MEETINGS']} new invitation(s)"
                )

        except Exception as error:
            messagebox.showerror("Unable to Load", str(error))
            return

        if not rows:
            message = (
                "No upcoming meeting invitations."
                if self.upcoming_only.get()
                else "No meeting invitations have been sent to you."
            )
            self._empty(self.meeting_list, message)
            return

        for row in rows:
            self._meeting_card(row)

    def _meeting_card(self, row):
        (
            meeting_id,
            title,
            agenda,
            meeting_date,
            start_time,
            end_time,
            venue,
            online_link,
            priority,
            status,
            cancel_reason,
            response_status,
            response_note,
            invitation_read,
            invitation_read_time,
            responded_time,
        ) = row

        card = ctk.CTkFrame(
            self.meeting_list,
            fg_color=SURFACE_ALT,
            corner_radius=14,
            border_width=1 if not invitation_read else 0,
            border_color=COLORS["resident"],
        )
        card.pack(fill="x", padx=8, pady=7)

        accent = {
            "SCHEDULED": GREEN,
            "COMPLETED": BLUE,
            "CANCELLED": RED,
        }.get(status, BLUE)
        ctk.CTkFrame(card, width=7, fg_color=accent,
            corner_radius=SIZES["corner"],
        ).pack(
            side="left",
            fill="y",
        )

        body = ctk.CTkFrame(card, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        body.pack(
            side="left",
            fill="both",
            expand=True,
            padx=16,
            pady=13,
        )

        heading = f"📅 {title}"
        if not invitation_read:
            heading += "   🟣 NEW INVITATION"

        _label(
            body,
            heading,
            font=FONTS["card_title"],
        ).pack(anchor="w")

        _label(
            body,
            f"{meeting_date} • {start_time} - {end_time or '-'} • "
            f"{venue or 'Online Meeting'}",
            text_color=COLORS["text_secondary"],
            font=FONTS["body_bold"],
        ).pack(anchor="w", pady=(5, 2))

        if online_link:
            _label(
                body,
                f"Meeting link: {online_link}",
                text_color=COLORS["primary"],
                font=FONTS["body"],
            ).pack(anchor="w", pady=(2, 2))

        if agenda:
            _label(
                body,
                f"Agenda: {agenda}",
                justify="left",
                anchor="w",
                wraplength=720,
                font=FONTS["body"],
            ).pack(anchor="w", pady=(6, 3))

        response_color = {
            "ACCEPTED": GREEN,
            "DECLINED": RED,
            "TENTATIVE": AMBER,
            "PENDING": MUTED,
        }.get(response_status, MUTED)

        _label(
            body,
            f"Priority: {priority} • Meeting: {status} • Your response: {response_status}",
            text_color=response_color,
            font=FONTS["body_bold"],
        ).pack(anchor="w", pady=(5, 0))

        if cancel_reason:
            _label(
                body,
                f"Cancellation reason: {cancel_reason}",
                text_color=COLORS["danger"],
                wraplength=720,
            ).pack(anchor="w", pady=(4, 0))

        if response_note:
            _label(
                body,
                f"Your note: {response_note}",
                text_color=MUTED,
                wraplength=720,
            ).pack(anchor="w", pady=(4, 0))

        actions = ctk.CTkFrame(card, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        actions.pack(side="right", padx=13, pady=12)

        if not invitation_read:
            ctk.CTkButton(
                actions,
                text="Mark Viewed",
                width=112,
                fg_color=PURPLE,
                command=lambda: self.mark_invitation_viewed(
                    meeting_id,
                    title,
                ),
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(pady=3)

        if status == "SCHEDULED":
            ctk.CTkButton(
                actions,
                text="✓ Accept",
                width=112,
                fg_color=GREEN,
                hover_color=GREEN_HOVER,
                command=lambda: self.open_response(
                    meeting_id,
                    title,
                    "ACCEPTED",
                ),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(pady=3)

            ctk.CTkButton(
                actions,
                text="? Tentative",
                width=112,
                fg_color=AMBER,
                command=lambda: self.open_response(
                    meeting_id,
                    title,
                    "TENTATIVE",
                ),
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(pady=3)

            ctk.CTkButton(
                actions,
                text="✕ Decline",
                width=112,
                fg_color=RED,
                hover_color=RED_HOVER,
                command=lambda: self.open_response(
                    meeting_id,
                    title,
                    "DECLINED",
                ),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(pady=3)

    def mark_invitation_viewed(self, meeting_id, title):
        try:
            changed = mark_meeting_invitation_read(
                meeting_id,
                RESIDENT,
                self.resident_id,
            )

            if changed:
                _log_resident_communication(
                    self.resident,
                    "MEETING_INVITATION_READ",
                    f"Viewed meeting invitation: {title}",
                    "MEETING",
                    meeting_id,
                )

            self.refresh_all()

        except Exception as error:
            messagebox.showerror("Unable to Update", str(error))

    def open_response(self, meeting_id, title, response_status):
        ResponseDialog(
            self,
            title,
            response_status,
            lambda response, note: self.submit_response(
                meeting_id,
                title,
                response,
                note,
            ),
        )

    def submit_response(
        self,
        meeting_id,
        title,
        response_status,
        note,
    ):
        try:
            changed = respond_to_meeting(
                meeting_id,
                RESIDENT,
                self.resident_id,
                response_status,
                note,
            )

            if not changed:
                raise ValueError(
                    "This invitation is unavailable or the meeting is no longer scheduled."
                )

            _log_resident_communication(
                self.resident,
                "MEETING_RESPONSE",
                f"Responded {response_status} to meeting: {title}",
                "MEETING",
                meeting_id,
            )

            messagebox.showinfo(
                "Response Saved",
                f"Your response has been recorded as {response_status.title()}.",
            )
            self.refresh_all()

        except Exception as error:
            messagebox.showerror("Response Failed", str(error))

    def go_back(self):
        if callable(self.back_callback):
            self.back_callback()
            return

        from pages.resident_portal import show_resident_portal

        try:
            show_resident_portal(
                self.parent_frame,
                self.resident,
                back_callback=self.back_callback,
            )
        except TypeError:
            show_resident_portal(
                self.parent_frame,
                self.resident,
            )

    @staticmethod
    def _empty(parent, text):
        _label(
            parent,
            text,
            text_color=MUTED,
            font=FONTS["body"],
        ).pack(pady=55)


def show_resident_communications(
    main_frame,
    resident,
    back_callback=None,
):
    """Open the authenticated resident's communication inbox."""

    for widget in main_frame.winfo_children():
        widget.destroy()

    page = ResidentCommunications(
        main_frame,
        resident,
        back_callback,
    )
    page.pack(fill="both", expand=True)


# Compatibility aliases for portal button naming styles.
show_resident_announcements = show_resident_communications
show_resident_meetings = show_resident_communications
