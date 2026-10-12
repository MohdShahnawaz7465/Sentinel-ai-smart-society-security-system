"""Society entry and exit history for Security and Service Staff.

Project destination:
    database/society_staff_entry_db.py

This module records physical society attendance. Flat-by-flat assignments are
kept separately in service_work_orders and service_work_history.
"""

from database.create_database import get_connection
from database.staff_scope import (
    staff_condition, begin_staff_write, map_staff_record, require_related_owner,
)
from database.society_session import get_current_society


SECURITY = "SECURITY"
SERVICE_STAFF = "SERVICE_STAFF"
INSIDE = "INSIDE"
EXITED = "EXITED"
DEFAULT_GATE = "Main Gate"


VISIT_COLUMNS = """
    id,
    staff_group,
    staff_id,
    staff_name,
    entry_time,
    exit_time,
    entry_gate,
    exit_gate,
    entry_confidence,
    exit_confidence,
    entry_snapshot_path,
    exit_snapshot_path,
    status,
    notes,
    created_time
"""


def _clean_text(value):
    if value is None:
        return None
    value = str(value).strip()
    return value or None


def normalise_staff_group(staff_group):
    """Convert face-label and portal names to one stored staff group."""

    value = str(staff_group or "").strip().upper().replace("-", " ")
    value = " ".join(value.replace("_", " ").split())

    if value in {
        "SECURITY",
        "SECURITY STAFF",
        "SECURITYSTAFF",
        "GUARD",
        "GATE STAFF",
    }:
        return SECURITY

    if value in {
        "SERVICE",
        "SERVICE STAFF",
        "SERVICESTAFF",
        "MAINTENANCE",
        "MAINTENANCE STAFF",
        "SOCIETY SERVICE STAFF",
    }:
        return SERVICE_STAFF

    raise ValueError("Staff group must be Security Staff or Service Staff.")


def _normalise_staff_id(staff_id):
    try:
        staff_id = int(staff_id)
    except (TypeError, ValueError) as error:
        raise ValueError("A valid staff ID is required.") from error

    if staff_id <= 0:
        raise ValueError("A valid staff ID is required.")

    return staff_id


def _normalise_confidence(confidence):
    if confidence in (None, ""):
        return None

    try:
        return float(confidence)
    except (TypeError, ValueError) as error:
        raise ValueError("Recognition confidence must be numeric.") from error


def _row_to_dict(row):
    if row is None:
        return None

    return {
        "id": row[0],
        "staff_group": row[1],
        "staff_id": row[2],
        "staff_name": row[3],
        "entry_time": row[4],
        "exit_time": row[5],
        "entry_gate": row[6],
        "exit_gate": row[7],
        "entry_confidence": row[8],
        "exit_confidence": row[9],
        "entry_snapshot_path": row[10],
        "exit_snapshot_path": row[11],
        "status": row[12],
        "notes": row[13],
        "created_time": row[14],
    }


def _get_staff_profile(cursor, staff_group, staff_id):
    """Return only an active, face-registered staff profile."""

    if staff_group == SECURITY:
        cursor.execute(f"""
            SELECT id, name, status, face_status, 'Security'
            FROM security_staff
            WHERE {staff_condition('security_staff')} AND id = ?
            LIMIT 1
        """, (staff_id,))
    else:
        cursor.execute(f"""
            SELECT id, name, status, face_status, staff_type
            FROM society_service_staff
            WHERE {staff_condition('society_service_staff')} AND id = ?
            LIMIT 1
        """, (staff_id,))

    row = cursor.fetchone()

    if row is None:
        return None

    return {
        "id": row[0],
        "name": row[1],
        "status": str(row[2] or "").strip().upper(),
        "face_status": str(row[3] or "").strip().upper(),
        "staff_type": row[4],
        "staff_group": staff_group,
    }


