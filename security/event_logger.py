"""Compatibility event logger for Sentinel AI security modules."""

from database.security_event_db import add_security_event


# ==========================================================
# SETTINGS
# ==========================================================

DEFAULT_GATE = "Main Gate"


# ==========================================================
# HELPERS
# ==========================================================

def _clean_text(value, default=None):
    if value is None:
        return default

    value = str(value).strip()
    return value if value else default


def _default_event_type(person_type, status):
    """Build a readable event category for legacy callers."""

    normalized_type = _clean_text(person_type, "Unknown")
    normalized_status = _clean_text(status, "Detected")

    type_part = normalized_type.upper().replace(" ", "_")
    status_part = normalized_status.upper().replace(" ", "_")

    return f"{type_part}_{status_part}"


# ==========================================================
# LOG SECURITY EVENT
# ==========================================================

def log_event(
    person_name,
    person_type,
    confidence,
    status,
    gate,
    snapshot_path,
    person_id=None,
    flat_number=None,
    event_type=None,
    notes=None,
    notify_resident=False
):
    """
    Save one event through the unified database service.

    Compatibility:
        log_event(
            person_name,
            person_type,
            confidence,
            status,
            gate,
            snapshot_path
        )

    The original six positional arguments are unchanged. Optional identity and
    notification fields are available for upgraded callers.
    """

    normalized_name = _clean_text(person_name, "Unknown")
    normalized_type = _clean_text(person_type, "Unknown")
    normalized_status = _clean_text(status, "Detected")
    normalized_gate = _clean_text(gate, DEFAULT_GATE)
    normalized_event_type = _clean_text(
        event_type,
        _default_event_type(normalized_type, normalized_status)
    )

    try:
        event_id = add_security_event(
            name=normalized_name,
            person_type=normalized_type,
            confidence=confidence,
            status=normalized_status,
            snapshot=snapshot_path,
            person_id=person_id,
            flat_number=flat_number,
            event_type=normalized_event_type,
            gate=normalized_gate,
            notes=notes,
            notify_resident=notify_resident
        )

        print(
            f"[Security Event] ID {event_id} | "
            f"{normalized_type} | {normalized_name} | "
            f"{normalized_status}"
        )

        return event_id

    except Exception as error:
        print("Security event logging error:", error)
        raise


# ==========================================================
# SPECIAL EVENT WRAPPERS
# ==========================================================

def log_unknown_event(
    snapshot_path,
    gate=DEFAULT_GATE,
    confidence=None,
    flat_number=None,
    notes="Unknown person detected",
    notify_resident=False
):
    """Log an Unknown-person event through the same unified service."""

    return log_event(
        person_name="Unknown",
        person_type="Unknown",
        confidence=confidence,
        status="UNKNOWN PERSON",
        gate=gate,
        snapshot_path=snapshot_path,
        person_id=None,
        flat_number=flat_number,
        event_type="UNKNOWN_DETECTED",
        notes=notes,
        notify_resident=notify_resident
    )


def log_blacklisted_event(
    person_name,
    visitor_id,
    confidence=None,
    gate=DEFAULT_GATE,
    snapshot_path=None,
    flat_number=None,
    reason="Blacklisted visitor detected",
    notify_resident=False
):
    """Log a Blacklisted visitor with the visitor identity attached."""

    return log_event(
        person_name=person_name,
        person_type="Blacklisted",
        confidence=confidence,
        status="BLACKLISTED",
        gate=gate,
        snapshot_path=snapshot_path,
        person_id=visitor_id,
        flat_number=flat_number,
        event_type="BLACKLISTED_DETECTED",
        notes=reason,
        notify_resident=notify_resident
    )


def log_access_event(
    person_name,
    person_type,
    person_id,
    flat_number=None,
    confidence=None,
    gate=DEFAULT_GATE,
    snapshot_path=None,
    status="ACCESS GRANTED"
):
    """Log a successful Resident, Family Member or Visitor recognition."""

    return log_event(
        person_name=person_name,
        person_type=person_type,
        confidence=confidence,
        status=status,
        gate=gate,
        snapshot_path=snapshot_path,
        person_id=person_id,
        flat_number=flat_number,
        event_type=(
            f"{str(person_type).upper().replace(' ', '_')}_RECOGNIZED"
        ),
        notes=None,
        notify_resident=False
    )

