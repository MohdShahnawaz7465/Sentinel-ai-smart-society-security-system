from database.unknown_log_scope import begin_unknown_capture, map_unknown
from database.visit_request_scope import create_visit_request_on
import csv
import json
import math
import os
import sqlite3
import threading
import time
from datetime import datetime
import cv2
from pages.helpers.security_helper import (
    save_blacklisted_visitor_alert,
    save_unknown_security_alert,
)
import pyttsx3
from ui.returning_visitor_popup import show_returning_visitor_popup
from database.resident_notification_db import create_notification
from database.resident_activity_db import log_guest_activity
from database.visit_log_db import add_visit_log
from database.blacklist_db import (
    is_blacklisted as database_is_blacklisted,
)
from database.society_staff_entry_db import (
    toggle_staff_entry_exit,
)
from database.face_recognition_scope import (
    get_society_labels_path,
    get_society_model_path,
    normalize_face_for_recognition,
    is_person_in_society,
)
from database.society_session import get_current_society


# ==========================================================
# PROJECT PATHS
# ==========================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "society.db")
LABELS_PATH = os.path.join(BASE_DIR, "labels.json")
MODEL_PATH = os.path.join(
    BASE_DIR,
    "trainer1",
    "trainer.yml"
)
ATTENDANCE_DIR = os.path.join(BASE_DIR, "attendance")
ATTENDANCE_CSV_PATH = os.path.join(
    ATTENDANCE_DIR,
    "attendance.csv"
)
ATTENDANCE_DB_PATH = os.path.join(
    BASE_DIR,
    "attendance.db"
)
UNKNOWN_FACES_DIR = os.path.join(
    BASE_DIR,
    "unknown_faces"
)


_gate_control = None
engine = None
label_map = {}
recognizer = None
face_cascade = None
sface_detector = None
sface_recognizer = None
sface_gallery = None
sface_label_ids = None

RECOGNITION_THRESHOLD = 55
VERIFICATION_SECONDS = 3.0
REARM_ABSENCE_SECONDS = 2.0
ACTION_COOLDOWN_SECONDS = 30.0
WINDOW_TITLE = "Sentinel AI - Face Recognition Attendance System"


class RecognitionGate:
    """Verify each identity independently and act once per continuous presence.

    Repeating a gate action requires both an absence of at least two seconds
    and a thirty-second cooldown. A detection gap over 0.75 seconds restarts
    verification, without immediately allowing another entry/exit toggle.
    """

    def __init__(self):
        self.states = {}

    def observe(self, identity_key, now):
        state = self.states.get(identity_key)
        if state is None:
            state = {
                "first_seen": now,
                "last_seen": now,
                "last_action": None,
                "handled": False,
                "absent_since": None,
            }
            self.states[identity_key] = state
        else:
            gap = now - state["last_seen"]
            if gap > 0.75:
                state["first_seen"] = now
            if (
                state["absent_since"] is not None
                and now - state["absent_since"] >= REARM_ABSENCE_SECONDS
            ):
                state["handled"] = False
            state["absent_since"] = None
            state["last_seen"] = now

        elapsed = max(0.0, now - state["first_seen"])
        cooled_down = (
            state["last_action"] is None
            or now - state["last_action"] >= ACTION_COOLDOWN_SECONDS
        )
        ready = (
            elapsed >= VERIFICATION_SECONDS
            and not state["handled"]
            and cooled_down
        )
        if ready:
            # Reserve before speech, popups, alerts or database callbacks.
            state["handled"] = True
            state["last_action"] = now
        return ready, elapsed

    def finish_frame(self, seen, now):
        for key, state in list(self.states.items()):
            if key not in seen:
                if state["absent_since"] is None:
                    state["absent_since"] = now
                if now - state["absent_since"] >= REARM_ABSENCE_SECONDS:
                    state["handled"] = False
                if now - state["last_seen"] > 300.0:
                    del self.states[key]



_speech_lock = threading.Lock()


def _speak_worker(text):
    try:
        with _speech_lock:
            local_engine = pyttsx3.init()
            local_engine.setProperty("rate", 160)
            local_engine.say(text)
            local_engine.runAndWait()
    except Exception as error:
        print("Speech notice:", error)


def speak(text):
    """Deliver non-blocking audible gate notifications without dropping camera frames."""
    if not text:
        return
    threading.Thread(target=_speak_worker, args=(text,), daemon=True).start()


# ==========================================================
# LOAD LABELS AND TRAINED MODEL SAFELY
# ==========================================================

