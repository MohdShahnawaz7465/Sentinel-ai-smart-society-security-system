"""
Security-event database services for Sentinel AI.

The legacy public functions and their return formats are preserved so older
dashboard and Security Alerts pages continue to work. New detailed helpers
provide stable named columns for upgraded pages.
"""

import os
from datetime import datetime
from pathlib import Path

from database.create_database import get_connection
from database.society_session import begin_account_scope, get_current_society
from database.security_event_scope import (
    event_condition as _event_condition, begin_event_write, map_event
)


# ==========================================================
# CONSTANTS
# ==========================================================

ALERT_PERSON_TYPES = ("Unknown", "Blacklisted")
VALID_REVIEW_STATUSES = ("NEW", "REVIEWED", "RESOLVED")
DEFAULT_GATE = "Main Gate"


# ==========================================================
# INTERNAL HELPERS
# ==========================================================

def _now():
    """Return a database-friendly local timestamp."""

    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _normalize_text(value, default=None):
    """Strip text while safely accepting None and non-string values."""

    if value is None:
        return default

    value = str(value).strip()
    return value if value else default


def _normalize_review_status(review_status):
    """Validate and normalize an alert review status."""

    value = _normalize_text(review_status, "NEW").upper()

    if value not in VALID_REVIEW_STATUSES:
        raise ValueError(
            "review_status must be NEW, REVIEWED, or RESOLVED"
        )

    return value


def _normalize_limit(limit, default=50, maximum=500):
    """Create a safe SQLite LIMIT value."""

    try:
        value = int(limit)
    except (TypeError, ValueError):
        value = default

    if value < 1:
        value = default

    return min(value, maximum)


def _table_columns(cursor, table_name):
    """Return the set of columns currently available in a table."""

    cursor.execute(f"PRAGMA table_info({table_name})")
    return {row[1] for row in cursor.fetchall()}


def _event_select_columns(cursor):
    """
    Return a compatibility-safe detailed SELECT list.

    Old databases may temporarily lack one of the upgraded columns. A NULL or
    legacy-column alias keeps the detailed row format stable during migration.
    """

    columns = _table_columns(cursor, "security_events")

    def available(name, fallback="NULL"):
        return name if name in columns else f"{fallback} AS {name}"

    image_expression = (
        "COALESCE(image_path, snapshot_path) AS image_path"
        if "image_path" in columns and "snapshot_path" in columns
        else available(
            "image_path",
            "snapshot_path" if "snapshot_path" in columns else "NULL"
        )
    )

    snapshot_expression = (
        "COALESCE(snapshot_path, image_path) AS snapshot_path"
        if "snapshot_path" in columns and "image_path" in columns
        else available(
            "snapshot_path",
            "image_path" if "image_path" in columns else "NULL"
        )
    )

    return """
        id,
        person_name,
        person_type,
        {person_id},
        {flat_number},
        confidence,
        {event_type},
        status,
        {gate},
        {snapshot_expression},
        {image_expression},
        event_time,
        review_status,
        {notes}
    """.format(
        person_id=available("person_id"),
        flat_number=available("flat_number"),
        event_type=available("event_type"),
        gate=available("gate", "'Main Gate'"),
        snapshot_expression=snapshot_expression,
        image_expression=image_expression,
        notes=available("notes"),
    )


