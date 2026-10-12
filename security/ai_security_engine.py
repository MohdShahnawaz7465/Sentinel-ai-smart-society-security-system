"""Unified LBPH recognition engine used by Sentinel AI Security Center."""

import json
import math
import os
import sqlite3

import cv2

from database.create_database import get_connection


# ==========================================================
# PROJECT PATHS
# ==========================================================

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)
MODEL_PATH = os.path.join(PROJECT_ROOT, "trainer1", "trainer.yml")
LABELS_PATH = os.path.join(PROJECT_ROOT, "labels.json")


# ==========================================================
# RECOGNITION SETTINGS
# ==========================================================

RECOGNITION_THRESHOLD = 55

SCALE_FACTOR = 1.1
MIN_NEIGHBORS = 4
MIN_FACE_SIZE = (60, 60)
FACE_SIZE = (200, 200)

RESIDENT_COLOR = (0, 255, 0)
VISITOR_COLOR = (0, 165, 255)
SECURITY_STAFF_COLOR = (255, 191, 0)
SERVICE_STAFF_COLOR = (255, 0, 255)
UNKNOWN_COLOR = (0, 0, 255)
BLACKLISTED_COLOR = (0, 0, 255)


# ==========================================================
# MODEL STATE
# ==========================================================

recognizer = None
label_map = {}
model_loaded = False
model_error = None
model_modified_time = None
labels_modified_time = None


# ==========================================================
# FACE DETECTORS
# ==========================================================

face_detector = cv2.CascadeClassifier(
    cv2.data.haarcascades +
    "haarcascade_frontalface_default.xml"
)

# Preserved for compatibility and possible side-profile enhancement.
profile_face_detector = cv2.CascadeClassifier(
    cv2.data.haarcascades +
    "haarcascade_profileface.xml"
)


# ==========================================================
# MODEL LOADING
# ==========================================================

def load_recognition_model(force=False):
    """
    Load trainer.yml and labels.json safely.

    Unlike the old module-level loader, a missing model no longer crashes the
    complete dashboard during import. The function returns True on success.
    """

    global recognizer
    global label_map
    global model_loaded
    global model_error
    global model_modified_time
    global labels_modified_time

    if not hasattr(cv2, "face"):
        model_loaded = False
        model_error = (
            "cv2.face is unavailable. Install opencv-contrib-python."
        )
        return False

    if not os.path.isfile(MODEL_PATH):
        model_loaded = False
        model_error = f"Recognition model not found: {MODEL_PATH}"
        return False

    if not os.path.isfile(LABELS_PATH):
        model_loaded = False
        model_error = f"Labels file not found: {LABELS_PATH}"
        return False

    try:
        current_model_mtime = os.path.getmtime(MODEL_PATH)
        current_labels_mtime = os.path.getmtime(LABELS_PATH)
    except OSError as error:
        model_loaded = False
        model_error = str(error)
        return False

    if (
        not force
        and model_loaded
        and model_modified_time == current_model_mtime
        and labels_modified_time == current_labels_mtime
    ):
        return True

    try:
        new_recognizer = cv2.face.LBPHFaceRecognizer_create()
        new_recognizer.read(MODEL_PATH)

        with open(LABELS_PATH, "r", encoding="utf-8") as file:
            raw_labels = json.load(file)

        if not isinstance(raw_labels, dict):
            raise ValueError("labels.json must contain a JSON object")

        normalized_labels = {}

        for label, person in raw_labels.items():
            try:
                numeric_label = int(label)
            except (TypeError, ValueError):
                continue

            if isinstance(person, str):
                person = {
                    "person_name": person,
                    "person_type": "Resident",
                    "person_id": None,
                }

            if not isinstance(person, dict):
                continue
            try:
                person["person_id"] = int(person.get("person_id"))
            except (TypeError, ValueError):
                continue
            if person["person_id"] <= 0:
                continue

            normalized_labels[numeric_label] = person

        if not normalized_labels:
            raise ValueError("labels.json contains no valid identities")

        recognizer = new_recognizer
        label_map = normalized_labels
        model_modified_time = current_model_mtime
        labels_modified_time = current_labels_mtime
        model_loaded = True
        model_error = None

        return True

    except Exception as error:
        recognizer = None
        label_map = {}
        model_loaded = False
        model_error = str(error)
        print("Security recognition model error:", error)
        return False


