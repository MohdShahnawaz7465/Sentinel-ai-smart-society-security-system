"""Society Manager audit-history query and retention helpers.

Project destination:
    database/admin_activity_db.py
"""

from datetime import datetime

from database.create_database import get_connection
from database.society_admin_account_db import log_admin_activity
from database.manager_scope import activity_condition, begin_manager_write, cleanup_manager_activity_maps


ACTIVITY_COLUMNS = """
    l.id,
    l.admin_id,
    COALESCE(NULLIF(l.admin_name, ''), a.full_name, 'Unknown Manager'),
    l.action_type,
    l.action_details,
    l.target_type,
    l.target_id,
    l.result,
    l.event_time
"""

VALID_RESULTS = {
    "SUCCESS",
    "FAILED",
    "DENIED",
    "CANCELLED",
    "INFO",
}


# ==========================================================
# NORMALISATION
# ==========================================================

def _clean(value):
    return str(value or "").strip()


def _normalise_result(result):
    result = _clean(result or "SUCCESS").upper()
    if result not in VALID_RESULTS:
        raise ValueError(
            "Result must be SUCCESS, FAILED, DENIED, CANCELLED, or INFO."
        )
    return result


def _normalise_action(action_type):
    action_type = _clean(action_type).upper().replace(" ", "_")
    if not action_type:
        raise ValueError("Action type is required.")
    return action_type


def _normalise_date(date_value, field_name):
    date_value = _clean(date_value)
    if not date_value:
        return None
    try:
        datetime.strptime(date_value, "%Y-%m-%d")
    except ValueError as error:
        raise ValueError(f"{field_name} must use YYYY-MM-DD format.") from error
    return date_value


# ==========================================================
# READ ONE ACTIVITY
# ==========================================================

def get_admin_activity_by_id(activity_id):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT {ACTIVITY_COLUMNS}
            FROM admin_activity_logs l
            LEFT JOIN society_admins a
                ON a.id = l.admin_id
            WHERE l.id = ? AND {activity_condition("l")}
        """, (activity_id,))
        return cursor.fetchone()
    finally:
        conn.close()


# ==========================================================
# FILTERED ACTIVITY HISTORY
# ==========================================================

def get_admin_activities(
    admin_id=None,
    action_type="ALL",
    result="ALL",
    keyword="",
    date_from=None,
    date_to=None,
    limit=500,
):
    """Return newest Manager audit records using combined filters."""
    action_type = _clean(action_type or "ALL").upper()
    result = _clean(result or "ALL").upper()
    keyword = _clean(keyword)
    date_from = _normalise_date(date_from, "Date From")
    date_to = _normalise_date(date_to, "Date To")

    if date_from and date_to and date_from > date_to:
        raise ValueError("Date From cannot be later than Date To.")
    if action_type != "ALL":
        action_type = _normalise_action(action_type)
    if result != "ALL":
        result = _normalise_result(result)

    query = f"""
        SELECT {ACTIVITY_COLUMNS}
        FROM admin_activity_logs l
        LEFT JOIN society_admins a
            ON a.id = l.admin_id
        WHERE {activity_condition("l")}
    """
    parameters = []

    if admin_id is not None:
        query += " AND l.admin_id = ?"
        parameters.append(admin_id)

    if action_type != "ALL":
        query += " AND UPPER(l.action_type) = ?"
        parameters.append(action_type)

    if result != "ALL":
        query += " AND UPPER(l.result) = ?"
        parameters.append(result)

    if keyword:
        pattern = f"%{keyword}%"
        query += """
            AND (
                l.admin_name LIKE ?
                OR a.full_name LIKE ?
                OR l.action_type LIKE ?
                OR l.action_details LIKE ?
                OR l.target_type LIKE ?
                OR CAST(l.target_id AS TEXT) LIKE ?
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


def get_all_admin_activities(limit=500):
    return get_admin_activities(limit=limit)


def get_admin_activity_history(admin_id, limit=500):
    return get_admin_activities(admin_id=admin_id, limit=limit)


def search_admin_activities(keyword, limit=500):
    return get_admin_activities(keyword=keyword, limit=limit)


def get_todays_admin_activities(limit=500):
    today = datetime.now().strftime("%Y-%m-%d")
    return get_admin_activities(date_from=today, date_to=today, limit=limit)


# ==========================================================
# AVAILABLE ACTION TYPES
# ==========================================================

def get_admin_action_types():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT DISTINCT UPPER(action_type)
            FROM admin_activity_logs
            WHERE {activity_condition()} AND action_type IS NOT NULL
              AND TRIM(action_type) != ''
            ORDER BY UPPER(action_type)
        """)
        return [row[0] for row in cursor.fetchall()]
    finally:
        conn.close()


# ==========================================================
# STATISTICS
# ==========================================================

def admin_activity_counts():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        row = cursor.execute(f"""
            SELECT
                COUNT(*),
                SUM(CASE
                    WHEN DATE(event_time) = DATE('now', 'localtime')
                    THEN 1 ELSE 0
                END),
                SUM(CASE
                    WHEN UPPER(result) = 'SUCCESS'
                    THEN 1 ELSE 0
                END),
                SUM(CASE
                    WHEN UPPER(result) = 'FAILED'
                    THEN 1 ELSE 0
                END),
                SUM(CASE
                    WHEN UPPER(result) = 'DENIED'
                    THEN 1 ELSE 0
                END),
                SUM(CASE
                    WHEN UPPER(action_type) = 'LOGIN'
                    THEN 1 ELSE 0
                END)
            FROM admin_activity_logs
            WHERE {activity_condition()}
        """).fetchone()

        return {
            "ALL": int(row[0] or 0),
            "TODAY": int(row[1] or 0),
            "SUCCESS": int(row[2] or 0),
            "FAILED": int(row[3] or 0),
            "DENIED": int(row[4] or 0),
            "LOGIN": int(row[5] or 0),
        }
    finally:
        conn.close()


def total_admin_activities():
    return admin_activity_counts()["ALL"]


def todays_admin_activity_count():
    return admin_activity_counts()["TODAY"]


# ==========================================================
# CONTROLLED RETENTION
# ==========================================================

def delete_admin_activity(activity_id):
    """Delete one audit record after confirmation in the administrator UI."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        begin_manager_write(conn)
        cursor.execute(
            f"DELETE FROM admin_activity_logs WHERE id = ? AND {activity_condition()}",
            (activity_id,),
        )
        changed = cursor.rowcount
        cleanup_manager_activity_maps(conn)
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_admin_activities_before(date_value):
    """Delete records strictly older than an ISO date."""
    cutoff = _normalise_date(date_value, "Cutoff Date")
    if cutoff is None:
        raise ValueError("Cutoff Date is required.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        begin_manager_write(conn)
        cursor.execute(f"""
            DELETE FROM admin_activity_logs
            WHERE {activity_condition()} AND DATE(event_time) < DATE(?)
        """, (cutoff,))
        changed = cursor.rowcount
        cleanup_manager_activity_maps(conn)
        conn.commit()
        return changed
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def clear_admin_activity_history(admin_id):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        begin_manager_write(conn)
        cursor.execute(
            f"DELETE FROM admin_activity_logs WHERE admin_id = ? AND {activity_condition()}",
            (admin_id,),
        )
        changed = cursor.rowcount
        cleanup_manager_activity_maps(conn)
        conn.commit()
        return changed
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# Compatibility names used by future pages.
create_admin_activity = log_admin_activity
add_admin_activity = log_admin_activity
get_society_admin_activities = get_admin_activities
get_society_admin_activity_counts = admin_activity_counts
delete_activities_before = delete_admin_activities_before
