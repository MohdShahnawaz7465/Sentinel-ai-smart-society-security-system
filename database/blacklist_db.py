"""Centralized visitor blacklist database services for Sentinel AI."""

from datetime import datetime

from database.create_database import get_connection
from database.society_session import begin_account_scope, get_current_society
from database.visitor_scope import begin_visitor_scope, record_condition
from database.blacklist_scope import (
    blacklist_condition, begin_blacklist_record, validate_blacklist_children, map_blacklist,
)


# ==========================================================
# CONSTANTS
# ==========================================================

ACTIVE_STATUS = "ACTIVE"
INACTIVE_STATUS = "INACTIVE"
VALID_STATUSES = (ACTIVE_STATUS, INACTIVE_STATUS)
DEFAULT_BLOCKED_BY = "Security Admin"


# ==========================================================
# INTERNAL HELPERS
# ==========================================================

def _clean_text(value, default=None):
    if value is None:
        return default

    value = str(value).strip()
    return value if value else default


def _normalize_visitor_id(visitor_id):
    try:
        normalized = int(visitor_id)
    except (TypeError, ValueError) as error:
        raise ValueError("visitor_id must be an integer") from error

    if normalized <= 0:
        raise ValueError("visitor_id must be greater than zero")

    return normalized


def _normalize_record_id(record_id):
    try:
        normalized = int(record_id)
    except (TypeError, ValueError) as error:
        raise ValueError("blacklist record ID must be an integer") from error

    if normalized <= 0:
        raise ValueError("blacklist record ID must be greater than zero")

    return normalized


def _normalize_status(status):
    normalized = _clean_text(status, ACTIVE_STATUS).upper()

    if normalized not in VALID_STATUSES:
        raise ValueError("Blacklist status must be ACTIVE or INACTIVE")

    return normalized


def _normalize_limit(limit, default=200, maximum=500):
    try:
        normalized = int(limit)
    except (TypeError, ValueError):
        normalized = default

    if normalized < 1:
        normalized = default

    return min(normalized, maximum)


def _blacklist_columns(cursor):
    cursor.execute("PRAGMA table_info(blacklist)")
    return {row[1] for row in cursor.fetchall()}


def _visitor_exists(cursor, visitor_id):
    cursor.execute(f"""
        SELECT
            id,
            name,
            phone,
            visitor_type,
            visiting_flat,
            image_path,
            status
        FROM visitors
        WHERE id = ?
          AND {record_condition("visitors")}
        LIMIT 1
    """, (visitor_id, get_current_society()))

    return cursor.fetchone()


def _active_status_condition(cursor, alias="b"):
    columns = _blacklist_columns(cursor)

    if "status" in columns:
        return f"UPPER(COALESCE({alias}.status, 'ACTIVE')) = 'ACTIVE'"

    return "1 = 1"


def _notify_blacklist_change(
    flat_number,
    visitor_name,
    notification_type,
    title,
    message,
    record_id
):
    """Notify the target resident without invalidating blacklist changes."""

    if not flat_number:
        return None

    try:
        from database.resident_notification_db import notify_resident_by_flat

        return notify_resident_by_flat(
            flat_number=flat_number,
            notification_type=notification_type,
            title=title,
            message=message,
            reference_type="BLACKLIST",
            reference_id=record_id
        )

    except Exception as error:
        print(
            f"Blacklist notification error for {visitor_name}:",
            error
        )
        return None


# ==========================================================
# ADD VISITOR TO BLACKLIST
# ==========================================================

