"""Resident-specific activity logging and history queries.

Project destination:
    database/resident_activity_db.py

Every read operation requires a resident ID. Resident identity and flat number
are resolved from the database before a log is written, preventing one portal
session from creating records under another resident's identity.
"""

from datetime import datetime

from database.create_database import get_connection
from database.resident_message_scope import begin_resident_scope, resident_available, map_child


VALID_RESULTS = {
    "SUCCESS",
    "FAILED",
    "DENIED",
    "CANCELLED",
    "INFO",
}


DEFAULT_ACTION_TYPES = (
    "LOGIN",
    "LOGOUT",
    "PROFILE_UPDATE_REQUEST",
    "PROFILE_UPDATE_APPROVED",
    "PROFILE_UPDATE_REJECTED",
    "FAMILY_MEMBER_ADDED",
    "FAMILY_MEMBER_UPDATED",
    "FAMILY_MEMBER_DELETED",
    "FACE_REGISTERED",
    "GUEST_PASS_CREATED",
    "GUEST_REQUEST_APPROVED",
    "GUEST_REQUEST_REJECTED",
    "GUEST_ENTRY",
    "GUEST_EXIT",
    "NOTIFICATION_READ",
    "ANNOUNCEMENT_READ",
    "ANNOUNCEMENTS_READ",
    "MEETING_INVITATION_READ",
    "MEETING_RESPONSE",
)


COMMUNICATION_ACTION_TYPES = (
    "ANNOUNCEMENT_READ",
    "ANNOUNCEMENTS_READ",
    "MEETING_INVITATION_READ",
    "MEETING_RESPONSE",
)


COMMUNICATION_ACTION_METADATA = {
    "ANNOUNCEMENT_READ": {
        "label": "Announcement Read",
        "icon": "📢",
        "category": "COMMUNICATION",
    },
    "ANNOUNCEMENTS_READ": {
        "label": "Announcements Read",
        "icon": "📬",
        "category": "COMMUNICATION",
    },
    "MEETING_INVITATION_READ": {
        "label": "Meeting Invitation Viewed",
        "icon": "📅",
        "category": "COMMUNICATION",
    },
    "MEETING_RESPONSE": {
        "label": "Meeting Response",
        "icon": "✅",
        "category": "COMMUNICATION",
    },
}


ACTIVITY_COLUMNS = """
    id,
    resident_id,
    resident_name,
    flat_number,
    action_type,
    action_details,
    reference_type,
    reference_id,
    result,
    event_time
"""


# ==========================================================
# NORMALISATION
# ==========================================================

def _clean(value):
    return str(value or "").strip()


def _normalise_resident_id(resident_id):
    try:
        resident_id = int(resident_id)
    except (TypeError, ValueError) as error:
        raise ValueError("A valid Resident ID is required.") from error

    if resident_id <= 0:
        raise ValueError("A valid Resident ID is required.")

    return resident_id


def _normalise_action(action_type):
    action_type = _clean(action_type).upper().replace(" ", "_")

    if not action_type:
        raise ValueError("Resident activity action type is required.")

    return action_type


def _normalise_result(result):
    result = _clean(result or "SUCCESS").upper()

    if result not in VALID_RESULTS:
        raise ValueError(
            "Result must be SUCCESS, FAILED, DENIED, CANCELLED, or INFO."
        )

    return result


def _normalise_date(date_value, field_name):
    date_value = _clean(date_value)

    if not date_value:
        return None

    try:
        datetime.strptime(date_value, "%Y-%m-%d")
    except ValueError as error:
        raise ValueError(
            f"{field_name} must use YYYY-MM-DD format."
        ) from error

    return date_value


def _normalise_reference_id(reference_id):
    if reference_id in (None, ""):
        return None

    try:
        reference_id = int(reference_id)
    except (TypeError, ValueError) as error:
        raise ValueError("Reference ID must be an integer.") from error

    return reference_id


# ==========================================================
# RESIDENT IDENTITY
# ==========================================================

def get_resident_activity_identity(resident_id):
    """Return ``(id, name, flat_number, status)`` for one resident."""

    resident_id = _normalise_resident_id(resident_id)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            return None

        cursor.execute("""
            SELECT
                id,
                name,
                flat_number,
                status
            FROM residents
            WHERE id = ?
            LIMIT 1
        """, (resident_id,))

        return cursor.fetchone()

    finally:
        conn.close()


def _resolve_identity(cursor, resident_id):
    if not resident_available(cursor.connection, resident_id):
        raise ValueError('Resident is unavailable in the selected society.')
    cursor.execute("""
        SELECT
            id,
            name,
            flat_number,
            status
        FROM residents
        WHERE id = ?
        LIMIT 1
    """, (resident_id,))

    resident = cursor.fetchone()

    if resident is None:
        raise ValueError("Resident record was not found.")

    return resident