def get_staff_profile_for_entry(staff_group, staff_id):
    """Return current profile and its entry eligibility."""

    staff_group = normalise_staff_group(staff_group)
    staff_id = _normalise_staff_id(staff_id)
    conn = get_connection()
    cursor = conn.cursor()

    try:
        profile = _get_staff_profile(cursor, staff_group, staff_id)

        if profile is None:
            return {
                "eligible": False,
                "reason": "NOT_FOUND",
                "profile": None,
            }

        if profile["status"] != "ACTIVE":
            return {
                "eligible": False,
                "reason": "INACTIVE",
                "profile": profile,
            }

        if profile["face_status"] != "REGISTERED":
            return {
                "eligible": False,
                "reason": "FACE_NOT_REGISTERED",
                "profile": profile,
            }

        return {
            "eligible": True,
            "reason": "ELIGIBLE",
            "profile": profile,
        }

    finally:
        conn.close()


def _get_active_visit(cursor, staff_group, staff_id):
    cursor.execute(f"""
        SELECT {VISIT_COLUMNS}
        FROM service_staff_visit_sessions
        WHERE {staff_condition('service_staff_visit_sessions')} AND staff_group = ?
          AND staff_id = ?
          AND UPPER(COALESCE(status, 'INSIDE')) = 'INSIDE'
          AND exit_time IS NULL
        ORDER BY id DESC
        LIMIT 1
    """, (staff_group, staff_id))

    return _row_to_dict(cursor.fetchone())


def _get_open_flat_work(cursor, active_visit):
    """Return flat work that must be closed before society exit."""
    if active_visit is None:
        return None

    cursor.execute(
        """
        SELECT
            id,
            flat_number,
            work_type,
            status,
            flat_entry_time,
            flat_exit_time
        FROM service_work_orders
        WHERE society_visit_id = ?
          AND flat_entry_time IS NOT NULL
          AND flat_exit_time IS NULL
          AND UPPER(COALESCE(status, '')) NOT IN ('CANCELLED')
        ORDER BY flat_entry_time DESC, id DESC
        LIMIT 1
        """,
        (active_visit["id"],),
    )

    row = cursor.fetchone()
    if row is None:
        return None

    require_related_owner(cursor.connection, get_current_society(), 'service_work_orders', row[0])
    return {
        "work_order_id": row[0],
        "flat_number": row[1],
        "work_type": row[2],
        "status": row[3],
        "flat_entry_time": row[4],
        "flat_exit_time": row[5],
    }


def get_active_staff_visit(staff_group, staff_id):
    """Return the worker's current open society visit, if present."""

    staff_group = normalise_staff_group(staff_group)
    staff_id = _normalise_staff_id(staff_id)
    conn = get_connection()
    cursor = conn.cursor()

    try:
        return _get_active_visit(cursor, staff_group, staff_id)
    finally:
        conn.close()


