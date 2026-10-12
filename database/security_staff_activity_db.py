"""Security Staff audit/activity database API for Sentinel AI.

Project destination:
    database/security_staff_activity_db.py

The activity log keeps a staff-name snapshot so audit history remains readable
even if a security-staff profile is later removed.
"""

from database.create_database import get_connection
from database.staff_scope import (
    staff_condition, begin_staff_write, map_staff_record, cleanup_staff_maps,
)


DEFAULT_GATE = "Main Gate"
VALID_RESULTS = ("SUCCESS", "FAILED", "DENIED", "CANCELLED", "INFO")

ACTION_LOGIN = "LOGIN"
ACTION_LOGOUT = "LOGOUT"
ACTION_QR_SCAN = "QR_SCAN"
ACTION_VISITOR_VERIFY = "VISITOR_VERIFY"
ACTION_FACE_RECOGNITION = "FACE_RECOGNITION"
ACTION_ENTRY = "ENTRY"
ACTION_EXIT = "EXIT"
ACTION_ALERT_REVIEW = "ALERT_REVIEW"
ACTION_ALERT_RESOLVE = "ALERT_RESOLVE"
ACTION_INCIDENT_REPORT = "INCIDENT_REPORT"
ACTION_SHIFT_CHECK_IN = "SHIFT_CHECK_IN"
ACTION_SHIFT_CHECK_OUT = "SHIFT_CHECK_OUT"
ACTION_ANNOUNCEMENT_READ = "ANNOUNCEMENT_READ"
ACTION_ANNOUNCEMENTS_READ = "ANNOUNCEMENTS_READ"
ACTION_MEETING_INVITATION_READ = "MEETING_INVITATION_READ"
ACTION_MEETING_RESPONSE = "MEETING_RESPONSE"


COMMUNICATION_ACTION_TYPES = (
    ACTION_ANNOUNCEMENT_READ,
    ACTION_ANNOUNCEMENTS_READ,
    ACTION_MEETING_INVITATION_READ,
    ACTION_MEETING_RESPONSE,
)


DEFAULT_ACTION_TYPES = (
    ACTION_LOGIN,
    ACTION_LOGOUT,
    ACTION_QR_SCAN,
    ACTION_VISITOR_VERIFY,
    ACTION_FACE_RECOGNITION,
    ACTION_ENTRY,
    ACTION_EXIT,
    ACTION_ALERT_REVIEW,
    ACTION_ALERT_RESOLVE,
    ACTION_INCIDENT_REPORT,
    ACTION_SHIFT_CHECK_IN,
    ACTION_SHIFT_CHECK_OUT,
    *COMMUNICATION_ACTION_TYPES,
)


COMMUNICATION_ACTION_METADATA = {
    ACTION_ANNOUNCEMENT_READ: {
        "label": "Announcement Read",
        "icon": "📢",
        "category": "COMMUNICATION",
    },
    ACTION_ANNOUNCEMENTS_READ: {
        "label": "Announcements Read",
        "icon": "📬",
        "category": "COMMUNICATION",
    },
    ACTION_MEETING_INVITATION_READ: {
        "label": "Meeting Invitation Viewed",
        "icon": "📅",
        "category": "COMMUNICATION",
    },
    ACTION_MEETING_RESPONSE: {
        "label": "Meeting Response",
        "icon": "✅",
        "category": "COMMUNICATION",
    },
}


def _clean_text(value):
    return "" if value is None else str(value).strip()


def _normalise_result(result):
    value = _clean_text(result or "SUCCESS").upper()

    if value not in VALID_RESULTS:
        raise ValueError(
            "Result must be SUCCESS, FAILED, DENIED, CANCELLED, or INFO."
        )

    return value


def _normalise_action(action_type):
    value = _clean_text(action_type).upper().replace(" ", "_")

    if not value:
        raise ValueError("Activity action type is required.")

    if len(value) > 80:
        raise ValueError("Activity action type is too long.")

    return value


# ==========================================================
# TABLE CREATION AND COMPATIBILITY MIGRATION
# ==========================================================