# ==========================================================
# CREATE ACTIVITY
# ==========================================================

def log_resident_activity(
    resident_id,
    action_type,
    action_details="",
    reference_type=None,
    reference_id=None,
    result="SUCCESS",
):
    """Write one resident-owned activity record and return its ID."""

    resident_id = _normalise_resident_id(resident_id)
    action_type = _normalise_action(action_type)
    action_details = _clean(action_details)
    reference_type = _clean(reference_type).upper() or None
    reference_id = _normalise_reference_id(reference_id)
    result = _normalise_result(result)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            raise ValueError('Resident is unavailable in the selected society.')

        resident = _resolve_identity(
            cursor,
            resident_id,
        )

        resident_name = resident[1]
        flat_number = resident[2]

        cursor.execute("""
            INSERT INTO resident_activity_logs(
                resident_id,
                resident_name,
                flat_number,
                action_type,
                action_details,
                reference_type,
                reference_id,
                result,
                event_time
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?,
                datetime('now', 'localtime')
            )
        """, (
            resident_id,
            resident_name,
            flat_number,
            action_type,
            action_details or None,
            reference_type,
            reference_id,
            result,
        ))

        activity_id = cursor.lastrowid
        map_child(conn, society_id, "resident_activity_logs", activity_id)
        conn.commit()

        return activity_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def safe_log_resident_activity(*args, **kwargs):
    """Log without interrupting the resident's primary application action."""

    try:
        return log_resident_activity(
            *args,
            **kwargs,
        )
    except Exception as error:
        print(
            "Resident activity logging error:",
            error,
        )
        return None


# ==========================================================
# READ ONE ACTIVITY
# ==========================================================

def get_resident_activity_by_id(
    resident_id,
    activity_id,
):
    """Return one record only when it belongs to the supplied resident."""

    resident_id = _normalise_resident_id(resident_id)

    try:
        activity_id = int(activity_id)
    except (TypeError, ValueError) as error:
        raise ValueError("A valid Activity ID is required.") from error

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            return None

        cursor.execute(f"""
            SELECT {ACTIVITY_COLUMNS}
            FROM resident_activity_logs
            WHERE id = ?
              AND resident_id = ?
            AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_activity_logs'
          AND child_owner.record_key=CAST(resident_activity_logs.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=resident_activity_logs.resident_id AND parent_owner.society_id=?)
            LIMIT 1
        """, (*(
            activity_id,
            resident_id,
        ), society_id, society_id))

        return cursor.fetchone()

    finally:
        conn.close()


# ==========================================================
# FILTERED PERSONAL HISTORY
# ==========================================================

def get_resident_activities(
    resident_id,
    action_type="ALL",
    result="ALL",
    keyword="",
    date_from=None,
    date_to=None,
    limit=300,
):
    """Return only the activity records belonging to one resident."""

    resident_id = _normalise_resident_id(resident_id)
    action_type = _clean(action_type or "ALL").upper()
    result = _clean(result or "ALL").upper()
    keyword = _clean(keyword)
    date_from = _normalise_date(
        date_from,
        "Date From",
    )
    date_to = _normalise_date(
        date_to,
        "Date To",
    )

    if date_from and date_to and date_from > date_to:
        raise ValueError(
            "Date From cannot be later than Date To."
        )

    if action_type != "ALL":
        action_type = _normalise_action(action_type)

    if result != "ALL":
        result = _normalise_result(result)

    query = f"""
        SELECT {ACTIVITY_COLUMNS}
        FROM resident_activity_logs
        WHERE resident_id = ? AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_activity_logs'
          AND child_owner.record_key=CAST(resident_activity_logs.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=resident_activity_logs.resident_id AND parent_owner.society_id=?)
    """
    parameters = [resident_id]

    if action_type == "COMMUNICATION":
        placeholders = ", ".join(
            "?" for _ in COMMUNICATION_ACTION_TYPES
        )
        query += f" AND UPPER(action_type) IN ({placeholders})"
        parameters.extend(COMMUNICATION_ACTION_TYPES)
    elif action_type == "FAMILY":
        query += " AND UPPER(action_type) LIKE 'FAMILY_MEMBER_%'"
    elif action_type == "GUEST":
        query += " AND UPPER(action_type) LIKE 'GUEST_%'"
    elif action_type == "PROFILE":
        query += " AND UPPER(action_type) LIKE 'PROFILE_%'"
    elif action_type != "ALL":
        query += " AND UPPER(action_type) = ?"
        parameters.append(action_type)

    if result != "ALL":
        query += " AND UPPER(result) = ?"
        parameters.append(result)

    if keyword:
        keyword_pattern = f"%{keyword}%"
        query += """
            AND (
                resident_name LIKE ?
                OR flat_number LIKE ?
                OR action_type LIKE ?
                OR action_details LIKE ?
                OR reference_type LIKE ?
                OR CAST(reference_id AS TEXT) LIKE ?
            )
        """
        parameters.extend(
            [keyword_pattern] * 6
        )

    if date_from:
        query += " AND DATE(event_time) >= DATE(?)"
        parameters.append(date_from)

    if date_to:
        query += " AND DATE(event_time) <= DATE(?)"
        parameters.append(date_to)

    query += " ORDER BY id DESC"

    if limit is not None:
        try:
            limit = int(limit)
        except (TypeError, ValueError) as error:
            raise ValueError(
                "Limit must be a positive integer."
            ) from error

        if limit <= 0:
            raise ValueError(
                "Limit must be a positive integer."
            )

        query += " LIMIT ?"
        parameters.append(limit)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            return []

        parameters[1:1] = [society_id, society_id]
        cursor.execute(
            query,
            parameters,
        )
        return cursor.fetchall()

    finally:
        conn.close()