def _resolve_resident_for_event(
    cursor,
    person_type,
    person_id=None,
    flat_number=None
):
    """Resolve the resident who should receive an event notification."""

    society_id = get_current_society()
    if society_id is None:
        return None

    normalized_type = _normalize_text(person_type, "").lower()

    if person_id is not None:
        from database.security_event_scope import identity_table
        table = identity_table(person_type)
        if table is None or not cursor.execute("""SELECT 1 FROM sentinel_society_records
                WHERE table_name=? AND record_key=? AND society_id=?""",
                (table, str(person_id), society_id)).fetchone():
            return None

    if flat_number:
        cursor.execute("""
            SELECT id, name, flat_number
            FROM residents
            WHERE LOWER(TRIM(flat_number)) = LOWER(TRIM(?))
              AND LOWER(status) = 'active'
              AND EXISTS (SELECT 1 FROM sentinel_society_records owner
                  WHERE owner.table_name='residents' AND owner.record_key=CAST(residents.id AS TEXT)
                    AND owner.society_id=?)
            ORDER BY id ASC
            LIMIT 1
        """, (flat_number, society_id))

        resident = cursor.fetchone()

        if resident:
            return resident

    if person_id is None:
        return None

    if normalized_type == "resident":
        cursor.execute("""
            SELECT id, name, flat_number
            FROM residents
            WHERE id = ?
              AND LOWER(status) = 'active'
              AND EXISTS (SELECT 1 FROM sentinel_society_records owner
                  WHERE owner.table_name='residents' AND owner.record_key=CAST(residents.id AS TEXT)
                    AND owner.society_id=?)
            LIMIT 1
        """, (person_id, society_id))

        return cursor.fetchone()

    if normalized_type in ("family member", "familymember", "family"):
        cursor.execute("""
            SELECT r.id, r.name, r.flat_number
            FROM family_members f
            JOIN residents r ON r.id = f.resident_id
            WHERE f.id = ?
              AND LOWER(r.status) = 'active'
              AND EXISTS (SELECT 1 FROM sentinel_society_records owner
                  WHERE owner.table_name='residents' AND owner.record_key=CAST(r.id AS TEXT)
                    AND owner.society_id=?)
            LIMIT 1
        """, (person_id, society_id))

        return cursor.fetchone()

    if normalized_type in ("visitor", "blacklisted", "guest"):
        cursor.execute("""
            SELECT r.id, r.name, r.flat_number
            FROM visitors v
            JOIN residents r
              ON LOWER(TRIM(r.flat_number)) =
                 LOWER(TRIM(v.visiting_flat))
            WHERE v.id = ?
              AND LOWER(r.status) = 'active'
              AND EXISTS (SELECT 1 FROM sentinel_society_records owner
                  WHERE owner.table_name='residents' AND owner.record_key=CAST(r.id AS TEXT)
                    AND owner.society_id=?)
            ORDER BY r.id ASC
            LIMIT 1
        """, (person_id, society_id))

        return cursor.fetchone()

    return None


def _create_security_notification(
    resident_id,
    person_name,
    person_type,
    status,
    gate,
    event_id
):
    """Create a resident alert without making event creation fail."""

    try:
        from database.resident_notification_db import (
            create_resident_notification
        )

        display_name = _normalize_text(person_name, "Unknown person")
        display_type = _normalize_text(person_type, "Unknown")
        display_status = _normalize_text(status, "Detected")
        display_gate = _normalize_text(gate, DEFAULT_GATE)

        return create_resident_notification(
            resident_id=resident_id,
            notification_type="SECURITY_ALERT",
            title=f"Security alert: {display_type}",
            message=(
                f"{display_name} was detected at {display_gate}. "
                f"Event status: {display_status}."
            ),
            reference_type="SECURITY_EVENT",
            reference_id=event_id
        )

    except Exception as error:
        # Recognition and security-event logging must remain operational even
        # if a notification cannot be created.
        print("Resident security notification error:", error)
        return None


# ==========================================================
# ADD SECURITY EVENT
# ==========================================================

def add_security_event(
    name,
    person_type,
    confidence,
    status,
    snapshot,
    person_id=None,
    flat_number=None,
    event_type=None,
    gate=DEFAULT_GATE,
    notes=None,
    notify_resident=True
):
    """
    Add a security event and return its ID.

    The original first five arguments are unchanged. All upgraded fields are
    optional, so existing recognition calls continue to work.
    """

    conn = get_connection()
    cursor = conn.cursor()

    try:
        person_name = _normalize_text(name, "Unknown")
        normalized_type = _normalize_text(person_type, "Unknown")
        normalized_status = _normalize_text(status, "Detected")
        normalized_gate = _normalize_text(gate, DEFAULT_GATE)
        normalized_event_type = _normalize_text(
            event_type,
            f"{normalized_type.upper()}_DETECTED"
        )
        event_time = _now()
        society_id = begin_event_write(conn, normalized_type, person_id)

        columns = _table_columns(cursor, "security_events")

        insert_values = {
            "person_name": person_name,
            "person_type": normalized_type,
            "person_id": person_id,
            "flat_number": flat_number,
            "confidence": confidence,
            "event_type": normalized_event_type,
            "status": normalized_status,
            "gate": normalized_gate,
            "snapshot_path": snapshot,
            "image_path": snapshot,
            "event_time": event_time,
            "review_status": "NEW",
            "notes": notes,
        }

        usable_columns = [
            column for column in insert_values
            if column in columns
        ]

        placeholders = ", ".join("?" for _ in usable_columns)
        column_sql = ", ".join(usable_columns)

        cursor.execute(
            f"INSERT INTO security_events "
            f"({column_sql}) VALUES ({placeholders})",
            tuple(insert_values[column] for column in usable_columns)
        )

        event_id = cursor.lastrowid
        map_event(conn, society_id, event_id)

        resident = None

        if notify_resident:
            resident = _resolve_resident_for_event(
                cursor,
                normalized_type,
                person_id,
                flat_number
            )

        conn.commit()

        if resident:
            _create_security_notification(
                resident_id=resident[0],
                person_name=person_name,
                person_type=normalized_type,
                status=normalized_status,
                gate=normalized_gate,
                event_id=event_id
            )

        return event_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# GET ALL SECURITY EVENTS — LEGACY
