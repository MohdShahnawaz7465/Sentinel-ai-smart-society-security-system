import customtkinter as ctk
import os
import subprocess
import sys
import sqlite3
import json
import time
from tkinter import messagebox, simpledialog
from datetime import datetime
from pages.visitors import *
from pages.residents import *
from pages.search import search_person
from database.create_database import get_connection
from database.report_scope import report_condition
from ui.modern_dashboard import ModernDashboard
from pages.unknown_persons import show_unknown_persons
from pages.security_alerts import show_security_alerts
from pages.helpers.dashboard_charts import visitors_chart
from pages.security_center import show_security_center
from database.security_event_db import total_security_alerts
from database.security_event_db import total_unknown_detected
from pages.resident_portal import show_resident_portal
from pages.resident_login import show_resident_login
from pages.resident_update_requests import show_resident_update_requests
from pages.blacklist import show_blacklist_page
from pages.security_staff import show_security_staff
from pages.security_staff_login import show_security_staff_login
from pages.security_staff_portal import show_security_staff_portal
from pages.security_staff_activity import show_security_staff_activity
from pages.staff_registration_requests import (
    show_staff_registration_requests,
)
from pages.society_staff_attendance import (
    show_society_staff_attendance,
)
from pages.gate_shift_management import show_gate_shift_management
from pages.incident_patrol_management import show_incident_patrol_management
from database.society_admin_account_db import (
    clear_active_admin_session,
    get_society_admin,
    log_society_admin_logout,
    set_active_admin_session,
    society_admin_exists,
    installation_has_manager,
)
from pages.society_admin_login import show_society_admin_login
from pages.admin_activity import show_admin_activity
from pages.portal_selector import show_portal_selector
from pages.society_selector import show_society_selector
from pages.society_setup import show_society_setup
from pages.society_registration import show_society_registration
from database.society_access_db import portal_society_available
from database.gate_camera_db import authorize_gate_camera
from database.society_session import set_current_society, clear_current_society
from database.profile_update_scope import pending_profile_update_count
from database.visit_request_scope import pending_visit_request_count
from pages.society_admin_profile import show_society_admin_profile
from pages.society_admin_setup import show_society_admin_setup
from pages.communication_management import (
    show_communication_management,
)
from pages.complaint_management import show_complaint_management
from pages.maintenance_management import show_maintenance_management
from pages.emergency_sos_management import show_emergency_sos_management
from pages.society_document_management import show_society_document_management
from pages.manager_reports import show_manager_reports
from pages.system_settings import show_system_settings
from pages.system_health import show_system_health
from utils.app_logger import install_global_exception_handler
from ui.theme import (
    COLORS,
    FONTS,
    SIZES,
    apply_button_consistency,
    configure_root,
    get_brand_logo,
    initialize_theme,
    install_sidebar_active_state,
)
from database.complaint_db import active_complaint_count
from database.maintenance_db import maintenance_counts
from database.emergency_sos_db import emergency_sos_counts
from database.society_document_db import society_document_counts
from database.staff_registration_request_db import (
    staff_registration_request_counts,
)
from database.society_staff_entry_db import (
    society_staff_visit_counts,
)


# ==========================================================
# PROJECT PATHS AND BACKGROUND PROCESSES
# ==========================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

CAPTURE_SCRIPT = os.path.join(
    BASE_DIR,
    "capture_faces.py"
)

TRAIN_SCRIPT = os.path.join(
    BASE_DIR,
    "train_model.py"
)

RECOGNITION_SCRIPT = os.path.join(
    BASE_DIR,
    "recognize_face.py"
)

background_processes = {}
current_admin_session = None
selected_society = None
demo_mode_active = False
gate_stop_pending = False
app_logger = install_global_exception_handler()


# ---------------- FUNCTIONS ---------------- #

def launch_project_script(
    process_name,
    script_path,
    arguments=None
):
    """Launch one project script using the active virtual environment."""

    arguments = arguments or []

    if not os.path.isfile(script_path):
        messagebox.showerror(
            "File Not Found",
            f"Required file was not found:\n\n{script_path}"
        )
        return None

    existing_process = background_processes.get(
        process_name
    )

    if (
        existing_process is not None
        and existing_process.poll() is None
    ):
        messagebox.showwarning(
            "Already Running",
            f"{process_name} is already running."
        )
        return existing_process

    camera_process_names = {
        "Face Capture",
        "Face Recognition"
    }

    if process_name in camera_process_names:
        for camera_process_name in camera_process_names:
            camera_process = background_processes.get(
                camera_process_name
            )

            if (
                camera_process is not None
                and camera_process.poll() is None
            ):
                messagebox.showwarning(
                    "Camera Already In Use",
                    (
                        f"{camera_process_name} is already using "
                        "the camera. Close it before starting "
                        f"{process_name}."
                    )
                )
                return camera_process

    command = [
        sys.executable,
        script_path,
        *[str(value) for value in arguments]
    ]

    creation_flags = 0

    if os.name == "nt":
        creation_flags = subprocess.CREATE_NEW_CONSOLE

    try:
        process = subprocess.Popen(
            command,
            cwd=BASE_DIR,
            creationflags=creation_flags
        )

        background_processes[process_name] = process

        return process

    except Exception as error:
        messagebox.showerror(
            f"{process_name} Error",
            f"Could not start {process_name}.\n\n{error}"
        )
        return None