def add_to_blacklist(
    visitor_id,
    reason,
    blocked_by=DEFAULT_BLOCKED_BY,
    blocked_date=None,
    notify_resident=True
):
    """
    Add a visitor to the active blacklist and return the record ID.

    If an inactive history record already exists, the newest record is
    reactivated instead of creating unnecessary duplicate history rows.
    """

    visitor_id = _normalize_visitor_id(visitor_id)
    reason = _clean_text(reason)
    blocked_by = _clean_text(blocked_by, DEFAULT_BLOCKED_BY)

    if not reason:
        raise ValueError("A blacklist reason is required")

    blocked_date = _clean_text(
        blocked_date,
        datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    )

    conn = get_connection()
    cursor = conn.cursor()

    visitor = None
    record_id = None

    try:
        society_id = begin_visitor_scope(conn, visitor_id)
        if society_id is None:
            raise ValueError("Visitor is unavailable in the selected active society.")
        validate_blacklist_children(conn, visitor_id)
        visitor = _visitor_exists(cursor, visitor_id)

        if visitor is None:
            raise ValueError(f"Visitor ID {visitor_id} was not found")

        columns = _blacklist_columns(cursor)
        active_condition = _active_status_condition(cursor)

        cursor.execute(f"""
            SELECT id
            FROM blacklist b
            WHERE b.visitor_id = ?
              AND {active_condition}
              AND {blacklist_condition()}
            ORDER BY b.id DESC
            LIMIT 1
        """, (visitor_id, society_id))

        active_record = cursor.fetchone()

        if active_record:
            raise ValueError(
                f"{visitor[1]} is already actively blacklisted"
            )

        cursor.execute(f"""
            SELECT b.id
            FROM blacklist b
            WHERE b.visitor_id = ? AND {blacklist_condition()}
            ORDER BY b.id DESC LIMIT 1
        """, (visitor_id, society_id))

        previous_record = cursor.fetchone()

        if previous_record and "status" in columns:
            assignments = [
                "reason = ?",
                "blocked_date = ?",
                "status = 'ACTIVE'",
            ]
            parameters = [reason, blocked_date]

            if "blocked_by" in columns:
                assignments.append("blocked_by = ?")
                parameters.append(blocked_by)

            parameters.append(previous_record[0])

            cursor.execute(f"""
                UPDATE blacklist
                SET {', '.join(assignments)}
                WHERE id = ?
            """, tuple(parameters))

            record_id = previous_record[0]

        else:
            values = {
                "visitor_id": visitor_id,
                "reason": reason,
                "blocked_date": blocked_date,
                "blocked_by": blocked_by,
                "status": ACTIVE_STATUS,
            }

            usable_columns = [
                column for column in values
                if column in columns
            ]

            cursor.execute(
                f"INSERT INTO blacklist "
                f"({', '.join(usable_columns)}) "
                f"VALUES ({', '.join('?' for _ in usable_columns)})",
                tuple(values[column] for column in usable_columns)
            )

            record_id = cursor.lastrowid

        map_blacklist(conn, society_id, record_id)
        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    if notify_resident and visitor:
        _notify_blacklist_change(
            flat_number=visitor[4],
            visitor_name=visitor[1],
            notification_type="SECURITY_ALERT",
            title="Visitor blacklisted",
            message=(
                f"{visitor[1]} has been blocked from entry. "
                f"Reason: {reason}"
            ),
            record_id=record_id
        )

    return record_id


# ==========================================================
# GET ONE BLACKLIST RECORD
# ==========================================================

def get_blacklist_record(record_id):
    """Return one detailed blacklist row by blacklist record ID."""

    record_id = _normalize_record_id(record_id)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        columns = _blacklist_columns(cursor)
        blocked_by_expression = 'b.blocked_by' if 'blocked_by' in columns else "'Security Admin'"
        status_expression = "COALESCE(b.status, 'ACTIVE')" if 'status' in columns else "'ACTIVE'"
        society_id = begin_account_scope(conn)
        if society_id is None:
            return None
        cursor.execute(f"""
            SELECT
                b.id,
                b.visitor_id,
                v.name,
                v.phone,
                v.visitor_type,
                v.visiting_flat,
                b.reason,
                b.blocked_date,
                {blocked_by_expression},
                {status_expression},
                v.image_path,
                v.company,
                v.vehicle_number,
                v.email
            FROM blacklist b
            JOIN visitors v ON v.id = b.visitor_id
            WHERE b.id = ? AND {blacklist_condition()}
            LIMIT 1
        """, (record_id, society_id))

        return cursor.fetchone()

    finally:
        conn.close()


# ==========================================================
# GET BLACKLIST RECORD BY VISITOR
# ==========================================================

