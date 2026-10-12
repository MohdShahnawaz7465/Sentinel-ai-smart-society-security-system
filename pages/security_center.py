import customtkinter as ctk
import cv2
import time
from ui.notification import show_notification

from PIL import Image
from datetime import datetime

from ui.layout import create_page
from ui.theme import COLORS, FONTS, SIZES, frame_style

from security.ai_security_engine import recognize_person, IdentityVerifier
from security.snapshot_manager import save_snapshot
from security.person_tracker import should_process, update_tracker
from database.security_event_db import add_security_event
from database.create_database import get_connection
from database.unknown_log_scope import begin_unknown_capture, map_unknown

# Compatibility names used by this camera page, now sourced from the
# centralized Sentinel design system.
BG_COLOR = COLORS["app_bg"]
CARD_COLOR = COLORS["card"]
CARD_RADIUS = SIZES["card_corner"]
SUBTITLE_FONT = FONTS["card_title"]
SECONDARY_TEXT = COLORS["text_secondary"]
TEXT_COLOR = COLORS["text"]
SUCCESS_COLOR = COLORS["success"]
WARNING_COLOR = COLORS["warning"]
DANGER_COLOR = COLORS["danger"]

camera = None
camera_label = None
camera_after_id = None
security_page_body = None

unknown_start_time = None
UNKNOWN_VERIFY_TIME = 3

last_recognized_person = None
last_recognized_time = 0

IDENTITY_HOLD_TIME = 3

# One verifier per camera session; candidates never share identity state.
identity_verifier = IdentityVerifier()

name_label = None
type_label = None
confidence_label = None
gate_label = None
status_label = None
timeline_frame = None


