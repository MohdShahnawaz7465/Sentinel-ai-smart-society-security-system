import sqlite3
import customtkinter as ctk
from tkinter import messagebox

from pages.visitors import save_visitor_to_db
from pages.guest_pass_history import show_guest_pass_history
from pages.current_guests import show_current_guests
from pages.resident_visit_requests import show_resident_visit_requests
from pages.resident_family_members import show_resident_family_members
from pages.resident_profile import show_resident_profile
from pages.resident_notifications import show_resident_notifications
from pages.resident_activity import show_resident_activity
from pages.resident_communications import show_resident_communications
from pages.resident_complaints import show_resident_complaints
from pages.resident_maintenance import show_resident_maintenance
from pages.resident_emergency_sos import show_resident_emergency_sos
from pages.society_documents import show_resident_documents
from database.create_database import get_connection
from database.resident_activity_db import log_resident_logout
from database.resident_notification_db import get_unread_notification_count
from database.communication_db import (
    RESIDENT,
    communication_counts_for_recipient,
)
from database.complaint_db import resident_active_complaint_count
from database.staff_work_visit_db import work_order_counts
from database.maintenance_db import maintenance_counts
from database.emergency_sos_db import emergency_sos_counts
from database.society_document_db import society_document_counts
from ui.theme import (
    COLORS,
    FONTS,
    SPACING,
    SIZES,
    apply_button_consistency,
    frame_style,
    status_color,
)


DB_NAME = "society.db"


# =========================================================
# LOAD RESIDENT DETAILS
# =========================================================
def get_resident_details(resident_id):

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT
            id,
            name,
            flat_number,
            phone,
            email,
            block,
            vehicle_number,
            emergency_contact,
            status
        FROM residents
        WHERE id = ?
        """,
        (resident_id,)
    )

    resident = cursor.fetchone()

    conn.close()

    return resident


# =========================================================
# LOAD FAMILY MEMBERS
# =========================================================
def get_family_members(resident_id):

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT
            id,
            name,
            relation,
            phone,
            age,
            gender,
            face_folder,
            status
        FROM family_members
        WHERE resident_id = ?
        ORDER BY id
        """,
        (resident_id,)
    )

    members = cursor.fetchall()

    conn.close()

    return members