def get_recent_resident_activities(
    resident_id,
    limit=20,
):
    return get_resident_activities(
        resident_id,
        limit=limit,
    )


def get_todays_resident_activities(
    resident_id,
    limit=300,
):
    today = datetime.now().strftime(
        "%Y-%m-%d"
    )

    return get_resident_activities(
        resident_id,
        date_from=today,
        date_to=today,
        limit=limit,
    )


def search_resident_activities(
    resident_id,
    keyword,
    limit=300,
):
    return get_resident_activities(
        resident_id,
        keyword=keyword,
        limit=limit,
    )


# ==========================================================
# ACTION TYPES AND STATISTICS
# ==========================================================

def get_resident_action_types(resident_id):
    """Return stored action types for only the logged-in resident."""

    resident_id = _normalise_resident_id(resident_id)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            return []

        cursor.execute("""
            SELECT DISTINCT UPPER(action_type)
            FROM resident_activity_logs
            WHERE resident_id = ?
              AND action_type IS NOT NULL
              AND TRIM(action_type) != ''
            AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_activity_logs'
          AND child_owner.record_key=CAST(resident_activity_logs.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=resident_activity_logs.resident_id AND parent_owner.society_id=?)
            ORDER BY UPPER(action_type)
        """, (*(resident_id,), society_id, society_id))

        stored_actions = [
            row[0]
            for row in cursor.fetchall()
        ]

        actions = list(DEFAULT_ACTION_TYPES)

        for action in stored_actions:
            if action not in actions:
                actions.append(action)

        return actions

    finally:
        conn.close()


def get_resident_action_metadata(action_type):
    """Return a UI label, icon and category for an activity action."""

    action_type = _normalise_action(action_type)
    metadata = COMMUNICATION_ACTION_METADATA.get(action_type)

    if metadata:
        return dict(metadata)

    return {
        "label": action_type.replace("_", " ").title(),
        "icon": "📜",
        "category": "GENERAL",
    }


def get_resident_activity_categories():
    """Return category names supported by the activity history UI."""

    return (
        "ALL",
        "LOGIN",
        "PROFILE",
        "FAMILY",
        "GUEST",
        "COMMUNICATION",
        "SECURITY",
    )


def resident_activity_counts(resident_id):
    """Return personal totals for Resident Activity statistic cards."""

    resident_id = _normalise_resident_id(resident_id)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            return {key: 0 for key in ("ALL", "TODAY", "LOGIN", "FAMILY", "GUEST", "COMMUNICATION", "ATTENTION")}

        cursor.execute("""
            SELECT
                COUNT(*),
                SUM(CASE
                    WHEN DATE(event_time) = DATE('now', 'localtime')
                    THEN 1 ELSE 0
                END),
                SUM(CASE
                    WHEN UPPER(action_type) = 'LOGIN'
                    THEN 1 ELSE 0
                END),
                SUM(CASE
                    WHEN UPPER(action_type) LIKE 'FAMILY_MEMBER_%'
                    THEN 1 ELSE 0
                END),
                SUM(CASE
                    WHEN UPPER(action_type) LIKE 'GUEST_%'
                    THEN 1 ELSE 0
                END),
                SUM(CASE
                    WHEN UPPER(action_type) IN (
                        'ANNOUNCEMENT_READ',
                        'ANNOUNCEMENTS_READ',
                        'MEETING_INVITATION_READ',
                        'MEETING_RESPONSE'
                    )
                    THEN 1 ELSE 0
                END),
                SUM(CASE
                    WHEN UPPER(result) IN ('FAILED', 'DENIED')
                    THEN 1 ELSE 0
                END)
            FROM resident_activity_logs
            WHERE resident_id = ?
         AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_activity_logs'
          AND child_owner.record_key=CAST(resident_activity_logs.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=resident_activity_logs.resident_id AND parent_owner.society_id=?)
""", (*(resident_id,), society_id, society_id))

        row = cursor.fetchone()

        return {
            "ALL": int(row[0] or 0),
            "TODAY": int(row[1] or 0),
            "LOGIN": int(row[2] or 0),
            "FAMILY": int(row[3] or 0),
            "GUEST": int(row[4] or 0),
            "COMMUNICATION": int(row[5] or 0),
            "ATTENTION": int(row[6] or 0),
        }

    finally:
        conn.close()