def load_recognition_resources():
    """Load the model only when recognition is explicitly started."""
    global label_map, recognizer, face_cascade

    if not hasattr(cv2, "face"):
        print(
            "Error: cv2.face is unavailable. "
            "Install opencv-contrib-python."
        )
        raise SystemExit(1)

    active_sid = _gate_control.society_id if _gate_control and getattr(_gate_control, 'society_id', None) else get_current_society()
    active_labels = str(get_society_labels_path(active_sid)) if active_sid is not None else LABELS_PATH
    active_model = str(get_society_model_path(active_sid)) if active_sid is not None else MODEL_PATH

    resolved_labels = active_labels if os.path.isfile(active_labels) else LABELS_PATH
    resolved_model = active_model if os.path.isfile(active_model) else MODEL_PATH

    if not os.path.isfile(resolved_labels):
        print("labels.json was not found. Train the model first.")
        raise SystemExit(1)

    if not os.path.isfile(resolved_model):
        print("trainer1/trainer.yml was not found. Train the model first.")
        raise SystemExit(1)

    try:
        with open(
            resolved_labels,
            "r",
            encoding="utf-8"
        ) as labels_file:
            loaded_label_map = json.load(labels_file)

        if not isinstance(loaded_label_map, dict):
            raise ValueError("labels.json must contain a dictionary.")

        label_map = {
            int(label_id): identity
            for label_id, identity
            in loaded_label_map.items()
        }

        if not label_map:
            print("No registered faces are available. Train the model first.")
            raise SystemExit(1)

        for label_id, identity in label_map.items():
            if not isinstance(identity, dict):
                raise ValueError(
                    f"Invalid identity data for label {label_id}."
                )

            required_fields = {
                "person_name",
                "person_type",
                "person_id"
            }

            if not required_fields.issubset(identity):
                raise ValueError(
                    f"Missing identity fields for label {label_id}."
                )

            identity["person_id"] = int(identity["person_id"])
            if identity["person_id"] <= 0:
                raise ValueError("Identity IDs must be positive.")
            if identity["person_type"] not in {
                "Resident", "Family Member", "Visitor",
                "Security Staff", "Service Staff",
            }:
                raise ValueError("Unsupported trained identity type.")
            if not str(identity["person_name"] or "").strip():
                raise ValueError("Identity name cannot be empty.")

    except SystemExit:
        raise
    except Exception as error:
        print("Unable to load labels.json:", error)
        raise SystemExit(1)

    try:
        recognizer = cv2.face.LBPHFaceRecognizer_create()
        recognizer.read(resolved_model)
    except Exception as error:
        print("Unable to load trainer.yml:", error)
        raise SystemExit(1)

    print(f"Loaded {len(label_map)} trained identities.")

    # Face detector
    face_cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )

    if face_cascade.empty():
        print("Face detector could not be loaded.")
        raise SystemExit(1)

    # Optional YuNet + SFace deep learning upgrade
    global sface_detector, sface_recognizer, sface_gallery, sface_label_ids
    sface_detector = None
    sface_recognizer = None
    sface_gallery = None
    sface_label_ids = None
    try:
        import database.face_recognition_scope as _frs
        from security.sface_engine import (
            create_sface_recognizer,
            create_yunet_detector,
            load_sface_gallery,
            sface_available,
        )
        get_sface_path = getattr(_frs, "get_society_sface_path", None)
        if sface_available() and callable(get_sface_path):
            sface_path = str(get_sface_path(active_sid))
            gal_vecs, gal_ids = load_sface_gallery(sface_path)
            if gal_vecs is not None and gal_ids is not None:
                sface_detector = create_yunet_detector()
                sface_recognizer = create_sface_recognizer()
                sface_gallery = gal_vecs
                sface_label_ids = gal_ids
                print(f"SFace deep recognition active ({len(gal_ids)} prototypes).")
    except Exception as sface_err:
        print("SFace optional loader notice (using LBPH):", sface_err)

    return True


# ---------------- ATTENDANCE ---------------- #


def mark_attendance(name):
    print("mark_attendance called for:", name)
    os.makedirs(ATTENDANCE_DIR, exist_ok=True)
    file_path = ATTENDANCE_CSV_PATH

    today = datetime.now().strftime("%Y-%m-%d")
    current_time = datetime.now().strftime("%H:%M:%S")
    print("Checking attendance file...")

    already_marked = False

    if os.path.exists(file_path):
        with open(file_path, "r", newline="") as file:
            reader = csv.reader(file)
            for row in reader:
                if len(row) >= 2:
                    if row[0] == name and row[1] == today:
                        already_marked = True
                        break

    if already_marked:
        return False
    else:
        with open(file_path, "a", newline="") as file:
            writer = csv.writer(file)
            writer.writerow([name, today, current_time])

        conn = sqlite3.connect(ATTENDANCE_DB_PATH)
        cursor = conn.cursor()
        cursor.execute(
            "INSERT INTO attendance(name, date, time) VALUES (?, ?, ?)",
            (name, today, current_time),
        )
        conn.commit()
        conn.close()

        print(f"Attendance Marked: {name}")
        return True


# ---------------- UNKNOWN FACE ---------------- #