def get_resident_stats(resident_id, flat_number):

    conn = get_connection()
    cursor = conn.cursor()

    # Family members
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM family_members
        WHERE resident_id = ?
        AND status = 'Active'
        """,
        (resident_id,)
    )
    family_count = cursor.fetchone()[0]

    # Active guest passes
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM guest_pass_history
        WHERE flat_number = ?
        AND pass_status = 'ACTIVE'
        """,
        (flat_number,)
    )
    active_passes = cursor.fetchone()[0]

    # Guests currently inside
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM visit_logs l
        JOIN visitors v
            ON l.visitor_id = v.id
        WHERE l.flat_number = ?
        AND l.status = 'IN'
        AND l.exit_time IS NULL
        AND v.visitor_type = 'Guest'
        """,
        (flat_number,)
    )
    current_guests = cursor.fetchone()[0]

    # Pending visitor requests
    cursor.execute(
        """
        SELECT COUNT(*)
        FROM visitor_visit_requests
        WHERE flat_number = ?
        AND approval_status = 'PENDING'
        """,
        (flat_number,)
    )
    pending_requests = cursor.fetchone()[0]

    conn.close()

    return {
        "family": family_count,
        "active_passes": active_passes,
        "current_guests": current_guests,
        "pending_requests": pending_requests
    }


# =========================================================
# RESIDENT PORTAL
# =========================================================
def show_resident_portal(
    main_frame,
    resident,
    logout_callback=None
):
    """Display the authenticated Resident Portal.

    ``logout_callback`` normally returns to the application's secure Portal
    Selection screen. It is stored on ``main_frame`` so child Resident pages
    can reopen this portal without losing the original logout destination.
    Older callers that do not supply the callback remain supported.
    """

    if callable(logout_callback):
        main_frame._resident_logout_callback = logout_callback
    else:
        logout_callback = getattr(
            main_frame,
            "_resident_logout_callback",
            None
        )

    def return_to_login_or_selector():
        """End Resident navigation without exposing Manager controls."""

        for widget in main_frame.winfo_children():
            widget.destroy()

        if callable(logout_callback):
            logout_callback()
            return

        # Compatibility fallback for older standalone Resident login flows.
        from pages.resident_login import show_resident_login

        show_resident_login(
            main_frame
        )

    # -----------------------------------------------------
    # VERIFY THE LOGGED-IN RESIDENT
    # -----------------------------------------------------
    # Never trust a name or flat number supplied by a page
    # callback. Only the resident ID is used to reload the
    # authoritative owner record from the database.

    try:
        resident_id = int(resident[0])
    except (TypeError, ValueError, IndexError):
        messagebox.showerror(
            "Resident Session Error",
            "The resident session is invalid. Please log in again."
        )

        return_to_login_or_selector()
        return

    resident_details = get_resident_details(
        resident_id
    )

    if resident_details is None:
        messagebox.showerror(
            "Resident Not Found",
            "This resident account no longer exists. Please log in again."
        )

        return_to_login_or_selector()
        return

    resident_status = resident_details[8]

    if (
        resident_status
        and resident_status.strip().lower() != "active"
    ):
        messagebox.showerror(
            "Resident Account Inactive",
            "This resident account is not active."
        )

        return_to_login_or_selector()
        return

    # From this point onward, every page receives only the
    # database-verified resident record and owner information.
    resident = resident_details
    resident_name = resident_details[1]
    flat_number = resident_details[2]

    # -----------------------------------------------------
    # LOGOUT
    # Local import avoids circular import
    # -----------------------------------------------------
    def logout():
        confirm = messagebox.askyesno(
            "Logout",
            "Are you sure you want to logout?"
        )

        if not confirm:
            return

        # Record only a confirmed logout. Activity logging is deliberately
        # non-blocking so a database issue cannot trap the resident inside
        # the portal or prevent secure session navigation.
        try:
            log_resident_logout(
                resident_id
            )
        except Exception as error:
            print(
                "Resident logout activity error:",
                error
            )

        return_to_login_or_selector()

    # -----------------------------------------------------
    # Load full resident information & stats
    # -----------------------------------------------------
    family_members = get_family_members(resident_id)
    resident_stats = get_resident_stats(
        resident_id,
        flat_number
    )

    # Resident notification badge count
    try:
        unread_notifications = get_unread_notification_count(
            resident_id
        )
    except Exception as e:
        print("Notification count error:", e)
        unread_notifications = 0

    # Resident-specific announcement and meeting badges.
    try:
        communication_counts = communication_counts_for_recipient(
            RESIDENT,
            resident_id,
        )
    except Exception as error:
        print("Resident communication count error:", error)
        communication_counts = {
            "UNREAD_ANNOUNCEMENTS": 0,
            "UNREAD_MEETINGS": 0,
        }

    # Resident-owned unresolved complaint badge.
    try:
        active_complaints = resident_active_complaint_count(
            resident_id
        )
    except Exception as error:
        print("Resident complaint count error:", error)
        active_complaints = 0

    try:
        resident_work_counts = work_order_counts(
            resident_id=resident_id
        )
        awaiting_resident_review = resident_work_counts.get(
            "AWAITING_RESIDENT",
            0,
        )
    except Exception as error:
        print("Resident work review count error:", error)
        awaiting_resident_review = 0

    # Resident maintenance attention badges.
    try:
        resident_maintenance_counts = maintenance_counts(
            resident_id
        )
    except Exception as error:
        print("Resident maintenance count error:", error)
        resident_maintenance_counts = {
            "OVERDUE": 0,
            "PENDING_PAYMENTS": 0,
            "TOTAL_BALANCE": 0,
        }

    try:
        resident_sos_counts = emergency_sos_counts(
            reporter_type="RESIDENT",
            reporter_id=resident_id,
        )
    except Exception as error:
        print("Resident SOS count error:", error)
        resident_sos_counts = {
            "UNASSIGNED": 0,
            "ACTIVE": 0,
            "CRITICAL": 0,
        }

    try:
        resident_document_counts = society_document_counts(
            "RESIDENT",
            resident_id,
        )
    except Exception as error:
        print("Resident document count error:", error)
        resident_document_counts = {
            "UNREAD": 0,
            "ACK_REQUIRED": 0,
        }

    # -----------------------------------------------------
    # Clear current page
    # -----------------------------------------------------
    for widget in main_frame.winfo_children():
        widget.destroy()

    # -----------------------------------------------------
    # Main scrollable page
    # -----------------------------------------------------
    page = ctk.CTkScrollableFrame(
        main_frame,
        fg_color="transparent",
        corner_radius=0,
        scrollbar_button_color=COLORS["border"],
        scrollbar_button_hover_color=COLORS["card_hover"],
    )

    page.pack(
        fill="both",
        expand=True,
        padx=SPACING["page_x"],
        pady=SPACING["page_y"],
    )

    # =====================================================
    # HEADER
    # =====================================================
    title = ctk.CTkLabel(
        page,
        text="🏠 Resident Portal",
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    )

    title.pack(pady=(15, 5))

    flat_label = ctk.CTkLabel(
        page,
        text=f"Welcome, {resident_name}  •  Flat {flat_number}",
        font=FONTS["body_bold"],
        text_color=COLORS["text_muted"],
    )

    flat_label.pack(pady=(0, 8))

    # -----------------------------------------------------
    # HEADER ACTIONS
    # -----------------------------------------------------
    header_actions = ctk.CTkFrame(
        page,
        **frame_style("subtle"),
    )

    header_actions.pack(
        fill="x",
        padx=25,
        pady=(4, 15)
    )

    notification_text = "🔔 Notifications"

    if unread_notifications > 0:
        notification_text += f" ({unread_notifications})"

    notification_btn = ctk.CTkButton(
        header_actions,
        text=notification_text,
        width=180,
        height=SIZES["button_height"],
        fg_color=COLORS["primary"],
        hover_color=COLORS["primary_hover"],
        command=lambda: show_resident_notifications(
            main_frame,
            resident
        )
    )

    notification_btn.pack(
        side="right",
        padx=(8, 12),
        pady=10,
    )

    def refresh_notification_badge():

        try:
            if not notification_btn.winfo_exists():
                return

            unread_count = (
                get_unread_notification_count(
                    resident_id
                )
            )

            text = "🔔 Notifications"

            if unread_count > 0:
                text += f" ({unread_count})"

            notification_btn.configure(
                text=text
            )

        except Exception as e:
            print(
                "Notification badge refresh error:",
                e
            )
            return

        notification_btn.after(
            5000,
            refresh_notification_badge
        )

    refresh_notification_badge()

    logout_btn = ctk.CTkButton(
        header_actions,
        text="🚪 Logout",
        width=130,
        height=SIZES["button_height"],
        fg_color=COLORS["danger"],
        hover_color=COLORS["danger_hover"],
        command=logout
    )

    logout_btn.pack(
        side="right",
        pady=10,
    )

    # =====================================================
    # RESIDENT SUMMARY CARDS
    # =====================================================
    stats_frame = ctk.CTkFrame(
        page,
        fg_color="transparent"
    )

    stats_frame.pack(
        fill="x",
        padx=25,
        pady=(0, 15)
    )

    for column in range(4):
        stats_frame.grid_columnconfigure(
            column,
            weight=1
        )

    def create_stat_card(column, title, value, command):

        card = ctk.CTkFrame(
            stats_frame,
            **frame_style("card"),
        )

        card.grid(
            row=0,
            column=column,
            padx=7,
            pady=5,
            sticky="nsew"
        )

        ctk.CTkLabel(
            card,
            text=title,
            font=FONTS["card_title"],
            text_color=COLORS["text_secondary"],
        ).pack(
            pady=(15, 5)
        )

        value_label = ctk.CTkLabel(
            card,
            text=str(value),
            font=("Segoe UI", 28, "bold"),
            text_color=COLORS["info"],
        )

        value_label.pack(
            pady=(0, 8)
        )

        ctk.CTkButton(
            card,
            text="View",
            width=100,
            height=SIZES["small_button_height"],
            command=command
        ).pack(
            pady=(0, 15)
        )

        return value_label

    family_count_label = create_stat_card(
        0,
        "👨👩👧 Family",
        resident_stats["family"],
        lambda: show_resident_family_members(
            main_frame,
            resident_id,
            flat_number,
            resident
        )
    )

    active_passes_label = create_stat_card(
        1,
        "🎫 Active Passes",
        resident_stats["active_passes"],
        lambda: show_guest_pass_history(
            main_frame,
            flat_number,
            resident
        )
    )

    current_guests_label = create_stat_card(
        2,
        "👤 Guests Inside",
        resident_stats["current_guests"],
        lambda: show_current_guests(
            main_frame,
            flat_number,
            resident
        )
    )

    pending_requests_label = create_stat_card(
        3,
        "🚪 Pending Requests",
        resident_stats["pending_requests"],
        lambda: show_resident_visit_requests(
            main_frame,
            flat_number,
            resident_name,
            resident
        )
    )

    def refresh_pending_requests():

        try:
            if not pending_requests_label.winfo_exists():
                return

            stats = get_resident_stats(
                resident_id,
                flat_number
            )

            pending_requests_label.configure(
                text=str(stats["pending_requests"])
            )

            visitor_request_text = "🚪 Visitor Requests"

            if stats["pending_requests"] > 0:
                visitor_request_text += (
                    f" ({stats['pending_requests']})"
                )

            if visitor_requests_btn.winfo_exists():
                visitor_requests_btn.configure(
                    text=visitor_request_text
                )

        except Exception as e:
            print(
                "Pending request refresh error:",
                e
            )
            return

        pending_requests_label.after(
            5000,
            refresh_pending_requests
        )

    def refresh_guest_stats():

        try:
            if (
                not family_count_label.winfo_exists()
                or not active_passes_label.winfo_exists()
                or not current_guests_label.winfo_exists()
            ):
                return

            stats = get_resident_stats(
                resident_id,
                flat_number
            )

            family_count_label.configure(
                text=str(stats["family"])
            )

            active_passes_label.configure(
                text=str(stats["active_passes"])
            )

            current_guests_label.configure(
                text=str(stats["current_guests"])
            )

        except Exception as e:
            print(
                "Guest stats refresh error:",
                e
            )
            return

        active_passes_label.after(
            5000,
            refresh_guest_stats
        )

    refresh_guest_stats()

    # =====================================================
    # PROFILE + FAMILY SECTION
    # =====================================================
    top_section = ctk.CTkFrame(
        page,
        fg_color="transparent",
    )

    top_section.pack(
        fill="x",
        padx=15,
        pady=10
    )

    top_section.grid_columnconfigure(
        0,
        weight=1
    )

    top_section.grid_columnconfigure(
        1,
        weight=1
    )

    # =====================================================
    # MY PROFILE CARD
    # =====================================================
    profile_card = ctk.CTkFrame(
        top_section,
        **frame_style("card"),
    )

    profile_card.grid(
        row=0,
        column=0,
        padx=10,
        pady=10,
        sticky="nsew"
    )

    ctk.CTkLabel(
        profile_card,
        text="👤 My Profile",
        font=FONTS["section_title"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=20,
        pady=(18, 12)
    )

    if resident_details:

        (
            db_id,
            db_name,
            db_flat,
            phone,
            email,
            block,
            vehicle_number,
            emergency_contact,
            status
        ) = resident_details

        # Only basic summary on dashboard
        summary_text = (
            f"Name: {db_name}\n"
            f"Flat Number: {db_flat}"
        )

        ctk.CTkLabel(
            profile_card,
            text=summary_text,
            justify="left",
            anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(
            fill="x",
            padx=20,
            pady=(5, 8)
        )

        ctk.CTkLabel(
            profile_card,
            text=f"● {status or '-'}",
            font=FONTS["body_bold"],
            text_color=status_color(status),
        ).pack(
            anchor="w",
            padx=20,
            pady=(0, 10),
        )

        view_profile_btn = ctk.CTkButton(
            profile_card,
            text="👤 View Full Profile",
            width=220,
            height=42,
            command=lambda: show_resident_profile(
                main_frame,
                resident_id,
                resident
            )
        )

        view_profile_btn.pack(
            pady=(5, 20)
        )

    else:

        ctk.CTkLabel(
            profile_card,
            text="Resident profile information not found.",
            font=("Arial", 14)
        ).pack(
            padx=20,
            pady=20
        )

    # =====================================================
    # FAMILY MEMBERS CARD
    # =====================================================
    family_card = ctk.CTkFrame(
        top_section,
        **frame_style("card"),
    )

    family_card.grid(
        row=0,
        column=1,
        padx=10,
        pady=10,
        sticky="nsew"
    )

    ctk.CTkLabel(
        family_card,
        text="👨👩👧 Family Members",
        font=FONTS["section_title"],
        text_color=COLORS["text"],
    ).pack(
        anchor="w",
        padx=20,
        pady=(18, 12)
    )

    family_count = len(family_members)

    ctk.CTkLabel(
        family_card,
        text=f"Registered Members: {family_count}",
        font=FONTS["body_bold"],
        text_color=COLORS["text_secondary"],
    ).pack(
        anchor="w",
        padx=20,
        pady=(5, 10)
    )

    if family_count == 0:

        ctk.CTkLabel(
            family_card,
            text="No family members registered.",
            font=("Arial", 14)
        ).pack(
            anchor="w",
            padx=20,
            pady=(0, 15)
        )

    else:

        ctk.CTkLabel(
            family_card,
            text="View complete family member details.",
            font=("Arial", 14)
        ).pack(
            anchor="w",
            padx=20,
            pady=(0, 15)
        )

    view_family_btn = ctk.CTkButton(
        family_card,
        text="👨👩👧 View Family Details",
        width=220,
        height=42,
        command=lambda: show_resident_family_members(
            main_frame,
            resident_id,
            flat_number,
            resident
        )
    )

    view_family_btn.pack(
        pady=(5, 20)
    )

    # =====================================================
    # GUEST MANAGEMENT SECTION
    # =====================================================
    guest_section = ctk.CTkFrame(
        page,
        **frame_style("card"),
    )

    guest_section.pack(
        fill="x",
        padx=25,
        pady=(15, 10)
    )

    ctk.CTkLabel(
        guest_section,
        text="🎫 Guest Management",
        font=FONTS["section_title"],
        text_color=COLORS["text"],
    ).pack(
        pady=(18, 15)
    )

    # -----------------------------------------------------
    # Guest form
    # -----------------------------------------------------
    form_frame = ctk.CTkFrame(
        guest_section,
        fg_color="transparent"
    )

    form_frame.pack(
        pady=5
    )

    guest_name_entry = ctk.CTkEntry(
        form_frame,
        width=260,
        height=40,
        placeholder_text="Guest Name"
    )

    guest_name_entry.grid(
        row=0,
        column=0,
        padx=8,
        pady=7
    )

    guest_phone_entry = ctk.CTkEntry(
        form_frame,
        width=260,
        height=40,
        placeholder_text="Guest Phone"
    )

    guest_phone_entry.grid(
        row=0,
        column=1,
        padx=8,
        pady=7
    )

    guest_email_entry = ctk.CTkEntry(
        form_frame,
        width=260,
        height=40,
        placeholder_text="Guest Email"
    )

    guest_email_entry.grid(
        row=1,
        column=0,
        padx=8,
        pady=7
    )

    guest_purpose_entry = ctk.CTkEntry(
        form_frame,
        width=260,
        height=40,
        placeholder_text="Purpose of Visit"
    )

    guest_purpose_entry.grid(
        row=1,
        column=1,
        padx=8,
        pady=7
    )

    # =====================================================
    # CREATE GUEST PASS
    # =====================================================
    def create_guest_pass():

        guest_name = guest_name_entry.get().strip()
        guest_phone = guest_phone_entry.get().strip()
        guest_email = guest_email_entry.get().strip()
        purpose = guest_purpose_entry.get().strip()

        if not guest_name:

            messagebox.showwarning(
                "Guest Name Required",
                "Please enter the guest name."
            )

            return

        save_visitor_to_db(
            guest_name,
            guest_phone,
            purpose,
            flat_number,
            "Guest",
            guest_email
        )

        # Clear form after successful creation
        guest_name_entry.delete(0, "end")
        guest_phone_entry.delete(0, "end")
        guest_email_entry.delete(0, "end")
        guest_purpose_entry.delete(0, "end")

    create_guest_btn = ctk.CTkButton(
        guest_section,
        text="➕ Create Guest Pass",
        width=250,
        height=45,
        command=create_guest_pass
    )

    create_guest_btn.pack(
        pady=(15, 20)
    )

    # =====================================================
    # RESIDENT ACTIONS
    # =====================================================
    action_section = ctk.CTkFrame(
        page,
        **frame_style("card"),
    )

    action_section.pack(
        fill="x",
        padx=25,
        pady=(5, 25)
    )

    ctk.CTkLabel(
        action_section,
        text="Resident Services",
        font=FONTS["section_title"],
        text_color=COLORS["text"],
    ).pack(
        pady=(15, 10)
    )

    buttons_frame = ctk.CTkFrame(
        action_section,
        fg_color="transparent"
    )

    buttons_frame.pack(
        fill="x",
        padx=18,
        pady=(5, 20)
    )

    for column in range(3):
        buttons_frame.grid_columnconfigure(
            column,
            weight=1,
            uniform="resident_action",
        )

    # -----------------------------------------------------
    # Guest Pass History
    # -----------------------------------------------------
    history_btn = ctk.CTkButton(
        buttons_frame,
        text="📋 My Guest Passes",
        width=220,
        height=45,
        command=lambda: show_guest_pass_history(
            main_frame,
            flat_number,
            resident
        )
    )

    history_btn.grid(
        row=0,
        column=0,
        padx=8,
        pady=8
    )

    # -----------------------------------------------------
    # Visitor Requests
    # -----------------------------------------------------
    visitor_request_text = "🚪 Visitor Requests"

    if resident_stats["pending_requests"] > 0:
        visitor_request_text += (
            f" ({resident_stats['pending_requests']})"
        )

    visitor_requests_btn = ctk.CTkButton(
        buttons_frame,
        text=visitor_request_text,
        width=220,
        height=45,
        command=lambda: show_resident_visit_requests(
            main_frame,
            flat_number,
            resident_name,
            resident
        )
    )

    visitor_requests_btn.grid(
        row=0,
        column=1,
        padx=8,
        pady=8
    )

    # Start pending requests auto-refresh after visitor_requests_btn is created
    refresh_pending_requests()

    # -----------------------------------------------------
    # Current Guests
    # -----------------------------------------------------
    current_guests_btn = ctk.CTkButton(
        buttons_frame,
        text="👤 Current Guests",
        width=220,
        height=45,
        command=lambda: show_current_guests(
            main_frame,
            flat_number,
            resident
        )
    )

    current_guests_btn.grid(
        row=0,
        column=2,
        padx=8,
        pady=8
    )

    # -----------------------------------------------------
    # Announcements and Meetings
    # -----------------------------------------------------
    unread_communications = (
        communication_counts["UNREAD_ANNOUNCEMENTS"]
        + communication_counts["UNREAD_MEETINGS"]
    )

    communication_text = "📬 Announcements & Meetings"

    if unread_communications > 0:
        communication_text += f" ({unread_communications})"

    communication_btn = ctk.CTkButton(
        buttons_frame,
        text=communication_text,
        width=220,
        height=45,
        fg_color=COLORS["resident"],
        hover_color=COLORS["resident_hover"],
        command=lambda: show_resident_communications(
            main_frame,
            resident,
            back_callback=lambda: show_resident_portal(
                main_frame,
                resident,
                logout_callback=logout_callback,
            ),
        ),
    )

    communication_btn.grid(
        row=1,
        column=0,
        padx=8,
        pady=8,
    )

    def refresh_communication_badge():
        try:
            if not communication_btn.winfo_exists():
                return

            counts = communication_counts_for_recipient(
                RESIDENT,
                resident_id,
            )
            unread_total = (
                counts["UNREAD_ANNOUNCEMENTS"]
                + counts["UNREAD_MEETINGS"]
            )
            button_text = "📬 Announcements & Meetings"

            if unread_total > 0:
                button_text += f" ({unread_total})"

            communication_btn.configure(text=button_text)

        except Exception as error:
            print("Communication badge refresh error:", error)
            return

        communication_btn.after(
            5000,
            refresh_communication_badge,
        )

    refresh_communication_badge()

    # -----------------------------------------------------
    # Personal Resident Activity
    # -----------------------------------------------------
    activity_btn = ctk.CTkButton(
        buttons_frame,
        text="📜 My Activity",
        width=220,
        height=45,
        command=lambda: show_resident_activity(
            main_frame,
            resident,
            back_callback=lambda: show_resident_portal(
                main_frame,
                resident,
                logout_callback=logout_callback,
            )
        )
    )

    activity_btn.grid(
        row=1,
        column=1,
        padx=8,
        pady=8
    )

    # -----------------------------------------------------
    # Resident Complaints and Service Requests
    # -----------------------------------------------------
    complaint_text = "🛠 My Complaints"

    if active_complaints > 0:
        complaint_text += f" ({active_complaints})"

    if awaiting_resident_review > 0:
        complaint_text += (
            f"\n🏠 Review Completed Work "
            f"({awaiting_resident_review})"
        )

    complaint_btn = ctk.CTkButton(
        buttons_frame,
        text=complaint_text,
        width=220,
        height=52,
        fg_color=COLORS["warning"],
        hover_color=COLORS["warning_hover"],
        command=lambda: show_resident_complaints(
            main_frame,
            resident,
            back_callback=lambda: show_resident_portal(
                main_frame,
                resident,
                logout_callback=logout_callback,
            ),
        ),
    )

    complaint_btn.grid(
        row=1,
        column=2,
        padx=8,
        pady=8,
    )

    def refresh_complaint_badge():
        try:
            if not complaint_btn.winfo_exists():
                return

            active_count = resident_active_complaint_count(
                resident_id
            )
            resident_counts = work_order_counts(
                resident_id=resident_id
            )
            review_count = resident_counts.get(
                "AWAITING_RESIDENT",
                0,
            )
            button_text = "🛠 My Complaints"

            if active_count > 0:
                button_text += f" ({active_count})"

            if review_count > 0:
                button_text += (
                    f"\n🏠 Review Completed Work "
                    f"({review_count})"
                )

            complaint_btn.configure(text=button_text)

        except Exception as error:
            print("Complaint badge refresh error:", error)
            return

        complaint_btn.after(
            5000,
            refresh_complaint_badge,
        )

    refresh_complaint_badge()

    # -----------------------------------------------------
    # Resident Maintenance Bills and Payments
    # -----------------------------------------------------
    def maintenance_button_text(counts):
        text = "🧾 My Maintenance"
        overdue = int(counts.get("OVERDUE", 0) or 0)
        pending = int(counts.get("PENDING_PAYMENTS", 0) or 0)

        if overdue > 0:
            text += f"\n⚠ Overdue ({overdue})"
        elif pending > 0:
            text += f"\n⏳ Under Review ({pending})"

        return text

    maintenance_btn = ctk.CTkButton(
        buttons_frame,
        text=maintenance_button_text(
            resident_maintenance_counts
        ),
        width=220,
        height=52,
        fg_color=(
            COLORS["danger"]
            if resident_maintenance_counts.get("OVERDUE", 0)
            else COLORS["staff"]
        ),
        hover_color=(
            COLORS["danger_hover"]
            if resident_maintenance_counts.get("OVERDUE", 0)
            else COLORS["staff_hover"]
        ),
        command=lambda: show_resident_maintenance(
            main_frame,
            resident,
            back_callback=lambda: show_resident_portal(
                main_frame,
                resident,
                logout_callback=logout_callback,
            ),
        ),
    )

    maintenance_btn.grid(
        row=2,
        column=0,
        padx=8,
        pady=8,
    )

    def refresh_maintenance_badge():
        try:
            if not maintenance_btn.winfo_exists():
                return

            counts = maintenance_counts(resident_id)
            has_overdue = counts.get("OVERDUE", 0) > 0
            maintenance_btn.configure(
                text=maintenance_button_text(counts),
                fg_color=COLORS["danger"] if has_overdue else COLORS["staff"],
                hover_color=COLORS["danger_hover"] if has_overdue else COLORS["staff_hover"],
            )

        except Exception as error:
            print("Maintenance badge refresh error:", error)
            return

        maintenance_btn.after(
            5000,
            refresh_maintenance_badge,
        )

    refresh_maintenance_badge()

    # -----------------------------------------------------
    # Resident Emergency/SOS
    # -----------------------------------------------------
    def sos_button_text(counts):
        active = int(counts.get("ACTIVE", 0) or 0)
        unassigned = int(counts.get("UNASSIGNED", 0) or 0)
        critical = int(counts.get("CRITICAL", 0) or 0)
        text = "🚨 Emergency SOS"

        if critical > 0:
            text += f"\n⚠ Critical Active ({critical})"
        elif active + unassigned > 0:
            text += f"\nResponse Active ({active + unassigned})"

        return text

    emergency_sos_btn = ctk.CTkButton(
        buttons_frame,
        text=sos_button_text(resident_sos_counts),
        width=220,
        height=52,
        fg_color=COLORS["danger"],
        hover_color=COLORS["danger_dark"],
        command=lambda: show_resident_emergency_sos(
            main_frame,
            resident,
            back_callback=lambda: show_resident_portal(
                main_frame,
                resident,
                logout_callback=logout_callback,
            ),
        ),
    )

    emergency_sos_btn.grid(
        row=2,
        column=1,
        padx=8,
        pady=8,
    )

    def refresh_sos_badge():
        try:
            if not emergency_sos_btn.winfo_exists():
                return

            counts = emergency_sos_counts(
                reporter_type="RESIDENT",
                reporter_id=resident_id,
            )
            emergency_sos_btn.configure(
                text=sos_button_text(counts)
            )

        except Exception as error:
            print("Resident SOS badge refresh error:", error)
            return

        emergency_sos_btn.after(
            5000,
            refresh_sos_badge,
        )

    refresh_sos_badge()

    # -----------------------------------------------------
    # Society Documents
    # -----------------------------------------------------
    def document_button_text(counts):
        unread = int(counts.get("UNREAD", 0) or 0)
        acknowledgement = int(
            counts.get("ACK_REQUIRED", 0) or 0
        )
        text = "📚 Society Documents"

        if acknowledgement > 0:
            text += (
                f"\n⚠ Acknowledge ({acknowledgement})"
            )
        elif unread > 0:
            text += f" ({unread} new)"

        return text

    society_documents_btn = ctk.CTkButton(
        buttons_frame,
        text=document_button_text(
            resident_document_counts
        ),
        width=220,
        height=52,
        fg_color=(
            COLORS["danger"]
            if resident_document_counts.get(
                "ACK_REQUIRED",
                0,
            )
            else COLORS["manager"]
        ),
        hover_color=(
            COLORS["danger_hover"]
            if resident_document_counts.get(
                "ACK_REQUIRED",
                0,
            )
            else COLORS["manager_hover"]
        ),
        command=lambda: show_resident_documents(
            main_frame,
            resident,
            back_callback=lambda: show_resident_portal(
                main_frame,
                resident,
                logout_callback=logout_callback,
            ),
        ),
    )

    society_documents_btn.grid(
        row=2,
        column=2,
        padx=8,
        pady=8,
    )

    def refresh_document_badge():
        try:
            if not society_documents_btn.winfo_exists():
                return

            counts = society_document_counts(
                "RESIDENT",
                resident_id,
            )
            needs_acknowledgement = (
                counts.get("ACK_REQUIRED", 0) > 0
            )
            society_documents_btn.configure(
                text=document_button_text(counts),
                fg_color=(
                    COLORS["danger"]
                    if needs_acknowledgement
                    else COLORS["manager"]
                ),
                hover_color=(
                    COLORS["danger_hover"]
                    if needs_acknowledgement
                    else COLORS["manager_hover"]
                ),
            )

        except Exception as error:
            print(
                "Resident document badge refresh error:",
                error,
            )
            return

        society_documents_btn.after(
            5000,
            refresh_document_badge,
        )

    refresh_document_badge()

    # Make the service grid expand evenly on different window sizes while
    # preserving taller multi-line alert buttons.
    for child in buttons_frame.winfo_children():
        if isinstance(child, ctk.CTkButton):
            child.grid_configure(sticky="ew")

    apply_button_consistency(page)