def record_staff_entry(
    staff_group,
    staff_id,
    gate=DEFAULT_GATE,
    confidence=None,
    snapshot_path=None,
    notes=None,
):
    """Create one society entry after validating the live staff profile."""

    staff_group = normalise_staff_group(staff_group)
    staff_id = _normalise_staff_id(staff_id)
    gate = _clean_text(gate) or DEFAULT_GATE
    confidence = _normalise_confidence(confidence)
    snapshot_path = _clean_text(snapshot_path)
    notes = _clean_text(notes)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        # Serialize the eligibility and active-visit checks. The database also
        # has a partial unique index protecting one active visit per worker.
        society_id = begin_staff_write(conn, 'service_staff_visit_sessions')
        if society_id is None:
            conn.rollback()
            return {'action': 'ENTRY_DENIED',
                    'reason': 'SOCIETY_UNAVAILABLE', 'visit': None, 'profile': None}

        profile = _get_staff_profile(cursor, staff_group, staff_id)

        if profile is None:
            conn.rollback()
            return {
                "action": "ENTRY_DENIED",
                "reason": "NOT_FOUND",
                "visit": None,
                "profile": None,
            }

        if profile["status"] != "ACTIVE":
            conn.rollback()
            return {
                "action": "ENTRY_DENIED",
                "reason": "INACTIVE",
                "visit": None,
                "profile": profile,
            }

        if profile["face_status"] != "REGISTERED":
            conn.rollback()
            return {
                "action": "ENTRY_DENIED",
                "reason": "FACE_NOT_REGISTERED",
                "visit": None,
                "profile": profile,
            }

        for existing in conn.execute("SELECT id FROM service_staff_visit_sessions WHERE staff_group=? AND staff_id=? AND exit_time IS NULL AND UPPER(COALESCE(status,'INSIDE'))='INSIDE'", (staff_group, staff_id)):
            require_related_owner(conn, society_id, 'service_staff_visit_sessions', existing[0])
        active_visit = _get_active_visit(cursor, staff_group, staff_id)

        if active_visit is not None:
            conn.rollback()
            return {
                "action": "ALREADY_INSIDE",
                "reason": None,
                "visit": active_visit,
                "profile": profile,
            }

        cursor.execute("""
            INSERT INTO service_staff_visit_sessions(
                staff_group,
                staff_id,
                staff_name,
                entry_time,
                entry_gate,
                entry_confidence,
                entry_snapshot_path,
                status,
                notes
            )
            VALUES (
                ?, ?, ?,
                datetime('now', 'localtime'),
                ?, ?, ?, 'INSIDE', ?
            )
        """, (
            staff_group,
            staff_id,
            profile["name"],
            gate,
            confidence,
            snapshot_path,
            notes,
        ))

        visit_id = cursor.lastrowid
        map_staff_record(conn, society_id, 'service_staff_visit_sessions', visit_id)
        conn.commit()

        cursor.execute(f"""
            SELECT {VISIT_COLUMNS}
            FROM service_staff_visit_sessions
            WHERE {staff_condition('service_staff_visit_sessions')} AND id = ?
        """, (visit_id,))

        return {
            "action": "ENTRY_RECORDED",
            "reason": None,
            "visit": _row_to_dict(cursor.fetchone()),
            "profile": profile,
        }

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def record_staff_exit(
    staff_group,
    staff_id,
    gate=DEFAULT_GATE,
    confidence=None,
    snapshot_path=None,
    notes=None,
):
    """Close the worker's current society visit."""

    staff_group = normalise_staff_group(staff_group)
    staff_id = _normalise_staff_id(staff_id)
    gate = _clean_text(gate) or DEFAULT_GATE
    confidence = _normalise_confidence(confidence)
    snapshot_path = _clean_text(snapshot_path)
    notes = _clean_text(notes)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_staff_write(conn, 'service_staff_visit_sessions')
        if society_id is None:
            conn.rollback()
            return {'action': 'NOT_INSIDE',
                    'reason': 'SOCIETY_UNAVAILABLE', 'visit': None, 'profile': None}
        profile = _get_staff_profile(cursor, staff_group, staff_id)
        for existing in conn.execute("SELECT id FROM service_staff_visit_sessions WHERE staff_group=? AND staff_id=? AND exit_time IS NULL AND UPPER(COALESCE(status,'INSIDE'))='INSIDE'", (staff_group, staff_id)):
            require_related_owner(conn, society_id, 'service_staff_visit_sessions', existing[0])
        active_visit = _get_active_visit(cursor, staff_group, staff_id) if profile is not None else None

        if active_visit is None:
            conn.rollback()
            return {
                "action": "NOT_INSIDE",
                "reason": None,
                "visit": None,
                "profile": profile,
            }

        open_flat_work = _get_open_flat_work(cursor, active_visit)

        if open_flat_work is not None:
            conn.rollback()
            return {
                "action": "EXIT_DENIED_ACTIVE_FLAT",
                "reason": "FLAT_DEPARTURE_REQUIRED",
                "visit": active_visit,
                "profile": profile,
                "work_order": open_flat_work,
            }

        conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('service_staff_visit_sessions',?,?)", (str(active_visit['id']), society_id))
        combined_notes = active_visit["notes"]

        if notes:
            combined_notes = (
                f"{combined_notes}\nExit: {notes}"
                if combined_notes
                else f"Exit: {notes}"
            )

        cursor.execute("""
            UPDATE service_staff_visit_sessions
            SET
                exit_time = datetime('now', 'localtime'),
                exit_gate = ?,
                exit_confidence = ?,
                exit_snapshot_path = ?,
                status = 'EXITED',
                notes = ?
            WHERE id = ?
              AND exit_time IS NULL
              AND UPPER(COALESCE(status, 'INSIDE')) = 'INSIDE'
        """, (
            gate,
            confidence,
            snapshot_path,
            combined_notes,
            active_visit["id"],
        ))

        if cursor.rowcount != 1:
            conn.rollback()
            return {
                "action": "NOT_INSIDE",
                "reason": "VISIT_CHANGED",
                "visit": None,
                "profile": profile,
            }

        conn.commit()

        cursor.execute(f"""
            SELECT {VISIT_COLUMNS}
            FROM service_staff_visit_sessions
            WHERE {staff_condition('service_staff_visit_sessions')} AND id = ?
        """, (active_visit["id"],))

        return {
            "action": "EXIT_RECORDED",
            "reason": None,
            "visit": _row_to_dict(cursor.fetchone()),
            "profile": profile,
        }

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def toggle_staff_entry_exit(
    person_type,
    staff_id,
    gate=DEFAULT_GATE,
    confidence=None,
    snapshot_path=None,
    notes=None,
):
    """Record entry when outside, otherwise record exit."""

    staff_group = normalise_staff_group(person_type)
    staff_id = _normalise_staff_id(staff_id)

    if get_active_staff_visit(staff_group, staff_id) is not None:
        return record_staff_exit(
            staff_group,
            staff_id,
            gate=gate,
            confidence=confidence,
            snapshot_path=snapshot_path,
            notes=notes,
        )

    return record_staff_entry(
        staff_group,
        staff_id,
        gate=gate,
        confidence=confidence,
        snapshot_path=snapshot_path,
        notes=notes,
    )