def get_blacklist_by_visitor(visitor_id, active_only=False):
    visitor_id = _normalize_visitor_id(visitor_id)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        columns = _blacklist_columns(cursor)
        blocked_by_expression = 'b.blocked_by' if 'blocked_by' in columns else "'Security Admin'"
        status_expression = "COALESCE(b.status, 'ACTIVE')" if 'status' in columns else "'ACTIVE'"
        society_id = begin_account_scope(conn)
        if society_id is None:
            return None
        condition = ""

        if active_only:
            condition = f"AND {_active_status_condition(cursor)}"

        cursor.execute(f"""
            SELECT
                b.id,
                b.visitor_id,
                v.name,
                v.phone,
                v.visitor_type,
                v.visiting_flat,
                b.reason,
                b.blocked_date,
                {blocked_by_expression},
                {status_expression},
                v.image_path,
                v.company,
                v.vehicle_number,
                v.email
            FROM blacklist b
            JOIN visitors v ON v.id = b.visitor_id
            WHERE b.visitor_id = ? AND {blacklist_condition()}
            {condition}
            ORDER BY b.id DESC
            LIMIT 1
        """, (visitor_id, society_id))

        return cursor.fetchone()

    finally:
        conn.close()


# ==========================================================
# CHECK ACTIVE BLACKLIST
# ==========================================================

def is_blacklisted(visitor_id):
    """Return (True, reason) for an active blacklist, otherwise (False, None)."""

    record = get_blacklist_by_visitor(visitor_id, active_only=True)

    if record:
        return True, record[6]

    return False, None


# ==========================================================
# GET ALL / SEARCH BLACKLIST
# ==========================================================

def get_all_blacklisted_visitors(
    status="ALL",
    keyword="",
    limit=200
):
    """
    Return detailed rows in the same stable order as get_blacklist_record().
    """

    normalized_status = _clean_text(status, "ALL").upper()

    if normalized_status not in ("ALL", *VALID_STATUSES):
        raise ValueError("status must be ALL, ACTIVE, or INACTIVE")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        columns = _blacklist_columns(cursor)
        blocked_by_expression = 'b.blocked_by' if 'blocked_by' in columns else "'Security Admin'"
        status_expression = "COALESCE(b.status, 'ACTIVE')" if 'status' in columns else "'ACTIVE'"
        society_id = begin_account_scope(conn)
        if society_id is None:
            return []
        conditions = [blacklist_condition()]
        parameters = [society_id]

        if normalized_status != "ALL":
            conditions.append(
                f"UPPER({status_expression}) = ?"
            )
            parameters.append(normalized_status)

        keyword = _clean_text(keyword, "")

        if keyword:
            search_value = f"%{keyword}%"
            conditions.append(f"""
                (
                    v.name LIKE ?
                    OR v.phone LIKE ?
                    OR v.visitor_type LIKE ?
                    OR v.visiting_flat LIKE ?
                    OR v.vehicle_number LIKE ?
                    OR b.reason LIKE ?
                    OR {blocked_by_expression} LIKE ?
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
            SELECT
                b.id,
                b.visitor_id,
                v.name,
                v.phone,
                v.visitor_type,
                v.visiting_flat,
                b.reason,
                b.blocked_date,
                {blocked_by_expression},
                {status_expression},
                v.image_path,
                v.company,
                v.vehicle_number,
                v.email
            FROM blacklist b
            JOIN visitors v ON v.id = b.visitor_id
            {where_sql}
            ORDER BY b.id DESC
            LIMIT ?
        """, tuple(parameters))

        return cursor.fetchall()

    finally:
        conn.close()


def search_blacklist(keyword, status="ALL", limit=200):
    return get_all_blacklisted_visitors(
        status=status,
        keyword=keyword,
        limit=limit
    )


# ==========================================================
# CHANGE BLACKLIST STATUS
# ==========================================================

