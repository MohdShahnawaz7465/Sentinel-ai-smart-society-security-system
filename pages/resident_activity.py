"""Personal activity history page for an authenticated resident.

Project destination:
    pages/resident_activity.py

Every database query includes the logged-in resident ID. The page never
accepts a flat number or resident ID from an editable UI field.
"""

from datetime import datetime

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from tkinter import messagebox

from database.resident_activity_db import (
    get_resident_action_types,
    get_resident_activities,
    resident_activity_counts,
)


RESULT_OPTIONS = (
    "ALL",
    "SUCCESS",
    "FAILED",
    "DENIED",
    "CANCELLED",
    "INFO",
)

LIMIT_OPTIONS = (
    "50",
    "100",
    "200",
    "300",
)


ACTION_PRESENTATION = {
    "LOGIN": ("🔐", "Resident Login", COLORS["success"]),
    "LOGOUT": ("🚪", "Resident Logout", COLORS["text_secondary"]),
    "PROFILE_UPDATE_REQUEST": ("📝", "Profile Update Requested", COLORS["primary"]),
    "PROFILE_UPDATE_APPROVED": ("✅", "Profile Update Approved", COLORS["success"]),
    "PROFILE_UPDATE_REJECTED": ("❌", "Profile Update Rejected", COLORS["danger"]),
    "FAMILY_MEMBER_ADDED": ("👨‍👩‍👧", "Family Member Added", COLORS["resident"]),
    "FAMILY_MEMBER_UPDATED": ("✏️", "Family Member Updated", COLORS["resident"]),
    "FAMILY_MEMBER_DELETED": ("🗑", "Family Member Deleted", COLORS["danger"]),
    "FACE_REGISTERED": ("📷", "Face Registered", COLORS["info"]),
    "GUEST_PASS_CREATED": ("🎫", "Guest Pass Created", COLORS["warning"]),
    "GUEST_REQUEST_APPROVED": ("✅", "Guest Request Approved", COLORS["success"]),
    "GUEST_REQUEST_REJECTED": ("❌", "Guest Request Rejected", COLORS["danger"]),
    "GUEST_ENTRY": ("🟢", "Guest Entered", COLORS["success"]),
    "GUEST_EXIT": ("🔴", "Guest Exited", COLORS["warning"]),
    "NOTIFICATION_READ": ("🔔", "Notification Read", COLORS["primary"]),
    "ANNOUNCEMENT_READ": ("📢", "Announcement Read", COLORS["primary"]),
    "ANNOUNCEMENTS_READ": ("📬", "Announcements Marked Read", COLORS["info"]),
    "MEETING_INVITATION_READ": (
        "📅",
        "Meeting Invitation Viewed",
        COLORS["resident"],
    ),
    "MEETING_RESPONSE": ("✅", "Meeting Response", COLORS["success"]),
}


RESULT_COLORS = {
    "SUCCESS": COLORS["success"],
    "FAILED": COLORS["danger"],
    "DENIED": COLORS["danger"],
    "CANCELLED": COLORS["warning"],
    "INFO": COLORS["primary"],
}


def _clean(value, fallback="-"):
    value = str(value or "").strip()
    return value if value else fallback


def _friendly_action(action_type):
    action_type = _clean(action_type, "ACTIVITY").upper()

    if action_type in ACTION_PRESENTATION:
        return ACTION_PRESENTATION[action_type]

    title = action_type.replace("_", " ").title()
    return "📌", title, COLORS["primary"]


def _format_event_time(value):
    value = _clean(value)

    if value == "-":
        return value

    try:
        parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
        return parsed.strftime("%d %b %Y • %I:%M:%S %p")
    except (TypeError, ValueError):
        return value


def _return_to_portal(main_frame, resident):
    from pages.resident_portal import show_resident_portal

    show_resident_portal(
        main_frame,
        resident,
    )