def recognition_model_status():
    """Return status information for UI diagnostics."""

    return {
        "loaded": model_loaded,
        "error": model_error,
        "model_path": MODEL_PATH,
        "labels_path": LABELS_PATH,
        "people": len(label_map),
    }


def reload_recognition_model():
    """Reload files after train_model.py creates a new model."""

    return load_recognition_model(force=True)


# ==========================================================
# RESULT HELPER
# ==========================================================

def make_result(
    person_type,
    name,
    confidence,
    color,
    box,
    person_id=None,
    flat_number=None,
    dataset_key=None,
    blacklist_reason=None,
    recognized=False
):
    """
    Create the result dictionary consumed by security_center.py.

    The original first five arguments remain unchanged.
    """

    display_type = person_type or "Unknown"
    display_name = name or "Unknown"

    return {
        "type": display_type,
        "name": display_name,
        "person_id": person_id,
        "id": person_id,
        "flat_number": flat_number,
        "visiting_flat": flat_number,
        "confidence": confidence,
        "color": color,
        "text": f"{display_type} : {display_name}",
        "box": box,
        "dataset_key": dataset_key,
        "blacklist_reason": blacklist_reason,
        "recognized": bool(recognized),
    }


# ==========================================================
# FACE DETECTION
# ==========================================================

def detect_faces(frame):
    """Convert a frame to grayscale and detect frontal faces."""

    if frame is None or getattr(frame, "size", 0) == 0:
        return None, ()

    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

    if face_detector.empty():
        return gray, ()

    faces = face_detector.detectMultiScale(
        gray,
        scaleFactor=SCALE_FACTOR,
        minNeighbors=MIN_NEIGHBORS,
        minSize=MIN_FACE_SIZE
    )

    return gray, faces


# ==========================================================
# DATABASE IDENTITY RESOLUTION
# ==========================================================

def _active_blacklist(cursor, visitor_id):
    cursor.execute("PRAGMA table_info(blacklist)")
    columns = {row[1] for row in cursor.fetchall()}

    active_condition = (
        "AND UPPER(COALESCE(status, 'ACTIVE')) = 'ACTIVE'"
        if "status" in columns
        else ""
    )

    cursor.execute(f"""
        SELECT reason
        FROM blacklist
        WHERE visitor_id = ?
        {active_condition}
        ORDER BY id DESC
        LIMIT 1
    """, (visitor_id,))

    return cursor.fetchone()