def save_unknown_face(face):
    if face is None or getattr(face, "size", 0) == 0:
        print("Unknown face was not saved: empty camera frame")
        return None

    from database.society_db import _connect
    conn = _connect(DB_PATH)
    cursor = conn.cursor()

    try:
        society_id = begin_unknown_capture(conn)
        os.makedirs(UNKNOWN_FACES_DIR, exist_ok=True)

        now = datetime.now()

        date = now.strftime("%Y-%m-%d")
        current_time = now.strftime("%H-%M-%S")

        filename = os.path.join(
            UNKNOWN_FACES_DIR,
            f"unknown_{date}_{current_time}_{now.microsecond:06d}.jpg"
        )

        image_saved = cv2.imwrite(filename, face)

        if not image_saved:
            print("Unknown face image could not be saved:", filename)
            return None

        cursor.execute(
            """
            INSERT INTO unknown_logs
            (
                image_path,
                date,
                time,
                gate,
                status
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                filename,
                date,
                current_time,
                "Main Gate",
                "Pending",
            ),
        )

        unknown_log_id = cursor.lastrowid
        map_unknown(conn, society_id, unknown_log_id)
        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    try:
        alert_result = save_unknown_security_alert(
            snapshot_path=filename,
            gate="Main Gate",
            confidence=None,
            notes=(
                f"Unknown face detection linked to "
                f"unknown log #{unknown_log_id}"
            ),
            notify_resident=False,
        )

        print("Unknown Security Alert:", alert_result)

    except Exception as error:
        # The unknown log and evidence image must remain saved even if
        # security-event mirroring fails.
        print("Unknown security alert error:", error)

    print("Unknown Face Saved:", filename)

    return unknown_log_id


# ---------------- PERSON DETAILS (ID-BASED) ---------------- #


def get_person_details(person_type, person_id):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    if person_type == "Resident":
        cursor.execute(
            """
            SELECT name, flat_number, phone
            FROM residents
            WHERE id = ?
              AND UPPER(COALESCE(status, '')) = 'ACTIVE'
            """,
            (person_id,),
        )

    elif person_type == "Visitor":
        cursor.execute(
            """
            SELECT
                name,
                phone,
                company,
                visitor_type,
                visiting_flat
            FROM visitors
            WHERE id = ?
            """,
            (person_id,),
        )

    elif person_type == "Family Member":
        cursor.execute(
            """
            SELECT
                fm.name,
                fm.relation,
                fm.phone,
                fm.age,
                fm.gender,
                fm.resident_id,
                r.name,
                r.flat_number
            FROM family_members fm

            LEFT JOIN residents r
                ON fm.resident_id = r.id

            WHERE fm.id = ?
              AND UPPER(COALESCE(fm.status, '')) = 'ACTIVE'
              AND UPPER(COALESCE(r.status, '')) = 'ACTIVE'
            """,
            (person_id,),
        )

    elif person_type == "Security Staff":
        cursor.execute(
            """
            SELECT
                name,
                phone,
                'Security',
                shift,
                status,
                face_status
            FROM security_staff
            WHERE id = ?
              AND UPPER(COALESCE(status, '')) = 'ACTIVE'
              AND UPPER(COALESCE(face_status, '')) = 'REGISTERED'
            """,
            (person_id,),
        )

    elif person_type == "Service Staff":
        cursor.execute(
            """
            SELECT
                name,
                phone,
                staff_type,
                skills,
                status,
                face_status
            FROM society_service_staff
            WHERE id = ?
              AND UPPER(COALESCE(status, '')) = 'ACTIVE'
              AND UPPER(COALESCE(face_status, '')) = 'REGISTERED'
            """,
            (person_id,),
        )

    else:
        conn.close()
        return None

    details = cursor.fetchone()

    conn.close()

    return details


# ---------------- ENTRY / EXIT (IN-OUT TOGGLE, ID-BASED) ---------------- #


def mark_entry(person_name, person_type, person_id, flat_number):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    entry_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    try:
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute(
            """
            SELECT id FROM face_logs
            WHERE person_type = ? AND person_id = ?
              AND UPPER(status) IN ('IN', 'INSIDE')
              AND exit_time IS NULL
            LIMIT 1
            """,
            (person_type, person_id),
        )
        if cursor.fetchone():
            return False

        cursor.execute(
            """
            INSERT INTO face_logs
            (
                person_name,
                person_type,
                person_id,
                flat_number,
                entry_time,
                status,
                exit_time
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                person_name,
                person_type,
                person_id,
                flat_number,
                entry_time,
                "IN",
                None,
            ),
        )

        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    print("ENTRY MARKED:", person_name)

    # -------------------------------------------------
    # NOTIFY RESIDENT - FAMILY MEMBER ENTRY
    # -------------------------------------------------
    if person_type == "Family Member":

        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()

            cursor.execute(
                """
                SELECT resident_id
                FROM family_members
                WHERE id = ?
                LIMIT 1
                """,
                (person_id,)
            )

            resident = cursor.fetchone()

            conn.close()

            if resident:

                create_notification(
                    resident_id=resident[0],
                    notification_type="FAMILY",
                    title="Family Member Entered",
                    message=(
                        f"{person_name} has entered "
                        f"the society."
                    ),
                    reference_id=person_id
                )

        except Exception as e:
            print(
                "Family entry notification error:",
                e
            )

    return True


def mark_exit(person_type, person_id):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    exit_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    cursor.execute(
        """
        UPDATE face_logs

        SET
            status = 'OUT',
            exit_time = ?

        WHERE id = (
            SELECT id
            FROM face_logs

            WHERE person_type = ?
            AND person_id = ?
            AND UPPER(status) IN ('IN', 'INSIDE')

            ORDER BY id DESC
            LIMIT 1
        )
        """,
        (exit_time, person_type, person_id),
    )

    exit_updated = cursor.rowcount

    conn.commit()
    conn.close()

    if exit_updated == 0:
        print(
            "EXIT NOT MARKED - No active entry:",
            person_type,
            person_id
        )
        return False

    print("EXIT MARKED:", person_type, person_id)

    # -------------------------------------------------
    # NOTIFY RESIDENT - FAMILY MEMBER EXIT
    # -------------------------------------------------
    if person_type == "Family Member":

        try:
            conn = sqlite3.connect(DB_PATH)
            cursor = conn.cursor()

            cursor.execute(
                """
                SELECT
                    fm.name,
                    fm.resident_id
                FROM family_members fm
                WHERE fm.id = ?
                LIMIT 1
                """,
                (person_id,)
            )

            family_member = cursor.fetchone()

            conn.close()

            if family_member:

                family_name = family_member[0]
                resident_id = family_member[1]

                create_notification(
                    resident_id=resident_id,
                    notification_type="FAMILY",
                    title="Family Member Exited",
                    message=(
                        f"{family_name} has exited "
                        f"the society."
                    ),
                    reference_id=person_id
                )

        except Exception as e:
            print(
                "Family exit notification error:",
                e
            )

    return True


# ---------------- LAST STATUS (ID-BASED) ---------------- #


def get_last_status(person_type, person_id):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT status
        FROM face_logs
        WHERE person_type = ?
        AND person_id = ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (person_type, person_id),
    )

    record = cursor.fetchone()

    conn.close()

    if record:
        status = str(record[0] or "").strip().upper()
        return "IN" if status in ("IN", "INSIDE") else status

    return None


def get_last_visitor_status(visitor_id):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT status
        FROM visit_logs
        WHERE visitor_id = ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (visitor_id,),
    )

    record = cursor.fetchone()

    conn.close()

    if record:
        status = str(record[0] or "").strip().upper()
        return "IN" if status in ("IN", "INSIDE") else status

    return None