def total_resident_activities(resident_id):
    return resident_activity_counts(
        resident_id
    )["ALL"]


def todays_resident_activity_count(resident_id):
    return resident_activity_counts(
        resident_id
    )["TODAY"]


# ==========================================================
# COMMON EVENT HELPERS
# ==========================================================

def log_resident_login(resident_id):
    return safe_log_resident_activity(
        resident_id,
        "LOGIN",
        "Resident login successful.",
        reference_type="RESIDENT_ACCOUNT",
        reference_id=resident_id,
    )


def log_resident_logout(resident_id):
    return safe_log_resident_activity(
        resident_id,
        "LOGOUT",
        "Resident logged out of the portal.",
        reference_type="RESIDENT_ACCOUNT",
        reference_id=resident_id,
    )


def log_family_activity(
    resident_id,
    action_type,
    member_id,
    details="",
    result="SUCCESS",
):
    action_type = _normalise_action(action_type)

    if not action_type.startswith("FAMILY_MEMBER_"):
        action_type = f"FAMILY_MEMBER_{action_type}"

    return safe_log_resident_activity(
        resident_id,
        action_type,
        details,
        reference_type="FAMILY_MEMBER",
        reference_id=member_id,
        result=result,
    )


def log_guest_activity(
    resident_id,
    action_type,
    guest_id,
    details="",
    result="SUCCESS",
):
    action_type = _normalise_action(action_type)

    if not action_type.startswith("GUEST_"):
        action_type = f"GUEST_{action_type}"

    return safe_log_resident_activity(
        resident_id,
        action_type,
        details,
        reference_type="VISITOR",
        reference_id=guest_id,
        result=result,
    )


def log_profile_activity(
    resident_id,
    action_type,
    request_id=None,
    details="",
    result="SUCCESS",
):
    return safe_log_resident_activity(
        resident_id,
        action_type,
        details,
        reference_type="PROFILE_UPDATE_REQUEST",
        reference_id=request_id,
        result=result,
    )


def log_face_activity(
    resident_id,
    person_type,
    person_id,
    details="Face registration completed.",
    result="SUCCESS",
):
    return safe_log_resident_activity(
        resident_id,
        "FACE_REGISTERED",
        details,
        reference_type=person_type,
        reference_id=person_id,
        result=result,
    )


def log_announcement_activity(
    resident_id,
    announcement_id=None,
    details="Society announcement read.",
    mark_all=False,
    result="SUCCESS",
):
    """Log one announcement read action or a mark-all-read action."""

    action_type = (
        "ANNOUNCEMENTS_READ"
        if mark_all
        else "ANNOUNCEMENT_READ"
    )

    return safe_log_resident_activity(
        resident_id,
        action_type,
        details,
        reference_type="ANNOUNCEMENT",
        reference_id=announcement_id,
        result=result,
    )


def log_meeting_activity(
    resident_id,
    meeting_id,
    action_type="MEETING_RESPONSE",
    details="",
    result="SUCCESS",
):
    """Log a resident viewing or responding to a meeting invitation."""

    action_type = _normalise_action(action_type)

    if action_type not in {
        "MEETING_INVITATION_READ",
        "MEETING_RESPONSE",
    }:
        raise ValueError(
            "Meeting action must be MEETING_INVITATION_READ "
            "or MEETING_RESPONSE."
        )

    return safe_log_resident_activity(
        resident_id,
        action_type,
        details,
        reference_type="MEETING",
        reference_id=meeting_id,
        result=result,
    )


# Compatibility aliases for future Resident modules.
create_resident_activity = log_resident_activity
add_resident_activity = log_resident_activity
get_resident_activity_history = get_resident_activities
get_my_activities = get_resident_activities
get_my_activity_counts = resident_activity_counts

