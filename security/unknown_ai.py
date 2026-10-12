"""Unknown-person AI compatibility handler for Sentinel AI."""

from security.incident_manager import (
    get_incident_status,
    handle_unknown_incident,
)


# ==========================================================
# RESULT CONSTANTS
# ==========================================================

UNKNOWN_RESULT = "UNKNOWN"
DEFAULT_GATE = "Main Gate"


# ==========================================================
# LAST RECOGNITION STATE
# ==========================================================

last_unknown_processed = False
last_unknown_context = None


# ==========================================================
# RECOGNIZE UNKNOWN PERSON
# ==========================================================

def recognize(
    frame,
    gate=DEFAULT_GATE,
    confidence=None,
    flat_number=None,
    notes="Unknown person detected by Unknown AI",
    notify_resident=False,
    play_sound=True
):
    """
    Process one Unknown detection and return ``"UNKNOWN"``.

    Compatibility:
        recognize(frame)

    The original return value is preserved even when cooldown prevents a
    duplicate incident. Call get_last_unknown_result() when the caller needs
    to know whether a new record was actually created.
    """

    global last_unknown_processed
    global last_unknown_context

    print("Unknown Person")

    processed = handle_unknown_incident(
        frame=frame,
        gate=gate,
        confidence=confidence,
        flat_number=flat_number,
        notes=notes,
        notify_resident=notify_resident,
        play_sound=play_sound
    )

    last_unknown_processed = bool(processed)
    last_unknown_context = {
        "result": UNKNOWN_RESULT,
        "processed": last_unknown_processed,
        "gate": gate or DEFAULT_GATE,
        "confidence": confidence,
        "flat_number": flat_number,
        "incident": get_incident_status(),
    }

    if processed:
        print("Unknown incident saved successfully")
    else:
        print("Unknown incident skipped by cooldown or save validation")

    return UNKNOWN_RESULT


# ==========================================================
# DETAILED RECOGNITION
# ==========================================================

def recognize_detailed(
    frame,
    gate=DEFAULT_GATE,
    confidence=None,
    flat_number=None,
    notes="Unknown person detected by Unknown AI",
    notify_resident=False,
    play_sound=True
):
    """Process an Unknown detection and return detailed result information."""

    result = recognize(
        frame=frame,
        gate=gate,
        confidence=confidence,
        flat_number=flat_number,
        notes=notes,
        notify_resident=notify_resident,
        play_sound=play_sound
    )

    return {
        "result": result,
        "processed": last_unknown_processed,
        "context": dict(last_unknown_context or {}),
    }


# ==========================================================
# STATUS HELPERS
# ==========================================================

def get_last_unknown_result():
    """Return a safe copy of the most recent Unknown AI result."""

    if last_unknown_context is None:
        return {
            "result": None,
            "processed": False,
            "context": None,
        }

    return {
        "result": last_unknown_context.get("result"),
        "processed": last_unknown_context.get("processed", False),
        "context": dict(last_unknown_context),
    }


def unknown_incident_created():
    """Return whether the last recognize() call created a new incident."""

    return bool(last_unknown_processed)