def is_blacklisted(visitor_id):
    """
    Preserve the original recognition helper contract while using the
    centralized blacklist backend and its ACTIVE-status validation.

    Return format:
        (True, reason)
            The visitor has an ACTIVE blacklist record.

        (False, None)
            The visitor has no active blacklist record, even when an
            INACTIVE blacklist history record still exists.

    Keeping this wrapper prevents changes in the recognition loop and keeps
    older modules that import recognize_face.is_blacklisted compatible.
    """

    try:
        return database_is_blacklisted(visitor_id)
    except (TypeError, ValueError):
        return False, None


# ---------------- ENTRY LOG ---------------- #


def save_entry_log(visitor_id, flat_number):
    log_id = add_visit_log(
        visitor_id=visitor_id,
        flat_number=flat_number,
        entry_gate="Main Gate",
    )
    print("Entry Log Saved")
    return log_id


# ---------------- VISITOR EXIT ---------------- #


def mark_visitor_exit(visitor_id):

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    try:
        cursor.execute("BEGIN IMMEDIATE")


        # ---------------------------------------------
        # GET ACTIVE VISIT
        # ---------------------------------------------
        cursor.execute(
            """
            SELECT
                id,
                flat_number
            FROM visit_logs

            WHERE visitor_id = ?
            AND UPPER(status) IN ('IN', 'INSIDE')
            AND exit_time IS NULL

            ORDER BY id DESC
            LIMIT 1
            """,
            (visitor_id,)
        )

        active_visit = cursor.fetchone()

        if not active_visit:
            return False

        visit_id = active_visit[0]
        flat_number = active_visit[1]

        exit_time = datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        # ---------------------------------------------
        # MARK EXIT
        # ---------------------------------------------
        cursor.execute(
            """
            UPDATE visit_logs

            SET
                exit_time = ?,
                status = 'OUT'

            WHERE id = ?
            AND UPPER(status) IN ('IN', 'INSIDE')
            """,
            (
                exit_time,
                visit_id
            )
        )

        if cursor.rowcount == 0:
            conn.rollback()
            return False

        conn.commit()

    except Exception as e:

        conn.rollback()

        print(
            "Visitor exit error:",
            e
        )

        return False

    finally:
        conn.close()

    # ---------------------------------------------
    # GET VISITOR NAME & TYPE
    # ---------------------------------------------
    visitor_details = get_person_details(
        "Visitor",
        visitor_id
    )

    visitor_name = (
        visitor_details[0]
        if visitor_details
        else "Visitor"
    )

    visitor_type = (
        visitor_details[3]
        if visitor_details
        else None
    )

    # ---------------------------------------------
    # FIND RESIDENT
    # ---------------------------------------------
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT id
        FROM residents

        WHERE flat_number = ?
        AND status = 'Active'

        ORDER BY id
        LIMIT 1
        """,
        (flat_number,)
    )

    resident = cursor.fetchone()

    conn.close()

    # ---------------------------------------------
    # NOTIFY RESIDENT (GUEST vs VISITOR)
    # ---------------------------------------------
    if resident:

        if str(visitor_type or "").strip().lower() == "guest":
            log_guest_activity(
                resident_id=resident[0],
                action_type="EXIT",
                guest_id=visitor_id,
                details=(
                    f"Guest {visitor_name} exited the society "
                    f"from Main Gate for Flat {flat_number}."
                )
            )

        try:

            if visitor_type == "Guest":

                conn = sqlite3.connect(DB_PATH)
                cursor = conn.cursor()

                cursor.execute(
                    """
                    SELECT id
                    FROM guest_pass_history
                    WHERE visitor_id = ?
                    ORDER BY id DESC
                    LIMIT 1
                    """,
                    (visitor_id,)
                )

                guest_pass = cursor.fetchone()
                conn.close()

                guest_pass_id = (
                    guest_pass[0]
                    if guest_pass
                    else None
                )

                create_notification(
                    resident_id=resident[0],
                    notification_type="GUEST_PASS",
                    title="Guest Exited",
                    message=(
                        f"{visitor_name} has exited "
                        f"the society."
                    ),
                    reference_id=guest_pass_id
                )

            else:

                create_notification(
                    resident_id=resident[0],
                    notification_type="VISITOR",
                    title="Visitor Exited",
                    message=(
                        f"{visitor_name} has exited "
                        f"the society."
                    ),
                    reference_id=visit_id
                )

        except Exception as e:

            print(
                "Visitor exit notification error:",
                e
            )

    print(
        f"VISITOR EXIT | "
        f"{visitor_name} | "
        f"Flat {flat_number}"
    )

    return True


def create_visitor_visit_request(
    visitor_id,
    flat_number
):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    try:
        request_id, resident_id, created = create_visit_request_on(conn, visitor_id, flat_number)
        if not created:
            conn.commit()
            return request_id

        conn.commit()

    except Exception as e:
        conn.rollback()

        print(
            "Visitor approval request error:",
            e
        )

        return None

    finally:
        conn.close()

    # ---------------------------------------------
    # LOAD VISITOR NAME
    # ---------------------------------------------
    visitor_details = get_person_details(
        "Visitor",
        visitor_id
    )

    if visitor_details:
        visitor_name = visitor_details[0]
    else:
        visitor_name = "A visitor"

    # ---------------------------------------------
    # NOTIFY RESIDENT
    # ---------------------------------------------
    try:
        create_notification(
            resident_id=resident_id,
            notification_type="VISITOR",
            title="New Visitor Request",
            message=(
                f"{visitor_name} is requesting "
                f"permission to visit your flat."
            ),
            reference_id=request_id
        )

    except Exception as e:
        print(
            "Visitor notification error:",
            e
        )

    print(
        f"Approval Request Created | "
        f"Request ID: {request_id} | "
        f"Visitor ID: {visitor_id} | "
        f"Flat: {flat_number}"
    )

    return request_id


def has_pending_request(visitor_id):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT id, flat_number
        FROM visitor_visit_requests
        WHERE visitor_id = ?
        AND approval_status = 'PENDING'
        ORDER BY id DESC
        LIMIT 1
        """,
        (visitor_id,),
    )

    request = cursor.fetchone()
    conn.close()

    return request