def show_security_center(main_frame):

    global camera
    global camera_label
    global name_label
    global type_label
    global confidence_label
    global gate_label
    global status_label
    global timeline_frame
    global security_page_body

    # Release a previous Security Center camera before opening a new one.
    stop_security_camera()

    # -------------------------
    # Page Shell
    # -------------------------

    body = create_page(
        main_frame,
        "🛡 Security Control Center"
    )

    security_page_body = body
    body.bind("<Destroy>", _on_security_page_destroy, add="+")

    # -------------------------
    # Two Columns
    # -------------------------

    content = ctk.CTkFrame(
        body,
        fg_color=BG_COLOR
    )

    content.pack(fill="both", expand=True, padx=20, pady=20)

    content.grid_columnconfigure(0, minsize=720)
    content.grid_columnconfigure(1, minsize=340)

    # =========================
    # Camera Card
    # =========================

    camera_frame = ctk.CTkFrame(
        content,
        fg_color=CARD_COLOR,
        corner_radius=CARD_RADIUS
    )

    camera_frame.grid(
        row=0,
        column=0,
        sticky="nsew",
        padx=10,
        pady=10
    )

    camera_label = ctk.CTkLabel(
        camera_frame,
        text=""
    )

    camera_label.pack(fill="both", expand=True)

    # =========================
    # AI Status Card
    # =========================

    status_frame = ctk.CTkFrame(
        content,
        width=340,
        fg_color=CARD_COLOR,
        corner_radius=CARD_RADIUS
    )

    status_frame.grid(
        row=0,
        column=1,
        sticky="nsew",
        padx=10,
        pady=10
    )

    status_frame.grid_propagate(False)

    ctk.CTkLabel(
        status_frame,
        text="🤖 AI STATUS",
        font=SUBTITLE_FONT,
        text_color=TEXT_COLOR
    ).pack(pady=15)

    ctk.CTkLabel(
        status_frame,
        text="Name",
        font=SUBTITLE_FONT
    ).pack(anchor="w", padx=20)

    name_label = ctk.CTkLabel(
        status_frame,
        text="---",
        font=("Arial", 18, "bold"),
        text_color=TEXT_COLOR,
        wraplength=280,
        justify="left"
    )
    name_label.pack(anchor="w", padx=20, pady=(0, 10))

    ctk.CTkFrame(
        status_frame,
        height=2,
        fg_color=COLORS["border"]
    ).pack(fill="x", padx=15, pady=8)

    ctk.CTkLabel(
        status_frame,
        text="Type",
        font=SUBTITLE_FONT
    ).pack(anchor="w", padx=20)

    type_label = ctk.CTkLabel(
        status_frame,
        text="---",
        font=("Arial", 18, "bold"),
        text_color=TEXT_COLOR
    )
    type_label.pack(anchor="w", padx=20, pady=(0, 10))

    ctk.CTkFrame(
        status_frame,
        height=2,
        fg_color=COLORS["border"]
    ).pack(fill="x", padx=15, pady=8)

    ctk.CTkLabel(
        status_frame,
        text="LBPH Distance",
        font=SUBTITLE_FONT
    ).pack(anchor="w", padx=20)

    confidence_label = ctk.CTkLabel(
        status_frame,
        text="---",
        font=("Arial", 18, "bold"),
        text_color=TEXT_COLOR
    )
    confidence_label.pack(anchor="w", padx=20, pady=(0, 10))

    ctk.CTkFrame(
        status_frame,
        height=2,
        fg_color=COLORS["border"]
    ).pack(fill="x", padx=15, pady=8)

    ctk.CTkLabel(
        status_frame,
        text="Gate",
        font=SUBTITLE_FONT
    ).pack(anchor="w", padx=20)

    gate_label = ctk.CTkLabel(
        status_frame,
        text="Main Gate",
        font=("Arial", 18, "bold"),
        text_color=TEXT_COLOR
    )
    gate_label.pack(anchor="w", padx=20, pady=(0, 10))

    ctk.CTkFrame(
        status_frame,
        height=2,
        fg_color=COLORS["border"]
    ).pack(fill="x", padx=15, pady=8)

    status_label = ctk.CTkLabel(
        status_frame,
        text="⚪ Waiting...",
        font=SUBTITLE_FONT,
        text_color=WARNING_COLOR
    )
    status_label.pack(pady=20)

    ctk.CTkLabel(
        status_frame,
        text="📋 LIVE EVENTS",
        font=SUBTITLE_FONT,
        text_color=TEXT_COLOR
    ).pack(pady=(10, 5))

    timeline_frame = ctk.CTkScrollableFrame(
        status_frame,
        width=300,
        height=220,
        fg_color=BG_COLOR
    )

    timeline_frame.pack(
        padx=10,
        pady=10,
        fill="both",
        expand=True
    )

    # =========================
    # Open Camera
    # =========================

    camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)

    if not camera.isOpened():
        status_label.configure(
            text="🔴 CAMERA UNAVAILABLE",
            text_color=DANGER_COLOR
        )
        show_notification(
            "Camera Error",
            "Unable to open camera 0",
            DANGER_COLOR
        )
        camera.release()
        camera = None
        return

    update_camera()