def find_people_by_name(person_name):
    """Find exact-name matches without guessing between duplicate names."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        conn.execute("BEGIN")
        cursor.execute(
            f"""
            SELECT
                'Resident' AS person_type,
                id AS person_id,
                name AS person_name
            FROM residents
            WHERE {report_condition(conn, 'residents')} AND LOWER(TRIM(name)) = LOWER(TRIM(?))

            UNION ALL

            SELECT
                'Family Member' AS person_type,
                id AS person_id,
                name AS person_name
            FROM family_members
            WHERE {report_condition(conn, 'family_members')} AND LOWER(TRIM(name)) = LOWER(TRIM(?))

            UNION ALL

            SELECT
                'Visitor' AS person_type,
                id AS person_id,
                name AS person_name
            FROM visitors
            WHERE {report_condition(conn, 'visitors')} AND LOWER(TRIM(name)) = LOWER(TRIM(?))

            ORDER BY person_type, person_id
            """,
            (
                person_name,
                person_name,
                person_name
            )
        )

        return cursor.fetchall()

    finally:
        conn.close()

def open_visit_logs():
    """Open Visitor Entry / Exit without blocking the main dashboard."""

    try:
        project_root = os.path.dirname(
            os.path.abspath(__file__)
        )

        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "pages.visit_logs"
            ],
            cwd=project_root
        )

    except Exception as error:
        messagebox.showerror(
            "Visit Logs Error",
            f"Could not open Visit Logs.\n\n{error}"
        )

def register_face():

    name = student_entry.get().strip()

    if name == "":
        messagebox.showwarning(
            "Person Name Required",
            "Please enter the registered person's exact name."
        )
        return

    try:
        matches = find_people_by_name(name)
    except Exception as error:
        messagebox.showerror(
            "Database Error",
            f"Could not find the person.\n\n{error}"
        )
        return

    if not matches:
        messagebox.showerror(
            "Person Not Found",
            (
                f"No registered resident, family member, or visitor "
                f"was found with the exact name '{name}'.\n\n"
                "Register the person before capturing their face."
            )
        )
        return

    if len(matches) > 1:
        match_details = "\n".join(
            f"• {row[0]} — ID {row[1]} — {row[2]}"
            for row in matches
        )

        messagebox.showwarning(
            "Multiple People Found",
            (
                "More than one person has this name, so Sentinel "
                "will not guess which face to register.\n\n"
                f"{match_details}\n\n"
                "Open the correct Resident, Family Member, or Visitor "
                "profile and use its face-enrollment button."
            )
        )
        return

    person_type, person_id, person_name = matches[0]

    launch_project_script(
        "Face Capture",
        CAPTURE_SCRIPT,
        [
            person_type,
            person_id,
            person_name
        ]
    )


def register_resident():

    try:

        import subprocess
        import sys

        subprocess.Popen([
            sys.executable,
            "-m",
            "pages.register_resident"
        ])

    except Exception as e:

        messagebox.showerror(
            "Error",
            f"Unable to open Register Resident:\n{e}"
        )


def train_model():
    launch_project_script(
        "Model Training",
        TRAIN_SCRIPT
    )


def gate_camera_running():
    process = background_processes.get("Face Recognition")
    return process is not None and process.poll() is None


def request_gate_pin(action):
    if selected_society is None:
        return None
    pin = simpledialog.askstring("Gate Camera Authorization",
                                 f"Enter Gate Camera PIN to {action}:", show="*", parent=app)
    if pin is None:
        return None
    try:
        result = authorize_gate_camera(selected_society["id"], pin)
        if result["status"] == "VERIFIED":
            return pin
        text = {"LOCKED": "Too many attempts. Wait before retrying.",
                "SETUP_REQUIRED": "Manager must configure the Gate Camera PIN first.",
                "ISOLATION_REQUIRED": "Society data isolation is required before opening the camera."}.get(
                    result["status"], "Incorrect Gate Camera PIN.")
        messagebox.showerror("Gate Camera Access Denied", text)
    except (sqlite3.Error, OSError, ValueError) as error:
        messagebox.showerror("Gate Camera Error", str(error))
    return None


def recognize_visitor():
    """Front-screen and Manager buttons both require the separate Camera PIN."""
    if not society_access_ready():
        show_society_selection()
        return
    if gate_camera_running():
        messagebox.showinfo("Gate Camera", "Recognition is already running.")
        return
    capture = background_processes.get("Face Capture")
    if capture is not None and capture.poll() is None:
        messagebox.showwarning("Camera In Use", "Close face capture before opening recognition.")
        return
    pin = request_gate_pin("open recognition")
    if pin is None:
        return
    try:
        script = os.path.join(BASE_DIR, "gate_camera.py")
        if not os.path.isfile(script):
            raise FileNotFoundError("gate_camera.py is missing.")
        process = subprocess.Popen([sys.executable, script, "--society-id", str(selected_society["id"])],
                                   cwd=BASE_DIR, stdin=subprocess.PIPE, text=True,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        background_processes["Face Recognition"] = process
        process.stdin.write(json.dumps({"pin": pin}) + "\n")
        process.stdin.flush()
    except (OSError, ValueError) as error:
        messagebox.showerror("Gate Camera Error", str(error))
    finally:
        pin = None


def stop_gate_camera(after_stop=None):
    """Send authorized graceful stop; never kill the camera as a UI shortcut."""
    global gate_stop_pending
    if gate_stop_pending:
        return
    if not gate_camera_running():
        if callable(after_stop):
            after_stop()
        return
    pin = request_gate_pin("close recognition")
    if pin is None:
        return
    process = background_processes["Face Recognition"]
    try:
        process.stdin.write(json.dumps({"action": "STOP", "pin": pin}) + "\n")
        process.stdin.flush()
    except (OSError, ValueError, AttributeError) as error:
        messagebox.showerror("Gate Camera Error", str(error))
        return
    finally:
        pin = None
    gate_stop_pending = True
    deadline = time.monotonic() + 30
    def wait_for_release():
        global gate_stop_pending
        if process.poll() is not None:
            gate_stop_pending = False
            process.stdin.close()
            if callable(after_stop):
                after_stop()
        elif time.monotonic() >= deadline:
            gate_stop_pending = False
            messagebox.showwarning("Gate Camera", "Camera is still busy. Finish any visitor dialog and retry closure.")
        else:
            app.after(150, wait_for_release)
    wait_for_release()


def view_attendance():
    os.system("python view_attendance_gui.py")


def export_excel():
    print("Export Button Clicked")
    os.system("start cmd /k python export_excel.py")


def open_society_database():
    os.system("python society_database.py")

def get_dashboard_data():

    conn = get_connection()
    cursor = conn.cursor()
    try:
        conn.execute("BEGIN")

        # Total Residents
        cursor.execute(f"""SELECT COUNT(*) FROM residents WHERE {report_condition(conn, 'residents')}""")
        total_residents = cursor.fetchone()[0]

        # Total Visitors
        cursor.execute(f"""SELECT COUNT(*) FROM visitors WHERE {report_condition(conn, 'visitors')}""")
        total_visitors = cursor.fetchone()[0]

        # Active Blacklisted Visitors
        # Inactive records remain available as security history but must not be
        # displayed as visitors who are currently blocked.
        cursor.execute(f"""
            SELECT COUNT(*)
            FROM blacklist
            WHERE {report_condition(conn, 'blacklist')} AND UPPER(COALESCE(status, 'ACTIVE')) = 'ACTIVE'
        """)
        total_blacklisted = cursor.fetchone()[0]

        # Residents + Family Members Currently Inside
        cursor.execute(f"""
            SELECT COUNT(*)
            FROM face_logs
            WHERE {report_condition(conn, 'face_logs')} AND person_type IN ('Resident', 'Family Member')
            AND status='IN'
        """)
        residents_inside = cursor.fetchone()[0]

        # Visitors Currently Inside
        cursor.execute(f"""
            SELECT COUNT(*)
            FROM visit_logs
            WHERE {report_condition(conn, 'visit_logs')} AND status='IN'
            AND exit_time IS NULL
        """)

        visitors_inside = cursor.fetchone()[0]

        # Today's Entries
        cursor.execute(f"""
            SELECT
                (
                    SELECT COUNT(*)
                    FROM face_logs
                    WHERE {report_condition(conn, 'face_logs')} AND DATE(entry_time)=DATE('now','localtime')
                )
                +
                (
                    SELECT COUNT(*)
                    FROM visit_logs
                    WHERE {report_condition(conn, 'visit_logs')} AND DATE(entry_time)=DATE('now','localtime')
                )
        """)

        today_entries = cursor.fetchone()[0]

        # Today's Exits
        cursor.execute(f"""
            SELECT
                (
                    SELECT COUNT(*)
                    FROM face_logs
                    WHERE {report_condition(conn, 'face_logs')} AND DATE(exit_time)=DATE('now','localtime')
                )
                +
                (
                    SELECT COUNT(*)
                    FROM visit_logs
                    WHERE {report_condition(conn, 'visit_logs')} AND DATE(exit_time)=DATE('now','localtime')
                )
        """)

        today_exits = cursor.fetchone()[0]

    finally:
        conn.close()

    return (
        total_residents,
        total_visitors,
        total_blacklisted,
        residents_inside,
        visitors_inside,
        today_entries,
        today_exits
    )

def get_recent_activity(limit=10):

    conn = get_connection()
    cursor = conn.cursor()
    try:
        conn.execute("BEGIN")

        cursor.execute(f"""
            SELECT
                person_name,
                person_type,
                status,
                flat_number,
                entry_time,
                exit_time
            FROM
            (
                SELECT
                    person_name,
                    person_type,
                    status,
                    flat_number,
                    entry_time,
                    exit_time,
                    CASE
                        WHEN status = 'OUT' AND exit_time IS NOT NULL
                        THEN exit_time
                        ELSE entry_time
                    END AS activity_time
                FROM face_logs
                WHERE {report_condition(conn, 'face_logs')} AND person_type IN ('Resident', 'Family Member')
                UNION ALL
                SELECT
                    v.name AS person_name,
                    'Visitor' AS person_type,
                    vl.status,
                    vl.flat_number,
                    vl.entry_time,
                    vl.exit_time,
                    CASE
                        WHEN vl.status = 'OUT' AND vl.exit_time IS NOT NULL
                        THEN vl.exit_time
                        ELSE vl.entry_time
                    END AS activity_time
                FROM visit_logs vl
                JOIN visitors v
                    ON vl.visitor_id = v.id
                WHERE {report_condition(conn, "visit_logs").replace("visit_logs.", "vl.")}
                  AND {report_condition(conn, "visitors").replace("visitors.", "v.")}
            )
            ORDER BY activity_time DESC
            LIMIT ?
        """, (limit,))

        rows = cursor.fetchall()

    finally:
        conn.close()

    return rows


def get_pending_profile_update_count():
    try:
        return pending_profile_update_count()
    except Exception as error:
        print('Profile request count error:',error)
        return 0


def get_pending_visitor_request_count():


    try:
        return pending_visit_request_count()
    except Exception as error:
        print('Visitor request count error:', error)
        return 0


def refresh_request_badges():

    try:
        # ---------------- PROFILE REQUESTS ----------------
        pending_profile_requests = (
            get_pending_profile_update_count()
        )

        profile_text = "Profile Update Requests"

        if pending_profile_requests > 0:
            profile_text += f" ({pending_profile_requests})"

        update_requests_btn.configure(
            text=profile_text
        )

        # ---------------- VISITOR REQUESTS ----------------
        pending_visitor_requests = (
            get_pending_visitor_request_count()
        )

        visitor_text = "Visitors"

        if pending_visitor_requests > 0:
            visitor_text += f" ({pending_visitor_requests})"

        visitor_btn.configure(
            text=visitor_text
        )

        # ---------------- ACTIVE COMPLAINTS ----------------
        active_complaints = active_complaint_count()
        complaint_text = "Complaint Management"

        if active_complaints > 0:
            complaint_text += f" ({active_complaints})"

        complaint_management_btn.configure(
            text=complaint_text
        )

        # ---------------- MAINTENANCE PAYMENTS ----------------
        maintenance_summary = maintenance_counts()
        pending_payments = maintenance_summary.get(
            "PENDING_PAYMENTS",
            0,
        )
        overdue_bills = maintenance_summary.get(
            "OVERDUE",
            0,
        )
        maintenance_text = "Maintenance & Payments"

        if pending_payments > 0:
            maintenance_text += f" ({pending_payments} review)"

        if overdue_bills > 0:
            maintenance_text += f"\n⚠ Overdue Bills: {overdue_bills}"

        maintenance_management_btn.configure(
            text=maintenance_text,
            fg_color="#DC2626" if overdue_bills > 0 else "#0F766E",
            hover_color="#B91C1C" if overdue_bills > 0 else "#115E59",
        )

        # ---------------- EMERGENCY / SOS ----------------
        sos_summary = emergency_sos_counts()
        critical_sos = sos_summary.get("CRITICAL", 0)
        unassigned_sos = sos_summary.get("UNASSIGNED", 0)
        active_sos = sos_summary.get("ACTIVE", 0)
        sos_text = "Emergency/SOS Control"

        if critical_sos > 0:
            sos_text += f"\n⚠ Critical ({critical_sos})"
        elif unassigned_sos > 0:
            sos_text += f" ({unassigned_sos} unassigned)"
        elif active_sos > 0:
            sos_text += f" ({active_sos} active)"

        emergency_sos_management_btn.configure(
            text=sos_text,
            fg_color="#DC2626" if critical_sos > 0 else "#B91C1C",
            hover_color="#991B1B" if critical_sos > 0 else "#7F1D1D",
        )

        # ---------------- SOCIETY DOCUMENTS ----------------
        document_summary = society_document_counts()
        draft_documents = document_summary.get("DRAFT", 0)
        acknowledgement_documents = document_summary.get(
            "ACK_REQUIRED",
            0,
        )
        document_text = "Society Documents"

        if draft_documents > 0:
            document_text += f" ({draft_documents} drafts)"

        if acknowledgement_documents > 0:
            document_text += (
                f"\n✓ Ack Required: "
                f"{acknowledgement_documents}"
            )

        society_documents_btn.configure(
            text=document_text
        )

        # ---------------- STAFF REGISTRATION REQUESTS ----------------
        staff_request_counts = staff_registration_request_counts()
        pending_staff_requests = staff_request_counts.get(
            "PENDING",
            0,
        )

        staff_request_text = "Staff Registration Requests"

        if pending_staff_requests > 0:
            staff_request_text += f" ({pending_staff_requests})"

        staff_registration_requests_btn.configure(
            text=staff_request_text
        )

        # ---------------- SOCIETY STAFF ATTENDANCE ----------------
        staff_visit_counts = society_staff_visit_counts()
        staff_inside_count = staff_visit_counts.get(
            "CURRENTLY_INSIDE",
            0,
        )

        staff_attendance_text = "Staff Attendance"

        if staff_inside_count > 0:
            staff_attendance_text += f" ({staff_inside_count} inside)"

        society_staff_attendance_btn.configure(
            text=staff_attendance_text
        )

    except Exception as e:
        print(
            "Request badge refresh error:",
            e
        )

    # Run again after 5 seconds
    app.after(
        5000,
        refresh_request_badges
    )

    
def refresh_dashboard():

    (
        total_residents,
        total_visitors,
        total_blacklisted,
        residents_inside,
        visitors_inside,
        today_entries,
        today_exits
    ) = get_dashboard_data()

    students_label.configure(
        text=f"Total Residents: {total_residents}"
    )

    present_label.configure(
        text=f"Total Visitors: {total_visitors}"
    )

    attendance_label.configure(
        text=f"Blacklisted: {total_blacklisted}"
    )

    residents_inside_label.configure(
        text=f"Residents Inside: {residents_inside}"
    )

    visitors_inside_label.configure(
        text=f"Visitors Inside: {visitors_inside}"
    )

    today_entries_label.configure(
        text=f"Today's Entries: {today_entries}"
    )

    today_exits_label.configure(
        text=f"Today's Exits: {today_exits}"
    )

    # Refresh pending profile update badge
    pending_profile_requests = (
        get_pending_profile_update_count()
    )

    profile_request_text = (
        "📋 Profile Update Requests"
    )

    if pending_profile_requests > 0:
        profile_request_text += (
            f" ({pending_profile_requests})"
        )

    update_requests_btn.configure(
        text=profile_request_text
    )

    # Refresh pending visitor request badge
    pending_visitor_requests = (
        get_pending_visitor_request_count()
    )

    visitor_button_text = "Visitors"

    if pending_visitor_requests > 0:
        visitor_button_text += (
            f" ({pending_visitor_requests})"
        )

    visitor_btn.configure(
        text=visitor_button_text
    )


# ---------------- MAIN FRAME ---------------- #

def clear_main_frame():
    for widget in main_frame.winfo_children():
        widget.destroy()


# ==========================================================
# SOCIETY MANAGER AUTHENTICATION FLOW
# ==========================================================

def clear_auth_frame():
    for widget in auth_frame.winfo_children():
        widget.destroy()


def prepare_auth_layout():
    """Hide Manager controls and show the full-window authentication area."""
    sidebar_frame.pack_forget()
    main_frame.pack_forget()
    clear_main_frame()
    clear_auth_frame()
    auth_frame.pack(
        fill="both",
        expand=True,
        padx=10,
        pady=10,
    )


def society_access_ready():
    """Recheck registry eligibility before exposing an existing portal."""
    try:
        return selected_society is not None and portal_society_available(selected_society["id"])
    except (sqlite3.Error, OSError, ValueError):
        return False


def show_new_society_registration():
    """Open the first-Manager registration flow without unlocking portals."""
    if gate_camera_running():
        messagebox.showwarning("Gate Camera", "Close the gate camera before registering a society.")
        return
    clear_current_society()
    prepare_auth_layout()
    show_society_registration(
        auth_frame,
        back_callback=show_society_selection,
        created_callback=lambda society: show_society_selection(),
    )


def show_society_selection():
    """Clear society and Manager sessions and request a new Society PIN."""
    global selected_society, current_admin_session, demo_mode_active
    if gate_camera_running():
        stop_gate_camera(after_stop=show_society_selection)
        return

    clear_current_society()
    selected_society = None
    demo_mode_active = False
    current_admin_session = None
    clear_active_admin_session()
    prepare_auth_layout()
    show_society_selector(auth_frame, open_selected_society,
                          show_society_configuration, close_application,
                          create_callback=show_new_society_registration,
                          demo_callback=enter_demo_mode)


def show_society_configuration():
    """PIN changes require linked Manager credentials inside the setup screen."""
    global selected_society, current_admin_session
    if gate_camera_running():
        stop_gate_camera(after_stop=show_society_configuration)
        return

    clear_current_society()
    selected_society = None
    current_admin_session = None
    clear_active_admin_session()
    prepare_auth_layout()
    show_society_setup(auth_frame, back_callback=show_society_selection)


def open_selected_society(society):
    global selected_society, demo_mode_active
    if not society or not portal_society_available(society["id"]):
        show_society_selection()
        return
    set_current_society(society["id"])
    selected_society = society
    demo_mode_active = False
    show_portal_selection()


def enter_demo_mode(society=None):
    """Open the 3-portal selector in Live Demo Mode without requiring a Society PIN."""
    global selected_society, demo_mode_active
    if not society or not portal_society_available(society["id"]):
        messagebox.showinfo(
            "Live Demo Mode",
            "Please select an active society from the list to launch Live Demo Mode.",
        )
        return
    set_current_society(society["id"])
    selected_society = society
    demo_mode_active = True
    show_portal_selection()


def show_portal_selection():
    """Display the secure Manager, Resident and Society Staff selector."""
    global current_admin_session

    if not society_access_ready():
        show_society_selection()
        return
    current_admin_session = None
    clear_active_admin_session()
    prepare_auth_layout()

    try:
        setup_required = not society_admin_exists()
    except Exception as error:
        messagebox.showerror(
            "Portal Selection Error",
            f"Unable to check the Manager account.\n\n{error}",
        )
        setup_required = True

    society_bar = ctk.CTkFrame(auth_frame, fg_color=COLORS["surface"], corner_radius=10, border_width=1, border_color=COLORS["border"])
    society_bar.pack(fill="x", padx=12, pady=(8, 0))
    society_title = f"{selected_society['name']} | {selected_society['society_code']}"
    if demo_mode_active:
        society_title += "   •   LIVE DEMO MODE (Quick Portal Preview)"
    ctk.CTkLabel(society_bar,
                 text=society_title,
                 font=FONTS["body_bold"]).pack(side="left", padx=16, pady=12)
    ctk.CTkButton(society_bar, text="Lock Society", command=show_society_selection,
                  width=120).pack(side="right", padx=12, pady=8)

    camera_bar = ctk.CTkFrame(auth_frame, fg_color=COLORS["card"], corner_radius=10, border_width=1, border_color=COLORS["border"])
    camera_bar.pack(fill="x", padx=12, pady=8)
    ctk.CTkButton(camera_bar, text="Face Recognition — Open Gate Camera",
                  command=recognize_visitor, height=42,
                  fg_color=COLORS["primary"], text_color="#FFFFFF", hover_color=COLORS["primary_hover"]).pack(side="left", expand=True, fill="x", padx=8, pady=8)
    ctk.CTkButton(camera_bar, text="Close Gate Camera", command=stop_gate_camera,
                  height=42, fg_color=COLORS["surface"], text_color=COLORS["danger"],
                  hover_color=COLORS["surface_alt"], border_width=1, border_color=COLORS["border"]).pack(side="right", padx=8, pady=8)

    show_portal_selector(
        auth_frame,
        manager_callback=show_manager_entry,
        resident_callback=show_resident_entry,
        security_staff_callback=show_security_staff_entry,
        exit_callback=close_application,
        manager_setup_required=setup_required,
        demo_manager_callback=demo_open_manager if demo_mode_active else None,
        demo_resident_callback=demo_open_resident if demo_mode_active else None,
        demo_staff_callback=demo_open_staff if demo_mode_active else None,
    )


def demo_open_manager():
    """Open the Society Manager dashboard directly in Live Demo Mode."""
    if not society_access_ready():
        show_society_selection()
        return

    try:
        admin_session = get_society_admin()
    except Exception as error:
        messagebox.showerror("Demo Mode Error", f"Unable to load demo Manager.\n\n{error}")
        return

    if admin_session:
        open_manager_dashboard(admin_session)
    else:
        messagebox.showinfo(
            "Live Demo Mode",
            "No Manager account exists for this society yet. Opening Manager Setup.",
        )
        show_manager_setup()


def demo_open_resident():
    """Open the first active Resident portal directly in Live Demo Mode."""
    if not society_access_ready():
        show_society_selection()
        return

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id, name, flat
            FROM residents
            WHERE society_id = ?
            ORDER BY CASE WHEN UPPER(COALESCE(status, '')) = 'ACTIVE' THEN 0 ELSE 1 END, id ASC
            LIMIT 1
            """,
            (selected_society["id"],),
        )
        row = cur.fetchone()
    finally:
        conn.close()

    if not row:
        messagebox.showinfo(
            "Live Demo Mode",
            "No Resident records found in this society yet. Add a Resident in Manager Portal first.",
        )
        return

    prepare_auth_layout()
    show_resident_portal(
        auth_frame,
        (row[0], row[1], row[2]),
        logout_callback=show_portal_selection,
    )


