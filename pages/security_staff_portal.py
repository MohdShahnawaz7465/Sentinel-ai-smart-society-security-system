"""Unified Society Staff portal for logged-in Sentinel AI workers.



Project destination:

    pages/security_staff_portal.py

"""



import os

import subprocess

import sys

import threading

from datetime import datetime

from tkinter import messagebox



import customtkinter as ctk

from PIL import Image



from database.attachment_scope import resolve_society_attachment
from database.security_event_db import total_security_alerts

from database.visit_log_db import active_visit_count, get_active_visits

from database.visitor_db import (

    get_visitor_by_id,

    todays_entries,

    todays_exits,

)

from database.security_staff_activity_db import (

    log_face_recognition_start,

    log_qr_scan,

    log_security_staff_activity,

    log_shift_check_in,

    log_shift_check_out,

    log_staff_logout,

)

from database.gate_shift_db import (

    check_in_security_staff,

    check_out_security_staff,

    get_security_staff_gate_access,

    get_todays_security_staff_shifts,

)

from database.communication_db import (

    SECURITY_STAFF,

    communication_counts_for_recipient,

)

from database.complaint_db import worker_complaint_counts

from database.staff_work_visit_db import work_order_counts
from database.emergency_sos_db import emergency_sos_counts
from database.society_document_db import society_document_counts
from ui.theme import (
    COLORS,
    FONTS,
    SIZES,
    apply_button_consistency,
    frame_style,
)





PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RECOGNITION_SCRIPT = os.path.join(PROJECT_ROOT, "recognize_face.py")





def _resolve_project_path(path):

    if not path:

        return ""



    if os.path.isabs(path):

        return path



    return os.path.join(PROJECT_ROOT, path)





def _safe_stat(function, default=0):

    """Prevent one missing statistics table from breaking the portal."""

    try:

        return function()

    except Exception as error:

        print("Security portal statistic error:", error)

        return default





