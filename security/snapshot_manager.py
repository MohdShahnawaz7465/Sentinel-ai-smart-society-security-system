"""Safe security-camera snapshot storage for Sentinel AI."""

import os
import re
from datetime import datetime

import cv2


# ==========================================================
# PATHS AND SETTINGS
# ==========================================================

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

SNAPSHOT_ROOT = os.path.join(PROJECT_ROOT, "snapshots")
DEFAULT_PERSON_TYPE = "Unknown"
DEFAULT_PERSON_NAME = "Unknown"
DEFAULT_IMAGE_EXTENSION = ".jpg"
DEFAULT_JPEG_QUALITY = 95


# ==========================================================
# PATH HELPERS
# ==========================================================

def _safe_component(value, default):
    """Convert user/database text into one safe path component."""

    text = str(value or "").strip()
    text = re.sub(r"[^A-Za-z0-9_-]+", "_", text)
    text = text.strip("_-")

    return text or default


def _safe_person_type(person_type):
    """Normalize common person-type folder names."""

    value = str(person_type or "").strip().lower()

    mapping = {
        "resident": "Residents",
        "residents": "Residents",
        "family": "FamilyMembers",
        "family member": "FamilyMembers",
        "family members": "FamilyMembers",
        "familymember": "FamilyMembers",
        "familymembers": "FamilyMembers",
        "visitor": "Visitors",
        "visitors": "Visitors",
        "guest": "Visitors",
        "blacklisted": "Blacklisted",
        "blacklisted visitor": "Blacklisted",
        "unknown": "Unknown",
        "unknown person": "Unknown",
    }

    if value in mapping:
        return mapping[value]

    return _safe_component(person_type, DEFAULT_PERSON_TYPE)


def snapshot_folder(person_type):
    """Return the absolute snapshot directory for a person type."""

    folder = os.path.abspath(
        os.path.join(
            SNAPSHOT_ROOT,
            _safe_person_type(person_type)
        )
    )

    snapshot_root = os.path.abspath(SNAPSHOT_ROOT)

    if os.path.commonpath((folder, snapshot_root)) != snapshot_root:
        raise ValueError("Invalid snapshot destination")

    return folder


def _unique_path(folder, filename):
    """Return a path that cannot overwrite an existing snapshot."""

    candidate = os.path.join(folder, filename)

    if not os.path.exists(candidate):
        return candidate

    base_name, extension = os.path.splitext(filename)
    counter = 1

    while True:
        candidate = os.path.join(
            folder,
            f"{base_name}_{counter}{extension}"
        )

        if not os.path.exists(candidate):
            return candidate

        counter += 1


# ==========================================================
# FRAME VALIDATION
# ==========================================================

def valid_frame(frame):
    """Return True when an OpenCV frame contains image pixels."""

    return bool(
        frame is not None
        and hasattr(frame, "size")
        and frame.size > 0
        and hasattr(frame, "shape")
        and len(frame.shape) in (2, 3)
    )


# ==========================================================
# SAVE SNAPSHOT
# ==========================================================

def save_snapshot(
    frame,
    person_name,
    person_type,
    jpeg_quality=DEFAULT_JPEG_QUALITY
):
    """
    Save one full-frame security snapshot and return its absolute path.

    Compatibility:
        save_snapshot(frame, person_name, person_type)

    None is returned when the frame is invalid or OpenCV cannot write the
    image. This prevents nonexistent paths from entering the database.
    """

    if not valid_frame(frame):
        print("[Snapshot Error] Invalid or empty camera frame")
        return None

    try:
        quality = int(jpeg_quality)
    except (TypeError, ValueError):
        quality = DEFAULT_JPEG_QUALITY

    quality = max(1, min(quality, 100))

    folder = snapshot_folder(person_type)

    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as error:
        print("[Snapshot Error] Unable to create folder:", error)
        return None

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    safe_name = _safe_component(person_name, DEFAULT_PERSON_NAME)
    filename = f"{safe_name}_{timestamp}{DEFAULT_IMAGE_EXTENSION}"
    filepath = _unique_path(folder, filename)

    try:
        saved = cv2.imwrite(
            filepath,
            frame,
            [cv2.IMWRITE_JPEG_QUALITY, quality]
        )
    except Exception as error:
        print("[Snapshot Error] OpenCV write failed:", error)
        return None

    if not saved or not os.path.isfile(filepath):
        print("[Snapshot Error] Image was not written:", filepath)
        return None

    normalized_path = os.path.normpath(filepath)
    print(f"[Snapshot Saved] {normalized_path}")

    return normalized_path


# ==========================================================
# SNAPSHOT INFORMATION
# ==========================================================

def snapshot_exists(snapshot_path):
    """Check whether a stored snapshot path still exists."""

    return bool(
        snapshot_path
        and os.path.isfile(os.path.abspath(snapshot_path))
    )


def snapshot_size(snapshot_path):
    """Return a snapshot size in bytes, or zero when missing."""

    if not snapshot_exists(snapshot_path):
        return 0

    try:
        return os.path.getsize(os.path.abspath(snapshot_path))
    except OSError:
        return 0


def get_snapshot_dimensions(snapshot_path):
    """Return (width, height), or None when the image is unreadable."""

    if not snapshot_exists(snapshot_path):
        return None

    image = cv2.imread(os.path.abspath(snapshot_path))

    if image is None or image.size == 0:
        return None

    height, width = image.shape[:2]
    return width, height


# ==========================================================
# DELETE ONE SNAPSHOT
# ==========================================================

def delete_snapshot(snapshot_path):
    """Delete one explicit snapshot only when it is inside SNAPSHOT_ROOT."""

    if not snapshot_path:
        return False

    target = os.path.abspath(snapshot_path)
    root = os.path.abspath(SNAPSHOT_ROOT)

    try:
        if os.path.commonpath((target, root)) != root:
            raise ValueError("Refusing to delete an external image")
    except ValueError as error:
        raise ValueError("Invalid snapshot path") from error

    if not os.path.isfile(target):
        return False

    os.remove(target)
    return True