def get_staff_visit_by_id(visit_id):
    try:
        visit_id = int(visit_id)
    except (TypeError, ValueError) as error:
        raise ValueError("A valid visit ID is required.") from error

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT {VISIT_COLUMNS}
            FROM service_staff_visit_sessions
            WHERE {staff_condition('service_staff_visit_sessions')} AND id = ?
        """, (visit_id,))
        return _row_to_dict(cursor.fetchone())
    finally:
        conn.close()


def get_staff_visit_history(staff_group, staff_id, limit=200):
    staff_group = normalise_staff_group(staff_group)
    staff_id = _normalise_staff_id(staff_id)
    limit = max(1, min(int(limit), 1000))
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT {VISIT_COLUMNS}
            FROM service_staff_visit_sessions
            WHERE {staff_condition('service_staff_visit_sessions')} AND staff_group = ?
              AND staff_id = ?
            ORDER BY id DESC
            LIMIT ?
        """, (staff_group, staff_id, limit))
        return [_row_to_dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def get_staff_currently_inside(staff_group=None, limit=500):
    limit = max(1, min(int(limit), 2000))
    conn = get_connection()
    cursor = conn.cursor()

    try:
        parameters = []
        condition = ""

        if staff_group is not None:
            condition = "AND staff_group = ?"
            parameters.append(normalise_staff_group(staff_group))

        parameters.append(limit)
        cursor.execute(f"""
            SELECT {VISIT_COLUMNS}
            FROM service_staff_visit_sessions
            WHERE {staff_condition('service_staff_visit_sessions')} AND UPPER(COALESCE(status, 'INSIDE')) = 'INSIDE'
              AND exit_time IS NULL
              {condition}
            ORDER BY entry_time DESC, id DESC
            LIMIT ?
        """, tuple(parameters))

        return [_row_to_dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def get_all_society_staff_visits(
    staff_group=None,
    visit_status=None,
    visit_date=None,
    keyword=None,
    limit=500,
):
    """Return Manager-visible Society Staff attendance with safe filters."""

    limit = max(1, min(int(limit), 2000))
    conditions = [staff_condition('service_staff_visit_sessions')]
    parameters = []

    if staff_group not in (None, "", "ALL"):
        conditions.append("staff_group = ?")
        parameters.append(normalise_staff_group(staff_group))

    if visit_status not in (None, "", "ALL"):
        normalized_status = str(visit_status).strip().upper()

        if normalized_status == "INSIDE":
            conditions.append(
                "UPPER(COALESCE(status, 'INSIDE')) = 'INSIDE' "
                "AND exit_time IS NULL"
            )
        elif normalized_status in {"EXITED", "OUT"}:
            conditions.append(
                "UPPER(COALESCE(status, '')) IN ('EXITED', 'OUT')"
            )
        else:
            raise ValueError("Visit status must be ALL, INSIDE or EXITED.")

    visit_date = _clean_text(visit_date)

    if visit_date:
        conditions.append("DATE(entry_time) = DATE(?)")
        parameters.append(visit_date)

    keyword = _clean_text(keyword)

    if keyword:
        search_value = f"%{keyword}%"
        conditions.append("""
            (
                staff_name LIKE ?
                OR CAST(staff_id AS TEXT) LIKE ?
                OR staff_group LIKE ?
                OR entry_gate LIKE ?
                OR exit_gate LIKE ?
            )
        """)
        parameters.extend([search_value] * 5)

    where_sql = (
        "WHERE " + " AND ".join(conditions)
        if conditions
        else ""
    )

    parameters.append(limit)
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT {VISIT_COLUMNS}
            FROM service_staff_visit_sessions
            {where_sql}
            ORDER BY entry_time DESC, id DESC
            LIMIT ?
        """, tuple(parameters))

        return [_row_to_dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def get_todays_society_staff_visits(staff_group=None, limit=500):
    """Return visits whose entry happened today in local SQLite time."""

    conditions = ["DATE(entry_time) = DATE('now', 'localtime')"]
    parameters = []

    if staff_group not in (None, "", "ALL"):
        conditions.append("staff_group = ?")
        parameters.append(normalise_staff_group(staff_group))

    parameters.append(max(1, min(int(limit), 2000)))
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT {VISIT_COLUMNS}
            FROM service_staff_visit_sessions
            WHERE {staff_condition('service_staff_visit_sessions')} AND {' AND '.join(conditions)}
            ORDER BY entry_time DESC, id DESC
            LIMIT ?
        """, tuple(parameters))

        return [_row_to_dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def society_staff_visit_counts(staff_group=None, staff_id=None):
    """Return Manager dashboard or individual staff attendance counts."""

    conditions = [staff_condition('service_staff_visit_sessions')]
    parameters = []

    if staff_group is not None:
        conditions.append("staff_group = ?")
        parameters.append(normalise_staff_group(staff_group))

    if staff_id is not None:
        conditions.append("staff_id = ?")
        parameters.append(_normalise_staff_id(staff_id))

    where_sql = (
        "WHERE " + " AND ".join(conditions)
        if conditions
        else ""
    )

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT
                COUNT(*),
                SUM(CASE
                    WHEN UPPER(COALESCE(status, '')) = 'INSIDE'
                     AND exit_time IS NULL THEN 1 ELSE 0 END),
                SUM(CASE
                    WHEN DATE(entry_time) = DATE('now', 'localtime')
                    THEN 1 ELSE 0 END),
                SUM(CASE
                    WHEN DATE(exit_time) = DATE('now', 'localtime')
                    THEN 1 ELSE 0 END)
            FROM service_staff_visit_sessions
            {where_sql}
        """, tuple(parameters))

        row = cursor.fetchone() or (0, 0, 0, 0)

        return {
            "ALL_VISITS": row[0] or 0,
            "CURRENTLY_INSIDE": row[1] or 0,
            "TODAY_ENTRIES": row[2] or 0,
            "TODAY_EXITS": row[3] or 0,
        }

    finally:
        conn.close()


# Compatibility names for camera and portal integrations.
mark_society_staff_entry = record_staff_entry
mark_society_staff_exit = record_staff_exit
process_society_staff_face = toggle_staff_entry_exit
get_society_staff_visit_history = get_staff_visit_history
get_all_staff_visits = get_all_society_staff_visits
search_society_staff_visits = get_all_society_staff_visits
