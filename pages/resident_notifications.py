"""
Resident notification page for Sentinel AI.

This page belongs to the logged-in resident. Every read/delete operation
passes the resident ID so one resident cannot change another resident's
notifications.
"""

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from tkinter import messagebox

from database.resident_activity_db import safe_log_resident_activity
from database.resident_notification_db import (
    delete_all_read_notifications,
    delete_notification,
    get_resident_notifications,
    get_resident_notifications_detailed,
    get_unread_notification_count,
    mark_all_notifications_read,
    mark_notification_read,
)


# ==========================================================
# PAGE COLOURS
# ==========================================================

PAGE_BG = "transparent"
CARD_UNREAD = COLORS["primary_soft"]
CARD_READ = COLORS["surface"]
TEXT_MUTED = COLORS["text_muted"]
BLUE = COLORS["primary"]
BLUE_HOVER = COLORS["primary_hover"]
RED = COLORS["danger"]
RED_HOVER = COLORS["danger_hover"]
GREEN = COLORS["success"]
GREEN_HOVER = COLORS["staff_hover"]


# ==========================================================
# HELPERS
# ==========================================================

def _resident_value(resident, index, default=""):
    """Safely read a value from the resident login tuple."""

    try:
        value = resident[index]
        return default if value is None else value
    except (IndexError, TypeError):
        return default


def _notification_icon(notification_type):
    """Return a suitable icon for every notification category."""

    category = str(notification_type or "").strip().upper()

    icon_map = {
        "PROFILE_UPDATE": "👤",
        "PROFILE_APPROVED": "✅",
        "PROFILE_REJECTED": "❌",
        "VISITOR": "🚪",
        "VISITOR_REQUEST": "🚪",
        "VISITOR_APPROVED": "✅",
        "VISITOR_REJECTED": "❌",
        "GUEST_REQUEST": "🚪",
        "GUEST_APPROVED": "✅",
        "GUEST_REJECTED": "❌",
        "GUEST_ENTRY": "➡️",
        "GUEST_EXIT": "⬅️",
        "GUEST_PASS": "🎫",
        "SECURITY": "🚨",
        "SECURITY_ALERT": "🚨",
        "FAMILY": "👨‍👩‍👧",
        "FAMILY_MEMBER": "👨‍👩‍👧",
        "FACE_REGISTERED": "📸",
        "STAFF_WORK": "🛠️",
        "SYSTEM": "⚙️",
    }

    return icon_map.get(category, "🔔")


def _friendly_type(notification_type):
    """Convert a database category into readable text."""

    value = str(notification_type or "Notification")
    return value.replace("_", " ").strip().title()


def _load_notifications(resident_id):
    """
    Load the detailed format created by the upgraded database module.

    The fallback keeps this page compatible if an older database helper is
    temporarily restored. Both paths are normalized into dictionaries.
    """

    normalized = []

    try:
        rows = get_resident_notifications_detailed(resident_id)

        for row in rows:
            normalized.append({
                "id": row[0],
                "type": row[1],
                "title": row[2],
                "message": row[3],
                "reference_type": row[4],
                "reference_id": row[5],
                "is_read": bool(row[6]),
                "created_time": row[7],
                "read_time": row[8],
            })

        return normalized

    except (AttributeError, IndexError, TypeError):
        rows = get_resident_notifications(resident_id)

        for row in rows:
            normalized.append({
                "id": row[0],
                "type": row[1],
                "title": row[2],
                "message": row[3],
                "reference_type": None,
                "reference_id": row[4],
                "is_read": bool(row[5]),
                "created_time": row[6],
                "read_time": None,
            })

        return normalized


# ==========================================================
# RESIDENT NOTIFICATION PAGE
# ==========================================================

