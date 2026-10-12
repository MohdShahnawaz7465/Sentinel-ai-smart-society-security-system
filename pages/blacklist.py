"""Blacklist Management page for Sentinel AI administrators."""

import os

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES, initialize_theme, configure_root, page_header
from PIL import Image
from tkinter import messagebox

from database.blacklist_db import (
    add_to_blacklist,
    blacklist_counts,
    deactivate_blacklist,
    get_all_blacklisted_visitors,
    reactivate_blacklist,
    update_blacklist_reason,
)
from database.create_database import get_connection
from database.blacklist_scope import visitor_selection_on
from database.society_admin_account_db import (
    safe_log_current_admin_activity,
)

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
# VISITOR LOOKUP
# ==========================================================


def _get_visitors_for_selection(keyword="", limit=100):
    """Return visitors that can be selected in the Add dialog."""

    conn = get_connection()
    try:
        return visitor_selection_on(conn, keyword, limit)
    finally:
        conn.close()


# ==========================================================
# BLACKLIST PAGE
# ==========================================================


class BlacklistPage(ctk.CTkFrame):
    """Manage active and historical visitor blacklist records."""

    def __init__(self, parent, refresh_dashboard=None):
        super().__init__(parent, fg_color=COLORS["app_bg"])

        self.refresh_dashboard = refresh_dashboard
        self.current_filter = "ACTIVE"
        self.filter_buttons = {}
        self.summary_labels = {}
        self.loaded_images = []
        self.search_after_id = None

        self._build_header()
        self._build_toolbar()
        self._build_summary()
        self._build_container()
        self.load_blacklist()

    # ======================================================
    # HEADER
    # ======================================================

    def _build_header(self):
        header = ctk.CTkFrame(
            self, fg_color="transparent", corner_radius=SIZES["corner"]
        )
        header.pack(fill="x", padx=28, pady=(20, 8))

        title_group = ctk.CTkFrame(
            header, fg_color="transparent", corner_radius=SIZES["corner"]
        )
        title_group.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            title_group,
            text="⛔ Blacklist Management",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")

        ctk.CTkLabel(
            title_group,
            text=("Block high-risk visitors and preserve security history"),
            font=FONTS["body"],
            text_color=MUTED_TEXT,
        ).pack(anchor="w", pady=(4, 0))

        ctk.CTkButton(
            header,
            text="＋ Add to Blacklist",
            width=155,
            height=SIZES["button_height"],
            fg_color=RED,
            hover_color=RED_HOVER,
            command=self.open_add_dialog,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right", padx=(8, 0))

        ctk.CTkButton(
            header,
            text="↻ Refresh",
            width=100,
            height=SIZES["button_height"],
            command=self.load_blacklist,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="right", padx=8)

    # ======================================================
    # TOOLBAR
    # ======================================================

    def _build_toolbar(self):
        toolbar = ctk.CTkFrame(self, corner_radius=12, fg_color=COLORS["surface"])
        toolbar.pack(fill="x", padx=28, pady=(5, 10))

        search_group = ctk.CTkFrame(
            toolbar, fg_color="transparent", corner_radius=SIZES["corner"]
        )
        search_group.pack(side="left", padx=12, pady=12)

        self.search_entry = ctk.CTkEntry(
            search_group,
            width=310,
            height=36,
            placeholder_text=("Search name, phone, flat, vehicle or reason"),
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.search_entry.pack(side="left", padx=(0, 6))
        self.search_entry.bind("<Return>", lambda _event: self.load_blacklist())
        self.search_entry.bind("<KeyRelease>", self._schedule_search)

        ctk.CTkButton(
            search_group,
            text="Search",
            width=78,
            height=SIZES["button_height"],
            command=self.load_blacklist,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="left", padx=3)

        ctk.CTkButton(
            search_group,
            text="Clear",
            width=68,
            height=SIZES["button_height"],
            fg_color="transparent",
            border_width=1,
            border_color=BLUE,
            command=self.clear_search,
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="left", padx=3)

        filters = ctk.CTkFrame(
            toolbar, fg_color="transparent", corner_radius=SIZES["corner"]
        )
        filters.pack(side="right", padx=12, pady=12)

        for value, text in (
            ("ALL", "All"),
            ("ACTIVE", "Active"),
            ("INACTIVE", "Inactive"),
        ):
            button = ctk.CTkButton(
                filters,
                text=text,
                width=90,
                height=SIZES["button_height"],
                border_width=1,
                border_color=BLUE,
                command=lambda selected=value: self.set_filter(selected),
                fg_color=COLORS["primary"],
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
            )
            button.pack(side="left", padx=3)
            self.filter_buttons[value] = button

        self._update_filter_colours()

    # ======================================================
    # SUMMARY
    # ======================================================

    def _build_summary(self):
        summary = ctk.CTkFrame(
            self, fg_color="transparent", corner_radius=SIZES["corner"]
        )
        summary.pack(fill="x", padx=28, pady=(0, 8))

        for key, title, colour in (
            ("ALL", "History Records", BLUE),
            ("ACTIVE", "Currently Blocked", RED),
            ("INACTIVE", "Removed", GREEN),
        ):
            card = ctk.CTkFrame(
                summary,
                corner_radius=11,
                border_width=1,
                border_color=colour,
                fg_color=COLORS["surface"],
            )
            card.pack(side="left", fill="x", expand=True, padx=5)

            ctk.CTkLabel(
                card, text=title, font=FONTS["body"], text_color=MUTED_TEXT
            ).pack(pady=(8, 0))

            label = ctk.CTkLabel(
                card, text="0", font=FONTS["section_title"], text_color=colour
            )
            label.pack(pady=(0, 8))
            self.summary_labels[key] = label

    # ======================================================
    # CONTAINER
    # ======================================================

    def _build_container(self):
        self.blacklist_container = ctk.CTkScrollableFrame(
            self,
            corner_radius=14,
            label_text="Visitor Blacklist",
            label_font=FONTS["card_title"],
            fg_color=COLORS["surface_alt"],
            border_width=1,
            border_color=COLORS["border_soft"],
        )
        self.blacklist_container.pack(fill="both", expand=True, padx=28, pady=(4, 20))

    # ======================================================
    # FILTER AND SEARCH
    # ======================================================

    def set_filter(self, status):
        self.current_filter = status
        self._update_filter_colours()
        self.load_blacklist()

    def _update_filter_colours(self):
        for value, button in self.filter_buttons.items():
            selected = value == self.current_filter

            button.configure(
                fg_color=BLUE if selected else "transparent",
                hover_color=BLUE_HOVER,
                text_color=("white" if selected else COLORS["text_secondary"]),
            )

    def _schedule_search(self, _event=None):
        if self.search_after_id is not None:
            self.after_cancel(self.search_after_id)

        self.search_after_id = self.after(350, self.load_blacklist)

    def clear_search(self):
        self.search_entry.delete(0, "end")
        self.load_blacklist()

    # ======================================================
    # LOAD BLACKLIST
    # ======================================================

    def load_blacklist(self):
        self.search_after_id = None

        for widget in self.blacklist_container.winfo_children():
            widget.destroy()

        self.loaded_images.clear()
        self._update_filter_colours()

        try:
            counts = blacklist_counts()

            for key, label in self.summary_labels.items():
                label.configure(text=str(counts.get(key, 0)))

            records = get_all_blacklisted_visitors(
                status=self.current_filter,
                keyword=self.search_entry.get().strip(),
                limit=200,
            )

        except Exception as error:
            messagebox.showerror(
                "Blacklist", f"Unable to load blacklist records.\n\n{error}"
            )
            self._show_empty("Unable to load blacklist records.")
            return

        if not records:
            if self.search_entry.get().strip():
                text = "No blacklist records match your search."
            elif self.current_filter == "ACTIVE":
                text = "No visitors are currently blacklisted."
            elif self.current_filter == "INACTIVE":
                text = "No inactive blacklist history found."
            else:
                text = "No blacklist records found."

            self._show_empty(text)
            return

        for record in records:
            self._create_record_card(record)

    def _show_empty(self, text):
        frame = ctk.CTkFrame(
            self.blacklist_container,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        frame.pack(fill="both", expand=True, pady=65)

        ctk.CTkLabel(
            frame, text="🛡️", font=("Segoe UI Emoji", 44), text_color=COLORS["text"]
        ).pack(pady=(0, 10))

        ctk.CTkLabel(
            frame, text=text, font=FONTS["card_title"], text_color=COLORS["text"]
        ).pack()

        ctk.CTkLabel(
            frame,
            text=("Use Add to Blacklist to block a registered visitor."),
            font=FONTS["body"],
            text_color=MUTED_TEXT,
        ).pack(pady=(7, 0))

    # ======================================================
    # RECORD CARD
    # ======================================================

    def _create_record_card(self, record):
        (
            record_id,
            visitor_id,
            name,
            phone,
            visitor_type,
            visiting_flat,
            reason,
            blocked_date,
            blocked_by,
            status,
            image_path,
            company,
            vehicle_number,
            email,
        ) = record

        active = str(status or "ACTIVE").upper() == "ACTIVE"
        status_colour = RED if active else GREEN

        card = ctk.CTkFrame(
            self.blacklist_container,
            corner_radius=14,
            border_width=1,
            border_color=status_colour,
            fg_color=COLORS["surface"],
        )
        card.pack(fill="x", padx=10, pady=8)

        self._add_visitor_image(card, image_path)

        content = ctk.CTkFrame(
            card, fg_color="transparent", corner_radius=SIZES["corner"]
        )
        content.pack(side="left", fill="both", expand=True, padx=12, pady=12)

        title_row = ctk.CTkFrame(
            content, fg_color="transparent", corner_radius=SIZES["corner"]
        )
        title_row.pack(fill="x")

        ctk.CTkLabel(
            title_row,
            text=f"⛔ {name}  •  Visitor #{visitor_id}",
            font=FONTS["card_title"],
            anchor="w",
            text_color=COLORS["text"],
        ).pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            title_row,
            text="ACTIVE" if active else "INACTIVE",
            width=85,
            height=26,
            corner_radius=13,
            fg_color=status_colour,
            text_color=COLORS["text"],
            font=FONTS["body_bold"],
        ).pack(side="right")

        details = (
            f"Type: {visitor_type or '-'}  •  Phone: {phone or '-'}\n"
            f"Company: {company or '-'}  •  Flat: {visiting_flat or '-'}\n"
            f"Vehicle: {vehicle_number or '-'}  •  Email: {email or '-'}\n"
            f"Blocked: {blocked_date or '-'}  •  By: {blocked_by or '-'}"
        )

        ctk.CTkLabel(
            content,
            text=details,
            justify="left",
            anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(fill="x", pady=(7, 5))

        reason_frame = ctk.CTkFrame(
            content, corner_radius=8, fg_color=COLORS["danger_dark"]
        )
        reason_frame.pack(fill="x", pady=(4, 0))

        ctk.CTkLabel(
            reason_frame,
            text=f"Reason: {reason or '-'}",
            justify="left",
            anchor="w",
            wraplength=650,
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(fill="x", padx=10, pady=8)

        actions = ctk.CTkFrame(
            card, fg_color="transparent", corner_radius=SIZES["corner"]
        )
        actions.pack(side="right", padx=12, pady=12)

        ctk.CTkButton(
            actions,
            text="Edit Reason",
            width=125,
            height=SIZES["button_height"],
            command=lambda rid=record_id, value=reason or "": (
                self.open_edit_reason_dialog(rid, value)
            ),
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(pady=4)

        if active:
            ctk.CTkButton(
                actions,
                text="Remove Block",
                width=125,
                height=SIZES["button_height"],
                fg_color=GREEN,
                hover_color=GREEN_HOVER,
                command=lambda rid=record_id, visitor=name: (
                    self.remove_block(rid, visitor)
                ),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
            ).pack(pady=4)
        else:
            ctk.CTkButton(
                actions,
                text="Reactivate",
                width=125,
                height=SIZES["button_height"],
                fg_color=RED,
                hover_color=RED_HOVER,
                command=lambda rid=record_id, visitor=name: (
                    self.reactivate_block(rid, visitor)
                ),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
            ).pack(pady=4)

    # ======================================================
    # VISITOR IMAGE
    # ======================================================

    def _add_visitor_image(self, parent, image_path):
        image_frame = ctk.CTkFrame(
            parent, width=135, height=135, corner_radius=10, fg_color=COLORS["surface"]
        )
        image_frame.pack(side="left", padx=(12, 2), pady=12)
        image_frame.pack_propagate(False)

        if image_path and os.path.isfile(image_path):
            try:
                with Image.open(image_path) as source:
                    image = source.convert("RGB").copy()

                visitor_image = ctk.CTkImage(
                    light_image=image, dark_image=image, size=(122, 122)
                )
                self.loaded_images.append(visitor_image)

                ctk.CTkLabel(
                    image_frame,
                    text="",
                    image=visitor_image,
                    font=FONTS["body"],
                    text_color=COLORS["text"],
                ).pack(expand=True)
                return

            except Exception as error:
                print("Blacklist visitor image error:", error)

        ctk.CTkLabel(
            image_frame,
            text="⛔\nNo Photo",
            font=FONTS["body_bold"],
            text_color=MUTED_TEXT,
        ).pack(expand=True)

    # ======================================================
    # ADD DIALOG
    # ======================================================

    def open_add_dialog(self):
        dialog = ctk.CTkToplevel(self, fg_color=COLORS["app_bg"])
        dialog.title("Add Visitor to Blacklist")
        dialog.geometry("760x650")
        dialog.minsize(720, 600)
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()

        ctk.CTkLabel(
            dialog,
            text="⛔ Add Visitor to Blacklist",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=(20, 5))

        ctk.CTkLabel(
            dialog,
            text="Select a registered visitor and provide a clear reason.",
            font=FONTS["body"],
            text_color=MUTED_TEXT,
        ).pack(pady=(0, 12))

        search_frame = ctk.CTkFrame(
            dialog, fg_color="transparent", corner_radius=SIZES["corner"]
        )
        search_frame.pack(fill="x", padx=30, pady=8)

        visitor_search = ctk.CTkEntry(
            search_frame,
            height=38,
            placeholder_text="Search visitor name, phone, type or flat",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        visitor_search.pack(side="left", fill="x", expand=True, padx=(0, 8))

        visitor_list = ctk.CTkScrollableFrame(
            dialog,
            height=280,
            label_text="Registered Visitors",
            fg_color=COLORS["surface_alt"],
            corner_radius=SIZES["corner"],
            border_width=1,
            border_color=COLORS["border_soft"],
        )
        visitor_list.pack(fill="both", expand=True, padx=30, pady=8)

        selected = {"visitor_id": None, "name": None}
        visitor_buttons = []

        selected_label = ctk.CTkLabel(
            dialog,
            text="Selected Visitor: None",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        )
        selected_label.pack(pady=(7, 3))

        reason_box = ctk.CTkTextbox(
            dialog,
            width=650,
            height=90,
            wrap="word",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
        )
        reason_box.pack(padx=30, pady=8)
        reason_box.insert("1.0", "")

        def select_visitor(visitor_id, visitor_name, button):
            selected["visitor_id"] = visitor_id
            selected["name"] = visitor_name

            for existing_button in visitor_buttons:
                existing_button.configure(fg_color="transparent")

            button.configure(fg_color=BLUE)
            selected_label.configure(
                text=(f"Selected Visitor: {visitor_name} " f"(ID {visitor_id})")
            )

        def load_visitors():
            for widget in visitor_list.winfo_children():
                widget.destroy()

            visitor_buttons.clear()

            try:
                visitors = _get_visitors_for_selection(visitor_search.get().strip())
            except Exception as error:
                messagebox.showerror("Visitors", str(error), parent=dialog)
                return

            if not visitors:
                ctk.CTkLabel(
                    visitor_list,
                    text="No matching visitors found.",
                    font=FONTS["body"],
                    text_color=COLORS["text"],
                ).pack(pady=30)
                return

            for visitor in visitors:
                (
                    visitor_id,
                    visitor_name,
                    phone,
                    visitor_type,
                    flat,
                    company,
                    _image,
                    already_blacklisted,
                ) = visitor

                text = (
                    f"{visitor_name}  •  ID {visitor_id}\n"
                    f"{visitor_type or '-'}  •  {phone or '-'}  •  "
                    f"Flat {flat or '-'}"
                )

                if already_blacklisted:
                    text += "\nAlready actively blacklisted"

                button = ctk.CTkButton(
                    visitor_list,
                    text=text,
                    height=60,
                    anchor="w",
                    fg_color="transparent",
                    border_width=1,
                    border_color=RED if already_blacklisted else BLUE,
                    state="disabled" if already_blacklisted else "normal",
                    hover_color=COLORS["primary_hover"],
                    text_color=COLORS["text"],
                    font=FONTS["button"],
                    corner_radius=10,
                )
                button.configure(
                    command=lambda vid=visitor_id, name=visitor_name, target=button: (
                        select_visitor(vid, name, target)
                    )
                )
                button.pack(fill="x", padx=6, pady=4)
                visitor_buttons.append(button)

        visitor_search.bind("<KeyRelease>", lambda _event: load_visitors())

        ctk.CTkButton(
            search_frame,
            text="Search",
            width=85,
            command=load_visitors,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right")

        footer = ctk.CTkFrame(
            dialog, fg_color="transparent", corner_radius=SIZES["corner"]
        )
        footer.pack(fill="x", padx=30, pady=(5, 18))

        def save_blacklist():
            visitor_id = selected["visitor_id"]
            reason = reason_box.get("1.0", "end").strip()

            if visitor_id is None:
                messagebox.showwarning(
                    "Select Visitor", "Please select a visitor.", parent=dialog
                )
                return

            if not reason:
                messagebox.showwarning(
                    "Reason Required",
                    "Please enter the reason for blacklisting.",
                    parent=dialog,
                )
                reason_box.focus_set()
                return

            confirm = messagebox.askyesno(
                "Confirm Blacklist",
                (
                    f"Block {selected['name']} from society entry?\n\n"
                    f"Reason: {reason}"
                ),
                parent=dialog,
            )

            if not confirm:
                return

            try:
                record_id = add_to_blacklist(
                    visitor_id=visitor_id,
                    reason=reason,
                    blocked_by="Security Admin",
                    notify_resident=True,
                )

                safe_log_current_admin_activity(
                    action_type="BLACKLIST_ADDED",
                    action_details=(
                        f"Blacklisted visitor {selected['name']}. " f"Reason: {reason}"
                    ),
                    target_type="BLACKLIST",
                    target_id=record_id,
                )

                messagebox.showinfo(
                    "Visitor Blacklisted",
                    f"{selected['name']} is now blocked from entry.",
                    parent=dialog,
                )

                dialog.destroy()
                self._refresh_all()

            except Exception as error:
                messagebox.showerror("Blacklist Failed", str(error), parent=dialog)

        ctk.CTkButton(
            footer,
            text="Cancel",
            width=100,
            fg_color="transparent",
            border_width=1,
            border_color=BLUE,
            command=dialog.destroy,
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right", padx=5)

        ctk.CTkButton(
            footer,
            text="⛔ Add to Blacklist",
            width=155,
            fg_color=RED,
            hover_color=RED_HOVER,
            command=save_blacklist,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right", padx=5)

        load_visitors()
        visitor_search.focus_set()

    # ======================================================
    # EDIT REASON
    # ======================================================

    def open_edit_reason_dialog(self, record_id, current_reason):
        dialog = ctk.CTkToplevel(self, fg_color=COLORS["app_bg"])
        dialog.title("Edit Blacklist Reason")
        dialog.geometry("520x330")
        dialog.resizable(False, False)
        dialog.transient(self.winfo_toplevel())
        dialog.grab_set()

        ctk.CTkLabel(
            dialog,
            text="Edit Blacklist Reason",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=(22, 10))

        reason_box = ctk.CTkTextbox(
            dialog,
            width=460,
            height=160,
            wrap="word",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
        )
        reason_box.pack(padx=25, pady=8)
        reason_box.insert("1.0", current_reason)
        reason_box.focus_set()

        buttons = ctk.CTkFrame(
            dialog, fg_color="transparent", corner_radius=SIZES["corner"]
        )
        buttons.pack(fill="x", padx=30, pady=12)

        def save_reason():
            reason = reason_box.get("1.0", "end").strip()

            if not reason:
                messagebox.showwarning(
                    "Reason Required",
                    "Blacklist reason cannot be empty.",
                    parent=dialog,
                )
                return

            try:
                changed = update_blacklist_reason(
                    record_id, reason, blocked_by="Security Admin"
                )

                if not changed:
                    messagebox.showwarning(
                        "Record Missing",
                        "The blacklist record no longer exists.",
                        parent=dialog,
                    )
                    return

                safe_log_current_admin_activity(
                    action_type="BLACKLIST_REASON_UPDATED",
                    action_details=(
                        f"Updated blacklist reason for record #{record_id}."
                    ),
                    target_type="BLACKLIST",
                    target_id=record_id,
                )

                dialog.destroy()
                self._refresh_all()

            except Exception as error:
                messagebox.showerror("Update Failed", str(error), parent=dialog)

        ctk.CTkButton(
            buttons,
            text="Cancel",
            width=100,
            fg_color="transparent",
            border_width=1,
            border_color=BLUE,
            command=dialog.destroy,
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right", padx=5)

        ctk.CTkButton(
            buttons,
            text="Save Reason",
            width=120,
            command=save_reason,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right", padx=5)

    # ======================================================
    # STATUS ACTIONS
    # ======================================================

    def remove_block(self, record_id, visitor_name):
        confirm = messagebox.askyesno(
            "Remove Blacklist Block",
            (
                f"Remove the active blacklist block for {visitor_name}?\n\n"
                "The record will remain in blacklist history."
            ),
        )

        if not confirm:
            return

        try:
            changed = deactivate_blacklist(
                record_id, changed_by="Security Admin", notify_resident=True
            )

            if changed:
                safe_log_current_admin_activity(
                    action_type="BLACKLIST_DEACTIVATED",
                    action_details=(
                        f"Deactivated blacklist record for {visitor_name}."
                    ),
                    target_type="BLACKLIST",
                    target_id=record_id,
                )

                messagebox.showinfo(
                    "Blacklist Updated",
                    f"{visitor_name} is no longer actively blocked.",
                )
            else:
                messagebox.showwarning(
                    "Record Missing", "The blacklist record no longer exists."
                )

            self._refresh_all()

        except Exception as error:
            messagebox.showerror("Update Failed", str(error))

    def reactivate_block(self, record_id, visitor_name):
        confirm = messagebox.askyesno(
            "Reactivate Blacklist", f"Block {visitor_name} from entry again?"
        )

        if not confirm:
            return

        try:
            changed = reactivate_blacklist(
                record_id, changed_by="Security Admin", notify_resident=True
            )

            if changed:
                safe_log_current_admin_activity(
                    action_type="BLACKLIST_REACTIVATED",
                    action_details=(
                        f"Reactivated blacklist record for {visitor_name}."
                    ),
                    target_type="BLACKLIST",
                    target_id=record_id,
                )

                messagebox.showinfo(
                    "Blacklist Reactivated",
                    f"{visitor_name} is actively blacklisted again.",
                )
            else:
                messagebox.showwarning(
                    "Record Missing", "The blacklist record no longer exists."
                )

            self._refresh_all()

        except Exception as error:
            messagebox.showerror("Update Failed", str(error))

    def _refresh_all(self):
        self.load_blacklist()

        if self.refresh_dashboard:
            try:
                self.refresh_dashboard()
            except Exception as error:
                print("Dashboard refresh error:", error)


# ==========================================================
# OPEN PAGE
# ==========================================================


def show_blacklist_page(parent, clear_callback=None, refresh_dashboard=None):
    """
    Open Blacklist Management.

    clear_callback is optional for compatibility with main.py page helpers.
    """

    if clear_callback:
        clear_callback()
    else:
        for widget in parent.winfo_children():
            widget.destroy()

    page = BlacklistPage(parent, refresh_dashboard=refresh_dashboard)
    page.pack(fill="both", expand=True)


# Simple alias for projects that prefer show_blacklist(parent).
def show_blacklist(parent, refresh_dashboard=None):
    show_blacklist_page(parent, refresh_dashboard=refresh_dashboard)