class ResidentActivityPage(ctk.CTkFrame):
    """Filtered, resident-owned activity history interface."""

    def __init__(
        self,
        parent,
        resident,
        back_callback=None,
    ):
        super().__init__(parent, fg_color=COLORS["app_bg"])

        self.parent_frame = parent
        self.resident = resident
        self.resident_id = int(resident[0])
        self.resident_name = _clean(resident[1], "Resident")
        self.flat_number = _clean(resident[2])
        self.back_callback = back_callback

        self.search_after_id = None
        self.status_after_id = None

        self.search_value = ctk.StringVar(value="")
        self.action_value = ctk.StringVar(value="ALL")
        self.result_value = ctk.StringVar(value="ALL")
        self.date_from_value = ctk.StringVar(value="")
        self.date_to_value = ctk.StringVar(value="")
        self.limit_value = ctk.StringVar(value="100")

        self.configure(fg_color="transparent")
        self.pack(fill="both", expand=True)

        self._build_header()
        self._build_summary()
        self._build_filters()
        self._build_activity_container()
        self.refresh_activity()

    # =====================================================
    # PAGE HEADER
    # =====================================================

    def _build_header(self):
        header = ctk.CTkFrame(
            self,
            corner_radius=16,
            fg_color=COLORS["surface"],
        )
        header.pack(
            fill="x",
            padx=25,
            pady=(20, 10),
        )

        title_area = ctk.CTkFrame(
            header,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        title_area.pack(
            side="left",
            fill="x",
            expand=True,
            padx=20,
            pady=16,
        )

        ctk.CTkLabel(
            title_area,
            text="📜 My Activity",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")

        ctk.CTkLabel(
            title_area,
            text=(
                f"{self.resident_name}  •  Flat {self.flat_number}  •  "
                "Private account history"
            ),
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(
            anchor="w",
            pady=(4, 0),
        )

        ctk.CTkButton(
            header,
            text="← Resident Portal",
            width=165,
            height=SIZES["button_height"],
            command=self.go_back,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(
            side="right",
            padx=20,
            pady=16,
        )

    # =====================================================
    # SUMMARY CARDS
    # =====================================================

    def _build_summary(self):
        self.summary_frame = ctk.CTkFrame(
            self,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        self.summary_frame.pack(
            fill="x",
            padx=20,
            pady=5,
        )

        self.summary_labels = {}

        cards = (
            ("ALL", "📚 Total", COLORS["primary"]),
            ("TODAY", "📅 Today", COLORS["info"]),
            ("LOGIN", "🔐 Logins", COLORS["success"]),
            ("FAMILY", "👨‍👩‍👧 Family", COLORS["resident"]),
            ("GUEST", "🎫 Guests", COLORS["warning"]),
            ("COMMUNICATION", "📬 Communication", COLORS["primary"]),
            ("ATTENTION", "⚠ Attention", COLORS["danger"]),
        )

        for key, title, color in cards:
            card = ctk.CTkFrame(
                self.summary_frame,
                corner_radius=14,
                border_width=1,
                border_color=COLORS["border"],
                fg_color=COLORS["surface"],
            )
            card.pack(
                side="left",
                fill="x",
                expand=True,
                padx=5,
                pady=5,
            )

            ctk.CTkLabel(
                card,
                text=title,
                font=FONTS["body_bold"],
                text_color=COLORS["text"],
            ).pack(pady=(12, 3))

            value_label = ctk.CTkLabel(
                card,
                text="0",
                font=FONTS["page_title"],
                text_color=color,
            )
            value_label.pack(pady=(0, 12))
            self.summary_labels[key] = value_label

    # =====================================================
    # FILTER TOOLBAR
    # =====================================================

    def _build_filters(self):
        filter_card = ctk.CTkFrame(
            self,
            corner_radius=16,
            fg_color=COLORS["surface"],
        )
        filter_card.pack(
            fill="x",
            padx=25,
            pady=10,
        )

        first_row = ctk.CTkFrame(
            filter_card,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        first_row.pack(
            fill="x",
            padx=15,
            pady=(14, 7),
        )

        self.search_entry = ctk.CTkEntry(
            first_row,
            textvariable=self.search_value,
            placeholder_text="Search activity, details, or reference ID",
            height=38,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.search_entry.pack(
            side="left",
            fill="x",
            expand=True,
            padx=(0, 8),
        )
        self.search_entry.bind(
            "<KeyRelease>",
            self._schedule_search,
        )
        self.search_entry.bind(
            "<Return>",
            lambda _event: self.refresh_activity(),
        )

        try:
            actions = [
                "ALL",
                "COMMUNICATION",
                *get_resident_action_types(self.resident_id),
            ]
            actions = list(dict.fromkeys(actions))
        except Exception as error:
            print("Resident activity action filter error:", error)
            actions = ["ALL"]

        self.action_menu = ctk.CTkOptionMenu(
            first_row,
            variable=self.action_value,
            values=actions,
            width=205,
            height=38,
            command=lambda _value: self.refresh_activity(),
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
        )
        self.action_menu.pack(side="left", padx=4)

        self.result_menu = ctk.CTkOptionMenu(
            first_row,
            variable=self.result_value,
            values=list(RESULT_OPTIONS),
            width=125,
            height=38,
            command=lambda _value: self.refresh_activity(),
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
        )
        self.result_menu.pack(side="left", padx=(4, 0))

        second_row = ctk.CTkFrame(
            filter_card,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        second_row.pack(
            fill="x",
            padx=15,
            pady=(7, 14),
        )

        ctk.CTkLabel(
            second_row,
            text="From:",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(side="left", padx=(0, 5))

        ctk.CTkEntry(
            second_row,
            textvariable=self.date_from_value,
            placeholder_text="YYYY-MM-DD",
            width=130,
            height=36,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 10))

        ctk.CTkLabel(
            second_row,
            text="To:",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(side="left", padx=(0, 5))

        ctk.CTkEntry(
            second_row,
            textvariable=self.date_to_value,
            placeholder_text="YYYY-MM-DD",
            width=130,
            height=36,
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(0, 10))

        ctk.CTkLabel(
            second_row,
            text="Show:",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(side="left", padx=(0, 5))

        ctk.CTkOptionMenu(
            second_row,
            variable=self.limit_value,
            values=list(LIMIT_OPTIONS),
            width=85,
            height=36,
            command=lambda _value: self.refresh_activity(),
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
        ).pack(side="left", padx=(0, 10))

        ctk.CTkButton(
            second_row,
            text="Apply",
            width=90,
            height=SIZES["button_height"],
            command=self.refresh_activity,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            second_row,
            text="Reset",
            width=90,
            height=SIZES["button_height"],
            fg_color=COLORS["border"],
            hover_color=COLORS["card_hover"],
            command=self.reset_filters,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="left", padx=4)

        ctk.CTkButton(
            second_row,
            text="↻ Refresh",
            width=100,
            height=SIZES["button_height"],
            command=self.refresh_activity,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right")

    # =====================================================
    # ACTIVITY AREA
    # =====================================================

    def _build_activity_container(self):
        history_card = ctk.CTkFrame(
            self,
            corner_radius=16,
            fg_color=COLORS["surface"],
        )
        history_card.pack(
            fill="both",
            expand=True,
            padx=25,
            pady=(0, 20),
        )

        heading = ctk.CTkFrame(
            history_card,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        heading.pack(
            fill="x",
            padx=18,
            pady=(14, 5),
        )

        ctk.CTkLabel(
            heading,
            text="Recent Personal Activity",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(side="left")

        self.record_count_label = ctk.CTkLabel(
            heading,
            text="0 records",
            font=FONTS["body_bold"],
            text_color=COLORS["text_secondary"],
        )
        self.record_count_label.pack(side="right")

        self.activity_container = ctk.CTkScrollableFrame(
            history_card,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
            border_width=1,
            border_color=COLORS["border_soft"],
        )
        self.activity_container.pack(
            fill="both",
            expand=True,
            padx=10,
            pady=(5, 12),
        )

        self.status_label = ctk.CTkLabel(
            self,
            text="",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        )
        self.status_label.pack(pady=(0, 10))

    # =====================================================
    # DATA REFRESH
    # =====================================================

    def refresh_activity(self):
        self._cancel_pending_search()

        for widget in self.activity_container.winfo_children():
            widget.destroy()

        self.status_label.configure(
            text="Loading activity...",
            text_color=COLORS["text_secondary"],
        )

        try:
            counts = resident_activity_counts(
                self.resident_id
            )

            for key, label in self.summary_labels.items():
                label.configure(
                    text=str(counts.get(key, 0))
                )

            activities = get_resident_activities(
                resident_id=self.resident_id,
                action_type=self.action_value.get(),
                result=self.result_value.get(),
                keyword=self.search_value.get().strip(),
                date_from=(
                    self.date_from_value.get().strip()
                    or None
                ),
                date_to=(
                    self.date_to_value.get().strip()
                    or None
                ),
                limit=int(self.limit_value.get()),
            )

        except Exception as error:
            self.record_count_label.configure(text="0 records")
            self.status_label.configure(
                text="Activity could not be loaded.",
                text_color=COLORS["danger"],
            )
            messagebox.showerror(
                "Resident Activity",
                str(error),
                parent=self,
            )
            return

        self.record_count_label.configure(
            text=(
                f"{len(activities)} record"
                if len(activities) == 1
                else f"{len(activities)} records"
            )
        )

        if not activities:
            self._show_empty_state()
            self.status_label.configure(
                text="No activity matches the selected filters."
            )
            return

        for activity in activities:
            self._create_activity_card(activity)

        self.status_label.configure(
            text=(
                f"Showing the latest {len(activities)} matching "
                "activities for this resident only."
            ),
            text_color=COLORS["text_secondary"],
        )

    def _show_empty_state(self):
        empty = ctk.CTkFrame(
            self.activity_container,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        empty.pack(fill="both", expand=True, pady=65)

        ctk.CTkLabel(
            empty,
            text="📜",
            font=("Segoe UI Emoji", 38),
            text_color=COLORS["text"],
        ).pack(pady=(0, 8))

        ctk.CTkLabel(
            empty,
            text="No activity found",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack()

        ctk.CTkLabel(
            empty,
            text=(
                "Your login, profile, family, Guest Pass, and gate "
                "activities, announcements and meeting responses "
                "will appear here."
            ),
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
            wraplength=600,
        ).pack(pady=(5, 0))

    def _create_activity_card(self, activity):
        (
            activity_id,
            _resident_id,
            _resident_name,
            flat_number,
            action_type,
            action_details,
            reference_type,
            reference_id,
            result,
            event_time,
        ) = activity

        icon, action_title, accent_color = _friendly_action(
            action_type
        )
        result = _clean(result, "INFO").upper()
        result_color = RESULT_COLORS.get(result, COLORS["primary"])

        card = ctk.CTkFrame(
            self.activity_container,
            corner_radius=13,
            border_width=1,
            border_color=COLORS["border"],
            fg_color=COLORS["surface"],
        )
        card.pack(
            fill="x",
            padx=7,
            pady=7,
        )

        accent = ctk.CTkFrame(
            card,
            width=7,
            fg_color=accent_color,
            corner_radius=6,
        )
        accent.pack(
            side="left",
            fill="y",
            padx=(0, 10),
            pady=7,
        )
        accent.pack_propagate(False)

        body = ctk.CTkFrame(
            card,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        body.pack(
            side="left",
            fill="both",
            expand=True,
            padx=(3, 8),
            pady=12,
        )

        title_row = ctk.CTkFrame(
            body,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        title_row.pack(fill="x")

        ctk.CTkLabel(
            title_row,
            text=f"{icon} {action_title}",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(side="left")

        ctk.CTkLabel(
            title_row,
            text=result,
            font=FONTS["body_bold"],
            text_color=result_color,
        ).pack(side="right", padx=5)

        ctk.CTkLabel(
            body,
            text=_format_event_time(event_time),
            font=FONTS["caption"],
            text_color=COLORS["text_secondary"],
        ).pack(anchor="w", pady=(2, 7))

        ctk.CTkLabel(
            body,
            text=_clean(
                action_details,
                "Activity completed.",
            ),
            justify="left",
            anchor="w",
            wraplength=760,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(fill="x", anchor="w")

        metadata = [
            f"Activity #{activity_id}",
            f"Flat {flat_number}",
        ]

        if reference_type:
            reference_text = _clean(reference_type).replace(
                "_",
                " ",
            ).title()

            if reference_id is not None:
                reference_text += f" #{reference_id}"

            metadata.append(reference_text)

        ctk.CTkLabel(
            body,
            text="  •  ".join(metadata),
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(8, 0))

    # =====================================================
    # FILTER ACTIONS
    # =====================================================

    def _schedule_search(self, _event=None):
        self._cancel_pending_search()
        self.search_after_id = self.after(
            350,
            self.refresh_activity,
        )

    def _cancel_pending_search(self):
        if self.search_after_id is not None:
            try:
                self.after_cancel(self.search_after_id)
            except Exception:
                pass

            self.search_after_id = None

    def reset_filters(self):
        self.search_value.set("")
        self.action_value.set("ALL")
        self.result_value.set("ALL")
        self.date_from_value.set("")
        self.date_to_value.set("")
        self.limit_value.set("100")
        self.refresh_activity()

    def go_back(self):
        self._cancel_pending_search()

        if callable(self.back_callback):
            self.back_callback()
            return

        _return_to_portal(
            self.parent_frame,
            self.resident,
        )


def show_resident_activity(
    main_frame,
    resident,
    back_callback=None,
):
    """Open the personal activity page for one authenticated resident."""

    if resident is None or len(resident) < 3:
        messagebox.showerror(
            "Resident Activity",
            "A valid logged-in resident session is required.",
            parent=main_frame,
        )
        return None

    for widget in main_frame.winfo_children():
        widget.destroy()

    page = ResidentActivityPage(
        main_frame,
        resident,
        back_callback=back_callback,
    )

    return page


# Compatibility aliases for future navigation code.
show_my_activity = show_resident_activity
show_resident_activity_page = show_resident_activity