class SecurityStaffPortal(ctk.CTkFrame):

    """Role-aware Society Staff dashboard rendered inside the main frame."""



    def __init__(

        self,

        parent,

        staff_session,

        logout_callback=None,

    ):

        super().__init__(parent, fg_color="transparent")



        self.parent_frame = parent

        self.staff_session = self._normalise_session(staff_session)

        self.is_security_staff = (

            self.staff_session["staff_group"] == "SECURITY"

        )



        # Preserve the selector destination on the shared parent frame. This

        # keeps logout routing available if another Staff page later rebuilds

        # the portal without explicitly forwarding the callback.

        if callable(logout_callback):

            self.parent_frame._security_staff_logout_callback = (

                logout_callback

            )

            self.logout_callback = logout_callback

        else:

            self.logout_callback = getattr(

                self.parent_frame,

                "_security_staff_logout_callback",

                None,

            )



        self.staff_photo_image = None

        self.clock_job = None

        self.refresh_job = None

        self.qr_scan_running = False

        self.recognition_process = None

        self.current_duty = None



        self._build_header()

        if self.is_security_staff:

            self._build_statistics()

            self._build_duty_panel()

            self._build_body()

        else:

            self._build_service_statistics()

            self._build_service_body()

        apply_button_consistency(self)

        self.refresh_dashboard()

        self._update_clock()

        self._schedule_refresh()



    # =====================================================

    # SESSION

    # =====================================================



    @staticmethod

    def _normalise_session(session):

        if isinstance(session, dict):

            staff_group = str(

                session.get("staff_group") or "SECURITY"

            ).strip().upper()



            if staff_group not in ("SECURITY", "SERVICE_STAFF"):

                raise ValueError("Invalid Society Staff group.")



            return {

                "staff_id": session.get("staff_id") or session.get("id"),

                "name": session.get("name") or "Society Staff",

                "phone": session.get("phone") or "",

                "email": session.get("email") or "",

                "shift": session.get("shift") or "Not assigned",

                "photo": session.get("photo") or "",

                "skills": session.get("skills") or "",

                "staff_status": (

                    session.get("staff_status")

                    or session.get("status")

                    or "ACTIVE"

                ),

                "role": session.get("role") or "SOCIETY_STAFF",

                "original_role": session.get("original_role") or "",

                "staff_group": staff_group,

                "staff_type": (

                    session.get("staff_type")

                    or (

                        "Security Guard"

                        if staff_group == "SECURITY"

                        else "Service Staff"

                    )

                ),

                "account_status": session.get("account_status") or "ACTIVE",

            }



        if isinstance(session, (tuple, list)) and len(session) >= 8:

            return {

                "staff_id": session[0],

                "name": session[1] or "Security Staff",

                "phone": session[2] or "",

                "shift": session[3] or "Not assigned",

                "photo": session[4] or "",

                "staff_status": session[5] or "ACTIVE",

                "role": session[6] or "SECURITY",

                "original_role": session[6] or "SECURITY",

                "staff_group": "SECURITY",

                "staff_type": "Security Guard",

                "email": "",

                "skills": "",

                "account_status": session[7] or "ACTIVE",

            }



        raise ValueError("Invalid Society Staff session.")



    # =====================================================

    # LAYOUT

    # =====================================================



    def _build_header(self):

        header = ctk.CTkFrame(
            self,
            height=95,
            **frame_style("card"),
        )

        header.pack(fill="x", padx=22, pady=(18, 9))

        header.pack_propagate(False)



        profile = ctk.CTkFrame(header, fg_color="transparent")

        profile.pack(side="left", fill="y", padx=16)



        photo_box = ctk.CTkFrame(

            profile,

            width=65,

            height=65,

            corner_radius=33,

            fg_color=COLORS["card_hover"],

        )

        photo_box.pack(side="left", pady=14)

        photo_box.pack_propagate(False)



        photo_label = ctk.CTkLabel(

            photo_box,

            text="" if self.is_security_staff else "",

            font=FONTS["emoji"],

        )

        photo_label.pack(fill="both", expand=True)



        photo_path = ""
        photo_category = (
            "security_staff_photo" if self.is_security_staff
            else "service_staff_photo"
        )
        for category in (photo_category, "staff_registration_upload"):
            try:
                photo_path = str(
                    resolve_society_attachment(
                        self.staff_session.get("photo"), category, require_exists=True
                    )
                )
                break
            except (FileNotFoundError, PermissionError, ValueError, OSError):
                continue

        if photo_path and os.path.isfile(photo_path):

            try:

                with Image.open(photo_path) as source:

                    image_data = source.convert("RGB").copy()



                self.staff_photo_image = ctk.CTkImage(

                    light_image=image_data,

                    dark_image=image_data,

                    size=(58, 58),

                )

                photo_label.configure(image=self.staff_photo_image, text="")

            except Exception as error:

                print("Security portal photo error:", error)



        identity = ctk.CTkFrame(profile, fg_color="transparent")

        identity.pack(side="left", padx=12, pady=14)



        ctk.CTkLabel(

            identity,

            text=f"Welcome, {self.staff_session['name']}",

            font=FONTS["section_title"],
            text_color=COLORS["text"],

        ).pack(anchor="w")



        ctk.CTkLabel(

            identity,

            text=(

                f"Staff ID: {self.staff_session['staff_id']}  •  "

                f"Type: {self.staff_session['staff_type']}"

                + (

                    f"  •  Shift: {self.staff_session['shift']}"

                    if self.is_security_staff

                    else ""

                )

            ),

            font=FONTS["body"],

            text_color=COLORS["text_muted"],

        ).pack(anchor="w", pady=(3, 0))



        right = ctk.CTkFrame(header, fg_color="transparent")

        right.pack(side="right", fill="y", padx=15)



        self.clock_label = ctk.CTkLabel(

            right,

            text="",

            font=FONTS["body_bold"],
            text_color=COLORS["primary_soft"],

        )

        self.clock_label.pack(side="left", padx=14)



        ctk.CTkButton(

            right,

            text="↻ Refresh",

            width=95,

            height=SIZES["button_height"],

            command=self.refresh_dashboard,

        ).pack(side="left", padx=5)



        ctk.CTkButton(

            right,

            text="Logout",

            width=90,

            height=SIZES["button_height"],

            fg_color=COLORS["danger"],
            text_color="#FFFFFF",

            hover_color=COLORS["danger_hover"],

            command=self.logout,

        ).pack(side="left", padx=5)



    def _build_statistics(self):

        stats = ctk.CTkFrame(self, fg_color="transparent")

        stats.pack(fill="x", padx=15, pady=5)



        self.inside_label = self._stat_card(

            stats,

            "Visitors Inside",

            "0",

            "#22C55E",

        )

        self.entries_label = self._stat_card(

            stats,

            "Today's Entries",

            "0",

            "#4F46E5",

        )

        self.exits_label = self._stat_card(

            stats,

            "Today's Exits",

            "0",

            "#F59E0B",

        )

        self.alerts_label = self._stat_card(

            stats,

            "Active Alerts",

            "0",

            "#EF4444",

        )



    def _build_service_statistics(self):

        """Build complaint-focused statistics for general service workers."""

        stats = ctk.CTkFrame(self, fg_color="transparent")

        stats.pack(fill="x", padx=15, pady=5)



        self.service_total_label = self._stat_card(

            stats, "Total Assigned", "0", "#4F46E5"

        )

        self.service_active_label = self._stat_card(

            stats, "Active Work", "0", "#4F46E5"

        )

        self.service_resident_label = self._stat_card(

            stats, "Waiting Resident", "0", "#F59E0B"

        )

        self.service_manager_label = self._stat_card(

            stats, "Waiting Manager", "0", "#0EA5E9"

        )

        self.service_completed_label = self._stat_card(

            stats, "Completed", "0", "#22C55E"

        )



    def _stat_card(self, parent, title, value, color):

        card = ctk.CTkFrame(
            parent,
            **frame_style("card"),
        )

        card.pack(side="left", fill="x", expand=True, padx=7, pady=5)



        ctk.CTkLabel(

            card,

            text=title,

            font=FONTS["body"],

            text_color=COLORS["text_muted"],

        ).pack(pady=(10, 2))



        label = ctk.CTkLabel(

            card,

            text=value,

            font=("Segoe UI", 24, "bold"),

            text_color=color,

        )

        label.pack(pady=(0, 10))

        return label



    def _build_duty_panel(self):

        """Show the logged-in guard's current roster assignment."""

        self.duty_panel = ctk.CTkFrame(
            self,
            **frame_style("subtle"),
        )

        self.duty_panel.pack(fill="x", padx=22, pady=(5, 4))



        icon = ctk.CTkLabel(

            self.duty_panel,

            text="",

            font=("Segoe UI Emoji", 25),

            width=45,

        )

        icon.pack(side="left", padx=(14, 3), pady=11)



        duty_text = ctk.CTkFrame(self.duty_panel, fg_color="transparent")

        duty_text.pack(side="left", fill="x", expand=True, pady=9)



        self.duty_title_label = ctk.CTkLabel(

            duty_text,

            text="Today's Duty: Loading...",

            font=FONTS["card_title"],
            text_color=COLORS["text"],

        )

        self.duty_title_label.pack(anchor="w")



        self.duty_detail_label = ctk.CTkLabel(

            duty_text,

            text="Checking the duty roster",

            font=FONTS["body"],

            text_color=COLORS["text_muted"],

        )

        self.duty_detail_label.pack(anchor="w", pady=(2, 0))



        duty_actions = ctk.CTkFrame(self.duty_panel, fg_color="transparent")

        duty_actions.pack(side="right", padx=14, pady=10)



        self.duty_status_label = ctk.CTkLabel(

            duty_actions,

            text="NOT ASSIGNED",

            fg_color="#64748B",

            corner_radius=7,

            font=("Segoe UI", 11, "bold"),

            padx=9,

            pady=3,

        )

        self.duty_status_label.pack(side="left", padx=5)



        self.check_in_button = ctk.CTkButton(

            duty_actions,

            text="Check In",

            width=88,

            height=34,

            fg_color=COLORS["success"],
            text_color="#FFFFFF",

            hover_color="#15803D",

            command=self.check_in_for_duty,

            state="disabled",

        )

        self.check_in_button.pack(side="left", padx=5)



        self.check_out_button = ctk.CTkButton(

            duty_actions,

            text="Check Out",

            width=92,

            height=34,

            fg_color=COLORS["staff"],
            text_color="#FFFFFF",

            hover_color=COLORS["staff_hover"],

            command=self.check_out_from_duty,

            state="disabled",

        )

        self.check_out_button.pack(side="left", padx=5)



    def _build_body(self):

        body = ctk.CTkFrame(self, fg_color="transparent")

        body.pack(fill="both", expand=True, padx=22, pady=(8, 20))



        # Scrollable because the staff portal now includes communications in

        # addition to the existing gate, patrol and incident operations.

        action_panel = ctk.CTkScrollableFrame(

            body,

            width=355,

            corner_radius=15,
            fg_color=COLORS["card"],
            border_width=1,
            border_color=COLORS["border"],
            scrollbar_button_color=COLORS["border"],
            scrollbar_button_hover_color=COLORS["card_hover"],

        )

        action_panel.pack(side="left", fill="y", padx=(0, 10))



        ctk.CTkLabel(

            action_panel,

            text="Gate Operations",

            font=FONTS["section_title"],
            text_color=COLORS["text"],

        ).pack(pady=(18, 12))



        self.qr_button = self._action_button(

            action_panel,

            "▣  Scan Guest QR",

            self.scan_guest_qr,

            COLORS["primary"],

            COLORS["primary_hover"],

        )

        self.face_recognition_button = self._action_button(

            action_panel,

            "Start Face Recognition",

            self.start_face_recognition,

            COLORS["success"],

            "#15803D",

        )

        self._action_button(

            action_panel,

            "Visitor Entry / Exit Logs",

            self.open_visit_logs,

        )

        self._action_button(

            action_panel,

            "Visitor Request Monitor",

            self.open_visitor_requests,

        )

        self._action_button(

            action_panel,

            "My Patrols",

            self.open_my_patrols,

            COLORS["manager"],

            COLORS["manager_hover"],

        )

        self._action_button(

            action_panel,

            "My Assigned Complaints",

            self.open_my_complaints,

            COLORS["warning"],

            COLORS["warning_hover"],

        )

        self._action_button(

            action_panel,

            "My Attendance",

            self.open_my_attendance,

            COLORS["staff"],

            COLORS["staff_hover"],

        )

        self.communication_button = self._action_button(

            action_panel,

            "Staff Communications",

            self.open_communications,

            COLORS["primary"],

            COLORS["primary_hover"],

        )

        self.emergency_sos_button = self._action_button(

            action_panel,

            "Emergency Responses",

            self.open_emergency_responses,

            COLORS["danger_hover"],

            COLORS["danger_dark"],

        )

        self.society_documents_button = self._action_button(

            action_panel,

            "Society Documents",

            self.open_society_documents,

            COLORS["manager"],

            COLORS["manager_hover"],

        )

        self._action_button(

            action_panel,

            "Report Emergency Incident",

            self.open_incident_report,

            COLORS["danger"],

            COLORS["danger_hover"],

        )

        self._action_button(

            action_panel,

            "Security Alerts",

            self.open_security_alerts,

            COLORS["danger"],

            COLORS["danger_hover"],

        )

        self._action_button(

            action_panel,

            "Security Center",

            self.open_security_center,

        )



        ctk.CTkLabel(

            action_panel,

            text=(

                "All physical entries and exits must be\n"

                "verified before access is granted."

            ),

            font=("Segoe UI", 11),

            justify="center",

            text_color=COLORS["text_muted"],

        ).pack(side="bottom", pady=18)



        activity_panel = ctk.CTkFrame(
            body,
            **frame_style("card"),
        )

        activity_panel.pack(side="right", fill="both", expand=True, padx=(10, 0))



        activity_header = ctk.CTkFrame(activity_panel, fg_color="transparent")

        activity_header.pack(fill="x", padx=15, pady=(15, 5))



        ctk.CTkLabel(

            activity_header,

            text="Currently Inside",

            font=FONTS["section_title"],
            text_color=COLORS["text"],

        ).pack(side="left")



        self.activity_summary = ctk.CTkLabel(

            activity_header,

            text="0 active visits",

            font=("Segoe UI", 12),

            text_color=COLORS["text_muted"],

        )

        self.activity_summary.pack(side="right")



        self.activity_frame = ctk.CTkScrollableFrame(
            activity_panel,
            fg_color=COLORS["surface_alt"],
            scrollbar_button_color=COLORS["border"],
            scrollbar_button_hover_color=COLORS["card_hover"],
        )

        self.activity_frame.pack(

            fill="both",

            expand=True,

            padx=15,

            pady=(5, 15),

        )



    def _build_service_body(self):

        """Build a focused workplace for non-security society workers."""

        body = ctk.CTkFrame(self, fg_color="transparent")

        body.pack(fill="both", expand=True, padx=22, pady=(8, 20))



        action_panel = ctk.CTkFrame(

            body,

            width=370,

            **frame_style("card"),

        )

        action_panel.pack(side="left", fill="y", padx=(0, 10))

        action_panel.pack_propagate(False)



        ctk.CTkLabel(

            action_panel,

            text="Assigned Work",

            font=FONTS["section_title"],
            text_color=COLORS["text"],

        ).pack(pady=(25, 12))



        self._action_button(

            action_panel,

            "My Assigned Complaints",

            self.open_my_complaints,

            COLORS["warning"],

            COLORS["warning_hover"],

        )

        self._action_button(

            action_panel,

            "My Attendance",

            self.open_my_attendance,

            COLORS["staff"],

            COLORS["staff_hover"],

        )

        self.emergency_sos_button = self._action_button(

            action_panel,

            "Emergency Responses",

            self.open_emergency_responses,

            COLORS["danger_hover"],

            COLORS["danger_dark"],

        )

        self.society_documents_button = self._action_button(

            action_panel,

            "Society Documents",

            self.open_society_documents,

            COLORS["manager"],

            COLORS["manager_hover"],

        )



        ctk.CTkLabel(

            action_panel,

            text=(

                "Work is assigned by the Society Manager.\n"

                "Completed work must be submitted for\n"

                "Manager approval."

            ),

            font=("Segoe UI", 12),

            justify="center",

            text_color=COLORS["text_muted"],

        ).pack(padx=20, pady=22)



        information_panel = ctk.CTkFrame(
            body,
            **frame_style("card"),
        )

        information_panel.pack(

            side="right",

            fill="both",

            expand=True,

            padx=(10, 0),

        )



        ctk.CTkLabel(

            information_panel,

            text="Society Staff Workspace",

            font=FONTS["section_title"],
            text_color=COLORS["text"],

        ).pack(pady=(35, 12))



        ctk.CTkLabel(

            information_panel,

            text=(

                f"Welcome, {self.staff_session['name']}\n\n"

                f"Staff Type: {self.staff_session['staff_type']}\n"

                f"Skills: {self.staff_session['skills'] or 'Not specified'}\n\n"

                "Open My Assigned Complaints to start work, add progress "

                "updates, and submit completed work to the Manager.\n\n"

                "Gate operations, visitor controls, patrols and security "

                "alerts are available only to Security Staff."

            ),

            font=("Segoe UI", 15),

            justify="center",

            wraplength=620,

            text_color=COLORS["text_secondary"],

        ).pack(padx=35, pady=20)



    def _action_button(
        self,
        parent,
        text,
        command,
        foreground="#FFFFFF",
        hover="#F1F5F9",
    ):
        fg_low = str(foreground or "").strip().lower()
        if fg_low in {"#dc2626", "#ef4444", "#b91c1c"}:
            bg, hov, txt, bw, bc = COLORS["danger"], COLORS["danger_hover"], "#FFFFFF", 0, COLORS["danger"]
        elif fg_low in {"#0f172a", "#1e293b", "#4f46e5", "#0F172A"}:
            bg, hov, txt, bw, bc = COLORS["primary"], COLORS["primary_hover"], "#FFFFFF", 0, COLORS["primary"]
        else:
            bg, hov, txt, bw, bc = COLORS["surface"], COLORS["surface_alt"], COLORS["text"], 1, COLORS["border"]

        button = ctk.CTkButton(
            parent,
            text=text,
            width=305,
            height=max(42, SIZES["button_height"]),
            anchor="w",
            font=FONTS["button"],
            fg_color=bg,
            hover_color=hov,
            text_color=txt,
            border_width=bw,
            border_color=bc,
            corner_radius=8,
            command=command,
        )
        button.pack(padx=16, pady=4, fill="x")
        return button



    # =====================================================

    # LIVE DATA

    # =====================================================



    def refresh_dashboard(self):

        self._refresh_emergency_sos_badge()

        self._refresh_society_document_badge()

        if not self.is_security_staff:

            self._refresh_service_dashboard()

            return



        self.inside_label.configure(text=str(_safe_stat(active_visit_count)))

        self.entries_label.configure(text=str(_safe_stat(todays_entries)))

        self.exits_label.configure(text=str(_safe_stat(todays_exits)))

        self.alerts_label.configure(text=str(_safe_stat(total_security_alerts)))

        self._refresh_communication_badge()

        self.load_today_duty()

        self.load_active_visits()



    def _refresh_service_dashboard(self):

        """Refresh this worker's complaint and approval-stage statistics."""

        try:

            complaint_counts = worker_complaint_counts(

                "SERVICE_STAFF",

                self.staff_session["staff_id"],

            )

            order_counts = work_order_counts(

                "SERVICE_STAFF",

                self.staff_session["staff_id"],

            )

        except Exception as error:

            print("Service Staff complaint statistic error:", error)

            complaint_counts = {}

            order_counts = {}



        self.service_total_label.configure(

            text=str(complaint_counts.get("ALL", 0))

        )

        self.service_active_label.configure(

            text=str(

                order_counts.get("ACTIVE", 0)

                + order_counts.get("REWORK_REQUIRED", 0)

            )

        )

        self.service_resident_label.configure(

            text=str(order_counts.get("AWAITING_RESIDENT", 0))

        )

        self.service_manager_label.configure(

            text=str(order_counts.get("AWAITING_MANAGER", 0))

        )

        self.service_completed_label.configure(

            text=str(order_counts.get("COMPLETED", 0))

        )



    def _refresh_communication_badge(self):

        """Refresh this guard's unread announcement and meeting count."""

        try:

            if not self.communication_button.winfo_exists():

                return



            counts = communication_counts_for_recipient(

                SECURITY_STAFF,

                self.staff_session["staff_id"],

            )

            unread_total = (

                counts["UNREAD_ANNOUNCEMENTS"]

                + counts["UNREAD_MEETINGS"]

            )

            text = "Staff Communications"



            if unread_total > 0:

                text += f" ({unread_total})"



            self.communication_button.configure(text=text)



        except Exception as error:

            print("Staff communication badge error:", error)


    def _refresh_emergency_sos_badge(self):

        """Show emergency assignments belonging only to this worker."""

        try:

            if not self.emergency_sos_button.winfo_exists():

                return



            counts = emergency_sos_counts(

                staff_group=self.staff_session["staff_group"],

                staff_id=self.staff_session["staff_id"],

            )

            active_count = counts.get("ACTIVE", 0)

            critical_count = counts.get("CRITICAL", 0)

            awaiting_manager = counts.get("AWAITING_MANAGER", 0)

            text = "Emergency Responses"



            if critical_count > 0:

                text += f"\n⚠ Critical ({critical_count})"

            elif awaiting_manager > 0:

                text += f" ({awaiting_manager} awaiting Manager)"

            elif active_count > 0:

                text += f" ({active_count} active)"



            self.emergency_sos_button.configure(

                text=text,

                fg_color=(
                    COLORS["danger"]
                    if critical_count > 0
                    else COLORS["danger_hover"]
                ),

                hover_color=COLORS["danger_dark"],

            )



        except Exception as error:

            print("Society Staff SOS badge error:", error)


    def _refresh_society_document_badge(self):

        """Refresh document counts for the authenticated staff identity."""

        try:

            if not self.society_documents_button.winfo_exists():

                return



            document_recipient_type = (

                "SERVICE_STAFF"

                if self.staff_session["staff_group"] == "SERVICE_STAFF"

                else "SECURITY_STAFF"

            )

            counts = society_document_counts(

                document_recipient_type,

                self.staff_session["staff_id"],

            )

            unread_count = counts.get("UNREAD", 0)

            acknowledgement_count = counts.get(

                "ACK_REQUIRED",

                0,

            )

            text = "Society Documents"



            if acknowledgement_count > 0:

                text += (

                    f"\n⚠ Acknowledge "

                    f"({acknowledgement_count})"

                )

            elif unread_count > 0:

                text += f" ({unread_count} new)"



            self.society_documents_button.configure(

                text=text,

                fg_color=(

                    COLORS["danger"]

                    if acknowledgement_count > 0

                    else COLORS["manager"]

                ),

                hover_color=(

                    COLORS["danger_hover"]

                    if acknowledgement_count > 0

                    else COLORS["manager_hover"]

                ),

            )



        except Exception as error:

            print("Society Staff document badge error:", error)



    def load_today_duty(self):

        """Load only this logged-in guard's assignments for today."""

        try:

            assignments = get_todays_security_staff_shifts(

                staff_id=self.staff_session["staff_id"]

            )

        except Exception as error:

            self.current_duty = None

            self.duty_title_label.configure(text="Today's Duty: Unable to load")

            self.duty_detail_label.configure(text=str(error))

            self.duty_status_label.configure(text="ERROR", fg_color="#DC2626")

            self.check_in_button.configure(state="disabled")

            self.check_out_button.configure(state="disabled")

            self._set_gate_operation_buttons(False)

            return



        if not assignments:

            self.current_duty = None

            self.duty_title_label.configure(text="Today's Duty: No shift assigned")

            self.duty_detail_label.configure(

                text="Contact the administrator if a duty assignment is expected."

            )

            self.duty_status_label.configure(text="NOT ASSIGNED", fg_color="#64748B")

            self.check_in_button.configure(state="disabled")

            self.check_out_button.configure(state="disabled")

            self._set_gate_operation_buttons(False)

            return



        # Prefer an active duty, then an upcoming assignment. Completed,

        # absent and cancelled records remain visible when no active one exists.

        priority = {

            "ON_DUTY": 0,

            "ASSIGNED": 1,

            "COMPLETED": 2,

            "ABSENT": 3,

            "CANCELLED": 4,

        }

        assignments.sort(key=lambda row: priority.get(row[9], 9))

        duty = assignments[0]

        self.current_duty = duty



        assignment_id = duty[0]

        gate_name = duty[4]

        shift_name = duty[5]

        start_time = duty[7]

        end_time = duty[8]

        status = duty[9]

        check_in = duty[12]

        check_out = duty[13]



        self.duty_title_label.configure(

            text=f"Today's Duty: {gate_name} • {shift_name} Shift"

        )

        self.duty_detail_label.configure(

            text=(

                f"Time: {start_time}–{end_time}   |   "

                f"Check-in: {check_in or '-'}   |   "

                f"Check-out: {check_out or '-'}   |   "

                f"Assignment #{assignment_id}"

            )

        )



        colors = {

            "ASSIGNED": "#0F172A",

            "ON_DUTY": "#16A34A",

            "COMPLETED": "#475569",

            "CANCELLED": "#DC2626",

            "ABSENT": "#D97706",

        }

        self.duty_status_label.configure(

            text=status,

            fg_color=colors.get(status, "#64748B"),

        )



        may_check_in = (

            status == "ASSIGNED"

            and not check_in

        )

        may_check_out = (

            status == "ON_DUTY"

            and bool(check_in)

            and not check_out

        )

        self.check_in_button.configure(

            state="normal" if may_check_in else "disabled"

        )

        self.check_out_button.configure(

            state="normal" if may_check_out else "disabled"

        )

        self._set_gate_operation_buttons(status == "ON_DUTY" and not check_out)



    def _set_gate_operation_buttons(self, enabled):

        """Enable physical access tools only during an active checked-in duty."""

        state = "normal" if enabled else "disabled"

        self.qr_button.configure(state=state)

        self.face_recognition_button.configure(state=state)



    def _require_active_duty(self, operation_name):

        """Authoritatively verify duty access before a physical gate action."""

        try:

            access_status, assignment = get_security_staff_gate_access(

                self.staff_session["staff_id"]

            )

        except Exception as error:

            self._log_activity(

                action_type="GATE_ACCESS_CHECK",

                details=f"{operation_name} blocked: duty check failed: {error}",

                result="FAILED",

            )

            messagebox.showerror(

                "Duty Verification Failed",

                f"Unable to verify your active duty.\n\n{error}",

            )

            return False



        if assignment:

            self.current_duty = assignment



        if access_status == "ALLOWED":

            return True



        messages = {

            "NO_SHIFT": (

                "No Duty Assigned",

                "You do not have a gate shift assigned for today."

            ),

            "CHECK_IN_REQUIRED": (

                "Check-In Required",

                "Check in to your assigned shift before using gate operations."

            ),

            "SHIFT_COMPLETED": (

                "Duty Completed",

                "This duty is already completed. Gate operations are disabled."

            ),

            "SHIFT_CANCELLED": (

                "Shift Cancelled",

                "This duty assignment was cancelled by the administrator."

            ),

            "MARKED_ABSENT": (

                "Duty Unavailable",

                "This shift is marked absent. Contact the administrator."

            ),

        }

        title, detail = messages.get(

            access_status,

            ("Access Denied", "Your current shift does not permit gate operations."),

        )

        self._log_activity(

            action_type="GATE_ACCESS_CHECK",

            details=f"{operation_name} blocked: {access_status}",

            result="DENIED",

            target_type="SecurityStaffShift" if assignment else None,

            target_id=assignment[0] if assignment else None,

        )

        messagebox.showwarning(title, detail)

        self.load_today_duty()

        return False



    def check_in_for_duty(self):

        """Check the logged-in guard into the displayed assignment."""

        if not self.current_duty:

            messagebox.showwarning("Duty Check-In", "No duty is assigned for today.")

            return



        assignment_id = self.current_duty[0]

        gate_name = self.current_duty[4]



        try:

            result, check_in_time = check_in_security_staff(assignment_id)



            if result == "CHECKED_IN":

                log_shift_check_in(

                    staff_id=self.staff_session["staff_id"],

                    staff_name=self.staff_session["name"],

                    assignment_id=assignment_id,

                    check_in_time=check_in_time,

                    gate=gate_name,

                )

                messagebox.showinfo(

                    "Duty Started",

                    f"Check-in successful.\n\nGate: {gate_name}\nTime: {check_in_time}",

                )

            elif result == "ALREADY_CHECKED_IN":

                messagebox.showinfo(

                    "Already Checked In",

                    f"You checked in earlier at {check_in_time}.",

                )

            elif result == "CANCELLED":

                messagebox.showwarning(

                    "Shift Cancelled", "This assignment has been cancelled."

                )

            else:

                messagebox.showerror("Duty Check-In", "Assignment was not found.")



            self.load_today_duty()

        except Exception as error:

            self._log_activity(

                action_type="SHIFT_CHECK_IN",

                details=f"Check-in failed for assignment #{assignment_id}: {error}",

                result="FAILED",

                target_type="SecurityStaffShift",

                target_id=assignment_id,

            )

            messagebox.showerror("Check-In Failed", str(error))



    def check_out_from_duty(self):

        """Check the logged-in guard out of the displayed assignment."""

        if not self.current_duty:

            messagebox.showwarning("Duty Check-Out", "No active duty was found.")

            return



        assignment_id = self.current_duty[0]

        gate_name = self.current_duty[4]



        if not messagebox.askyesno(

            "Complete Duty",

            f"Check out and complete duty at {gate_name}?",

        ):

            return



        try:

            result, check_out_time = check_out_security_staff(assignment_id)



            if result == "CHECKED_OUT":

                log_shift_check_out(

                    staff_id=self.staff_session["staff_id"],

                    staff_name=self.staff_session["name"],

                    assignment_id=assignment_id,

                    check_out_time=check_out_time,

                    gate=gate_name,

                )

                messagebox.showinfo(

                    "Duty Completed",

                    f"Check-out successful.\n\nGate: {gate_name}\nTime: {check_out_time}",

                )

            elif result == "ALREADY_CHECKED_OUT":

                messagebox.showinfo(

                    "Already Checked Out",

                    f"You checked out earlier at {check_out_time}.",

                )

            elif result == "NOT_CHECKED_IN":

                messagebox.showwarning(

                    "Check-In Required", "You must check in before checking out."

                )

            else:

                messagebox.showerror("Duty Check-Out", "Assignment was not found.")



            self.load_today_duty()

        except Exception as error:

            self._log_activity(

                action_type="SHIFT_CHECK_OUT",

                details=f"Check-out failed for assignment #{assignment_id}: {error}",

                result="FAILED",

                target_type="SecurityStaffShift",

                target_id=assignment_id,

            )

            messagebox.showerror("Check-Out Failed", str(error))



    def load_active_visits(self):

        for widget in self.activity_frame.winfo_children():

            widget.destroy()



        try:

            active_visits = get_active_visits()

        except Exception as error:

            active_visits = []

            ctk.CTkLabel(

                self.activity_frame,

                text=f"Unable to load active visits.\n{error}",

                font=("Segoe UI", 13),

                text_color="#EF4444",

            ).pack(pady=35)

            return



        self.activity_summary.configure(

            text=f"{len(active_visits)} active visit(s)"

        )



        if not active_visits:

            ctk.CTkLabel(

                self.activity_frame,

                text="No visitors are currently marked inside.",

                font=("Segoe UI", 14),

                text_color="#AAB2C0",

            ).pack(pady=50)

            return



        for visit in active_visits[:30]:

            self._create_visit_row(visit)



    def _create_visit_row(self, visit):

        # visit_logs stable order:

        # id, visitor_id, flat_number, entry_time, exit_time, status

        log_id, visitor_id, flat_number, entry_time, _exit_time, status = visit



        visitor_name = f"Visitor #{visitor_id}"

        visitor_type = "Visitor"



        try:

            visitor = get_visitor_by_id(visitor_id)

            if visitor:

                visitor_name = visitor[1] or visitor_name

                visitor_type = visitor[4] or visitor_type

        except Exception as error:

            print("Security portal visitor lookup error:", error)



        row = ctk.CTkFrame(self.activity_frame, corner_radius=10)

        row.pack(fill="x", padx=6, pady=5)



        ctk.CTkLabel(

            row,

            text="●",

            font=("Segoe UI", 17),

            text_color="#22C55E",

        ).pack(side="left", padx=(12, 7))



        ctk.CTkLabel(

            row,

            text=(

                f"{visitor_name}  •  {visitor_type}\n"

                f"Flat: {flat_number or '-'}  |  Entry: {entry_time or '-'}\n"

                f"Log ID: {log_id}  |  Status: {status or 'IN'}"

            ),

            justify="left",

            anchor="w",

            font=("Segoe UI", 12),

        ).pack(side="left", fill="x", expand=True, padx=5, pady=10)



    def _update_clock(self):

        if not self.winfo_exists():

            return



        self.clock_label.configure(

            text=datetime.now().strftime("%d %b %Y  •  %I:%M:%S %p")

        )

        self.clock_job = self.after(1000, self._update_clock)



    def _schedule_refresh(self):

        if not self.winfo_exists():

            return



        self.refresh_job = self.after(10000, self._auto_refresh)



    def _auto_refresh(self):

        try:

            if self.winfo_exists():

                self.refresh_dashboard()

                self._schedule_refresh()

        except Exception as error:

            print("Security portal auto-refresh error:", error)



    # =====================================================

    # GATE OPERATIONS

    # =====================================================



    def _assigned_gate_name(self):

        """Return today's assigned gate, with compatibility fallback."""

        if self.current_duty and len(self.current_duty) > 4:

            return self.current_duty[4] or "Main Gate"

        return "Main Gate"



    def _log_activity(

        self,

        action_type,

        details="",

        result="SUCCESS",

        target_type=None,

        target_id=None,

    ):

        """Write an audit entry without interrupting a gate operation."""

        try:

            return log_security_staff_activity(

                staff_id=self.staff_session["staff_id"],

                staff_name=self.staff_session["name"],

                action_type=action_type,

                action_details=details,

                gate=self._assigned_gate_name(),

                target_type=target_type,

                target_id=target_id,

                result=result,

            )

        except Exception as error:

            print("Security staff portal activity error:", error)

            return None



    def scan_guest_qr(self):

        if not self._require_active_duty("Guest QR scan"):

            return



        if self.qr_scan_running:

            messagebox.showinfo("QR Scanner", "The QR scanner is already running.")

            return



        self.qr_scan_running = True

        self.qr_button.configure(state="disabled", text="Scanning QR...")



        threading.Thread(

            target=self._scan_qr_worker,

            daemon=True,

        ).start()



    def _scan_qr_worker(self):

        visitor_id = None

        error_message = None



        try:

            from gate_pass.scan_qr import scan_qr

            visitor_id = scan_qr()

        except Exception as error:

            error_message = str(error)



        try:

            self.after(

                0,

                lambda: self._handle_qr_result(visitor_id, error_message),

            )

        except Exception:

            pass



    def _handle_qr_result(self, visitor_id, error_message):

        self.qr_scan_running = False

        self.qr_button.configure(state="normal", text="▣  Scan Guest QR")



        if error_message:

            self._log_activity(

                action_type="QR_SCAN",

                details=f"Guest QR scanner error: {error_message}",

                result="FAILED",

            )

            messagebox.showerror(

                "QR Scanner Error",

                f"Unable to scan the guest QR code.\n\n{error_message}",

            )

            return



        if visitor_id is None:

            self._log_activity(

                action_type="QR_SCAN",

                details="QR scan cancelled or no valid GUEST QR was detected",

                result="CANCELLED",

            )

            messagebox.showwarning(

                "QR Not Verified",

                "No valid GUEST QR code was scanned.",

            )

            return



        try:

            visitor = get_visitor_by_id(visitor_id)

        except Exception as error:

            self._log_activity(

                action_type="QR_SCAN",

                details=f"QR decoded but visitor lookup failed: {error}",

                result="FAILED",

                target_type="Visitor",

                target_id=visitor_id,

            )

            messagebox.showerror("Database Error", str(error))

            return



        if visitor is None:

            self._log_activity(

                action_type="QR_SCAN",

                details="QR decoded but no matching visitor record was found",

                result="DENIED",

                target_type="Visitor",

                target_id=visitor_id,

            )

            messagebox.showerror(

                "Guest Not Found",

                f"No visitor record exists for Guest ID {visitor_id}.",

            )

            return



        visitor_name = visitor[1] or f"Visitor #{visitor_id}"

        try:

            log_qr_scan(

                staff_id=self.staff_session["staff_id"],

                staff_name=self.staff_session["name"],

                visitor_id=visitor_id,

                details=f"Valid Guest QR scanned for {visitor_name}",

                gate=self._assigned_gate_name(),

                result="SUCCESS",

            )

        except Exception as error:

            print("Security Staff QR activity error:", error)



        try:

            from ui.visitor_verify_popup import VisitorVerifyPopup



            VisitorVerifyPopup(

                self,

                visitor,

                allow_callback=self._guest_verified,

            )

        except Exception as error:

            self._log_activity(

                action_type="VISITOR_VERIFY",

                details=f"Unable to open visitor verification: {error}",

                result="FAILED",

                target_type="Visitor",

                target_id=visitor_id,

            )

            messagebox.showerror(

                "Verification Error",

                f"Unable to open visitor verification.\n\n{error}",

            )



    def _guest_verified(self, visitor):

        visitor_name = visitor[1] if visitor else "Guest"

        visitor_id = visitor[0] if visitor else None



        self._log_activity(

            action_type="VISITOR_VERIFY",

            details=f"Guest QR verification accepted for {visitor_name}",

            result="SUCCESS",

            target_type="Visitor",

            target_id=visitor_id,

        )



        messagebox.showinfo(

            "Continue Verification",

            f"QR verified for {visitor_name}. Face recognition will now start.",

        )

        self.start_face_recognition()



    def start_face_recognition(self):

        if not self._require_active_duty("Face recognition"):

            return



        if not os.path.isfile(RECOGNITION_SCRIPT):

            self._log_activity(

                action_type="FACE_RECOGNITION",

                details="Face-recognition launch failed: script not found",

                result="FAILED",

            )

            messagebox.showerror(

                "File Not Found",

                f"Recognition script was not found:\n{RECOGNITION_SCRIPT}",

            )

            return



        if self.recognition_process and self.recognition_process.poll() is None:

            self._log_activity(

                action_type="FACE_RECOGNITION",

                details="Face-recognition launch ignored because it is already running",

                result="INFO",

            )

            messagebox.showinfo(

                "Face Recognition",

                "Face recognition is already running.",

            )

            return



        try:

            startupinfo = None

            if os.name == "nt":

                startupinfo = subprocess.STARTUPINFO()

                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

                startupinfo.wShowWindow = subprocess.SW_HIDE



            self.recognition_process = subprocess.Popen(

                [sys.executable, RECOGNITION_SCRIPT],

                cwd=PROJECT_ROOT,

                startupinfo=startupinfo,

            )



            try:

                log_face_recognition_start(

                    staff_id=self.staff_session["staff_id"],

                    staff_name=self.staff_session["name"],

                    gate=self._assigned_gate_name(),

                )

            except Exception as error:

                print("Face-recognition activity log error:", error)



            messagebox.showinfo(

                "Face Recognition",

                "Gate face recognition has started.",

            )

        except Exception as error:

            self._log_activity(

                action_type="FACE_RECOGNITION",

                details=f"Face-recognition process failed to start: {error}",

                result="FAILED",

            )

            messagebox.showerror(

                "Recognition Error",

                f"Unable to start face recognition.\n\n{error}",

            )



    # =====================================================

    # PAGE NAVIGATION

    # =====================================================



    def open_visit_logs(self):

        self._open_module_window("pages.visit_logs", "Visitor Entry / Exit Logs")



    def _open_module_window(self, module_name, title):

        try:

            startupinfo = None

            if os.name == "nt":

                startupinfo = subprocess.STARTUPINFO()

                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

                startupinfo.wShowWindow = subprocess.SW_HIDE



            subprocess.Popen(

                [sys.executable, "-m", module_name],

                cwd=PROJECT_ROOT,

                startupinfo=startupinfo,

            )

        except Exception as error:

            messagebox.showerror(

                title,

                f"Unable to open this page.\n\n{error}",

            )



    def open_visitor_requests(self):

        try:

            from pages.visitor_approvals import show_visitor_approvals

            window = self._create_child_window("Visitor Request Monitor")

            show_visitor_approvals(window)

        except Exception as error:

            messagebox.showerror("Visitor Requests", str(error))



    def open_my_patrols(self):

        """Open patrol assignments belonging to the logged-in guard."""

        try:

            from pages.security_staff_patrols import (

                show_security_staff_patrols,

            )



            window = self._create_child_window("My Patrols")

            show_security_staff_patrols(

                window,

                self.staff_session,

                back_callback=window.destroy,

            )

        except Exception as error:

            self._log_activity(

                action_type="PATROL_OPEN",

                details=f"Unable to open My Patrols page: {error}",

                result="FAILED",

            )

            messagebox.showerror(

                "My Patrols",

                f"Unable to open the patrol page.\n\n{error}",

            )



    def open_my_complaints(self):

        """Open only complaints assigned to the authenticated worker."""

        try:

            window = self._create_child_window("My Assigned Complaints")

            from pages.service_staff_complaints import (

                show_society_staff_complaints,

            )



            show_society_staff_complaints(

                window,

                self.staff_session,

                back_callback=window.destroy,

            )



        except Exception as error:

            messagebox.showerror(

                "Assigned Complaints",

                f"Unable to open assigned complaints.\n\n{error}",

            )



    def open_my_attendance(self):

        """Open attendance history for only the authenticated worker."""

        try:

            from pages.my_staff_attendance import show_my_staff_attendance



            window = self._create_child_window("My Attendance")

            show_my_staff_attendance(

                window,

                self.staff_session,

                back_callback=window.destroy,

            )



            self._log_activity(

                action_type="ATTENDANCE_OPEN",

                details="Opened personal staff attendance history.",

                result="SUCCESS",

            )



        except Exception as error:

            self._log_activity(

                action_type="ATTENDANCE_OPEN",

                details=f"Unable to open My Attendance page: {error}",

                result="FAILED",

            )

            messagebox.showerror(

                "My Attendance",

                f"Unable to open attendance history.\n\n{error}",

            )



    def open_communications(self):

        """Open communications for only the authenticated staff member."""

        try:

            from pages.security_staff_communications import (

                show_security_staff_communications,

            )



            staff_session = dict(self.staff_session)

            logout_callback = self.logout_callback

            parent_frame = self.parent_frame



            show_security_staff_communications(

                parent_frame,

                staff_session,

                back_callback=lambda: show_security_staff_portal(

                    parent_frame,

                    staff_session,

                    logout_callback=logout_callback,

                ),

            )



        except Exception as error:

            self._log_activity(

                action_type="COMMUNICATIONS_OPEN",

                details=f"Unable to open Staff Communications: {error}",

                result="FAILED",

            )

            messagebox.showerror(

                "Staff Communications",

                f"Unable to open the communication page.\n\n{error}",

            )



    def open_emergency_responses(self):

        """Open SOS requests assigned to the authenticated worker."""

        try:

            from pages.society_staff_emergency_sos import (

                show_society_staff_emergency_sos,

            )



            staff_session = dict(self.staff_session)

            logout_callback = self.logout_callback

            parent_frame = self.parent_frame



            show_society_staff_emergency_sos(

                parent_frame,

                staff_session,

                back_callback=lambda: show_security_staff_portal(

                    parent_frame,

                    staff_session,

                    logout_callback=logout_callback,

                ),

            )



            self._log_activity(

                action_type="EMERGENCY_RESPONSES_OPEN",

                details="Opened assigned Emergency/SOS responses.",

                result="SUCCESS",

            )



        except Exception as error:

            self._log_activity(

                action_type="EMERGENCY_RESPONSES_OPEN",

                details=f"Unable to open Emergency Responses: {error}",

                result="FAILED",

            )

            messagebox.showerror(

                "Emergency Responses",

                f"Unable to open assigned emergency responses.\n\n{error}",

            )



    def open_society_documents(self):

        """Open documents published for the authenticated worker."""

        try:

            from pages.society_documents import show_staff_documents



            staff_session = dict(self.staff_session)

            logout_callback = self.logout_callback

            parent_frame = self.parent_frame



            show_staff_documents(

                parent_frame,

                staff_session,

                back_callback=lambda: show_security_staff_portal(

                    parent_frame,

                    staff_session,

                    logout_callback=logout_callback,

                ),

            )



            self._log_activity(

                action_type="SOCIETY_DOCUMENTS_OPEN",

                details="Opened Society Documents.",

                result="SUCCESS",

            )



        except Exception as error:

            self._log_activity(

                action_type="SOCIETY_DOCUMENTS_OPEN",

                details=f"Unable to open Society Documents: {error}",

                result="FAILED",

            )

            messagebox.showerror(

                "Society Documents",

                f"Unable to open Society Documents.\n\n{error}",

            )



    def open_incident_report(self):

        """Open emergency reporting without requiring an active duty."""

        try:

            from pages.report_security_incident import show_report_security_incident



            window = self._create_child_window("Report Emergency Incident")

            show_report_security_incident(

                window,

                self.staff_session,

                gate_assignment=self.current_duty,

                back_callback=window.destroy,

                success_callback=lambda _incident_id: self.refresh_dashboard(),

            )

        except Exception as error:

            self._log_activity(

                action_type="INCIDENT_REPORT",

                details=f"Unable to open incident-report page: {error}",

                result="FAILED",

            )

            messagebox.showerror(

                "Incident Reporting",

                f"Unable to open the incident-report page.\n\n{error}",

            )



    def open_security_alerts(self):

        try:

            from pages.security_alerts import show_security_alerts

            window = self._create_child_window("Security Alerts")

            show_security_alerts(window)

        except Exception as error:

            messagebox.showerror("Security Alerts", str(error))



    def open_security_center(self):

        try:

            from pages.security_center import show_security_center

            window = self._create_child_window("Security Center")

            show_security_center(window)

        except Exception as error:

            messagebox.showerror("Security Center", str(error))



    def _create_child_window(self, title):

        """Open an operational page without destroying the staff portal."""

        window = ctk.CTkToplevel(self)

        window.title(title)

        window.geometry("1200x760")

        window.minsize(950, 620)

        window.transient(self.winfo_toplevel())

        window.after(100, window.lift)

        return window



    # =====================================================

    # LOGOUT / CLEANUP

    # =====================================================



    def logout(self):

        confirmed = messagebox.askyesno(

            "Society Staff Logout",

            f"Do you want to log out, {self.staff_session['name']}?",

        )



        if not confirmed:

            return



        if self.is_security_staff:

            try:

                log_staff_logout(

                    staff_id=self.staff_session["staff_id"],

                    staff_name=self.staff_session["name"],

                    gate=self._assigned_gate_name(),

                )

            except Exception as error:

                print("Security Staff logout activity error:", error)



        self._cancel_jobs()



        try:

            for widget in self.parent_frame.winfo_children():

                widget.destroy()



            if callable(self.logout_callback):

                self.logout_callback()

                return



            # Compatibility fallback for standalone Staff Portal use.

            from pages.security_staff_login import show_security_staff_login



            show_security_staff_login(

                self.parent_frame

            )



        except Exception as error:

            messagebox.showerror(

                "Logout Error",

                str(error)

            )



    def _cancel_jobs(self):

        for job in (self.clock_job, self.refresh_job):

            if job:

                try:

                    self.after_cancel(job)

                except Exception:

                    pass



        self.clock_job = None

        self.refresh_job = None



    def destroy(self):

        self._cancel_jobs()

        super().destroy()





# ==========================================================

# PUBLIC PAGE FUNCTION

# ==========================================================



def show_security_staff_portal(

    main_frame,

    staff_session,

    logout_callback=None,

):

    """Clear main_frame and display the role-aware Society Staff Portal."""

    for widget in main_frame.winfo_children():

        widget.destroy()



    page = SecurityStaffPortal(

        main_frame,

        staff_session,

        logout_callback=logout_callback,

    )

    page.pack(fill="both", expand=True)

    return page





# Compatibility aliases.

SocietyStaffPortal = SecurityStaffPortal

show_society_staff_portal = show_security_staff_portal

show_staff_portal = show_security_staff_portal

show_guard_portal = show_security_staff_portal