# ==========================================================

def get_all_security_events():
    """Return all raw security-event rows for older project pages."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT *
            FROM security_events
            WHERE {_event_condition(cursor)}
            ORDER BY event_time DESC, id DESC
        """)

        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# GET DETAILED SECURITY EVENTS — NEW STABLE FORMAT
# ==========================================================

def get_security_events_detailed(
    limit=100,
    review_status=None,
    person_type=None,
    keyword=None
):
    """
    Return stable detailed rows.

    Row order:
        0 id, 1 person_name, 2 person_type, 3 person_id,
        4 flat_number, 5 confidence, 6 event_type, 7 status,
        8 gate, 9 snapshot_path, 10 image_path, 11 event_time,
        12 review_status, 13 notes.
    """

    conn = get_connection()
    cursor = conn.cursor()

    try:
        select_columns = _event_select_columns(cursor)
        conditions = [_event_condition(cursor)]
        parameters = []

        if review_status:
            conditions.append("UPPER(review_status) = ?")
            parameters.append(_normalize_review_status(review_status))

        if person_type:
            conditions.append("LOWER(person_type) = LOWER(?)")
            parameters.append(person_type)

        if keyword:
            search_value = f"%{keyword.strip()}%"
            conditions.append("""
                (
                    person_name LIKE ?
                    OR person_type LIKE ?
                    OR status LIKE ?
                    OR event_type LIKE ?
                    OR gate LIKE ?
                    OR notes LIKE ?
                    OR flat_number LIKE ?
                )
            """)
            parameters.extend([search_value] * 7)

        where_sql = (
            "WHERE " + " AND ".join(conditions)
            if conditions
            else ""
        )

        parameters.append(_normalize_limit(limit))

        cursor.execute(f"""
            SELECT {select_columns}
            FROM security_events
            {where_sql}
            ORDER BY event_time DESC, id DESC
            LIMIT ?
        """, tuple(parameters))

        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# GET ONE SECURITY EVENT
# ==========================================================