def create_security_staff_activity_table():
    """Create and safely upgrade the Security Staff audit table."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("PRAGMA foreign_keys = ON")

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS security_staff_activity_logs(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                staff_id INTEGER,
                staff_name TEXT,
                action_type TEXT NOT NULL,
                action_details TEXT,
                gate TEXT DEFAULT 'Main Gate',
                target_type TEXT,
                target_id INTEGER,
                result TEXT DEFAULT 'SUCCESS',
                event_time TEXT DEFAULT (datetime('now', 'localtime')),
                FOREIGN KEY (staff_id)
                    REFERENCES security_staff(id)
                    ON DELETE SET NULL
            )
        """)

        cursor.execute("PRAGMA table_info(security_staff_activity_logs)")
        existing_columns = {row[1] for row in cursor.fetchall()}

        columns_to_add = {
            "staff_id": "INTEGER",
            "staff_name": "TEXT",
            "action_type": "TEXT",
            "action_details": "TEXT",
            "gate": "TEXT DEFAULT 'Main Gate'",
            "target_type": "TEXT",
            "target_id": "INTEGER",
            "result": "TEXT DEFAULT 'SUCCESS'",
            "event_time": "TEXT",
        }

        for column_name, definition in columns_to_add.items():
            if column_name not in existing_columns:
                cursor.execute(
                    f"ALTER TABLE security_staff_activity_logs "
                    f"ADD COLUMN {column_name} {definition}"
                )

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_staff_activity_staff
            ON security_staff_activity_logs(staff_id)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_staff_activity_action
            ON security_staff_activity_logs(action_type)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_staff_activity_result
            ON security_staff_activity_logs(result)
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_staff_activity_time
            ON security_staff_activity_logs(event_time)
        """)

        conn.commit()
        return True

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def _ensure_table():
    create_security_staff_activity_table()


# ==========================================================
# STAFF LOOKUP
# ==========================================================

def _get_staff_name(cursor, staff_id):
    if staff_id is None:
        return "System"

    cursor.execute("""
        SELECT name
        FROM security_staff
        WHERE id = ?
    """, (staff_id,))

    row = cursor.fetchone()
    return row[0] if row and row[0] else f"Staff #{staff_id}"


# ==========================================================
# LOG ACTIVITY
# ==========================================================

def log_security_staff_activity(
    staff_id,
    action_type,
    action_details="",
    gate=DEFAULT_GATE,
    target_type=None,
    target_id=None,
    result="SUCCESS",
    staff_name=None,
):
    """Write one immutable Security Staff audit entry and return its ID."""
    _ensure_table()

    action_type = _normalise_action(action_type)
    action_details = _clean_text(action_details)
    gate = _clean_text(gate or DEFAULT_GATE)
    target_type = _clean_text(target_type) or None
    result = _normalise_result(result)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_staff_write(conn, 'security_staff_activity_logs')
        if society_id is None:
            raise ValueError('Select and unlock an active society before logging staff activity.')
        if staff_id is not None and not conn.execute(f'SELECT 1 FROM security_staff WHERE id=? AND {staff_condition("security_staff")}', (staff_id,)).fetchone():
            raise PermissionError('Security staff is unavailable in this society.')
        name_snapshot = _clean_text(staff_name)
        if not name_snapshot:
            name_snapshot = _get_staff_name(cursor, staff_id)

        cursor.execute("""
            INSERT INTO security_staff_activity_logs(
                staff_id,
                staff_name,
                action_type,
                action_details,
                gate,
                target_type,
                target_id,
                result,
                event_time
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?,
                datetime('now', 'localtime')
            )
        """, (
            staff_id,
            name_snapshot,
            action_type,
            action_details,
            gate,
            target_type,
            target_id,
            result,
        ))

        activity_id = cursor.lastrowid
        map_staff_record(conn, society_id, 'security_staff_activity_logs', activity_id)
        conn.commit()
        return activity_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# Compatibility aliases for concise callers.
add_staff_activity = log_security_staff_activity
log_staff_activity = log_security_staff_activity


def safe_log_security_staff_activity(*args, **kwargs):
    """Log activity without interrupting the staff member's main action."""

    try:
        return log_security_staff_activity(*args, **kwargs)
    except Exception as error:
        print("Security staff activity logging error:", error)
        return None


def log_staff_login(staff_id, staff_name=None, gate=DEFAULT_GATE, result="SUCCESS"):
    return log_security_staff_activity(
        staff_id,
        ACTION_LOGIN,
        "Security Staff Portal login",
        gate,
        result=result,
        staff_name=staff_name,
    )