def update_camera():

    global camera
    global camera_label
    global name_label
    global type_label
    global confidence_label
    global status_label
    global unknown_start_time
    global last_recognized_person
    global last_recognized_time
    global camera_after_id

    update_tracker()

    if camera is None:
        return

    ret, frame = camera.read()

    if not ret or frame is None or getattr(frame, "size", 0) == 0:

        identity_verifier.reset()
        name_label.configure(text="---", text_color=TEXT_COLOR)
        status_label.configure(text="🟠 CAMERA FRAME UNAVAILABLE", text_color=WARNING_COLOR)
        _schedule_next_frame()

        return

    # =====================================
    # AI Recognition
    # =====================================

    raw_results = recognize_person(frame)
    results = identity_verifier.update(raw_results, time.monotonic())

    if results:

        for person in results:

            x, y, w, h = person["box"]

            cv2.rectangle(
                frame,
                (x, y),
                (x + w, y + h),
                person["color"],
                2
            )

            cv2.putText(
                frame,
                person["text"],
                (x, y - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                person["color"],
                2
            )

            type_label.configure(text=person["type"])

            if person.get("verified"):
                last_recognized_person = person.copy()
                last_recognized_time = time.monotonic()

            confidence = person.get("confidence")
            person_id = person.get("person_id", person.get("id"))
            flat_number = person.get(
                "flat_number",
                person.get("visiting_flat")
            )

            if confidence is None:
                confidence_label.configure(text="N/A")
            else:
                confidence_label.configure(
                    text=f"{confidence:.1f}"
                )

            verification_state = person.get("verification_state")
            if verification_state in ("verifying", "uncertain"):
                name_label.configure(text="Unverified", text_color=WARNING_COLOR)
                type_label.configure(text="Identity check")
                elapsed = person.get("verification_elapsed", 0.0)
                status_label.configure(
                    text=(
                        "🟠 IDENTITY UNCERTAIN"
                        if verification_state == "uncertain"
                        else f"🟡 VERIFYING IDENTITY {elapsed:.1f}s"
                    ),
                    text_color=WARNING_COLOR,
                )
                continue

            if person["type"] == "Blacklisted":

                name_label.configure(text=person["name"], text_color=DANGER_COLOR)

                status_label.configure(
                    text="🔴 BLACKLISTED",
                    text_color=DANGER_COLOR
                )

                if person.get("event_ready") and should_process(
                    person["name"],
                    person["type"],
                    person_id=person_id,
                ):
                    identity_verifier.mark_event(person)
                    add_event(person["name"], person["type"])

                    snapshot_path = save_snapshot(
                        frame,
                        person["name"],
                        "Blacklisted"
                    )

                    add_security_event(
                        name=person["name"],
                        person_type="Blacklisted",
                        confidence=confidence,
                        status="BLACKLISTED",
                        snapshot=snapshot_path,
                        person_id=person_id,
                        flat_number=flat_number,
                        event_type="BLACKLISTED_DETECTED",
                        gate="Main Gate",
                        notes="Blacklisted person detected by Security Center",
                        notify_resident=True
                    )

                    show_notification(
                        "🔴 BLACKLISTED PERSON",
                        person["name"],
                        DANGER_COLOR
                    )

            elif person["type"] == "Resident":

                name_label.configure(text=person["name"], text_color=SUCCESS_COLOR)

                status_label.configure(
                    text="🟢 IDENTITY VERIFIED",
                    text_color=SUCCESS_COLOR
                )

                if person.get("event_ready") and should_process(
                    person["name"],
                    person["type"],
                    person_id=person_id,
                ):
                    identity_verifier.mark_event(person)
                    add_event(person["name"], person["type"])

                    snapshot_path = save_snapshot(
                        frame,
                        person["name"],
                        "Residents"
                    )

                    add_security_event(
                        name=person["name"],
                        person_type="Resident",
                        confidence=confidence,
                        status="ACCESS GRANTED",
                        snapshot=snapshot_path,
                        person_id=person_id,
                        flat_number=flat_number,
                        event_type="RESIDENT_RECOGNIZED",
                        gate="Main Gate",
                        notes="Resident recognized by Security Center",
                        notify_resident=False
                    )

                    show_notification(
                        "🟢 Resident Recognized",
                        person["name"],
                        SUCCESS_COLOR
                    )

            elif person["type"] == "Family Member":

                name_label.configure(
                    text=person["name"],
                    text_color=SUCCESS_COLOR
                )

                status_label.configure(
                    text="🟢 IDENTITY VERIFIED",
                    text_color=SUCCESS_COLOR
                )

                if person.get("event_ready") and should_process(
                    person["name"],
                    person["type"],
                    person_id=person_id,
                ):
                    identity_verifier.mark_event(person)

                    add_event(
                        person["name"],
                        person["type"]
                    )

                    snapshot_path = save_snapshot(
                        frame,
                        person["name"],
                        "FamilyMembers"
                    )

                    add_security_event(
                        name=person["name"],
                        person_type="Family Member",
                        confidence=confidence,
                        status="ACCESS GRANTED",
                        snapshot=snapshot_path,
                        person_id=person_id,
                        flat_number=flat_number,
                        event_type="FAMILY_MEMBER_RECOGNIZED",
                        gate="Main Gate",
                        notes="Family member recognized by Security Center",
                        notify_resident=False
                    )

                    show_notification(
                        "🟢 Family Member Recognized",
                        person["name"],
                        SUCCESS_COLOR
                    )

            elif person["type"] == "Visitor":

                name_label.configure(text=person["name"], text_color=WARNING_COLOR)

                status_label.configure(
                    text="🟠 VISITOR VERIFIED",
                    text_color=WARNING_COLOR
                )

                if person.get("event_ready") and should_process(
                    person["name"],
                    person["type"],
                    person_id=person_id,
                ):
                    identity_verifier.mark_event(person)
                    add_event(person["name"], person["type"])

                    snapshot_path = save_snapshot(
                        frame,
                        person["name"],
                        "Visitors"
                    )

                    add_security_event(
                        name=person["name"],
                        person_type="Visitor",
                        confidence=confidence,
                        status="VISITOR VERIFIED",
                        snapshot=snapshot_path,
                        person_id=person_id,
                        flat_number=flat_number,
                        event_type="VISITOR_RECOGNIZED",
                        gate="Main Gate",
                        notes="Visitor recognized by Security Center",
                        notify_resident=False
                    )

                    show_notification(
                        "🟠 Visitor Verified",
                        person["name"],
                        WARNING_COLOR
                    )

            elif person["type"] in ("Security Staff", "Service Staff"):
                name_label.configure(text=person["name"], text_color=SUCCESS_COLOR)
                status_label.configure(
                    text="🟢 STAFF IDENTITY VERIFIED",
                    text_color=SUCCESS_COLOR,
                )
                if person.get("event_ready") and should_process(
                    person["name"], person["type"], person_id=person_id,
                ):
                    identity_verifier.mark_event(person)
                    add_event(person["name"], person["type"])
                    snapshot_path = save_snapshot(frame, person["name"], person["type"])
                    add_security_event(
                        name=person["name"],
                        person_type=person["type"],
                        confidence=confidence,
                        status="STAFF VERIFIED",
                        snapshot=snapshot_path,
                        person_id=person_id,
                        flat_number=flat_number,
                        event_type="STAFF_RECOGNIZED",
                        gate="Main Gate",
                        notes="Staff identity verified by Security Center; no gate entry recorded",
                        notify_resident=False,
                    )
                    show_notification("🟢 Staff Recognized", person["name"], SUCCESS_COLOR)

            else:

                # Unknown verification belongs to this face track. No prior
                # recognized identity is reused for an uncertain camera result.
                unknown_elapsed = person.get("verification_elapsed", 0.0)

                name_label.configure(
                    text=person["name"],
                    text_color=WARNING_COLOR
                )

                if unknown_elapsed < UNKNOWN_VERIFY_TIME:
                    status_label.configure(
                        text="🟡 VERIFYING UNKNOWN...",
                        text_color=WARNING_COLOR
                    )
                    continue

                status_label.configure(
                    text="🟡 UNKNOWN PERSON",
                    text_color=WARNING_COLOR
                )

                if person.get("event_ready") and should_process(
                    person["name"],
                    person["type"],
                    person_id=person_id,
                ):
                    identity_verifier.mark_event(person)
                    add_event(person["name"], person["type"])

                    snapshot_path = save_snapshot(
                        frame,
                        "Unknown",
                        "Unknown"
                    )

                    unknown_log_id = save_unknown_log(
                        snapshot_path,
                        gate="Main Gate"
                    )

                    add_security_event(
                        name="Unknown",
                        person_type="Unknown",
                        confidence=confidence,
                        status="UNKNOWN PERSON",
                        snapshot=snapshot_path,
                        person_id=None,
                        flat_number=None,
                        event_type="UNKNOWN_DETECTED",
                        gate="Main Gate",
                        notes=(
                            f"Unknown detection linked to "
                            f"unknown log #{unknown_log_id}"
                        ),
                        notify_resident=False
                    )

                    show_notification(
                        "🟡 Unknown Person",
                        "Unknown",
                        WARNING_COLOR
                    )

    else:

        unknown_start_time = None

        name_label.configure(text="---", text_color=TEXT_COLOR)
        type_label.configure(text="---")
        confidence_label.configure(text="---")

        status_label.configure(
            text="⚪ Waiting...",
            text_color=WARNING_COLOR
        )

    # =====================================
    # Convert for CustomTkinter
    # =====================================

    frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    image = Image.fromarray(frame)

    photo = ctk.CTkImage(
        light_image=image,
        dark_image=image,
        size=(700, 480)
    )

    camera_label.configure(image=photo)
    camera_label.image = photo

    _schedule_next_frame()


# ==========================================================
# CAMERA LIFECYCLE
# ==========================================================

def _schedule_next_frame():
    """Schedule one camera update only while the page still exists."""

    global camera_after_id

    if camera is None or camera_label is None:
        camera_after_id = None
        return

    try:
        if camera_label.winfo_exists():
            camera_after_id = camera_label.after(20, update_camera)
        else:
            camera_after_id = None
    except Exception:
        camera_after_id = None
        stop_security_camera()


def stop_security_camera():
    """Cancel callbacks and release the Security Center camera safely."""

    global camera
    global camera_after_id
    global camera_label
    global unknown_start_time
    global last_recognized_person
    global last_recognized_time

    if camera_after_id is not None and camera_label is not None:
        try:
            camera_label.after_cancel(camera_after_id)
        except Exception:
            pass

    camera_after_id = None

    if camera is not None:
        try:
            if camera.isOpened():
                camera.release()
        except Exception:
            pass

    camera = None
    identity_verifier.reset()
    unknown_start_time = None
    last_recognized_person = None
    last_recognized_time = 0


def _on_security_page_destroy(event):
    """Release the camera only when the Security Center body is destroyed."""

    global security_page_body

    if security_page_body is not None and event.widget == security_page_body:
        stop_security_camera()
        security_page_body = None


# ==========================================================
# UNKNOWN LOG STORAGE
# ==========================================================

def save_unknown_log(snapshot_path, gate="Main Gate"):
    """Create the Pending audit row used by pages/unknown_persons.py."""

    if not snapshot_path:
        return None

    now = datetime.now()

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_unknown_capture(conn)
        cursor.execute(
            """
            INSERT INTO unknown_logs(
                image_path,
                date,
                time,
                gate,
                status
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                snapshot_path,
                now.strftime("%Y-%m-%d"),
                now.strftime("%H-%M-%S"),
                gate,
                "Pending"
            )
        )

        log_id = cursor.lastrowid
        map_unknown(conn, society_id, log_id)
        conn.commit()
        return log_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# LIVE EVENT TIMELINE
# ==========================================================

def add_event(name, person_type):

    global timeline_frame

    if timeline_frame is None:
        return

    time_str = datetime.now().strftime("%H:%M:%S")

    card = ctk.CTkFrame(
        timeline_frame,
        fg_color=CARD_COLOR,
        corner_radius=10
    )

    card.pack(fill="x", padx=5, pady=5)

    ctk.CTkLabel(
        card,
        text=f"{time_str}",
        font=("Arial", 11),
        text_color=SECONDARY_TEXT
    ).pack(anchor="w", padx=10)

    ctk.CTkLabel(
        card,
        text=name,
        font=("Arial", 15, "bold")
    ).pack(anchor="w", padx=10)

    ctk.CTkLabel(
        card,
        text=person_type,
        font=("Arial", 12)
    ).pack(anchor="w", padx=10, pady=(0, 8))