def get_security_event_by_id(event_id, detailed=True):
    """Return one security event, or None when it does not exist."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        select_columns = (
            _event_select_columns(cursor)
            if detailed
            else "*"
        )

        cursor.execute(f"""
            SELECT {select_columns}
            FROM security_events
            WHERE (id = ?) AND ({_event_condition(cursor)})
            LIMIT 1
        """, (event_id,))

        return cursor.fetchone()

    finally:
        conn.close()


def security_event_snapshot_is_scoped(event_id, snapshot_path):
    """Return True only when the snapshot path is exclusively owned by this society."""
    raw_path = str(snapshot_path or "").strip()
    society_id = get_current_society()
    if not raw_path or type(society_id) is not int or society_id < 1:
        return False

    def normalized_path(value):
        value = str(value or "").strip()
        if not value:
            return None
        candidate = Path(value).expanduser()
        if not candidate.is_absolute():
            candidate = Path(__file__).resolve().parents[1] / candidate
        try:
            return os.path.normcase(str(candidate.resolve(strict=False)))
        except (OSError, RuntimeError, ValueError):
            return os.path.normcase(os.path.abspath(os.path.normpath(str(candidate))))

    target = normalized_path(raw_path)
    conn = get_connection()
    cursor = conn.cursor()
    try:
        columns = _table_columns(cursor, "security_events")
        if "snapshot_path" in columns and "image_path" in columns:
            path_sql = "COALESCE(snapshot_path, image_path)"
        elif "snapshot_path" in columns:
            path_sql = "snapshot_path"
        elif "image_path" in columns:
            path_sql = "image_path"
        else:
            return False

        selected = cursor.execute(
            f"SELECT {path_sql} FROM security_events WHERE id=? AND ({_event_condition(cursor)}) LIMIT 1",
            (event_id,),
        ).fetchone()
        if selected is None or normalized_path(selected[0]) != target:
            return False

        rows = cursor.execute(
            f"SELECT id, {path_sql} FROM security_events WHERE {path_sql} IS NOT NULL"
        ).fetchall()
        matching_ids = [row_id for row_id, value in rows if normalized_path(value) == target]
        if not matching_ids:
            return False

        for row_id in matching_ids:
            owner = cursor.execute(
                "SELECT society_id FROM sentinel_society_records "
                "WHERE table_name='security_events' AND record_key=?",
                (str(row_id),),
            ).fetchone()
            if owner is None or owner[0] != society_id:
                return False
        return True
    except Exception:
        return False
    finally:
        conn.close()


# ==========================================================
# SEARCH SECURITY EVENTS — LEGACY FORMAT
# ==========================================================

def search_security_events(keyword):
    """Search raw security-event rows for existing project callers."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        search_value = f"%{str(keyword or '').strip()}%"

        cursor.execute(f"""
            SELECT *
            FROM security_events
            WHERE (person_name LIKE ?
               OR person_type LIKE ?
               OR status LIKE ?
               OR event_type LIKE ?
               OR gate LIKE ?
               OR notes LIKE ?
               OR flat_number LIKE ?) AND ({_event_condition(cursor)})
            ORDER BY event_time DESC, id DESC
        """, (search_value,) * 7)

        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# TOTAL SECURITY EVENTS
# ==========================================================

def total_events():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"SELECT COUNT(*) FROM security_events WHERE {_event_condition(cursor)}")
        return cursor.fetchone()[0]

    finally:
        conn.close()


# ==========================================================
# PERSON-TYPE TOTALS
# ==========================================================

def _total_by_person_type(person_type):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT COUNT(*)
            FROM security_events
            WHERE (LOWER(person_type) = LOWER(?)) AND ({_event_condition(cursor)})
            """, (person_type,))

        return cursor.fetchone()[0]

    finally:
        conn.close()


def total_residents_detected():
    return _total_by_person_type("Resident")


def total_family_members_detected():
    return _total_by_person_type("Family Member")


def total_visitors_detected():
    return _total_by_person_type("Visitor")


def total_unknown_detected():
    return _total_by_person_type("Unknown")


def total_blacklisted_detected():
    return _total_by_person_type("Blacklisted")


# ==========================================================
# TOTAL ACTIVE SECURITY ALERTS
# ==========================================================

def total_security_alerts():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT COUNT(*)
            FROM security_events
            WHERE (LOWER(person_type) IN ('unknown', 'blacklisted')
              AND UPPER(COALESCE(review_status, 'NEW')) != 'RESOLVED') AND ({_event_condition(cursor)})
            """)

        return cursor.fetchone()[0]

    finally:
        conn.close()


# ==========================================================
# RECENT SECURITY ALERTS — PRESERVED 8-COLUMN FORMAT
# ==========================================================