def log_staff_logout(staff_id, staff_name=None, gate=DEFAULT_GATE):
    return log_security_staff_activity(
        staff_id,
        ACTION_LOGOUT,
        "Security Staff Portal logout",
        gate,
        staff_name=staff_name,
    )


def log_qr_scan(
    staff_id,
    visitor_id=None,
    details="Guest QR scan",
    gate=DEFAULT_GATE,
    result="SUCCESS",
    staff_name=None,
):
    return log_security_staff_activity(
        staff_id,
        ACTION_QR_SCAN,
        details,
        gate,
        "Visitor" if visitor_id is not None else None,
        visitor_id,
        result,
        staff_name,
    )


def log_face_recognition_start(staff_id, staff_name=None, gate=DEFAULT_GATE):
    return log_security_staff_activity(
        staff_id,
        ACTION_FACE_RECOGNITION,
        "Gate face-recognition process started",
        gate,
        result="INFO",
        staff_name=staff_name,
    )


def log_shift_check_in(
    staff_id,
    assignment_id,
    check_in_time,
    gate=DEFAULT_GATE,
    staff_name=None,
    result="SUCCESS",
):
    """Record a guard starting an assigned gate duty."""
    return log_security_staff_activity(
        staff_id=staff_id,
        action_type=ACTION_SHIFT_CHECK_IN,
        action_details=(
            f"Checked in for shift assignment #{assignment_id} "
            f"at {check_in_time or 'unknown time'}"
        ),
        gate=gate,
        target_type="SecurityStaffShift",
        target_id=assignment_id,
        result=result,
        staff_name=staff_name,
    )


def log_shift_check_out(
    staff_id,
    assignment_id,
    check_out_time,
    gate=DEFAULT_GATE,
    staff_name=None,
    result="SUCCESS",
):
    """Record a guard completing an assigned gate duty."""
    return log_security_staff_activity(
        staff_id=staff_id,
        action_type=ACTION_SHIFT_CHECK_OUT,
        action_details=(
            f"Checked out from shift assignment #{assignment_id} "
            f"at {check_out_time or 'unknown time'}"
        ),
        gate=gate,
        target_type="SecurityStaffShift",
        target_id=assignment_id,
        result=result,
        staff_name=staff_name,
    )


def log_staff_announcement_activity(
    staff_id,
    announcement_id=None,
    details="Staff announcement read.",
    mark_all=False,
    gate=DEFAULT_GATE,
    staff_name=None,
    result="SUCCESS",
):
    """Log one staff announcement read or mark-all-read action."""

    action_type = (
        ACTION_ANNOUNCEMENTS_READ
        if mark_all
        else ACTION_ANNOUNCEMENT_READ
    )

    return safe_log_security_staff_activity(
        staff_id=staff_id,
        staff_name=staff_name,
        action_type=action_type,
        action_details=details,
        gate=gate,
        target_type="ANNOUNCEMENT",
        target_id=announcement_id,
        result=result,
    )


def log_staff_meeting_activity(
    staff_id,
    meeting_id,
    action_type=ACTION_MEETING_RESPONSE,
    details="",
    gate=DEFAULT_GATE,
    staff_name=None,
    result="SUCCESS",
):
    """Log a staff member viewing or responding to a meeting."""

    action_type = _normalise_action(action_type)

    if action_type not in {
        ACTION_MEETING_INVITATION_READ,
        ACTION_MEETING_RESPONSE,
    }:
        raise ValueError(
            "Meeting action must be MEETING_INVITATION_READ "
            "or MEETING_RESPONSE."
        )

    return safe_log_security_staff_activity(
        staff_id=staff_id,
        staff_name=staff_name,
        action_type=action_type,
        action_details=details,
        gate=gate,
        target_type="MEETING",
        target_id=meeting_id,
        result=result,
    )


# ==========================================================
# STABLE SELECT COLUMNS
# ==========================================================

ACTIVITY_COLUMNS = """
    l.id,
    l.staff_id,
    COALESCE(l.staff_name, s.name, 'System'),
    l.action_type,
    l.action_details,
    l.gate,
    l.target_type,
    l.target_id,
    l.result,
    l.event_time
"""


# ==========================================================
# GET ONE ACTIVITY
# ==========================================================

