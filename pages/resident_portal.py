"""Authenticated Resident Portal with Manager-style Left Sidebar and Dashboard."""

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
    SIZES,
    apply_button_consistency,
    frame_style,
    get_brand_logo,
    install_sidebar_active_state,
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
        (resident_id,),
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
        (resident_id,),
    )
    members = cursor.fetchall()
    conn.close()
    return members


def get_resident_stats(resident_id, flat_number):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT COUNT(*)
        FROM family_members
        WHERE resident_id = ?
        AND status = 'Active'
        """,
        (resident_id,),
    )
    family_count = cursor.fetchone()[0]

    cursor.execute(
        """
        SELECT COUNT(*)
        FROM guest_pass_history
        WHERE flat_number = ?
        AND pass_status = 'ACTIVE'
        """,
        (flat_number,),
    )
    active_passes = cursor.fetchone()[0]

    cursor.execute(
        """
        SELECT COUNT(*)
        FROM visit_logs l
        JOIN visitors v ON l.visitor_id = v.id
        WHERE l.flat_number = ?
        AND l.status = 'IN'
        AND l.exit_time IS NULL
        AND v.visitor_type = 'Guest'
        """,
        (flat_number,),
    )
    current_guests = cursor.fetchone()[0]

    cursor.execute(
        """
        SELECT COUNT(*)
        FROM visitor_visit_requests
        WHERE flat_number = ?
        AND approval_status = 'PENDING'
        """,
        (flat_number,),
    )
    pending_requests = cursor.fetchone()[0]

    conn.close()
    return {
        "family": family_count,
        "active_passes": active_passes,
        "current_guests": current_guests,
        "pending_requests": pending_requests,
    }


# =========================================================
# RESIDENT PORTAL
# =========================================================
def show_resident_portal(
    main_frame,
    resident,
    logout_callback=None,
):
    """Display the authenticated Resident Portal with left sidebar & right dashboard."""
    # If a sub-page's Back button calls show_resident_portal(content_frame, resident),
    # render the Overview cleanly inside content_frame without nesting sidebars.
    if callable(getattr(main_frame, "_resident_overview_loader", None)):
        main_frame._resident_overview_loader()
        return

    if callable(logout_callback):
        main_frame._resident_logout_callback = logout_callback
    else:
        logout_callback = getattr(main_frame, "_resident_logout_callback", None)

    def return_to_login_or_selector():
        for widget in main_frame.winfo_children():
            widget.destroy()
        if callable(logout_callback):
            logout_callback()
            return
        from pages.resident_login import show_resident_login
        show_resident_login(main_frame)

    # -----------------------------------------------------
    # VERIFY THE LOGGED-IN RESIDENT
    # -----------------------------------------------------
    try:
        resident_id = int(resident[0])
    except (TypeError, ValueError, IndexError):
        messagebox.showerror(
            "Resident Session Error",
            "The resident session is invalid. Please log in again.",
        )
        return_to_login_or_selector()
        return

    resident_details = get_resident_details(resident_id)
    if resident_details is None:
        messagebox.showerror(
            "Resident Not Found",
            "This resident account no longer exists. Please log in again.",
        )
        return_to_login_or_selector()
        return

    resident_status = resident_details[8]
    if resident_status and resident_status.strip().lower() != "active":
        messagebox.showerror(
            "Resident Account Inactive",
            "This resident account is not active.",
        )
        return_to_login_or_selector()
        return

    resident = resident_details
    resident_name = resident_details[1]
    flat_number = resident_details[2]

    def logout():
        if not messagebox.askyesno("Logout", "Are you sure you want to logout?"):
            return
        try:
            log_resident_logout(resident_id)
        except Exception as error:
            print("Resident logout activity error:", error)
        return_to_login_or_selector()

    # Load initial counts for sidebar badges
    try:
        unread_notifications = get_unread_notification_count(resident_id)
    except Exception:
        unread_notifications = 0

    try:
        communication_counts = communication_counts_for_recipient(RESIDENT, resident_id)
    except Exception:
        communication_counts = {"UNREAD_ANNOUNCEMENTS": 0, "UNREAD_MEETINGS": 0}

    try:
        active_complaints = resident_active_complaint_count(resident_id)
    except Exception:
        active_complaints = 0

    try:
        awaiting_resident_review = work_order_counts(resident_id=resident_id).get("AWAITING_RESIDENT", 0)
    except Exception:
        awaiting_resident_review = 0

    try:
        resident_maintenance_counts = maintenance_counts(resident_id)
    except Exception:
        resident_maintenance_counts = {"OVERDUE": 0, "PENDING_PAYMENTS": 0, "TOTAL_BALANCE": 0}

    try:
        resident_sos_counts = emergency_sos_counts(reporter_type="RESIDENT", reporter_id=resident_id)
    except Exception:
        resident_sos_counts = {"UNASSIGNED": 0, "ACTIVE": 0, "CRITICAL": 0}

    try:
        resident_document_counts = society_document_counts("RESIDENT", resident_id)
    except Exception:
        resident_document_counts = {"UNREAD": 0, "ACK_REQUIRED": 0}

    resident_stats = get_resident_stats(resident_id, flat_number)

    # -----------------------------------------------------
    # Clear container & build Two-Panel SaaS Shell
    # -----------------------------------------------------
    for widget in main_frame.winfo_children():
        widget.destroy()

    shell = ctk.CTkFrame(main_frame, fg_color=COLORS["app_bg"], corner_radius=0)
    shell.pack(fill="both", expand=True)

    sidebar = ctk.CTkScrollableFrame(
        shell,
        width=260,
        fg_color=COLORS["sidebar_bg"],
        border_width=1,
        border_color=COLORS["border"],
        corner_radius=14,
        scrollbar_button_color=COLORS["border"],
        scrollbar_button_hover_color=COLORS["card_hover"],
    )
    sidebar.pack(side="left", fill="y", padx=(10, 6), pady=10)

    content_frame = ctk.CTkFrame(
        shell,
        fg_color=COLORS["surface"],
        border_width=1,
        border_color=COLORS["border"],
        corner_radius=14,
    )
    content_frame.pack(side="right", fill="both", expand=True, padx=(6, 10), pady=10)

    # -----------------------------------------------------
    # SIDEBAR HEADER
    # -----------------------------------------------------
    brand_logo = get_brand_logo((34, 34))
    ctk.CTkLabel(
        sidebar,
        text="  Resident Portal" if brand_logo else "Resident Portal",
        image=brand_logo,
        compound="left",
        font=FONTS["brand"],
        text_color=COLORS["text"],
    ).pack(pady=(16, 6), padx=12)

    identity_pill = ctk.CTkFrame(
        sidebar,
        fg_color=COLORS["surface_alt"],
        corner_radius=10,
        border_width=1,
        border_color=COLORS["border_soft"],
    )
    identity_pill.pack(fill="x", padx=10, pady=(0, 10))
    ctk.CTkLabel(
        identity_pill,
        text=f"{resident_name}\nFlat {flat_number}",
        font=FONTS["caption_bold"],
        text_color=COLORS["text_secondary"],
        justify="center",
    ).pack(padx=10, pady=8)

    def sidebar_section(label_text):
        ctk.CTkLabel(
            sidebar,
            text=label_text.upper(),
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
            anchor="w",
        ).pack(fill="x", padx=14, pady=(10, 4))

    def nav_btn(text, cmd, fg=None, hover=None, text_col=None):
        kwargs = {
            "text": text,
            "width": 236,
            "height": 40,
            "anchor": "w",
            "command": cmd,
        }
        if fg:
            kwargs["fg_color"] = fg
        if hover:
            kwargs["hover_color"] = hover
        if text_col:
            kwargs["text_color"] = text_col
        btn = ctk.CTkButton(sidebar, **kwargs)
        btn.pack(pady=3, padx=10, fill="x")
        return btn

    # -----------------------------------------------------
    # RIGHT CONTENT OVERVIEW RENDERER
    # -----------------------------------------------------
    def render_overview():
        for w in content_frame.winfo_children():
            w.destroy()

        fresh_details = get_resident_details(resident_id) or resident_details
        fresh_family = get_family_members(resident_id)
        fresh_stats = get_resident_stats(resident_id, flat_number)

        page = ctk.CTkScrollableFrame(
            content_frame,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color=COLORS["border"],
            scrollbar_button_hover_color=COLORS["card_hover"],
        )
        page.pack(fill="both", expand=True, padx=16, pady=12)

        # Header Row
        header = ctk.CTkFrame(page, fg_color="transparent")
        header.pack(fill="x", padx=6, pady=(4, 12))

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left")
        ctk.CTkLabel(
            title_box,
            text="Resident Command Center",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_box,
            text=f"Welcome back, {resident_name}  •  Flat {flat_number}",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(anchor="w", pady=(2, 0))

        pill = ctk.CTkFrame(
            header,
            fg_color=COLORS["success_bg"],
            corner_radius=8,
            border_width=1,
            border_color=COLORS["success"],
        )
        pill.pack(side="right", pady=6)
        ctk.CTkLabel(
            pill,
            text=f" ● {fresh_details[8] or 'ACTIVE'} ",
            font=FONTS["badge"],
            text_color=COLORS["success"],
        ).pack(padx=10, pady=4)

        # 4 Uniform KPI Stat Cards
        stats_frame = ctk.CTkFrame(page, fg_color="transparent")
        stats_frame.pack(fill="x", padx=2, pady=(0, 12))
        for col_idx in range(4):
            stats_frame.grid_columnconfigure(col_idx, weight=1, uniform="res_kpi")

        def make_kpi(col, title_txt, val, dot_col, click_cmd):
            card = ctk.CTkFrame(stats_frame, **frame_style("card"), height=96, cursor="hand2")
            card.grid(row=0, column=col, padx=5, pady=4, sticky="ew")
            card.pack_propagate(False)

            top = ctk.CTkFrame(card, fg_color="transparent")
            top.pack(fill="x", padx=14, pady=(12, 2))
            ctk.CTkLabel(
                top,
                text=title_txt,
                font=FONTS["card_title"],
                text_color=COLORS["text_secondary"],
                anchor="w",
            ).pack(side="left")
            dot = ctk.CTkFrame(top, width=8, height=8, corner_radius=4, fg_color=dot_col)
            dot.pack(side="right")
            dot.pack_propagate(False)

            val_lbl = ctk.CTkLabel(
                card,
                text=str(val),
                font=("Segoe UI", 24, "bold"),
                text_color=COLORS["text"],
                anchor="w",
            )
            val_lbl.pack(fill="x", padx=14, pady=(2, 8))

            for w in (card, top, val_lbl):
                w.bind("<Button-1>", lambda _e: click_cmd())
            return val_lbl

        make_kpi(0, "Family Members", fresh_stats["family"], COLORS["primary"],
                 lambda: open_subpage(lambda: show_resident_family_members(content_frame, resident_id, flat_number, resident), family_btn))
        make_kpi(1, "Active Passes", fresh_stats["active_passes"], COLORS["success"],
                 lambda: open_subpage(lambda: show_guest_pass_history(content_frame, flat_number, resident), passes_btn))
        make_kpi(2, "Guests Inside", fresh_stats["current_guests"], COLORS["resident"],
                 lambda: open_subpage(lambda: show_current_guests(content_frame, flat_number, resident), current_guests_btn))
        make_kpi(3, "Pending Requests", fresh_stats["pending_requests"], COLORS["warning"],
                 lambda: open_subpage(lambda: show_resident_visit_requests(content_frame, flat_number, resident_name, resident), visitor_requests_btn))

        # 2 Uniform 50/50 Cards: Profile + Family
        top_section = ctk.CTkFrame(page, fg_color="transparent")
        top_section.pack(fill="x", padx=2, pady=(0, 12))
        top_section.grid_columnconfigure(0, weight=1, uniform="res_top")
        top_section.grid_columnconfigure(1, weight=1, uniform="res_top")

        profile_card = ctk.CTkFrame(top_section, **frame_style("card"))
        profile_card.grid(row=0, column=0, padx=5, pady=4, sticky="nsew")

        ctk.CTkLabel(
            profile_card,
            text="My Flat & Profile",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=18, pady=(16, 8))

        ctk.CTkLabel(
            profile_card,
            text=f"Resident: {fresh_details[1]}\nFlat: {fresh_details[2]}  •  Block: {fresh_details[5] or '-'}\nPhone: {fresh_details[3] or '-'}",
            justify="left",
            anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(fill="x", padx=18, pady=(0, 12))

        ctk.CTkButton(
            profile_card,
            text="View Full Profile",
            height=38,
            fg_color=COLORS["surface"],
            hover_color=COLORS["surface_alt"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            command=lambda: open_subpage(lambda: show_resident_profile(content_frame, resident_id, resident), profile_btn),
        ).pack(anchor="w", padx=18, pady=(0, 16))

        family_card = ctk.CTkFrame(top_section, **frame_style("card"))
        family_card.grid(row=0, column=1, padx=5, pady=4, sticky="nsew")

        ctk.CTkLabel(
            family_card,
            text="Family Directory",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=18, pady=(16, 8))

        fam_count = len(fresh_family)
        fam_msg = (
            "No family members registered yet.\nAdd members for contactless gate entry."
            if fam_count == 0
            else f"{fam_count} registered family member(s).\nManage profiles & face enrollment."
        )
        ctk.CTkLabel(
            family_card,
            text=fam_msg,
            justify="left",
            anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(fill="x", padx=18, pady=(0, 12))

        ctk.CTkButton(
            family_card,
            text="Manage Family Members",
            height=38,
            fg_color=COLORS["surface"],
            hover_color=COLORS["surface_alt"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            command=lambda: open_subpage(lambda: show_resident_family_members(content_frame, resident_id, flat_number, resident), family_btn),
        ).pack(anchor="w", padx=18, pady=(0, 16))

        # Quick Invite Guest Card (Uniform 2-Column Form)
        guest_section = ctk.CTkFrame(page, **frame_style("card"))
        guest_section.pack(fill="x", padx=7, pady=(0, 12))

        ctk.CTkLabel(
            guest_section,
            text="Quick Pre-Invite Guest",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=18, pady=(16, 2))
        ctk.CTkLabel(
            guest_section,
            text="Register an upcoming guest for your flat directly from the dashboard.",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", padx=18, pady=(0, 12))

        form_frame = ctk.CTkFrame(guest_section, fg_color="transparent")
        form_frame.pack(fill="x", padx=12, pady=(0, 8))
        form_frame.grid_columnconfigure(0, weight=1, uniform="gform")
        form_frame.grid_columnconfigure(1, weight=1, uniform="gform")

        guest_name_entry = ctk.CTkEntry(form_frame, height=40, placeholder_text="Guest Name *",
                                        fg_color=COLORS["surface"], border_color=COLORS["border"])
        guest_name_entry.grid(row=0, column=0, padx=6, pady=6, sticky="ew")

        guest_phone_entry = ctk.CTkEntry(form_frame, height=40, placeholder_text="Guest Phone",
                                         fg_color=COLORS["surface"], border_color=COLORS["border"])
        guest_phone_entry.grid(row=0, column=1, padx=6, pady=6, sticky="ew")

        guest_email_entry = ctk.CTkEntry(form_frame, height=40, placeholder_text="Guest Email",
                                         fg_color=COLORS["surface"], border_color=COLORS["border"])
        guest_email_entry.grid(row=1, column=0, padx=6, pady=6, sticky="ew")

        guest_purpose_entry = ctk.CTkEntry(form_frame, height=40, placeholder_text="Purpose of Visit",
                                           fg_color=COLORS["surface"], border_color=COLORS["border"])
        guest_purpose_entry.grid(row=1, column=1, padx=6, pady=6, sticky="ew")

        def create_guest_pass():
            gname = guest_name_entry.get().strip()
            if not gname:
                messagebox.showwarning("Guest Name Required", "Please enter the guest name.")
                return
            save_visitor_to_db(
                gname,
                guest_phone_entry.get().strip(),
                guest_purpose_entry.get().strip(),
                flat_number,
                "Guest",
                guest_email_entry.get().strip(),
            )
            guest_name_entry.delete(0, "end")
            guest_phone_entry.delete(0, "end")
            guest_email_entry.delete(0, "end")
            guest_purpose_entry.delete(0, "end")

        ctk.CTkButton(
            guest_section,
            text="Create Guest Pass",
            width=210,
            height=40,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color="#FFFFFF",
            font=FONTS["button"],
            command=create_guest_pass,
        ).pack(anchor="w", padx=18, pady=(6, 18))

    content_frame._resident_overview_loader = render_overview

    def open_subpage(loader_fn, btn=None):
        if btn is not None and callable(activate_nav):
            activate_nav(btn)
        loader_fn()

    # -----------------------------------------------------
    # SIDEBAR NAVIGATION BUTTONS
    # -----------------------------------------------------
    sidebar_section("Overview")
    dashboard_btn = nav_btn("Dashboard", render_overview)

    sidebar_section("Gate & Guests")
    req_txt = "Visitor Requests" + (f" ({resident_stats['pending_requests']})" if resident_stats["pending_requests"] > 0 else "")
    visitor_requests_btn = nav_btn(req_txt, lambda: show_resident_visit_requests(content_frame, flat_number, resident_name, resident))
    passes_btn = nav_btn("My Guest Passes", lambda: show_guest_pass_history(content_frame, flat_number, resident))
    current_guests_btn = nav_btn("Current Guests", lambda: show_current_guests(content_frame, flat_number, resident))

    sidebar_section("Home & Society")
    profile_btn = nav_btn("My Profile", lambda: show_resident_profile(content_frame, resident_id, resident))
    family_btn = nav_btn("Family Members", lambda: show_resident_family_members(content_frame, resident_id, flat_number, resident))

    unread_comm = communication_counts["UNREAD_ANNOUNCEMENTS"] + communication_counts["UNREAD_MEETINGS"]
    comm_txt = "Announcements" + (f" ({unread_comm})" if unread_comm > 0 else "")
    communication_btn = nav_btn(comm_txt, lambda: show_resident_communications(content_frame, resident, back_callback=render_overview))

    doc_unread = int(resident_document_counts.get("UNREAD", 0) or 0)
    doc_ack = int(resident_document_counts.get("ACK_REQUIRED", 0) or 0)
    doc_txt = "Society Documents" + (f" ({doc_ack}!)" if doc_ack > 0 else (f" ({doc_unread})" if doc_unread > 0 else ""))
    society_documents_btn = nav_btn(doc_txt, lambda: show_resident_documents(content_frame, resident, back_callback=render_overview))

    sidebar_section("Services & Safety")
    comp_txt = "My Complaints" + (f" ({active_complaints})" if active_complaints > 0 else "")
    complaint_btn = nav_btn(comp_txt, lambda: show_resident_complaints(content_frame, resident, back_callback=render_overview))

    overdue_m = int(resident_maintenance_counts.get("OVERDUE", 0) or 0)
    maint_txt = "My Maintenance" + (f" ({overdue_m}!)" if overdue_m > 0 else "")
    maintenance_btn = nav_btn(maint_txt, lambda: show_resident_maintenance(content_frame, resident, back_callback=render_overview))

    activity_btn = nav_btn("My Activity", lambda: show_resident_activity(content_frame, resident, back_callback=render_overview))

    notif_txt = "Notifications" + (f" ({unread_notifications})" if unread_notifications > 0 else "")
    notification_btn = nav_btn(notif_txt, lambda: show_resident_notifications(content_frame, resident))

    sos_active = int(resident_sos_counts.get("ACTIVE", 0) or 0) + int(resident_sos_counts.get("UNASSIGNED", 0) or 0)
    sos_txt = "Emergency SOS" + (f" ({sos_active})" if sos_active > 0 else "")
    emergency_sos_btn = nav_btn(
        sos_txt,
        lambda: show_resident_emergency_sos(content_frame, resident, back_callback=render_overview),
        fg=COLORS["danger"],
        hover=COLORS["danger_hover"],
        text_col="#FFFFFF",
    )

    logout_btn = nav_btn(
        "Logout",
        logout,
        fg=COLORS["danger"],
        hover=COLORS["danger_hover"],
        text_col="#FFFFFF",
    )

    apply_button_consistency(sidebar)
    activate_nav = install_sidebar_active_state(
        sidebar,
        exclude_widgets=(emergency_sos_btn, logout_btn),
        default_active=dashboard_btn,
    )

    # Background badge refreshers
    def refresh_badges():
        try:
            if not sidebar.winfo_exists():
                return
            st = get_resident_stats(resident_id, flat_number)
            visitor_requests_btn.configure(
                text="Visitor Requests" + (f" ({st['pending_requests']})" if st["pending_requests"] > 0 else "")
            )
            unr = get_unread_notification_count(resident_id)
            notification_btn.configure(text="Notifications" + (f" ({unr})" if unr > 0 else ""))
        except Exception:
            return
        sidebar.after(6000, refresh_badges)

    refresh_badges()
    render_overview()