def get_approved_request(visitor_id):

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT
            id,
            flat_number
        FROM visitor_visit_requests

        WHERE visitor_id = ?
        AND approval_status = 'APPROVED'

        ORDER BY id DESC
        LIMIT 1
        """,
        (visitor_id,)
    )

    request = cursor.fetchone()

    conn.close()

    return request


def _visitor_blocked(cursor, visitor_id):
    cursor.execute("PRAGMA table_info(blacklist)")
    columns = {row[1] for row in cursor.fetchall()}
    condition = (
        "AND UPPER(COALESCE(status, 'ACTIVE')) = 'ACTIVE'"
        if "status" in columns else ""
    )
    cursor.execute(
        f"SELECT id FROM blacklist WHERE visitor_id = ? {condition} LIMIT 1",
        (visitor_id,),
    )
    return cursor.fetchone() is not None


def mark_approved_visitor_entry(
    request_id,
    visitor_id,
    visitor_name,
    flat_number
):

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    try:
        cursor.execute("BEGIN IMMEDIATE")


        # ---------------------------------------------
        # MAKE SURE REQUEST IS STILL APPROVED
        # ---------------------------------------------
        cursor.execute(
            """
            SELECT approval_status
            FROM visitor_visit_requests
            WHERE id = ? AND visitor_id = ? AND flat_number = ?
            """,
            (request_id, visitor_id, flat_number)
        )

        request = cursor.fetchone()

        if not request:
            return False

        if request[0] != "APPROVED":
            return False

        if _visitor_blocked(cursor, visitor_id):
            return False
        cursor.execute(
            """
            SELECT id FROM visitors
            WHERE id = ? AND LOWER(COALESCE(status, '')) = 'registered'
            """,
            (visitor_id,),
        )
        if cursor.fetchone() is None:
            return False

        # ---------------------------------------------
        # CHECK VISITOR IS NOT ALREADY INSIDE
        # ---------------------------------------------
        cursor.execute(
            """
            SELECT id
            FROM visit_logs

            WHERE visitor_id = ?
            AND UPPER(status) IN ('IN', 'INSIDE')
            AND exit_time IS NULL

            ORDER BY id DESC
            LIMIT 1
            """,
            (visitor_id,)
        )

        if cursor.fetchone():
            return False

        # ---------------------------------------------
        # MARK REAL PHYSICAL ENTRY
        # ---------------------------------------------
        entry_time = datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        cursor.execute(
            """
            INSERT INTO visit_logs
            (
                visitor_id,
                flat_number,
                entry_time,
                status
            )
            VALUES (?, ?, ?, 'IN')
            """,
            (
                visitor_id,
                flat_number,
                entry_time
            )
        )

        # ---------------------------------------------
        # CONSUME APPROVAL
        # ---------------------------------------------
        cursor.execute(
            """
            UPDATE visitor_visit_requests
            SET approval_status = 'USED'
            WHERE id = ?
            AND approval_status = 'APPROVED'
            """,
            (request_id,)
        )

        if cursor.rowcount != 1:
            conn.rollback()
            return False
        conn.commit()

    except Exception as e:

        conn.rollback()

        print(
            "Approved visitor entry error:",
            e
        )

        return False

    finally:
        conn.close()

    # ---------------------------------------------
    # FIND RESIDENT
    # ---------------------------------------------
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT id
        FROM residents

        WHERE flat_number = ?
        AND status = 'Active'

        ORDER BY id
        LIMIT 1
        """,
        (flat_number,)
    )

    resident = cursor.fetchone()

    conn.close()

    # ---------------------------------------------
    # NOTIFY RESIDENT
    # ---------------------------------------------
    if resident:

        try:

            create_notification(
                resident_id=resident[0],
                notification_type="VISITOR",
                title="Visitor Entered",
                message=(
                    f"{visitor_name} has entered "
                    f"the society for Flat {flat_number}."
                ),
                reference_id=request_id
            )

        except Exception as e:

            print(
                "Visitor entry notification error:",
                e
            )

    print(
        f"APPROVED VISITOR ENTRY | "
        f"{visitor_name} | Flat {flat_number}"
    )

    return True


# ---------------- CAMERA ---------------- #