def get_security_staff_activity_by_id(activity_id):
    _ensure_table()
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT {ACTIVITY_COLUMNS}
            FROM security_staff_activity_logs l
            LEFT JOIN security_staff s
                ON s.id = l.staff_id
            WHERE {staff_condition('security_staff_activity_logs', 'l')} AND l.id = ?
        """, (activity_id,))
        return cursor.fetchone()

    finally:
        conn.close()


# ==========================================================
# LIST / SEARCH / FILTER
# ==========================================================

def get_security_staff_activities(
    staff_id=None,
    action_type="ALL",
    result="ALL",
    keyword="",
    date_from=None,
    date_to=None,
    limit=200,
):
    """Return newest audit entries using optional combined filters."""
    _ensure_table()

    action_type = _clean_text(action_type or "ALL").upper()
    result = _clean_text(result or "ALL").upper()
    keyword = _clean_text(keyword)
    date_from = _clean_text(date_from)
    date_to = _clean_text(date_to)

    if result != "ALL":
        result = _normalise_result(result)

    query = f"""
        SELECT {ACTIVITY_COLUMNS}
        FROM security_staff_activity_logs l
        LEFT JOIN security_staff s
            ON s.id = l.staff_id
        WHERE {staff_condition('security_staff_activity_logs', 'l')} AND 1 = 1
    """
    parameters = []

    if staff_id is not None:
        query += " AND l.staff_id = ?"
        parameters.append(staff_id)

    if action_type == "COMMUNICATION":
        placeholders = ", ".join(
            "?" for _ in COMMUNICATION_ACTION_TYPES
        )
        query += f" AND UPPER(l.action_type) IN ({placeholders})"
        parameters.extend(COMMUNICATION_ACTION_TYPES)
    elif action_type == "SHIFT":
        query += " AND UPPER(l.action_type) LIKE 'SHIFT_%'"
    elif action_type == "ALERT":
        query += " AND UPPER(l.action_type) LIKE 'ALERT_%'"
    elif action_type != "ALL":
        query += " AND UPPER(l.action_type) = ?"
        parameters.append(_normalise_action(action_type))

    if result != "ALL":
        query += " AND UPPER(l.result) = ?"
        parameters.append(result)

    if keyword:
        pattern = f"%{keyword}%"
        query += """
            AND (
                l.staff_name LIKE ?
                OR s.name LIKE ?
                OR l.action_type LIKE ?
                OR l.action_details LIKE ?
                OR l.gate LIKE ?
                OR l.target_type LIKE ?
            )
        """
        parameters.extend((pattern,) * 6)

    if date_from:
        query += " AND DATE(l.event_time) >= DATE(?)"
        parameters.append(date_from)

    if date_to:
        query += " AND DATE(l.event_time) <= DATE(?)"
        parameters.append(date_to)

    query += " ORDER BY l.id DESC"

    if limit is not None:
        try:
            limit = int(limit)
        except (TypeError, ValueError) as error:
            raise ValueError("Limit must be a positive integer.") from error

        if limit <= 0:
            raise ValueError("Limit must be a positive integer.")

        query += " LIMIT ?"
        parameters.append(limit)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(query, parameters)
        return cursor.fetchall()

    finally:
        conn.close()


def get_all_security_staff_activities(limit=200):
    return get_security_staff_activities(limit=limit)


def get_staff_activity_history(staff_id, limit=200):
    return get_security_staff_activities(staff_id=staff_id, limit=limit)


def search_security_staff_activities(keyword, limit=200):
    return get_security_staff_activities(keyword=keyword, limit=limit)


def get_todays_security_staff_activities(limit=200):
    _ensure_table()
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT {ACTIVITY_COLUMNS}
            FROM security_staff_activity_logs l
            LEFT JOIN security_staff s
                ON s.id = l.staff_id
            WHERE {staff_condition('security_staff_activity_logs', 'l')} AND DATE(l.event_time) = DATE('now', 'localtime')
            ORDER BY l.id DESC
            LIMIT ?
        """, (int(limit),))
        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# DISTINCT ACTION TYPES
# ==========================================================