def show_resident_notifications(main_frame, resident):
    """Display notifications belonging to the logged-in resident."""

    # ------------------------------------------------------
    # CURRENT RESIDENT
    # ------------------------------------------------------

    resident_id = _resident_value(resident, 0, None)
    resident_name = _resident_value(resident, 1, "Resident")
    flat_number = _resident_value(resident, 2, "-")

    if resident_id is None:
        messagebox.showerror(
            "Resident Error",
            "The resident session is invalid. Please log in again."
        )
        return

    # ------------------------------------------------------
    # CLEAR CURRENT PAGE
    # ------------------------------------------------------

    for widget in main_frame.winfo_children():
        widget.destroy()

    # The active filter is held inside the page lifecycle.
    filter_state = {"value": "ALL"}

    # ------------------------------------------------------
    # PAGE HEADER
    # ------------------------------------------------------

    header = ctk.CTkFrame(

        main_frame,

        fg_color=PAGE_BG,

        corner_radius=SIZES["corner"],

    )
    header.pack(fill="x", padx=30, pady=(22, 8))

    heading_group = ctk.CTkFrame(

        header,

        fg_color=PAGE_BG,

        corner_radius=SIZES["corner"],

    )
    heading_group.pack(side="left", fill="x", expand=True)

    ctk.CTkLabel(
        heading_group,
        text="🔔 My Notifications",
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    ).pack(anchor="w")

    ctk.CTkLabel(
        heading_group,
        text=(
            f"Updates for {resident_name}  •  "
            f"Flat {flat_number}"
        ),
        font=FONTS["body"],
        text_color=TEXT_MUTED
    ).pack(anchor="w", pady=(4, 0))

    unread_badge = ctk.CTkLabel(
        header,
        text="0 Unread",
        width=105,
        height=34,
        corner_radius=17,
        fg_color=BLUE,
        text_color=COLORS["text"],
        font=FONTS["body_bold"]
    )
    unread_badge.pack(side="right", padx=(12, 0))

    # ------------------------------------------------------
    # NAVIGATION AND ACTION BAR
    # ------------------------------------------------------

    action_frame = ctk.CTkFrame(main_frame, corner_radius=12,
                       fg_color=COLORS["surface"],
                   )
    action_frame.pack(fill="x", padx=30, pady=(8, 12))

    def go_back():
        """Return to the same logged-in resident portal."""

        try:
            from pages.resident_portal import show_resident_portal
            show_resident_portal(main_frame, resident)
        except Exception as error:
            messagebox.showerror(
                "Navigation Error",
                f"Unable to open the resident portal.\n\n{error}"
            )

    ctk.CTkButton(
        action_frame,
        text="← Resident Portal",
        width=145,
        height=SIZES["button_height"],
        command=go_back,
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    ).pack(side="left", padx=(12, 6), pady=12)

    # Filter buttons are configured after render_notifications is defined.
    filter_buttons = {}

    filter_group = ctk.CTkFrame(

        action_frame,

        fg_color="transparent",

        corner_radius=SIZES["corner"],

    )
    filter_group.pack(side="left", padx=8, pady=12)

    # ------------------------------------------------------
    # SCROLLABLE NOTIFICATION AREA
    # ------------------------------------------------------

    notification_frame = ctk.CTkScrollableFrame(
        main_frame,
        corner_radius=14,
        label_text="Notification History",
        label_font=FONTS["card_title"],
        fg_color=COLORS["surface_alt"],
        border_width=1,
        border_color=COLORS["border_soft"],
    )
    notification_frame.pack(
        fill="both",
        expand=True,
        padx=30,
        pady=(0, 25)
    )

    # ------------------------------------------------------
    # PAGE REFRESH
    # ------------------------------------------------------

    def refresh_page():
        show_resident_notifications(main_frame, resident)

    # ------------------------------------------------------
    # MARK ONE AS READ
    # ------------------------------------------------------

    def mark_one_read(notification_id):
        try:
            changed = mark_notification_read(
                notification_id,
                resident_id
            )

            if not changed:
                messagebox.showwarning(
                    "Notification Changed",
                    "This notification was not found or was already changed."
                )

            else:
                safe_log_resident_activity(
                    resident_id=resident_id,
                    action_type="NOTIFICATION_READ",
                    action_details=(
                        f"Marked notification #{notification_id} as read."
                    ),
                    reference_type="NOTIFICATION",
                    reference_id=notification_id,
                    result="SUCCESS"
                )

            refresh_page()

        except Exception as error:
            messagebox.showerror(
                "Update Failed",
                f"Unable to mark the notification as read.\n\n{error}"
            )

    # ------------------------------------------------------
    # MARK ALL AS READ
    # ------------------------------------------------------

    def mark_all_read():
        try:
            updated = mark_all_notifications_read(resident_id)

            if updated > 0:
                safe_log_resident_activity(
                    resident_id=resident_id,
                    action_type="NOTIFICATION_READ",
                    action_details=(
                        f"Marked {updated} unread notification(s) as read."
                    ),
                    reference_type="NOTIFICATION_BATCH",
                    reference_id=None,
                    result="SUCCESS"
                )

                messagebox.showinfo(
                    "Notifications Updated",
                    f"{updated} notification(s) marked as read."
                )
            else:
                messagebox.showinfo(
                    "Notifications",
                    "You have no unread notifications."
                )

            refresh_page()

        except Exception as error:
            messagebox.showerror(
                "Update Failed",
                f"Unable to mark notifications as read.\n\n{error}"
            )

    # ------------------------------------------------------
    # DELETE ONE NOTIFICATION
    # ------------------------------------------------------

    def remove_notification(notification_id):
        confirm = messagebox.askyesno(
            "Delete Notification",
            "Do you want to permanently delete this notification?"
        )

        if not confirm:
            return

        try:
            deleted = delete_notification(
                notification_id,
                resident_id
            )

            if not deleted:
                messagebox.showwarning(
                    "Notification Changed",
                    "This notification was not found or was already deleted."
                )

            refresh_page()

        except Exception as error:
            messagebox.showerror(
                "Delete Failed",
                f"Unable to delete the notification.\n\n{error}"
            )

    # ------------------------------------------------------
    # CLEAR ALL READ NOTIFICATIONS
    # ------------------------------------------------------

    def clear_read_notifications():
        confirm = messagebox.askyesno(
            "Clear Read Notifications",
            (
                "Delete all notifications that you have already read?\n\n"
                "Unread notifications will remain available."
            )
        )

        if not confirm:
            return

        try:
            deleted = delete_all_read_notifications(resident_id)

            if deleted > 0:
                messagebox.showinfo(
                    "Notifications Cleared",
                    f"{deleted} read notification(s) deleted."
                )
            else:
                messagebox.showinfo(
                    "Notifications",
                    "There are no read notifications to delete."
                )

            refresh_page()

        except Exception as error:
            messagebox.showerror(
                "Delete Failed",
                f"Unable to clear read notifications.\n\n{error}"
            )

    # ------------------------------------------------------
    # EMPTY STATE
    # ------------------------------------------------------

    def show_empty_state(filter_name):
        if filter_name == "UNREAD":
            heading = "You are all caught up!"
            description = "There are no unread notifications."
            icon = "✅"
        elif filter_name == "READ":
            heading = "No read notifications"
            description = "Notifications you read will appear here."
            icon = "📭"
        elif filter_name == "WORK":
            heading = "No staff-work updates"
            description = (
                "Staff assignments, flat arrival and completed-work "
                "updates will appear here."
            )
            icon = "🛠️"
        else:
            heading = "No notifications yet"
            description = (
                "Visitor, guest-pass, family, staff-work, profile and security "
                "updates will appear here."
            )
            icon = "🔔"

        empty_card = ctk.CTkFrame(
            notification_frame,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        empty_card.pack(fill="both", expand=True, pady=70)

        ctk.CTkLabel(
            empty_card,
            text=icon,
            font=("Segoe UI Emoji", 44),
            text_color=COLORS["text"],
        ).pack(pady=(0, 10))

        ctk.CTkLabel(
            empty_card,
            text=heading,
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack()

        ctk.CTkLabel(
            empty_card,
            text=description,
            font=FONTS["body"],
            text_color=TEXT_MUTED,
            wraplength=600,
            justify="center"
        ).pack(pady=(8, 0))

    # ------------------------------------------------------
    # CREATE ONE NOTIFICATION CARD
    # ------------------------------------------------------

    def create_notification_card(notification):
        notification_id = notification["id"]
        notification_type = notification["type"]
        title = notification["title"] or "Notification"
        message = notification["message"] or "-"
        reference_type = notification["reference_type"]
        reference_id = notification["reference_id"]
        is_read = notification["is_read"]
        created_time = notification["created_time"] or "-"
        read_time = notification["read_time"]

        card = ctk.CTkFrame(
            notification_frame,
            corner_radius=14,
            fg_color=CARD_READ if is_read else CARD_UNREAD,
            border_width=0 if is_read else 1,
            border_color=BLUE
        )
        card.pack(fill="x", padx=10, pady=8)

        card_header = ctk.CTkFrame(

            card,

            fg_color="transparent",

            corner_radius=SIZES["corner"],

        )
        card_header.pack(fill="x", padx=18, pady=(14, 4))

        icon = _notification_icon(notification_type)

        ctk.CTkLabel(
            card_header,
            text=f"{icon}  {title}",
            font=(
                "Segoe UI",
                16,
                "bold" if not is_read else "normal"
            ),
            anchor="w",
            text_color=COLORS["text"],
        ).pack(side="left", fill="x", expand=True)

        status_text = "READ" if is_read else "NEW"
        status_colour = GREEN if is_read else BLUE

        ctk.CTkLabel(
            card_header,
            text=status_text,
            width=55,
            height=25,
            corner_radius=12,
            fg_color=status_colour,
            text_color=COLORS["text"],
            font=FONTS["body_bold"]
        ).pack(side="right", padx=(10, 0))

        metadata = ctk.CTkFrame(

            card,

            fg_color="transparent",

            corner_radius=SIZES["corner"],

        )
        metadata.pack(fill="x", padx=18)

        ctk.CTkLabel(
            metadata,
            text=f"{_friendly_type(notification_type)}  •  {created_time}",
            font=FONTS["caption"],
            text_color=TEXT_MUTED,
            anchor="w"
        ).pack(side="left")

        if reference_id is not None:
            reference_label = (
                str(reference_type).replace("_", " ").title()
                if reference_type
                else "Reference"
            )

            ctk.CTkLabel(
                metadata,
                text=f"{reference_label} #{reference_id}",
                font=FONTS["caption"],
                text_color=TEXT_MUTED
            ).pack(side="right")

        ctk.CTkLabel(
            card,
            text=message,
            font=FONTS["body"],
            justify="left",
            anchor="w",
            wraplength=820,
            text_color=COLORS["text"],
        ).pack(fill="x", padx=18, pady=(9, 8))

        if is_read and read_time:
            ctk.CTkLabel(
                card,
                text=f"Read: {read_time}",
                font=FONTS["caption"],
                text_color=TEXT_MUTED
            ).pack(anchor="w", padx=18, pady=(0, 4))

        button_frame = ctk.CTkFrame(

            card,

            fg_color="transparent",

            corner_radius=SIZES["corner"],

        )
        button_frame.pack(fill="x", padx=18, pady=(3, 14))

        if not is_read:
            ctk.CTkButton(
                button_frame,
                text="✓ Mark as Read",
                width=130,
                height=SIZES["button_height"],
                fg_color=GREEN,
                hover_color=GREEN_HOVER,
                command=lambda nid=notification_id: mark_one_read(nid),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
            ).pack(side="left")

        ctk.CTkButton(
            button_frame,
            text="🗑 Delete",
            width=100,
            height=SIZES["button_height"],
            fg_color=RED,
            hover_color=RED_HOVER,
            command=lambda nid=notification_id: remove_notification(nid),
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right")

    # ------------------------------------------------------
    # RENDER NOTIFICATIONS
    # ------------------------------------------------------

    def render_notifications(filter_name="ALL"):
        filter_state["value"] = filter_name

        for widget in notification_frame.winfo_children():
            widget.destroy()

        for name, button in filter_buttons.items():
            selected = name == filter_name
            button.configure(
                fg_color=BLUE if selected else "transparent",
                hover_color=BLUE_HOVER,
                text_color="white" if selected else COLORS["text_secondary"]
            )

        try:
            notifications = _load_notifications(resident_id)
            unread_count = sum(
                1 for item in notifications if not item["is_read"]
            )

            unread_badge.configure(
                text=f"{unread_count} Unread"
            )

            if filter_name == "UNREAD":
                visible = [
                    item for item in notifications
                    if not item["is_read"]
                ]
            elif filter_name == "READ":
                visible = [
                    item for item in notifications
                    if item["is_read"]
                ]
            elif filter_name == "WORK":
                visible = [
                    item for item in notifications
                    if str(item["type"] or "").strip().upper()
                    == "STAFF_WORK"
                ]
            else:
                visible = notifications

            if not visible:
                show_empty_state(filter_name)
                return

            for notification in visible:
                create_notification_card(notification)

        except Exception as error:
            messagebox.showerror(
                "Database Error",
                f"Unable to load notifications.\n\n{error}"
            )

    # ------------------------------------------------------
    # FILTER BUTTONS
    # ------------------------------------------------------

    for filter_name, button_text in (
        ("ALL", "All"),
        ("UNREAD", "Unread"),
        ("READ", "Read"),
        ("WORK", "🛠 Work"),
    ):
        button = ctk.CTkButton(
            filter_group,
            text=button_text,
            width=72,
            height=SIZES["button_height"],
            border_width=1,
            border_color=BLUE,
            command=lambda value=filter_name: render_notifications(value),
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        )
        button.pack(side="left", padx=3)
        filter_buttons[filter_name] = button

    ctk.CTkButton(
        action_frame,
        text="↻ Refresh",
        width=95,
        height=SIZES["button_height"],
        fg_color="transparent",
        border_width=1,
        border_color=BLUE,
        command=refresh_page,
        hover_color=COLORS["primary_hover"],
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    ).pack(side="right", padx=(6, 12), pady=12)

    ctk.CTkButton(
        action_frame,
        text="🗑 Clear Read",
        width=115,
        height=SIZES["button_height"],
        fg_color=RED,
        hover_color=RED_HOVER,
        command=clear_read_notifications,
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    ).pack(side="right", padx=6, pady=12)

    ctk.CTkButton(
        action_frame,
        text="✓ Mark All Read",
        width=125,
        height=SIZES["button_height"],
        fg_color=GREEN,
        hover_color=GREEN_HOVER,
        command=mark_all_read,
        text_color=COLORS["text"],
        font=FONTS["button"],
        corner_radius=10,
    ).pack(side="right", padx=6, pady=12)

    # ------------------------------------------------------
    # INITIAL LOAD
    # ------------------------------------------------------

    render_notifications("ALL")

