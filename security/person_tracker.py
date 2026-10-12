"""In-memory duplicate-event tracker for Sentinel AI camera recognition."""

import threading
import time


# ==========================================================
# TRACKER SETTINGS
# ==========================================================

TRACK_TIMEOUT = 10
DEFAULT_COOLDOWN_SECONDS = 30.0
UNKNOWN_COOLDOWN_SECONDS = 30.0
BLACKLISTED_COOLDOWN_SECONDS = 15.0
TRACKER_RETENTION_SECONDS = float(TRACK_TIMEOUT)


# ==========================================================
# TRACKER STATE
# ==========================================================

_tracked_people = {}
_tracker_lock = threading.RLock()
_last_cleanup_time = 0.0

# Public compatibility alias retained from the original file. Code should not
# mutate this dictionary directly, but older diagnostics can still inspect it.
tracked_people = _tracked_people


# ==========================================================
# NORMALIZATION HELPERS
# ==========================================================

def _clean_text(value, default=""):
    if value is None:
        return default

    value = str(value).strip()
    return value if value else default


def _normalize_person_type(person_type):
    value = _clean_text(person_type, "Unknown").lower()

    mapping = {
        "resident": "Resident",
        "family": "Family Member",
        "familymember": "Family Member",
        "family member": "Family Member",
        "visitor": "Visitor",
        "guest": "Visitor",
        "blacklisted": "Blacklisted",
        "blacklisted visitor": "Blacklisted",
        "unknown": "Unknown",
        "unknown person": "Unknown",
    }

    return mapping.get(value, _clean_text(person_type, "Unknown"))


def _tracker_key(person_name, person_type, person_id=None):
    """Create a stable identity key while preserving old name-based calls."""

    normalized_type = _normalize_person_type(person_type)

    if person_id is not None and str(person_id).strip() != "":
        try:
            normalized_id = int(person_id)
        except (TypeError, ValueError):
            normalized_id = _clean_text(person_id)

        return normalized_type.lower(), f"id:{normalized_id}"

    normalized_name = _clean_text(person_name, "Unknown").lower()
    return normalized_type.lower(), f"name:{normalized_name}"


def _cooldown_for(person_type, cooldown_seconds=None):
    if cooldown_seconds is not None:
        try:
            cooldown = float(cooldown_seconds)
        except (TypeError, ValueError):
            cooldown = DEFAULT_COOLDOWN_SECONDS

        return max(0.0, cooldown)

    normalized_type = _normalize_person_type(person_type)

    if normalized_type == "Unknown":
        return UNKNOWN_COOLDOWN_SECONDS

    if normalized_type == "Blacklisted":
        return BLACKLISTED_COOLDOWN_SECONDS

    return DEFAULT_COOLDOWN_SECONDS


# ==========================================================
# SHOULD PROCESS
# ==========================================================

def should_process(
    person_name,
    person_type,
    person_id=None,
    cooldown_seconds=None,
    current_time=None
):
    """
    Return True only when a recognition event should be processed.

    Compatibility:
        should_process(person_name, person_type)

    When True is returned, the event timestamp is recorded immediately. This
    makes the check atomic even if multiple camera callbacks arrive together.
    """

    now = time.monotonic() if current_time is None else float(current_time)
    key = _tracker_key(person_name, person_type, person_id)
    cooldown = _cooldown_for(person_type, cooldown_seconds)

    with _tracker_lock:
        previous = _tracked_people.get(key)

        if previous is not None:
            elapsed = now - previous["last_processed"]

            # A negative elapsed value means a caller supplied a different
            # clock source, so it is safer to allow and replace the timestamp.
            if 0 <= elapsed < cooldown:
                previous["last_seen"] = now
                previous["seen_count"] += 1
                return False

        _tracked_people[key] = {
            "person_name": _clean_text(person_name, "Unknown"),
            "person_type": _normalize_person_type(person_type),
            "person_id": person_id,
            "last_processed": now,
            "last_seen": now,
            "seen_count": (
                previous["seen_count"] + 1
                if previous is not None
                else 1
            ),
            "cooldown": cooldown,
        }

        return True


# ==========================================================
# UPDATE TRACKER
# ==========================================================

def update_tracker(
    current_time=None,
    retention_seconds=TRACKER_RETENTION_SECONDS
):
    """
    Remove expired tracker records and return the number removed.

    Security Center calls this once per camera frame. Cleanup is internally
    throttled to avoid repeatedly scanning the dictionary every 20 ms.
    """

    global _last_cleanup_time

    now = time.monotonic() if current_time is None else float(current_time)

    try:
        retention = max(1.0, float(retention_seconds))
    except (TypeError, ValueError):
        retention = TRACKER_RETENTION_SECONDS

    # Run cleanup no more than once every five seconds.
    if 0 <= now - _last_cleanup_time < 5.0:
        return 0

    with _tracker_lock:
        expired_keys = [
            key
            for key, record in _tracked_people.items()
            if now - record["last_seen"] >= retention
            or now - record["last_seen"] < 0
        ]

        for key in expired_keys:
            _tracked_people.pop(key, None)

        _last_cleanup_time = now
        return len(expired_keys)


# ==========================================================
# MANUAL TRACKER OPERATIONS
# ==========================================================

def mark_seen(
    person_name,
    person_type,
    person_id=None,
    current_time=None
):
    """Update last_seen without creating a new processable event."""

    now = time.monotonic() if current_time is None else float(current_time)
    key = _tracker_key(person_name, person_type, person_id)

    with _tracker_lock:
        record = _tracked_people.get(key)

        if record is None:
            return False

        record["last_seen"] = now
        record["seen_count"] += 1
        return True


def reset_person(person_name, person_type, person_id=None):
    """Remove one person so their next detection is processed immediately."""

    key = _tracker_key(person_name, person_type, person_id)

    with _tracker_lock:
        return _tracked_people.pop(key, None) is not None


def clear_tracker():
    """Clear every tracked identity and return the previous record count."""

    global _last_cleanup_time

    with _tracker_lock:
        count = len(_tracked_people)
        _tracked_people.clear()
        _last_cleanup_time = 0.0
        return count


def get_tracker_snapshot():
    """Return a safe copy for diagnostics without exposing mutable state."""

    with _tracker_lock:
        return {
            key: dict(record)
            for key, record in _tracked_people.items()
        }


def tracked_person_count():
    """Return the number of identities currently held in memory."""

    with _tracker_lock:
        return len(_tracked_people)