def get_security_staff_action_types():
    _ensure_table()
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT DISTINCT action_type
            FROM security_staff_activity_logs
            WHERE {staff_condition('security_staff_activity_logs')} AND action_type IS NOT NULL
              AND TRIM(action_type) != ''
            ORDER BY action_type
        """)
        stored_actions = [row[0] for row in cursor.fetchall()]
        actions = list(DEFAULT_ACTION_TYPES)

        for action in stored_actions:
            if action not in actions:
                actions.append(action)

        return actions

    finally:
        conn.close()


def get_security_staff_action_metadata(action_type):
    """Return the activity label, icon and category used by staff UI pages."""

    action_type = _normalise_action(action_type)
    metadata = COMMUNICATION_ACTION_METADATA.get(action_type)

    if metadata:
        return dict(metadata)

    return {
        "label": action_type.replace("_", " ").title(),
        "icon": "📜",
        "category": "GENERAL",
    }


def get_security_staff_activity_categories():
    return (
        "ALL",
        "LOGIN",
        "SHIFT",
        "PATROL",
        "INCIDENT",
        "ALERT",
        "COMMUNICATION",
    )


# ==========================================================
# COUNTS
# ==========================================================

def security_staff_activity_counts():
    """Return total, today, success, failed, and denied activity totals."""
    _ensure_table()
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT
                COUNT(*),
                SUM(
                    CASE
                        WHEN DATE(event_time) = DATE('now', 'localtime')
                        THEN 1 ELSE 0
                    END
                ),
                SUM(CASE WHEN UPPER(result) = 'SUCCESS' THEN 1 ELSE 0 END),
                SUM(CASE WHEN UPPER(result) = 'FAILED' THEN 1 ELSE 0 END),
                SUM(CASE WHEN UPPER(result) = 'DENIED' THEN 1 ELSE 0 END),
                SUM(CASE
                    WHEN UPPER(action_type) IN (
                        'ANNOUNCEMENT_READ',
                        'ANNOUNCEMENTS_READ',
                        'MEETING_INVITATION_READ',
                        'MEETING_RESPONSE'
                    )
                    THEN 1 ELSE 0
                END)
            FROM security_staff_activity_logs
            WHERE {staff_condition('security_staff_activity_logs')}
        """)
        row = cursor.fetchone() or (0, 0, 0, 0, 0, 0)

        return {
            "ALL": int(row[0] or 0),
            "TODAY": int(row[1] or 0),
            "SUCCESS": int(row[2] or 0),
            "FAILED": int(row[3] or 0),
            "DENIED": int(row[4] or 0),
            "COMMUNICATION": int(row[5] or 0),
        }

    finally:
        conn.close()


def total_security_staff_activities():
    return security_staff_activity_counts()["ALL"]


def todays_security_staff_activity_count():
    return security_staff_activity_counts()["TODAY"]


# ==========================================================
# DELETE / RETENTION MANAGEMENT
# ==========================================================

def delete_security_staff_activity(activity_id):
    """Permanently delete one administrator-selected audit record."""
    _ensure_table()
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_staff_write(conn, 'security_staff_activity_logs')
        if society_id is None:
            conn.rollback()
            return False
        cursor.execute(f"""
            DELETE FROM security_staff_activity_logs
            WHERE {staff_condition('security_staff_activity_logs')} AND id = ?
        """, (activity_id,))
        deleted = cursor.rowcount
        cleanup_staff_maps(conn, society_id)
        conn.commit()
        return deleted > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def delete_staff_activity_history(staff_id):
    """Permanently delete all audit entries for one staff ID."""
    _ensure_table()
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_staff_write(conn, 'security_staff_activity_logs')
        if society_id is None:
            conn.rollback()
            return 0
        cursor.execute(f"""
            DELETE FROM security_staff_activity_logs
            WHERE {staff_condition('security_staff_activity_logs')} AND staff_id = ?
        """, (staff_id,))
        deleted = cursor.rowcount
        cleanup_staff_maps(conn, society_id)
        conn.commit()
        return deleted

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def delete_activities_before(date_value):
    """Delete audit entries older than YYYY-MM-DD for retention cleanup."""
    _ensure_table()
    date_value = _clean_text(date_value)

    if not date_value:
        raise ValueError("A retention cutoff date is required.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_staff_write(conn, 'security_staff_activity_logs')
        if society_id is None:
            conn.rollback()
            return 0
        cursor.execute(f"""
            DELETE FROM security_staff_activity_logs
            WHERE {staff_condition('security_staff_activity_logs')} AND DATE(event_time) < DATE(?)
        """, (date_value,))
        deleted = cursor.rowcount
        cleanup_staff_maps(conn, society_id)
        conn.commit()
        return deleted

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    create_security_staff_activity_table()
    print("Security Staff activity table is ready.")
    print("Activity counts:", security_staff_activity_counts())
