"""Shared security-alert helpers for Sentinel AI recognition flows."""

from datetime import datetime

from database.create_database import get_connection
from database.security_event_db import add_security_event
from database.security_event_scope import begin_event_write
from database.society_session import get_current_society
from database.blacklist_scope import blacklist_condition


# ==========================================================
# CONSTANTS
# ==========================================================

DEFAULT_GATE = "Main Gate"


# ==========================================================
# INTERNAL HELPERS
# ==========================================================

def _clean_text(value, default=None):
    if value is None:
        return default

    value = str(value).strip()
    return value if value else default


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _person_type_from_alert(alert_type):
    """Infer a security-event person type from an older alert label."""

    value = _clean_text(alert_type, "").lower()

    if "blacklist" in value:
        return "Blacklisted"

    if "unknown" in value or "unrecognized" in value:
        return "Unknown"

    if "visitor" in value or "guest" in value:
        return "Visitor"

    if "family" in value:
        return "Family Member"

    if "resident" in value:
        return "Resident"

    return "Unknown"


def _active_blacklist_reason(cursor, visitor_id):
    """Return an active blacklist reason when the schema supports status."""

    if get_current_society() is None:
        return None

    cursor.execute("PRAGMA table_info(blacklist)")
    columns = {row[1] for row in cursor.fetchall()}

    status_condition = (
        "AND UPPER(COALESCE(b.status, 'ACTIVE')) = 'ACTIVE'"
        if "status" in columns
        else ""
    )

    cursor.execute(f"""
        SELECT b.reason
        FROM blacklist b
        WHERE b.visitor_id = ?
          AND {blacklist_condition()}
        {status_condition}
        ORDER BY b.id DESC
        LIMIT 1
    """, (visitor_id, get_current_society()))

    row = cursor.fetchone()
    return row[0] if row else None


# ==========================================================
# SAVE SECURITY ALERT
# ==========================================================

def save_security_alert(
    person_name,
    alert_type,
    reason,
    gate,
    person_id=None,
    person_type=None,
    flat_number=None,
    confidence=None,
    snapshot_path=None,
    status="BLOCKED",
    notify_resident=False
):
    """
    Save an alert in both supported Sentinel security stores.

    Compatibility:
        save_security_alert(person_name, alert_type, reason, gate)

    The original first four arguments remain unchanged. The legacy
    security_alerts table is preserved, while security_events receives the
    unified record displayed by pages/security_alerts.py.
    """

    normalized_name = _clean_text(person_name, "Unknown Person")
    normalized_alert_type = _clean_text(alert_type, "Security Alert")
    normalized_reason = _clean_text(reason, "Security policy violation")
    normalized_gate = _clean_text(gate, DEFAULT_GATE)
    normalized_person_type = _clean_text(
        person_type,
        _person_type_from_alert(normalized_alert_type)
    )
    normalized_status = _clean_text(status, "BLOCKED")

    conn = get_connection()
    cursor = conn.cursor()

    alert_id = None

    try:
        # Take the write lock before checking society and identity ownership.
        # Rejection here must never leave a legacy alert or send a notification.
        society_id = begin_event_write(conn, normalized_person_type, person_id)
        cursor.execute("PRAGMA table_info(security_alerts)")
        columns = {row[1] for row in cursor.fetchall()}

        values = {
            "person_name": normalized_name,
            "alert_type": normalized_alert_type,
            "reason": normalized_reason,
            "gate": normalized_gate,
            "alert_time": _now(),
            "reference_type": "SECURITY_EVENT",
            "status": "ACTIVE",
        }

        usable_columns = [
            name for name in values
            if name in columns
        ]

        placeholders = ", ".join("?" for _ in usable_columns)

        cursor.execute(
            f"INSERT INTO security_alerts "
            f"({', '.join(usable_columns)}) "
            f"VALUES ({placeholders})",
            tuple(values[name] for name in usable_columns)
        )

        alert_id = cursor.lastrowid
        cursor.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)',
                       ('security_alerts', str(alert_id), society_id))
        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    event_id = None

    try:
        event_id = add_security_event(
            name=normalized_name,
            person_type=normalized_person_type,
            confidence=confidence,
            status=normalized_status,
            snapshot=snapshot_path,
            person_id=person_id,
            flat_number=flat_number,
            event_type=normalized_alert_type,
            gate=normalized_gate,
            notes=normalized_reason,
            notify_resident=notify_resident
        )

    except Exception as error:
        # The legacy security alert is still valuable even if the unified
        # mirror cannot be created.
        print("Unified security event error:", error)

    print("✅ Security Alert Saved")

    return {
        "alert_id": alert_id,
        "event_id": event_id,
    }


# ==========================================================
# SAVE UNKNOWN-PERSON ALERT
# ==========================================================

def save_unknown_security_alert(
    snapshot_path,
    gate=DEFAULT_GATE,
    confidence=None,
    flat_number=None,
    notes="Unrecognized face detected",
    notify_resident=False
):
    """Convenience wrapper for an Unknown face security alert."""

    return save_security_alert(
        person_name="Unknown Person",
        alert_type="Unknown Person Detected",
        reason=notes,
        gate=gate,
        person_id=None,
        person_type="Unknown",
        flat_number=flat_number,
        confidence=confidence,
        snapshot_path=snapshot_path,
        status="DETECTED",
        notify_resident=notify_resident
    )


# ==========================================================
# SAVE BLACKLISTED-VISITOR ALERT
# ==========================================================

def save_blacklisted_visitor_alert(
    visitor_id,
    visitor_name=None,
    reason=None,
    gate=DEFAULT_GATE,
    flat_number=None,
    confidence=None,
    snapshot_path=None,
    notify_resident=False
):
    """Create a complete Blacklisted visitor security alert."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        # Validate before loading a name, flat or reason. save_security_alert
        # checks again in its own transaction before writing either store.
        begin_event_write(conn, "Blacklisted", visitor_id)
        cursor.execute("""
            SELECT name, visiting_flat
            FROM visitors
            WHERE id = ?
            LIMIT 1
        """, (visitor_id,))

        visitor = cursor.fetchone()

        if visitor:
            visitor_name = _clean_text(visitor_name, visitor[0])
            flat_number = _clean_text(flat_number, visitor[1])

        if reason is None:
            reason = _active_blacklist_reason(cursor, visitor_id)

    finally:
        conn.close()

    return save_security_alert(
        person_name=_clean_text(visitor_name, "Blacklisted Visitor"),
        alert_type="Blacklisted Visitor",
        reason=_clean_text(reason, "Visitor is blacklisted"),
        gate=gate,
        person_id=visitor_id,
        person_type="Blacklisted",
        flat_number=flat_number,
        confidence=confidence,
        snapshot_path=snapshot_path,
        status="BLOCKED",
        notify_resident=notify_resident
    )