def get_recent_security_alerts(limit=10):
    """
    Return the original eight columns expected by security_alerts.py.

    Do not change this result order; upgraded pages should use
    get_recent_security_alerts_detailed().
    """

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT
                id,
                person_name,
                person_type,
                confidence,
                status,
                COALESCE(snapshot_path, image_path),
                event_time,
                COALESCE(review_status, 'NEW')
            FROM security_events
            WHERE (LOWER(person_type) IN ('unknown', 'blacklisted')) AND ({_event_condition(cursor)})
            ORDER BY event_time DESC, id DESC
            LIMIT ?
        """, (_normalize_limit(limit),))

        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# RECENT SECURITY ALERTS — DETAILED FORMAT
# ==========================================================

def get_recent_security_alerts_detailed(
    limit=50,
    review_status=None,
    keyword=None
):
    """Return detailed Unknown and Blacklisted security alerts."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        select_columns = _event_select_columns(cursor)
        conditions = [
            "LOWER(person_type) IN ('unknown', 'blacklisted')",
            _event_condition(cursor),
        ]
        parameters = []

        if review_status and str(review_status).upper() != "ALL":
            conditions.append("UPPER(review_status) = ?")
            parameters.append(_normalize_review_status(review_status))

        if keyword:
            search_value = f"%{keyword.strip()}%"
            conditions.append("""
                (
                    person_name LIKE ?
                    OR person_type LIKE ?
                    OR status LIKE ?
                    OR event_type LIKE ?
                    OR gate LIKE ?
                    OR notes LIKE ?
                    OR flat_number LIKE ?
                )
            """)
            parameters.extend([search_value] * 7)

        parameters.append(_normalize_limit(limit))

        cursor.execute(f"""
            SELECT {select_columns}
            FROM security_events
            WHERE {' AND '.join(conditions)}
            ORDER BY event_time DESC, id DESC
            LIMIT ?
        """, tuple(parameters))

        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# ALERT STATUS SUMMARY
# ==========================================================

def get_alert_status_counts():
    """Return counts for ALL, NEW, REVIEWED, and RESOLVED alerts."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT
                COUNT(*) AS total_count,
                SUM(
                    CASE WHEN UPPER(COALESCE(review_status, 'NEW')) = 'NEW'
                         THEN 1 ELSE 0 END
                ) AS new_count,
                SUM(
                    CASE WHEN UPPER(review_status) = 'REVIEWED'
                         THEN 1 ELSE 0 END
                ) AS reviewed_count,
                SUM(
                    CASE WHEN UPPER(review_status) = 'RESOLVED'
                         THEN 1 ELSE 0 END
                ) AS resolved_count
            FROM security_events
            WHERE (LOWER(person_type) IN ('unknown', 'blacklisted')) AND ({_event_condition(cursor)})
            """)

        row = cursor.fetchone() or (0, 0, 0, 0)

        return {
            "ALL": row[0] or 0,
            "NEW": row[1] or 0,
            "REVIEWED": row[2] or 0,
            "RESOLVED": row[3] or 0,
        }

    finally:
        conn.close()


# ==========================================================
# UPDATE ALERT STATUS
# ==========================================================

def update_alert_status(event_id, review_status):
    """Update one alert and return True only when a row was changed."""

    normalized_status = _normalize_review_status(review_status)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        if begin_account_scope(conn) is None:
            return False
        cursor.execute(f"""
            UPDATE security_events
            SET review_status = ?
            WHERE (id = ?
              AND LOWER(person_type) IN ('unknown', 'blacklisted')) AND ({_event_condition(cursor)})
            """, (normalized_status, event_id))

        changed = cursor.rowcount > 0
        conn.commit()
        return changed

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# UPDATE EVENT NOTES
# ==========================================================

def update_security_event_notes(event_id, notes):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        if begin_account_scope(conn) is None:
            return False
        cursor.execute(f"""
            UPDATE security_events
            SET notes = ?
            WHERE (id = ?) AND ({_event_condition(cursor)})
            """, (_normalize_text(notes), event_id))

        changed = cursor.rowcount > 0
        conn.commit()
        return changed

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# DELETE SECURITY EVENT
# ==========================================================

def delete_security_event(event_id):
    """Delete one event and return True when it existed."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        if begin_account_scope(conn) is None:
            return False
        cursor.execute(
            f"DELETE FROM security_events WHERE (id = ?) AND ({_event_condition(cursor)}) ",
            (event_id,)
        )

        deleted = cursor.rowcount > 0
        if deleted:
            cursor.execute("DELETE FROM sentinel_society_records WHERE table_name='security_events' AND record_key=? AND society_id=?",
                           (str(event_id), get_current_society()))
        conn.commit()
        return deleted

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# GET NEW ALERT COUNT
# ==========================================================

def get_new_alert_count():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT COUNT(*)
            FROM security_events
            WHERE (LOWER(person_type) IN ('unknown', 'blacklisted')
              AND UPPER(COALESCE(review_status, 'NEW')) = 'NEW') AND ({_event_condition(cursor)})
            """)

        return cursor.fetchone()[0]

    finally:
        conn.close()