def resolve_person_details(person_type, person_id):
    """Resolve the current name, flat and blacklist state from SQLite."""

    if person_id is None:
        return None

    try:
        person_id = int(person_id)
    except (TypeError, ValueError):
        return None

    normalized_type = str(person_type or "").strip().lower()

    conn = get_connection()
    cursor = conn.cursor()

    try:
        if normalized_type == "resident":
            cursor.execute("""
                SELECT name, flat_number, status
                FROM residents
                WHERE id = ?
                  AND UPPER(COALESCE(status, '')) = 'ACTIVE'
                LIMIT 1
            """, (person_id,))

            row = cursor.fetchone()

            if not row:
                return None

            return {
                "person_id": person_id,
                "person_name": row[0],
                "person_type": "Resident",
                "flat_number": row[1],
                "status": row[2],
                "blacklist_reason": None,
            }

        if normalized_type in (
            "family member",
            "familymember",
            "family"
        ):
            cursor.execute("""
                SELECT
                    f.name,
                    r.flat_number,
                    f.status
                FROM family_members f
                JOIN residents r ON r.id = f.resident_id
                WHERE f.id = ?
                  AND UPPER(COALESCE(f.status, '')) = 'ACTIVE'
                  AND UPPER(COALESCE(r.status, '')) = 'ACTIVE'
                LIMIT 1
            """, (person_id,))

            row = cursor.fetchone()

            if not row:
                return None

            return {
                "person_id": person_id,
                "person_name": row[0],
                "person_type": "Family Member",
                "flat_number": row[1],
                "status": row[2],
                "blacklist_reason": None,
            }

        if normalized_type in ("visitor", "guest", "blacklisted"):
            cursor.execute("""
                SELECT name, visiting_flat, status
                FROM visitors
                WHERE id = ?
                LIMIT 1
            """, (person_id,))

            row = cursor.fetchone()

            if not row:
                return None

            blacklist = _active_blacklist(cursor, person_id)

            return {
                "person_id": person_id,
                "person_name": row[0],
                "person_type": (
                    "Blacklisted" if blacklist else "Visitor"
                ),
                "flat_number": row[1],
                "status": row[2],
                "blacklist_reason": blacklist[0] if blacklist else None,
            }

        if normalized_type in (
            "security staff",
            "securitystaff",
            "security",
            "guard",
        ):
            cursor.execute("""
                SELECT name, status, face_status, shift
                FROM security_staff
                WHERE id = ?
                  AND UPPER(COALESCE(status, '')) = 'ACTIVE'
                  AND UPPER(COALESCE(face_status, '')) = 'REGISTERED'
                LIMIT 1
            """, (person_id,))

            row = cursor.fetchone()

            if not row:
                return None

            return {
                "person_id": person_id,
                "person_name": row[0],
                "person_type": "Security Staff",
                "flat_number": None,
                "status": row[1],
                "face_status": row[2],
                "staff_type": "Security",
                "shift": row[3],
                "blacklist_reason": None,
            }

        if normalized_type in (
            "service staff",
            "servicestaff",
            "service_staff",
            "maintenance staff",
        ):
            cursor.execute("""
                SELECT name, status, face_status, staff_type
                FROM society_service_staff
                WHERE id = ?
                  AND UPPER(COALESCE(status, '')) = 'ACTIVE'
                  AND UPPER(COALESCE(face_status, '')) = 'REGISTERED'
                LIMIT 1
            """, (person_id,))

            row = cursor.fetchone()

            if not row:
                return None

            return {
                "person_id": person_id,
                "person_name": row[0],
                "person_type": "Service Staff",
                "flat_number": None,
                "status": row[1],
                "face_status": row[2],
                "staff_type": row[3],
                "shift": None,
                "blacklist_reason": None,
            }

        return None

    finally:
        conn.close()


# ==========================================================
# DETAILED FACE RECOGNITION
# ==========================================================

def _unknown_details(confidence=None, dataset_key=None):
    return {
        "person_type": "Unknown",
        "person_name": "Unknown",
        "person_id": None,
        "flat_number": None,
        "confidence": confidence,
        "color": UNKNOWN_COLOR,
        "dataset_key": dataset_key,
        "blacklist_reason": None,
        "recognized": False,
    }


def recognize_face_details(face):
    """Recognize one normalized face and retain identity metadata."""
    global model_error

    if face is None or getattr(face, "size", 0) == 0:
        return {
            "person_type": "Unknown",
            "person_name": "Unknown",
            "person_id": None,
            "flat_number": None,
            "confidence": None,
            "color": UNKNOWN_COLOR,
            "dataset_key": None,
            "blacklist_reason": None,
            "recognized": False,
        }

    if not load_recognition_model():
        return {
            "person_type": "Unknown",
            "person_name": "Unknown",
            "person_id": None,
            "flat_number": None,
            "confidence": None,
            "color": UNKNOWN_COLOR,
            "dataset_key": None,
            "blacklist_reason": None,
            "recognized": False,
        }

    try:
        normalized_face = cv2.resize(face, FACE_SIZE)
        label, confidence = recognizer.predict(normalized_face)
        confidence = float(confidence)
    except (cv2.error, TypeError, ValueError, OverflowError) as error:
        model_error = f"Face prediction failed: {error}"
        return _unknown_details()
    person = label_map.get(label)

    if (
        not math.isfinite(float(confidence))
        or confidence < 0
        or confidence >= RECOGNITION_THRESHOLD
        or person is None
    ):
        return {
            "person_type": "Unknown",
            "person_name": "Unknown",
            "person_id": None,
            "flat_number": None,
            "confidence": float(confidence),
            "color": UNKNOWN_COLOR,
            "dataset_key": None,
            "blacklist_reason": None,
            "recognized": False,
        }

    person_type = person.get("person_type")
    person_name = person.get("person_name")
    person_id = person.get("person_id")
    dataset_key = person.get("dataset_key")

    try:
        details = resolve_person_details(person_type, person_id)
    except (sqlite3.Error, TypeError, ValueError) as error:
        model_error = f"Identity validation failed: {error}"
        return _unknown_details(float(confidence), dataset_key)

    # Every accepted label must resolve to a current eligible database profile.
    if details is None:
        return {
            "person_type": "Unknown",
            "person_name": "Unknown",
            "person_id": None,
            "flat_number": None,
            "confidence": float(confidence),
            "color": UNKNOWN_COLOR,
            "dataset_key": dataset_key,
            "blacklist_reason": None,
            "recognized": False,
        }

    if details:
        person_type = details["person_type"]
        person_name = details["person_name"]
        flat_number = details["flat_number"]
        blacklist_reason = details["blacklist_reason"]
        person_id = details["person_id"]
    else:
        flat_number = None
        blacklist_reason = None

    if person_type == "Blacklisted":
        color = BLACKLISTED_COLOR
    elif person_type in ("Resident", "Family Member"):
        color = RESIDENT_COLOR
    elif person_type == "Visitor":
        color = VISITOR_COLOR
    elif person_type == "Security Staff":
        color = SECURITY_STAFF_COLOR
    elif person_type == "Service Staff":
        color = SERVICE_STAFF_COLOR
    else:
        return {
            "person_type": "Unknown",
            "person_name": "Unknown",
            "person_id": None,
            "flat_number": None,
            "confidence": float(confidence),
            "color": UNKNOWN_COLOR,
            "dataset_key": dataset_key,
            "blacklist_reason": None,
            "recognized": False,
        }

    return {
        "person_type": person_type,
        "person_name": person_name,
        "person_id": person_id,
        "flat_number": flat_number,
        "confidence": float(confidence),
        "color": color,
        "dataset_key": dataset_key,
        "blacklist_reason": blacklist_reason,
        "recognized": True,
    }