def demo_open_staff():
    """Open the first active Society Staff portal directly in Live Demo Mode."""
    if not society_access_ready():
        show_society_selection()
        return

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id, name, phone, shift, staff_group, staff_type, account_status, status
            FROM security_staff
            WHERE society_id = ?
            ORDER BY CASE WHEN UPPER(COALESCE(status, '')) = 'ACTIVE' THEN 0 ELSE 1 END, id ASC
            LIMIT 1
            """,
            (selected_society["id"],),
        )
        row = cur.fetchone()
    finally:
        conn.close()

    if not row:
        messagebox.showinfo(
            "Live Demo Mode",
            "No Society Staff records found in this society yet. Add Staff in Manager Portal first.",
        )
        return

    staff_session = {
        "staff_id": row[0],
        "name": row[1],
        "phone": row[2] or "",
        "shift": row[3] or "Day",
        "staff_group": row[4] or "SECURITY",
        "staff_type": row[5] or "Security Guard",
        "account_status": row[6] or "ACTIVE",
        "staff_status": row[7] or "ACTIVE",
    }
    prepare_auth_layout()
    show_security_staff_portal(
        auth_frame,
        staff_session,
        logout_callback=show_portal_selection,
    )


def show_manager_entry():
    """Open setup for the first Manager, otherwise open Manager login."""
    if not society_access_ready():
        show_society_selection()
        return

    try:
        if society_admin_exists():
            show_manager_login()
        else:
            show_manager_setup()
    except Exception as error:
        messagebox.showerror(
            "Manager Portal Error",
            f"Unable to open the Society Manager portal.\n\n{error}",
        )


def show_resident_entry():
    """Open Resident login without exposing the Manager sidebar."""
    if not society_access_ready():
        show_society_selection()
        return

    prepare_auth_layout()
    show_resident_login(
        auth_frame,
        back_callback=show_portal_selection,
    )


def show_security_staff_entry():
    """Open Society Staff login without exposing Manager controls."""
    if not society_access_ready():
        show_society_selection()
        return

    prepare_auth_layout()
    show_security_staff_login(
        auth_frame,
        back_callback=show_portal_selection,
    )


def show_manager_setup():
    """Show first-run setup only while no Manager account exists."""
    prepare_auth_layout()

    show_society_admin_setup(
        auth_frame,
        login_callback=show_manager_login,
        back_callback=show_portal_selection,
    )


def show_manager_login():
    """Show the secure Society Manager login screen."""
    if not society_access_ready():
        show_society_selection()
        return

    prepare_auth_layout()

    show_society_admin_login(
        auth_frame,
        success_callback=open_manager_dashboard,
        setup_callback=show_manager_setup,
        back_callback=show_portal_selection,
    )


def open_manager_dashboard(admin_session):
    """Open existing administration features after successful login."""
    global current_admin_session

    if not society_access_ready():
        show_society_selection()
        return

    if not admin_session:
        messagebox.showerror(
            "Access Denied",
            "A valid Society Manager session is required.",
        )
        show_manager_login()
        return

    current_admin_session = admin_session
    set_active_admin_session(admin_session)
    clear_auth_frame()
    auth_frame.pack_forget()

    sidebar_frame.pack(
        side="left",
        fill="y",
        padx=10,
        pady=10,
    )
    main_frame.pack(
        side="right",
        fill="both",
        expand=True,
        padx=10,
        pady=10,
    )

    manager_identity_label.configure(
        text=(
            f"Manager: {admin_session[1]}\n"
            f"Role: {admin_session[5]}"
        )
    )
    open_dashboard()
    refresh_dashboard()


def update_manager_session(admin_session):
    """Keep the active session and sidebar identity synchronized."""
    global current_admin_session

    if not admin_session:
        return

    current_admin_session = admin_session
    set_active_admin_session(admin_session)
    manager_identity_label.configure(
        text=(
            f"Manager: {admin_session[1]}\n"
            f"Role: {admin_session[5]}"
        )
    )


def open_manager_profile():
    """Open the authenticated Society Manager profile page."""
    if current_admin_session is None:
        messagebox.showerror(
            "Access Denied",
            "Please log in as the Society Manager.",
        )
        show_manager_login()
        return

    show_society_admin_profile(
        main_frame,
        current_admin_session,
        back_callback=open_dashboard,
        session_update_callback=update_manager_session,
    )


def open_manager_activity():
    """Open the authenticated Society Manager audit-history page."""
    if current_admin_session is None:
        messagebox.showerror(
            "Access Denied",
            "Please log in as the Society Manager.",
        )
        show_manager_login()
        return

    show_admin_activity(
        main_frame,
        current_admin_session,
        back_callback=open_dashboard,
    )


def open_communication_center():
    """Open Manager announcements and meeting management securely."""
    if current_admin_session is None:
        messagebox.showerror(
            "Access Denied",
            "Please log in as the Society Manager.",
        )
        show_manager_login()
        return

    show_communication_management(main_frame)


def open_complaint_center():
    """Open Manager complaint management securely."""
    if current_admin_session is None:
        messagebox.showerror(
            "Access Denied",
            "Please log in as the Society Manager.",
        )
        show_manager_login()
        return

    show_complaint_management(
        main_frame,
        admin_session=current_admin_session,
        back_callback=open_dashboard,
    )


def open_maintenance_center():
    """Open Manager maintenance billing and payment verification."""
    if current_admin_session is None:
        messagebox.showerror(
            "Access Denied",
            "Please log in as the Society Manager.",
        )
        show_manager_login()
        return

    show_maintenance_management(
        main_frame,
        admin_session=current_admin_session,
        back_callback=open_dashboard,
    )


def open_emergency_sos_center():
    """Open the Manager-only Emergency/SOS control center."""
    if current_admin_session is None:
        messagebox.showerror(
            "Access Denied",
            "Please log in as the Society Manager.",
        )
        show_manager_login()
        return

    show_emergency_sos_management(
        main_frame,
        admin_session=current_admin_session,
        back_callback=open_dashboard,
    )


def open_society_documents_center():
    """Open Manager-controlled Society Documents securely."""
    if current_admin_session is None:
        messagebox.showerror(
            "Access Denied",
            "Please log in as the Society Manager.",
        )
        show_manager_login()
        return

    show_society_document_management(
        main_frame,
        admin_session=current_admin_session,
        back_callback=open_dashboard,
    )


def open_manager_reports_center():
    """Open society-wide reports for the authenticated Manager."""
    if current_admin_session is None:
        messagebox.showerror(
            "Access Denied",
            "Please log in as the Society Manager.",
        )
        show_manager_login()
        return

    show_manager_reports(
        main_frame,
        admin_session=current_admin_session,
        back_callback=open_dashboard,
    )


def open_system_settings_center():
    """Open Manager-only system configuration and backup tools."""
    if current_admin_session is None:
        messagebox.showerror(
            "Access Denied",
            "Please log in as the Society Manager.",
        )
        show_manager_login()
        return

    show_system_settings(
        main_frame,
        admin_session=current_admin_session,
        back_callback=open_dashboard,
    )


def open_system_health_center():
    """Open Manager-only runtime and infrastructure diagnostics."""
    if current_admin_session is None:
        messagebox.showerror(
            "Access Denied",
            "Please log in as the Society Manager.",
        )
        show_manager_login()
        return

    show_system_health(
        main_frame,
        admin_session=current_admin_session,
        back_callback=open_dashboard,
    )


def open_staff_registration_requests():
    """Open Manager approval and face-enrolment workflow for staff."""
    if current_admin_session is None:
        messagebox.showerror(
            "Access Denied",
            "Please log in as the Society Manager.",
        )
        show_manager_login()
        return

    show_staff_registration_requests(
        main_frame,
        manager_session=current_admin_session,
        back_callback=open_dashboard,
    )


def open_society_staff_attendance():
    """Open the Manager-only Society Staff gate-attendance page."""
    if current_admin_session is None:
        messagebox.showerror(
            "Access Denied",
            "Please log in as the Society Manager.",
        )
        show_manager_login()
        return

    show_society_staff_attendance(
        main_frame,
        manager_session=current_admin_session,
        back_callback=open_dashboard,
    )


def logout_society_manager():
    """End the active Manager session and return to portal selection."""
    global current_admin_session

    if current_admin_session is None:
        show_portal_selection()
        return

    confirmed = messagebox.askyesno(
        "Manager Logout",
        "Log out from the Society Manager Portal?",
    )
    if not confirmed:
        return

    try:
        log_society_admin_logout(current_admin_session)
    except Exception as error:
        print("Manager logout audit error:", error)

    current_admin_session = None
    clear_active_admin_session()
    clear_main_frame()
    show_portal_selection()


def close_application():
    """Close the program and audit an active Manager logout."""
    global current_admin_session

    if gate_camera_running():
        stop_gate_camera(after_stop=close_application)
        return

    if current_admin_session is not None:
        try:
            log_society_admin_logout(current_admin_session)
        except Exception as error:
            print("Manager close audit error:", error)
        current_admin_session = None
        clear_active_admin_session()

    try:
        if globals().get("companion_api_process") and companion_api_process.poll() is None:
            companion_api_process.terminate()
    except Exception:
        pass

    clear_current_society()
    app.destroy()


def start_secure_application():
    """Route first launch to setup and later launches to society selection."""
    try:
        if installation_has_manager():
            show_society_selection()
        else:
            show_manager_setup()
    except Exception as error:
        messagebox.showerror(
            "Startup Error",
            f"Unable to start Society Manager authentication.\n\n{error}",
        )

# ---------------- GUI SETTINGS ---------------- #

def open_dashboard():

    for widget in main_frame.winfo_children():
        widget.destroy()

    dashboard = ModernDashboard(main_frame)
    dashboard.pack(fill="both", expand=True)

    (
        residents,
        visitors,
        alerts,
        residents_inside,
        visitors_inside,
        today_entries,
        today_exits
    ) = get_dashboard_data()

    unknown = total_unknown_detected()

    alerts = total_security_alerts()

    dashboard.refresh(
        residents,
        visitors,
        alerts,
        unknown,
        get_recent_activity()
    )

initialize_theme()

app = ctk.CTk()
configure_root(app)
app.title("Sentinel AI — Smart Residential Society Security")
app.geometry("1350x800")
app.minsize(1200, 750)
app.resizable(True, True)

# ---------------- LAYOUT: SIDEBAR + MAIN FRAME ---------------- #

sidebar_frame = ctk.CTkScrollableFrame(
    app,
    width=SIZES["sidebar_width"],
    fg_color=COLORS["sidebar_bg"],
    border_width=1,
    border_color=COLORS["border"],
    corner_radius=14,
    scrollbar_button_color=COLORS["border"],
    scrollbar_button_hover_color=COLORS["card_hover"],
)
sidebar_frame.pack(side="left", fill="y", padx=10, pady=10)

main_frame = ctk.CTkFrame(
    app,
    fg_color=COLORS["surface"],
    corner_radius=14,
    border_width=1,
    border_color=COLORS["border"],
)
main_frame.pack(side="right", fill="both", expand=True, padx=10, pady=10)

# Full-window authentication container. It replaces the administration
# layout until a valid Society Manager session is created.
auth_frame = ctk.CTkFrame(
    app,
    fg_color=COLORS["app_bg"],
    corner_radius=0,
)

# ---------------- TITLE ---------------- #

_sidebar_brand_logo = get_brand_logo((38, 38))
title = ctk.CTkLabel(
    sidebar_frame,
    text="  Sentinel AI\n  Smart Society" if _sidebar_brand_logo else "Sentinel AI\nSmart Society",
    image=_sidebar_brand_logo,
    compound="left",
    font=FONTS["brand"],
    text_color=COLORS["text"],
)
title.pack(pady=18)


def sidebar_section(text):
    """Add a compact visual divider without changing navigation behavior."""
    label = ctk.CTkLabel(
        sidebar_frame,
        text=text.upper(),
        font=FONTS["caption"],
        text_color=COLORS["text_muted"],
        anchor="w",
    )
    label.pack(fill="x", padx=14, pady=(12, 5))
    return label

manager_identity_label = ctk.CTkLabel(
    sidebar_frame,
    text="Manager: Not Logged In",
    font=FONTS["body_bold"],
    text_color=COLORS["info"],
    justify="center",
)
manager_identity_label.pack(pady=(0, 12))

sidebar_section("Manager Workspace")

manager_profile_btn = ctk.CTkButton(
    sidebar_frame,
    text="Manager Profile",
    width=250,
    height=42,
    command=open_manager_profile,
)
manager_profile_btn.pack(
    pady=(0, 10),
    padx=10,
    fill="x",
)

manager_activity_btn = ctk.CTkButton(
    sidebar_frame,
    text="Manager Activity",
    width=250,
    height=42,
    command=open_manager_activity,
)
manager_activity_btn.pack(
    pady=(0, 10),
    padx=10,
    fill="x",
)

communication_management_btn = ctk.CTkButton(
    sidebar_frame,
    text="Communications & Meetings",
    width=250,
    height=42,
    command=open_communication_center,
)
communication_management_btn.pack(
    pady=(0, 10),
    padx=10,
    fill="x",
)

complaint_management_btn = ctk.CTkButton(
    sidebar_frame,
    text="Complaint Management",
    width=250,
    height=42,
    command=open_complaint_center,
)
complaint_management_btn.pack(
    pady=(0, 10),
    padx=10,
    fill="x",
)

maintenance_management_btn = ctk.CTkButton(
    sidebar_frame,
    text="Maintenance & Payments",
    width=250,
    height=48,
    command=open_maintenance_center,
)
maintenance_management_btn.pack(
    pady=(0, 10),
    padx=10,
    fill="x",
)

emergency_sos_management_btn = ctk.CTkButton(
    sidebar_frame,
    text="Emergency/SOS Control",
    width=250,
    height=50,
    fg_color="#B91C1C",
    hover_color="#7F1D1D",
    command=open_emergency_sos_center,
)
emergency_sos_management_btn.pack(
    pady=(0, 10),
    padx=10,
    fill="x",
)

society_documents_btn = ctk.CTkButton(
    sidebar_frame,
    text="Society Documents",
    width=250,
    height=48,
    command=open_society_documents_center,
)
society_documents_btn.pack(
    pady=(0, 10),
    padx=10,
    fill="x",
)

manager_reports_btn = ctk.CTkButton(
    sidebar_frame,
    text="Reports & Analytics",
    width=250,
    height=48,
    command=open_manager_reports_center,
)
manager_reports_btn.pack(
    pady=(0, 10),
    padx=10,
    fill="x",
)

system_settings_btn = ctk.CTkButton(
    sidebar_frame,
    text="System Settings & Backup",
    width=250,
    height=48,
    command=open_system_settings_center,
)
system_settings_btn.pack(
    pady=(0, 10),
    padx=10,
    fill="x",
)

system_health_btn = ctk.CTkButton(
    sidebar_frame,
    text="System Health",
    width=250,
    height=44,
    command=open_system_health_center,
)
system_health_btn.pack(
    pady=(0, 10),
    padx=10,
    fill="x",
)

# ---------------- DASHBOARD ---------------- #
sidebar_section("Society Overview")
(
    total_residents,
    total_visitors,
    total_blacklisted,
    residents_inside,
    visitors_inside,
    today_entries,
    today_exits
) = get_dashboard_data()

students_label = ctk.CTkLabel(
    sidebar_frame,
    text=f"Total Residents: {total_residents}",
    font=FONTS["body"],
    text_color=COLORS["text_secondary"]
)
students_label.pack()

present_label = ctk.CTkLabel(
    sidebar_frame,
    text=f"Total Visitors: {total_visitors}",
    font=FONTS["body"],
    text_color=COLORS["text_secondary"]
)
present_label.pack()

attendance_label = ctk.CTkLabel(
    sidebar_frame,
    text=f"Blacklisted Visitors: {total_blacklisted}",
    font=FONTS["body"],
    text_color=COLORS["warning"]
)
attendance_label.pack(pady=10)
residents_inside_label = ctk.CTkLabel(
    sidebar_frame,
    text=f"Residents Inside: {residents_inside}",
    font=FONTS["body"],
    text_color=COLORS["success"]
)
residents_inside_label.pack()

visitors_inside_label = ctk.CTkLabel(
    sidebar_frame,
    text=f"Visitors Inside: {visitors_inside}",
    font=FONTS["body"],
    text_color=COLORS["info"]
)
visitors_inside_label.pack()

today_entries_label = ctk.CTkLabel(
    sidebar_frame,
    text=f"Today's Entries: {today_entries}",
    font=FONTS["body"],
    text_color=COLORS["text_secondary"]
)
today_entries_label.pack()

today_exits_label = ctk.CTkLabel(
    sidebar_frame,
    text=f"Today's Exits: {today_exits}",
    font=FONTS["body"],
    text_color=COLORS["text_secondary"]
)
today_exits_label.pack(pady=10)

# ---------------- STUDENT ENTRY ---------------- #

student_entry = ctk.CTkEntry(
    sidebar_frame,
    width=250,
    height=40,
    placeholder_text="Enter Person Name"
)
student_entry.pack(pady=10)

# ---------------- SIDEBAR BUTTONS ---------------- #
sidebar_section("Society Management")
dashboard_btn = ctk.CTkButton(
    sidebar_frame,
    text="Dashboard",
    width=250,
    height=45,
    command=lambda: open_dashboard()
)
dashboard_btn.pack(pady=5, padx=10, fill="x")

resident_btn = ctk.CTkButton(
    sidebar_frame,
    text="Register Resident",
    width=250,
    height=45,
    command=register_resident
)
resident_btn.pack(pady=5, padx=10, fill="x")

resident_portal_btn = ctk.CTkButton(
    sidebar_frame,
    text="Resident Portal",
    width=250,
    height=45,
    command=lambda: show_resident_login(main_frame)
)
resident_portal_btn.pack(pady=5, padx=10, fill="x")

pending_profile_requests = (
    get_pending_profile_update_count()
)

profile_request_text = (
    "📋 Profile Update Requests"
)

if pending_profile_requests > 0:
    profile_request_text += (
        f" ({pending_profile_requests})"
    )

update_requests_btn = ctk.CTkButton(
    sidebar_frame,
    text=profile_request_text,
    width=250,
    height=45,
    command=lambda: show_resident_update_requests(
        main_frame
    )
)

update_requests_btn.pack(
    pady=5,
    padx=10,
    fill="x"
)

pending_visitor_requests = (
    get_pending_visitor_request_count()
)

visitor_button_text = "Visitors"

if pending_visitor_requests > 0:
    visitor_button_text += (
        f" ({pending_visitor_requests})"
    )

visitor_btn = ctk.CTkButton(
    sidebar_frame,
    text=visitor_button_text,
    width=250,
    height=45,
    command=lambda: show_visitors_page(
        main_frame,
        clear_main_frame,
        refresh_dashboard
    )
)

visitor_btn.pack(pady=5, padx=10, fill="x")

visit_logs_btn = ctk.CTkButton(
    sidebar_frame,
    text="Visit Logs",
    width=250,
    height=45,
    command=open_visit_logs
)

visit_logs_btn.pack(
    pady=5,
    padx=10,
    fill="x"
)

unknown_btn = ctk.CTkButton(
    sidebar_frame,
    text="Unknown Persons",
    width=250,
    height=45,
    command=lambda: show_unknown_persons(main_frame)
)

unknown_btn.pack(pady=5, padx=10, fill="x")

blacklist_btn = ctk.CTkButton(
    sidebar_frame,
    text="Blacklist Management",
    width=250,
    height=45,
    command=lambda: show_blacklist_page(
        main_frame,
        clear_main_frame,
        refresh_dashboard
    )
)

blacklist_btn.pack(
    pady=5,
    padx=10,
    fill="x"
)

search_btn = ctk.CTkButton(
    sidebar_frame,
    text="Search Person",
    width=250,
    height=45,
    command=search_person
)
search_btn.pack(pady=5, padx=10, fill="x")
database_btn = ctk.CTkButton(
    sidebar_frame,
    text="Create Society Database",
    width=250,
    height=45,
    command=open_society_database
)
database_btn.pack(pady=5, padx=10, fill="x")

register_btn = ctk.CTkButton(
    sidebar_frame,
    text="Register Face",
    width=250,
    height=45,
    command=register_face
)
register_btn.pack(pady=5, padx=10, fill="x")

train_btn = ctk.CTkButton(
    sidebar_frame,
    text="Train Model",
    width=250,
    height=45,
    command=train_model
)
train_btn.pack(pady=5, padx=10, fill="x")

attendance_btn = ctk.CTkButton(
    sidebar_frame,
    text="Recognize Visitor",
    width=250,
    height=45,
    command=recognize_visitor
)
attendance_btn.pack(pady=5, padx=10, fill="x")

view_btn = ctk.CTkButton(
    sidebar_frame,
    text="View Attendance",
    width=250,
    height=45,
    command=view_attendance
)
view_btn.pack(pady=5, padx=10, fill="x")

export_btn = ctk.CTkButton(
    sidebar_frame,
    text="Export to Excel",
    width=250,
    height=45,
    command=export_excel
)
export_btn.pack(pady=5, padx=10, fill="x")

refresh_btn = ctk.CTkButton(
    sidebar_frame,
    text="Refresh Dashboard",
    width=250,
    height=45,
    command=refresh_dashboard
)
refresh_btn.pack(pady=5, padx=10, fill="x")

alerts_btn = ctk.CTkButton(
    sidebar_frame,
    text="Security Alerts",
    width=250,
    height=45,
    command=lambda: show_security_alerts(main_frame)
)
alerts_btn.pack(pady=5, padx=10, fill="x")

charts_btn = ctk.CTkButton(
    sidebar_frame,
    text="Analytics",
    width=250,
    height=45,
    command=visitors_chart
)

charts_btn.pack(pady=5, padx=10, fill="x")

security_center_btn = ctk.CTkButton(
    sidebar_frame,
    text="Security Center",
    width=250,
    height=45,
    command=lambda: show_security_center(main_frame)
)

security_center_btn.pack(pady=5, padx=10, fill="x")

sidebar_section("Security & Staff")

security_staff_btn = ctk.CTkButton(
    sidebar_frame,
    text="Society Staff",
    width=250,
    height=45,
    command=lambda: show_security_staff(main_frame)
)

security_staff_btn.pack(
    pady=5,
    padx=10,
    fill="x"
)

staff_registration_requests_btn = ctk.CTkButton(
    sidebar_frame,
    text="Staff Registration Requests",
    width=250,
    height=45,
    command=open_staff_registration_requests,
)

staff_registration_requests_btn.pack(
    pady=5,
    padx=10,
    fill="x",
)

society_staff_attendance_btn = ctk.CTkButton(
    sidebar_frame,
    text="Staff Attendance",
    width=250,
    height=45,
    command=open_society_staff_attendance,
)

society_staff_attendance_btn.pack(
    pady=5,
    padx=10,
    fill="x",
)

gate_shift_management_btn = ctk.CTkButton(
    sidebar_frame,
    text="Gate & Shift Management",
    width=250,
    height=45,
    command=lambda: show_gate_shift_management(
        main_frame,
        back_callback=open_dashboard
    )
)

gate_shift_management_btn.pack(
    pady=5,
    padx=10,
    fill="x"
)

incident_patrol_management_btn = ctk.CTkButton(
    sidebar_frame,
    text="Incident & Patrol Management",
    width=250,
    height=45,
    command=lambda: show_incident_patrol_management(
        main_frame,
        back_callback=open_dashboard
    )
)

incident_patrol_management_btn.pack(
    pady=5,
    padx=10,
    fill="x"
)

security_staff_activity_btn = ctk.CTkButton(
    sidebar_frame,
    text="Staff Activity Logs",
    width=250,
    height=45,
    command=lambda: show_security_staff_activity(
        main_frame,
        back_callback=open_dashboard
    )
)

security_staff_activity_btn.pack(
    pady=5,
    padx=10,
    fill="x"
)

security_staff_login_btn = ctk.CTkButton(
    sidebar_frame,
    text="Society Staff Login",
    width=250,
    height=45,
    command=lambda: show_security_staff_login(
        main_frame,
        back_callback=open_dashboard
    )
)

security_staff_login_btn.pack(
    pady=5,
    padx=10,
    fill="x"
)

companion_api_process = None


def _get_lan_ip():
    import socket
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        return "127.0.0.1"


def toggle_companion_api():
    """Start or stop the local FastAPI Resident Mobile/Web Companion server."""
    global companion_api_process
    if companion_api_process is not None and companion_api_process.poll() is None:
        try:
            companion_api_process.terminate()
        except Exception:
            pass
        companion_api_process = None
        companion_api_btn.configure(text="Start Mobile Web Portal")
        messagebox.showinfo("Mobile Web Portal", "Resident Companion API server stopped.")
        return

    try:
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        companion_api_process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "api.server:app", "--host", "0.0.0.0", "--port", "8000"],
            cwd=os.path.dirname(os.path.abspath(__file__)),
            creationflags=flags,
        )
        lan_ip = _get_lan_ip()
        companion_api_btn.configure(text="Stop Mobile Web Portal")
        messagebox.showinfo(
            "Mobile Web Portal Active",
            f"Sentinel AI Mobile & Tablet Portals are now running!\n\n"
            f"• Resident Portal (Browser): http://localhost:8000\n"
            f"• Resident Portal (Wi-Fi Phone): http://{lan_ip}:8000\n"
            f"• Guard Gate Portal (Tablet): http://{lan_ip}:8000/guard\n\n"
            f"Residents can approve visitors & issue QR passes; Guards can verify passes & monitor SOS.",
        )
    except Exception as error:
        messagebox.showerror("Companion API Error", f"Unable to start Companion API:\n\n{error}")


companion_api_btn = ctk.CTkButton(
    sidebar_frame,
    text="Start Mobile Web Portal",
    width=250,
    height=45,
    command=toggle_companion_api,
)
companion_api_btn.pack(pady=5, padx=10, fill="x")

manager_logout_btn = ctk.CTkButton(
    sidebar_frame,
    text="Society Manager Logout",
    width=250,
    height=45,
    fg_color=COLORS["warning"],
    hover_color=COLORS["warning_hover"],
    command=logout_society_manager,
)
manager_logout_btn.pack(
    pady=5,
    padx=10,
    fill="x",
)

exit_btn = ctk.CTkButton(
    sidebar_frame,
    text="Exit",
    width=250,
    height=45,
    fg_color=COLORS["danger"],
    hover_color=COLORS["danger_hover"],
    command=close_application
)
exit_btn.pack(pady=15, padx=10, fill="x")

# Standardize all existing and future Manager sidebar controls without
# changing their commands or semantic colors.
apply_button_consistency(sidebar_frame)
install_sidebar_active_state(
    sidebar_frame,
    exclude_widgets=(companion_api_btn, manager_logout_btn, exit_btn),
    default_active=dashboard_btn if "dashboard_btn" in globals() else None,
)

# ---------------- SECURE STARTUP ---------------- #

app.protocol("WM_DELETE_WINDOW", close_application)
start_secure_application()

# Start automatic request badge refresh
refresh_request_badges()

_last_toast_counts = {"alerts": None, "sos": None}


def show_manager_toast(title_text, body_text, accent=COLORS["danger"]):
    """Display a sleek auto-dismissing Upstream White SaaS toast alert."""
    try:
        toast = ctk.CTkFrame(
            app,
            fg_color=COLORS["surface"],
            corner_radius=12,
            border_width=1,
            border_color=COLORS["border"],
            width=360,
        )
        toast.place(relx=0.985, rely=0.965, anchor="se")

        bar = ctk.CTkFrame(toast, width=5, fg_color=accent, corner_radius=3)
        bar.pack(side="left", fill="y", padx=(8, 0), pady=8)

        content = ctk.CTkFrame(toast, fg_color="transparent")
        content.pack(side="left", fill="both", expand=True, padx=12, pady=10)

        top = ctk.CTkFrame(content, fg_color="transparent")
        top.pack(fill="x")
        ctk.CTkLabel(
            top,
            text=title_text,
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(side="left")
        ctk.CTkButton(
            top,
            text="×",
            width=24,
            height=24,
            fg_color="transparent",
            hover_color=COLORS["surface_alt"],
            text_color=COLORS["text_muted"],
            command=toast.destroy,
        ).pack(side="right")

        ctk.CTkLabel(
            content,
            text=body_text,
            font=FONTS["caption"],
            text_color=COLORS["text_secondary"],
            wraplength=290,
            justify="left",
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        app.after(6500, lambda: toast.destroy() if toast.winfo_exists() else None)
    except Exception:
        pass


def poll_live_security_toast():
    """Notify logged-in Managers when new gate alerts or SOS requests arrive."""
    try:
        if current_admin_session is not None and society_access_ready():
            alerts_now = int(total_security_alerts() or 0)
            sos_data = emergency_sos_counts()
            sos_now = int(sos_data.get("ACTIVE", 0) or 0) + int(sos_data.get("UNASSIGNED", 0) or 0)

            if _last_toast_counts["alerts"] is not None and alerts_now > _last_toast_counts["alerts"]:
                diff = alerts_now - _last_toast_counts["alerts"]
                show_manager_toast(
                    "New Security Alert",
                    f"{diff} new security alert(s) logged at the gate. Open Security Alerts to review.",
                    COLORS["warning"],
                )
            if _last_toast_counts["sos"] is not None and sos_now > _last_toast_counts["sos"]:
                show_manager_toast(
                    "Emergency SOS Triggered",
                    "An active Emergency SOS request was just raised! Immediate attention required.",
                    COLORS["danger"],
                )
            _last_toast_counts["alerts"] = alerts_now
            _last_toast_counts["sos"] = sos_now
        else:
            _last_toast_counts["alerts"] = None
            _last_toast_counts["sos"] = None
    except Exception:
        pass
    app.after(8000, poll_live_security_toast)


poll_live_security_toast()

# ---------------- RUN APP ---------------- #

app.mainloop()