def update_blacklist_status(
    record_id,
    status,
    changed_by=DEFAULT_BLOCKED_BY,
    notify_resident=True
):
    """Activate or deactivate one blacklist record without deleting history."""

    record_id = _normalize_record_id(record_id)
    normalized_status = _normalize_status(status)
    changed_by = _clean_text(changed_by, DEFAULT_BLOCKED_BY)

    conn = get_connection()
    cursor = conn.cursor()

    visitor = None

    try:
        society_id = begin_blacklist_record(conn, record_id)
        if society_id is None:
            return False
        cursor.execute("""
            SELECT
                b.visitor_id,
                v.name,
                v.visiting_flat,
                b.reason
            FROM blacklist b
            JOIN visitors v ON v.id = b.visitor_id
            WHERE b.id = ?
            LIMIT 1
        """, (record_id,))

        visitor = cursor.fetchone()

        if visitor is None:
            return False

        if "status" not in _blacklist_columns(cursor):
            if normalized_status == INACTIVE_STATUS:
                raise ValueError("Blacklist status column is required to deactivate history safely.")
            return False
        if normalized_status == ACTIVE_STATUS:
            validate_blacklist_children(conn, visitor[0])
            other = cursor.execute(f"""SELECT b.id FROM blacklist b
                WHERE b.visitor_id=? AND b.id<>? AND {_active_status_condition(cursor)}
                  AND {blacklist_condition()} LIMIT 1""", (visitor[0],record_id,society_id)).fetchone()
            if other:
                raise ValueError("Visitor already has another active blacklist record.")

        assignments = ["status = ?"]
        parameters = [normalized_status]
        columns = _blacklist_columns(cursor)

        if normalized_status == ACTIVE_STATUS:
            assignments.append("blocked_date = ?")
            parameters.append(
                datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            )

            if "blocked_by" in columns:
                assignments.append("blocked_by = ?")
                parameters.append(changed_by)

        parameters.append(record_id)

        cursor.execute(f"""
            UPDATE blacklist
            SET {', '.join(assignments)}
            WHERE id = ?
        """, tuple(parameters))

        changed = cursor.rowcount > 0
        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    if changed and notify_resident and visitor:
        active = normalized_status == ACTIVE_STATUS

        _notify_blacklist_change(
            flat_number=visitor[2],
            visitor_name=visitor[1],
            notification_type="SECURITY_ALERT",
            title=(
                "Visitor blacklist activated"
                if active
                else "Visitor removed from blacklist"
            ),
            message=(
                f"{visitor[1]} is now blocked from entry. "
                f"Reason: {visitor[3]}"
                if active
                else f"{visitor[1]} is no longer actively blacklisted."
            ),
            record_id=record_id
        )

    return changed


def deactivate_blacklist(
    record_id,
    changed_by=DEFAULT_BLOCKED_BY,
    notify_resident=True
):
    return update_blacklist_status(
        record_id,
        INACTIVE_STATUS,
        changed_by,
        notify_resident
    )


def reactivate_blacklist(
    record_id,
    changed_by=DEFAULT_BLOCKED_BY,
    notify_resident=True
):
    return update_blacklist_status(
        record_id,
        ACTIVE_STATUS,
        changed_by,
        notify_resident
    )


# ==========================================================
# UPDATE BLACKLIST REASON
# ==========================================================

def update_blacklist_reason(record_id, reason, blocked_by=None):
    record_id = _normalize_record_id(record_id)
    reason = _clean_text(reason)

    if not reason:
        raise ValueError("A blacklist reason is required")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_blacklist_record(conn, record_id)
        if society_id is None:
            return False
        assignments = ["reason = ?"]
        parameters = [reason]

        if blocked_by and "blocked_by" in _blacklist_columns(cursor):
            assignments.append("blocked_by = ?")
            parameters.append(_clean_text(blocked_by))

        parameters.append(record_id)

        cursor.execute(f"""
            UPDATE blacklist
            SET {', '.join(assignments)}
            WHERE id = ?
        """, tuple(parameters))

        changed = cursor.rowcount > 0
        conn.commit()
        return changed

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# COUNTS
# ==========================================================

def blacklist_counts():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return {"ALL": 0, "ACTIVE": 0, "INACTIVE": 0}
        columns = _blacklist_columns(cursor)
        status_expression = "COALESCE(b.status, 'ACTIVE')" if 'status' in columns else "'ACTIVE'"
        cursor.execute(f"""
            SELECT
                COUNT(*),
                SUM(
                    CASE
                        WHEN UPPER({status_expression}) = 'ACTIVE'
                        THEN 1 ELSE 0
                    END
                ),
                SUM(
                    CASE
                        WHEN UPPER({status_expression}) = 'INACTIVE'
                        THEN 1 ELSE 0
                    END
                )
            FROM blacklist b WHERE {blacklist_condition()}
        """, (society_id,))

        row = cursor.fetchone() or (0, 0, 0)

        return {
            "ALL": row[0] or 0,
            "ACTIVE": row[1] or 0,
            "INACTIVE": row[2] or 0,
        }

    finally:
        conn.close()


def total_blacklisted(active_only=True):
    counts = blacklist_counts()
    return counts["ACTIVE"] if active_only else counts["ALL"]

