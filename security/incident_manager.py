"""Unknown-person incident orchestration for Sentinel AI."""

import threading
import time

from security.alert_manager import play_alarm
from unknown.save_unknown import save_unknown_face


# ==========================================================
# INCIDENT SETTINGS
# ==========================================================

COOLDOWN = 10
DEFAULT_GATE = "Main Gate"


# ==========================================================
# INCIDENT STATE
# ==========================================================

last_incident_time = 0
last_incident_path = None
last_incident_error = None
incident_count = 0

_incident_lock = threading.RLock()
_incident_in_progress = False


# ==========================================================
# COOLDOWN HELPERS
# ==========================================================

def incident_cooldown_remaining(current_time=None):
    """Return the remaining cooldown in seconds."""

    now = time.monotonic() if current_time is None else float(current_time)

    with _incident_lock:
        elapsed = now - last_incident_time

    if elapsed < 0:
        return 0.0

    return max(0.0, float(COOLDOWN) - elapsed)


def can_create_incident(current_time=None):
    """Return True when no incident is running and cooldown has expired."""

    with _incident_lock:
        if _incident_in_progress:
            return False

    return incident_cooldown_remaining(current_time) <= 0


# ==========================================================
# PLAY ALARM SAFELY
# ==========================================================

def _play_alarm_safely():
    """Play the configured alarm without invalidating a saved incident."""

    try:
        play_alarm()
        return True

    except Exception as error:
        print("Security alarm error:", error)
        return False


# ==========================================================
# HANDLE UNKNOWN INCIDENT
# ==========================================================

def handle_unknown_incident(
    frame,
    gate=DEFAULT_GATE,
    confidence=None,
    flat_number=None,
    notes="Unknown person detected",
    notify_resident=False,
    play_sound=True
):
    """
    Save and alert for one Unknown-person incident.

    Compatibility:
        handle_unknown_incident(frame)

    True is returned only after the snapshot and unknown-log record are saved.
    Cooldown is applied after successful saving rather than before it.
    """

    global last_incident_time
    global last_incident_path
    global last_incident_error
    global incident_count
    global _incident_in_progress

    now = time.monotonic()

    with _incident_lock:
        if _incident_in_progress:
            return False

        elapsed = now - last_incident_time

        if 0 <= elapsed < COOLDOWN:
            return False

        _incident_in_progress = True

    try:
        image_path = save_unknown_face(
            frame=frame,
            gate=gate,
            confidence=confidence,
            flat_number=flat_number,
            notes=notes,
            notify_resident=notify_resident,
            create_security_event=True
        )

        if not image_path:
            last_incident_error = (
                "Unknown snapshot or database record could not be saved"
            )
            print("Unknown incident was not created:", last_incident_error)
            return False

        alarm_played = True

        if play_sound:
            alarm_played = _play_alarm_safely()

        with _incident_lock:
            last_incident_time = time.monotonic()
            last_incident_path = image_path
            last_incident_error = None
            incident_count += 1

        print("\n==============================")
        print("🚨 SECURITY ALERT")
        print("Unknown Person Detected")
        print("Incident Saved Successfully")
        print("Snapshot:", image_path)
        print("Gate:", gate or DEFAULT_GATE)
        print("Alarm Played:", alarm_played)
        print("==============================\n")

        return True

    except Exception as error:
        with _incident_lock:
            last_incident_error = str(error)

        print("Unknown incident error:", error)
        return False

    finally:
        with _incident_lock:
            _incident_in_progress = False


# ==========================================================
# INCIDENT DIAGNOSTICS
# ==========================================================

def get_incident_status():
    """Return a safe status snapshot for UI or debugging."""

    with _incident_lock:
        return {
            "in_progress": _incident_in_progress,
            "last_incident_time": last_incident_time,
            "last_incident_path": last_incident_path,
            "last_error": last_incident_error,
            "incident_count": incident_count,
            "cooldown": COOLDOWN,
            "cooldown_remaining": incident_cooldown_remaining(),
        }


def reset_incident_cooldown():
    """Allow the next Unknown detection to be processed immediately."""

    global last_incident_time

    with _incident_lock:
        last_incident_time = 0


def set_incident_cooldown(seconds):
    """Update the cooldown safely and return the normalized value."""

    global COOLDOWN

    try:
        normalized = max(0.0, float(seconds))
    except (TypeError, ValueError) as error:
        raise ValueError("Cooldown must be a number") from error

    with _incident_lock:
        COOLDOWN = normalized

    return COOLDOWN