# ==========================================================
# SECURITY CENTER TEMPORAL IDENTITY VERIFICATION
# ==========================================================

class IdentityVerifier:
    """Confirm an identity on a spatial face track before named events.

    Predictions must agree for at least three seconds and twenty frames.
    A confirmed track never changes to another identity while the face stays
    visible. Uncertain/unknown results never inherit a previous person's name.
    This checks prediction stability; it does not calibrate LBPH accuracy.
    """

    def __init__(self, verify_seconds=3.0, minimum_frames=20, absence_seconds=1.0):
        self.verify_seconds = float(verify_seconds)
        self.minimum_frames = int(minimum_frames)
        self.absence_seconds = float(absence_seconds)
        self.tracks = {}
        self.next_track_id = 1

    def reset(self):
        self.tracks.clear()
        self.next_track_id = 1

    @staticmethod
    def _overlap(left, right):
        lx, ly, lw, lh = left
        rx, ry, rw, rh = right
        width = max(0, min(lx + lw, rx + rw) - max(lx, rx))
        height = max(0, min(ly + lh, ry + rh) - max(ly, ry))
        intersection = width * height
        union = lw * lh + rw * rh - intersection
        return intersection / union if union > 0 else 0.0

    @staticmethod
    def _key(person):
        kind = person.get("type")
        allowed = {"Resident", "Family Member", "Visitor", "Blacklisted", "Security Staff", "Service Staff"}
        if kind not in allowed or not person.get("recognized", False):
            return None
        try:
            person_id = int(person.get("person_id", person.get("id")))
            distance = float(person.get("confidence"))
        except (TypeError, ValueError, OverflowError):
            return None
        if person_id <= 0 or not math.isfinite(distance) or distance < 0 or distance >= RECOGNITION_THRESHOLD:
            return None
        # Blacklist activation changes authorization, not visitor identity.
        identity_type = "Visitor" if kind == "Blacklisted" else kind
        return identity_type, person_id

    def update(self, people, now):
        now = float(now)
        for track_id, track in list(self.tracks.items()):
            if now - track["last_seen"] >= self.absence_seconds:
                del self.tracks[track_id]

        # Match geometry before looking at predicted names. Never combine votes
        # from two faces that happen to receive the same model label.
        pairs = []
        for index, person in enumerate(people):
            box = person["box"]
            for track_id, track in self.tracks.items():
                overlap = self._overlap(box, track["box"])
                if overlap >= 0.25:
                    pairs.append((overlap, index, track_id))
        assigned = {}
        used_tracks = set()
        for overlap, index, track_id in sorted(pairs, reverse=True):
            if index not in assigned and track_id not in used_tracks:
                assigned[index] = track_id
                used_tracks.add(track_id)

        verified_people = []
        for index, person in enumerate(people):
            track_id = assigned.get(index)
            if track_id is None:
                track_id = self.next_track_id
                self.next_track_id += 1
                self.tracks[track_id] = {
                    "box": person["box"],
                    "last_seen": now,
                    "candidate": None,
                    "candidate_since": now,
                    "samples": 0,
                    "confirmed": None,
                    "unknown_since": None,
                    "event_types": set(),
                }
            track = self.tracks[track_id]
            gap = now - track["last_seen"]
            track["box"] = person["box"]
            track["last_seen"] = now
            key = self._key(person)
            result = person.copy()
            result["track_id"] = track_id
            result["event_ready"] = False
            result["verification_elapsed"] = 0.0
            result["verification_samples"] = 0

            if key is None:
                track["candidate"] = None
                track["samples"] = 0
                if track["unknown_since"] is None or gap > 0.5:
                    track["unknown_since"] = now
                elapsed = now - track["unknown_since"]
                result.update({
                    "type": "Unknown", "name": "Unknown",
                    "person_id": None, "id": None,
                    "flat_number": None, "visiting_flat": None,
                    "recognized": False, "verified": False,
                    "color": UNKNOWN_COLOR, "text": "Unknown / unverified",
                    "verification_state": "unknown",
                    "verification_elapsed": elapsed,
                })
                if elapsed >= self.verify_seconds and "Unknown" not in track["event_types"]:
                    result["event_ready"] = True
                verified_people.append(result)
                continue

            track["unknown_since"] = None
            mismatch = track["confirmed"] is not None and track["confirmed"] != key
            if key != track["candidate"] or gap > 0.5:
                track["candidate"] = key
                track["candidate_since"] = now
                track["samples"] = 1
            else:
                track["samples"] += 1
            elapsed = max(0.0, now - track["candidate_since"])
            result["verification_elapsed"] = elapsed
            result["verification_samples"] = track["samples"]
            ready = (
                not mismatch
                and elapsed >= self.verify_seconds
                and track["samples"] >= self.minimum_frames
            )
            if ready:
                track["confirmed"] = key
                result["verified"] = True
                result["verification_state"] = "verified"
                result["event_ready"] = person["type"] not in track["event_types"]
            else:
                state = "uncertain" if mismatch else "verifying"
                result.update({
                    "type": "Unknown", "name": "Unverified",
                    "person_id": None, "id": None,
                    "flat_number": None, "visiting_flat": None,
                    "recognized": False, "verified": False,
                    "verification_state": state,
                    "color": (0, 191, 255),
                    "text": "Identity uncertain" if mismatch else "Verifying identity",
                })
            verified_people.append(result)
        return verified_people

    def mark_event(self, person):
        track = self.tracks.get(person.get("track_id"))
        if track is not None:
            track["event_types"].add(person["type"])


# ==========================================================
# LEGACY FACE RECOGNITION CONTRACT
# ==========================================================

def recognize_face(face):
    """Preserve the original four-value tuple used by older callers."""

    details = recognize_face_details(face)

    return (
        details["person_type"],
        details["person_name"],
        details["confidence"],
        details["color"],
    )


# ==========================================================
# MAIN AI ENGINE
# ==========================================================

def recognize_person(frame):
    """Detect and recognize all frontal faces in one camera frame."""

    gray, faces = detect_faces(frame)

    if gray is None:
        return []

    results = []

    for x, y, width, height in faces:
        face = gray[y:y + height, x:x + width]

        if face.size == 0:
            continue

        face = cv2.resize(face, FACE_SIZE)
        details = recognize_face_details(face)

        results.append(
            make_result(
                person_type=details["person_type"],
                name=details["person_name"],
                confidence=details["confidence"],
                color=details["color"],
                box=(int(x), int(y), int(width), int(height)),
                person_id=details["person_id"],
                flat_number=details["flat_number"],
                dataset_key=details["dataset_key"],
                blacklist_reason=details["blacklist_reason"],
                recognized=details["recognized"],
            )
        )

    return results


# Attempt the initial load without allowing import-time failure.
load_recognition_model()