def run_recognition():
    """Run live recognition with camera cleanup on every exit path."""
    cap = None
    try:
        load_recognition_resources()
        cap = cv2.VideoCapture(0)
        last_unknown_save_time = float("-inf")
        gate = RecognitionGate()

        if not cap.isOpened():
            print("Could not open camera!")
            raise RuntimeError("Camera is unavailable. Check permissions and other apps.")

        while True:
            if _gate_control is not None and _gate_control.should_stop():
                break
            ret, frame = cap.read()

            if not ret or frame is None or getattr(frame, "size", 0) == 0:
                raise RuntimeError("Camera stopped supplying frames. Restart recognition.")

            use_sface = (
                sface_detector is not None
                and sface_recognizer is not None
                and sface_gallery is not None
                and sface_label_ids is not None
            )

            if use_sface:
                from security.sface_engine import (
                    detect_faces_yunet,
                    extract_sface_feature,
                    match_sface_embedding,
                )
                detected_faces = detect_faces_yunet(sface_detector, frame)
                gray = None
            else:
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                detected_faces = [
                    (x, y, w, h, None)
                    for (x, y, w, h) in face_cascade.detectMultiScale(
                        gray,
                        scaleFactor=1.2,
                        minNeighbors=4,
                        minSize=(50, 50),
                    )
                ]

            frame_time = time.monotonic()
            seen_identities = set()

            for x, y, w, h, face_row in detected_faces:
                person_identity = None

                if use_sface:
                    vec = extract_sface_feature(sface_recognizer, sface_detector, frame, face_row)
                    matched_label, _score = match_sface_embedding(vec, sface_gallery, sface_label_ids)
                    confidence = round(float(_score) * 100.0, 1)
                    if matched_label is not None:
                        person_identity = label_map.get(matched_label)
                else:
                    face = gray[y : y + h, x : x + w]
                    face = normalize_face_for_recognition(face, (200, 200))

                    label, confidence = recognizer.predict(face)

                    if math.isfinite(float(confidence)) and confidence < RECOGNITION_THRESHOLD:
                        person_identity = label_map.get(label)

                if person_identity and get_person_details(
                    person_identity["person_type"],
                    int(person_identity["person_id"]),
                ) is None:
                    person_identity = None

                if person_identity:
                    _check_sid = _gate_control.society_id if _gate_control and getattr(_gate_control, "society_id", None) else get_current_society()
                    if _check_sid is not None:
                        _chk_conn = sqlite3.connect(DB_PATH)
                        try:
                            if not is_person_in_society(
                                _chk_conn,
                                person_identity["person_type"],
                                int(person_identity["person_id"]),
                                _check_sid,
                            ):
                                person_identity = None
                        finally:
                            _chk_conn.close()

                if person_identity:
                    name = person_identity["person_name"]
                    person_type = person_identity["person_type"]
                    person_id = int(person_identity["person_id"])

                    identity_key = (person_type, person_id)

                else:
                    name = "Unknown"
                    person_type = None
                    person_id = None
                    identity_key = None

                current_time = frame_time

                if name == "Unknown":
                    if current_time - last_unknown_save_time > 30:
                        save_unknown_face(frame)
                        speak("Unknown person detected")
                        last_unknown_save_time = current_time

                if name != "Unknown":
                    seen_identities.add(identity_key)
                    ready, elapsed = gate.observe(identity_key, current_time)
                    cv2.putText(
                        frame,
                        f"Verifying {int(elapsed)}s",
                        (x, y - 40),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.8,
                        (0, 255, 255),
                        2,
                    )
                    if ready:
                        print("Recognized:", name)

                        details = get_person_details(person_type, person_id)

                        if details:
                            if person_type == "Resident":
                                resident_name = details[0]
                                flat_number = details[1]
                                phone = details[2]

                                cv2.putText(
                                    frame,
                                    f"Resident: {resident_name}",
                                    (x, y + h + 25),
                                    cv2.FONT_HERSHEY_SIMPLEX,
                                    0.7,
                                    (255, 255, 0),
                                    2,
                                )

                                cv2.putText(
                                    frame,
                                    f"Flat: {flat_number}",
                                    (x, y + h + 50),
                                    cv2.FONT_HERSHEY_SIMPLEX,
                                    0.7,
                                    (255, 255, 0),
                                    2,
                                )

                                last_status = get_last_status(
                                    person_type, person_id
                                )

                                if last_status is None:
                                    mark_entry(
                                        resident_name,
                                        person_type,
                                        person_id,
                                        flat_number,
                                    )

                                elif last_status == "OUT":
                                    mark_entry(
                                        resident_name,
                                        person_type,
                                        person_id,
                                        flat_number,
                                    )

                                elif last_status == "IN":
                                    mark_exit(person_type, person_id)

                            elif person_type == "Visitor":
                                visitor_name = details[0]
                                visitor_type = details[3]
                                visiting_flat = details[4]

                                cv2.putText(
                                    frame,
                                    f"Visitor: {visitor_name}",
                                    (x, y + h + 25),
                                    cv2.FONT_HERSHEY_SIMPLEX,
                                    0.7,
                                    (0, 255, 255),
                                    2,
                                )

                                (
                                    blacklisted,
                                    reason,
                                ) = is_blacklisted(person_id)

                                if blacklisted:
                                    save_blacklisted_visitor_alert(
                                        visitor_id=person_id,
                                        visitor_name=visitor_name,
                                        reason=reason,
                                        gate="Main Gate",
                                        flat_number=visiting_flat,
                                        confidence=confidence,
                                        snapshot_path=None,
                                        notify_resident=False,
                                    )

                                    # ---------------------------------------------
                                    # NOTIFY TARGET RESIDENT
                                    # ---------------------------------------------
                                    if visiting_flat:

                                        try:

                                            conn = sqlite3.connect(DB_PATH)
                                            cursor = conn.cursor()

                                            cursor.execute(
                                                """
                                                SELECT id
                                                FROM residents
                                                WHERE flat_number = ?
                                                AND status = 'Active'
                                                ORDER BY id
                                                LIMIT 1
                                                """,
                                                (visiting_flat,)
                                            )

                                            resident = cursor.fetchone()

                                            conn.close()

                                            if resident:

                                                create_notification(
                                                    resident_id=resident[0],
                                                    notification_type="SECURITY",
                                                    title="Security Alert",
                                                    message=(
                                                        f"Blacklisted visitor {visitor_name} "
                                                        f"was detected at the Main Gate. "
                                                        f"Entry has been blocked."
                                                    ),
                                                    reference_id=person_id
                                                )

                                        except Exception as e:

                                            print(
                                                "Resident security notification error:",
                                                e
                                            )

                                    cv2.rectangle(
                                        frame,
                                        (x, y),
                                        (x + w, y + h),
                                        (0, 0, 255),
                                        4,
                                    )

                                    cv2.putText(
                                        frame,
                                        "BLACKLISTED",
                                        (x, y - 15),
                                        cv2.FONT_HERSHEY_SIMPLEX,
                                        1,
                                        (0, 0, 255),
                                        3,
                                    )

                                    speak(
                                        "Alert! Blacklisted visitor detected."
                                    )

                                    print("BLACKLISTED:", visitor_name)

                                    print("Reason:", reason)

                                    continue

                                # ==========================================
                                # VISITOR IN / OUT
                                # ==========================================

                                last_status = get_last_visitor_status(
                                    person_id
                                )

                                # --- UPDATED VISITOR EXIT BRANCH ---
                                if last_status == "IN":

                                    exited = mark_visitor_exit(
                                        person_id
                                    )

                                    if exited:

                                        if visitor_type == "Guest":

                                            print(
                                                "GUEST EXIT:",
                                                visitor_name
                                            )

                                            speak(
                                                "Guest exit recorded."
                                            )

                                        else:

                                            print(
                                                "VISITOR EXIT:",
                                                visitor_name
                                            )

                                            speak(
                                                "Visitor exit recorded."
                                            )

                                elif (
                                    last_status is None or last_status == "OUT"
                                ):
                                    # Returning Delivery / Service / Cab
                                    # must get fresh resident approval
                                    if visitor_type in [
                                        "Delivery",
                                        "Service",
                                        "Cab",
                                    ]:

                                        # ---------------------------------------------
                                        # 1. CHECK FOR RESIDENT APPROVAL
                                        # ---------------------------------------------
                                        approved_request = get_approved_request(
                                            person_id
                                        )

                                        if approved_request:

                                            request_id = approved_request[0]
                                            approved_flat = approved_request[1]

                                            entered = mark_approved_visitor_entry(
                                                request_id,
                                                person_id,
                                                visitor_name,
                                                approved_flat
                                            )

                                            if entered:

                                                print(
                                                    f"Visitor entry allowed for "
                                                    f"Flat {approved_flat}"
                                                )

                                                speak(
                                                    "Visitor entry approved. "
                                                    "Access granted."
                                                )

                                            else:

                                                print(
                                                    "Could not process approved "
                                                    "visitor entry."
                                                )

                                        else:

                                            # ---------------------------------------------
                                            # 2. CHECK EXISTING PENDING REQUEST
                                            # ---------------------------------------------
                                            pending_request = has_pending_request(
                                                person_id
                                            )

                                            if pending_request:

                                                print(
                                                    f"Approval already pending "
                                                    f"for Flat {pending_request[1]}"
                                                )

                                                speak(
                                                    "Resident approval is still pending."
                                                )

                                            else:

                                                # -----------------------------------------
                                                # 3. CREATE NEW REQUEST
                                                # -----------------------------------------
                                                print(
                                                    "\nRETURNING VISITOR DETECTED"
                                                )

                                                print(
                                                    "--------------------------"
                                                )

                                                print(
                                                    "Name    :",
                                                    visitor_name
                                                )

                                                print(
                                                    "Phone   :",
                                                    details[1]
                                                )

                                                print(
                                                    "Company :",
                                                    details[2]
                                                )

                                                print(
                                                    "Type    :",
                                                    visitor_type
                                                )

                                                target_flat = (
                                                    show_returning_visitor_popup(
                                                        visitor_name,
                                                        details[1],
                                                        details[2],
                                                        visitor_type
                                                    )
                                                )

                                                if target_flat:

                                                    create_visitor_visit_request(
                                                        person_id,
                                                        target_flat
                                                    )

                                                    print(
                                                        f"Approval pending from "
                                                        f"Flat {target_flat}"
                                                    )

                                                else:

                                                    print(
                                                        "No flat selected. "
                                                        "Entry request cancelled."
                                                    )

                                    elif visitor_type == "Guest":
                                        print(
                                            "Guest cannot enter using face only."
                                        )

                                        print("A new Guest Pass is required.")

                            elif person_type == "Family Member":
                                family_name = details[0]
                                relation = details[1]
                                phone = details[2]
                                age = details[3]
                                gender = details[4]
                                resident_id = details[5]
                                resident_name = details[6]
                                flat_number = details[7]

                                # ------------------------------------------
                                # DISPLAY FAMILY MEMBER
                                # ------------------------------------------

                                cv2.putText(
                                    frame,
                                    f"Family: {family_name}",
                                    (x, y + h + 25),
                                    cv2.FONT_HERSHEY_SIMPLEX,
                                    0.7,
                                    (255, 200, 0),
                                    2,
                                )

                                cv2.putText(
                                    frame,
                                    f"Relation: {relation}",
                                    (x, y + h + 50),
                                    cv2.FONT_HERSHEY_SIMPLEX,
                                    0.7,
                                    (255, 200, 0),
                                    2,
                                )

                                cv2.putText(
                                    frame,
                                    f"Resident: {resident_name}",
                                    (x, y + h + 75),
                                    cv2.FONT_HERSHEY_SIMPLEX,
                                    0.7,
                                    (255, 200, 0),
                                    2,
                                )

                                cv2.putText(
                                    frame,
                                    f"Flat: {flat_number}",
                                    (x, y + h + 100),
                                    cv2.FONT_HERSHEY_SIMPLEX,
                                    0.7,
                                    (255, 200, 0),
                                    2,
                                )

                                # ------------------------------------------
                                # FAMILY MEMBER ENTRY / EXIT
                                # ------------------------------------------

                                last_status = get_last_status(
                                    person_type, person_id
                                )

                                if last_status is None:
                                    mark_entry(
                                        family_name,
                                        person_type,
                                        person_id,
                                        flat_number,
                                    )

                                elif last_status == "OUT":
                                    mark_entry(
                                        family_name,
                                        person_type,
                                        person_id,
                                        flat_number,
                                    )

                                elif last_status == "IN":
                                    mark_exit(person_type, person_id)

                                print(
                                    f"Family Member recognized: {family_name}"
                                )

                                print(f"Relation: {relation}")

                                print(
                                    f"Belongs to Resident: {resident_name}"
                                )

                            elif person_type in (
                                "Security Staff",
                                "Service Staff",
                            ):
                                staff_name = details[0]
                                staff_phone = details[1]
                                staff_type = details[2]
                                staff_skill_or_shift = details[3]

                                cv2.putText(
                                    frame,
                                    f"{person_type}: {staff_name}",
                                    (x, y + h + 25),
                                    cv2.FONT_HERSHEY_SIMPLEX,
                                    0.7,
                                    (255, 191, 0),
                                    2,
                                )

                                cv2.putText(
                                    frame,
                                    f"Role: {staff_type}",
                                    (x, y + h + 50),
                                    cv2.FONT_HERSHEY_SIMPLEX,
                                    0.7,
                                    (255, 191, 0),
                                    2,
                                )

                                try:
                                    staff_visit_result = (
                                        toggle_staff_entry_exit(
                                            person_type=person_type,
                                            staff_id=person_id,
                                            gate="Main Gate",
                                            confidence=confidence,
                                            snapshot_path=None,
                                            notes="Recorded by live face recognition",
                                        )
                                    )

                                    staff_action = staff_visit_result["action"]
                                    staff_visit = staff_visit_result.get("visit")

                                    if staff_action == "ENTRY_RECORDED":
                                        print(
                                            "SOCIETY STAFF ENTRY:",
                                            staff_name,
                                            "| Visit:",
                                            staff_visit["id"],
                                        )
                                        speak("Society staff entry recorded.")

                                    elif staff_action == "EXIT_RECORDED":
                                        print(
                                            "SOCIETY STAFF EXIT:",
                                            staff_name,
                                            "| Visit:",
                                            staff_visit["id"],
                                        )
                                        speak("Society staff exit recorded.")

                                    elif staff_action == "ENTRY_DENIED":
                                        print(
                                            "SOCIETY STAFF ENTRY DENIED:",
                                            staff_name,
                                            staff_visit_result.get("reason"),
                                        )
                                        speak("Society staff entry denied.")

                                    elif staff_action == "EXIT_DENIED_ACTIVE_FLAT":
                                        active_work = staff_visit_result.get(
                                            "work_order"
                                        ) or {}
                                        active_flat = active_work.get(
                                            "flat_number",
                                            "the assigned flat",
                                        )
                                        print(
                                            "SOCIETY STAFF EXIT DENIED:",
                                            staff_name,
                                            "| Complete flat departure for:",
                                            active_flat,
                                        )
                                        speak(
                                            "Exit denied. Please complete the "
                                            "flat departure first."
                                        )

                                    else:
                                        print(
                                            "SOCIETY STAFF VISIT NOT CHANGED:",
                                            staff_name,
                                            staff_action,
                                        )

                                except Exception as error:
                                    print(
                                        "Society staff entry exit error:",
                                        error,
                                    )

                                print(
                                    f"Staff recognized: {staff_name} | "
                                    f"Type: {staff_type} | "
                                    f"Skill/Shift: {staff_skill_or_shift or '-'} | "
                                    f"Phone: {staff_phone or '-'}"
                                )

                            if person_type not in (
                                "Security Staff",
                                "Service Staff",
                            ):
                                speak(f"Recognized {name}")

                blocked_now = (
                    person_type == "Visitor" and is_blacklisted(person_id)[0]
                )
                display_color = (0, 0, 255) if name == "Unknown" or blocked_now else (0, 255, 0)
                display_name = "BLACKLISTED" if blocked_now else name
                cv2.rectangle(
                    frame,
                    (x, y),
                    (x + w, y + h),
                    display_color,
                    2,
                )

                score_text = f"{float(confidence):.1f}%" if use_sface else f"{float(confidence):.1f}"
                cv2.putText(
                    frame,
                    f"{display_name} ({score_text})",
                    (x, y - 10),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    display_color,
                    2,
                )

            gate.finish_frame(seen_identities, frame_time)

            engine_tag = "SFACE DEEP AI" if use_sface else "LBPH"
            if hasattr(cv2, "putText"):
                cv2.putText(
                    frame,
                    f"SENTINEL GATE | {engine_tag} | Press Q to Lock",
                    (14, 28),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.65,
                    (255, 255, 255),
                    2,
                    getattr(cv2, "LINE_AA", 16),
                )

            cv2.imshow(WINDOW_TITLE, frame)

            close_requested = cv2.waitKey(1) & 0xFF == ord("q")
            try:
                window_closed = cv2.getWindowProperty(WINDOW_TITLE, cv2.WND_PROP_VISIBLE) < 1
            except cv2.error:
                if _gate_control is None:
                    raise
                window_closed = True
            if close_requested or window_closed:
                if _gate_control is None or _gate_control.request_close():
                    break
                # A rejected/cancelled window-close request recreates the preview.
                if window_closed:
                    cv2.imshow(WINDOW_TITLE, frame)

        return 0
    except KeyboardInterrupt:
        print("Recognition stopped.")
        return 0
    except SystemExit as error:
        return int(error.code or 0)
    except Exception as error:
        print("Recognition stopped safely:", error)
        return 1
    finally:
        try:
            if cap is not None:
                cap.release()
        finally:
            try:
                cv2.destroyAllWindows()
            except cv2.error:
                pass
            if engine is not None:
                try:
                    engine.stop()
                except Exception:
                    pass


def run_gate_recognition(control):
    """Run the unchanged recognition workflow under authorized gate controls."""
    global _gate_control
    if _gate_control is not None:
        raise RuntimeError("A gate recognition session is already active.")
    _gate_control = control
    try:
        return run_recognition()
    finally:
        _gate_control = None


if __name__ == "__main__":
    raise SystemExit(run_recognition())
