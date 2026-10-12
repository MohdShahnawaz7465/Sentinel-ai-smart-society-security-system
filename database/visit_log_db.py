"""Visitor entry and exit log operations for Sentinel AI."""

from datetime import datetime

from database.create_database import get_connection
from database.society_session import begin_account_scope, get_current_society
from database.visit_scope import visitor_available, visit_condition, map_visit


# ==========================================================
# INTERNAL HELPERS
# ==========================================================

def current_time_text():
    return datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )


def clean_text(value, fallback=""):
    if value is None:
        return fallback

    value = str(value).strip()
    return value if value else fallback


def normalize_entry_status(status):
    """Normalize legacy entry status values to the canonical value IN."""

    normalized = clean_text(
        status,
        "IN"
    ).lower()

    if normalized in (
        "in",
        "inside"
    ):
        return "IN"

    raise ValueError(
        "A new visit log must use entry status IN."
    )


def table_columns(cursor, table_name):
    cursor.execute(
        f"PRAGMA table_info({table_name})"
    )

    return {
        row[1]
        for row in cursor.fetchall()
    }


def visitor_exists(cursor, visitor_id):
    if not visitor_available(cursor.connection, visitor_id):
        return False
    cursor.execute("""
        SELECT id
        FROM visitors
        WHERE id = ?
        LIMIT 1
    """, (visitor_id,))

    return cursor.fetchone() is not None


def visitor_has_open_visit(cursor, visitor_id):
    if not visitor_available(cursor.connection, visitor_id):
        return None
    cursor.execute("""
        SELECT id
        FROM visit_logs
        WHERE visitor_id = ?
          AND exit_time IS NULL
          AND LOWER(status) IN ('in', 'inside')
        ORDER BY id DESC
        LIMIT 1
    """, (visitor_id,))

    return cursor.fetchone()


# ==========================================================
# ADD VISIT LOG
# ==========================================================

def add_visit_log(
    visitor_id,
    flat_number,
    entry_time=None,
    status="IN",
    entry_gate="Main Gate"
):
    """Create one visitor entry record and return its log ID.

    Older calls that pass ``Inside`` remain accepted, but every new row is
    stored using the canonical status ``IN``.
    """

    try:
        visitor_id = int(visitor_id)
    except (TypeError, ValueError) as error:
        raise ValueError(
            "Visitor ID must be a valid integer."
        ) from error

    if visitor_id <= 0:
        raise ValueError(
            "Visitor ID must be greater than zero."
        )

    flat_number = clean_text(
        flat_number
    )

    if not flat_number:
        raise ValueError(
            "Flat number is required for a visit entry."
        )

    entry_time = clean_text(
        entry_time,
        current_time_text()
    )

    normalized_status = normalize_entry_status(
        status
    )

    entry_gate = clean_text(
        entry_gate,
        "Main Gate"
    )

    conn = get_connection()
    cursor = conn.cursor()

    try:
        # Serialize the duplicate check and INSERT so two gate actions cannot
        # create two open entries for the same visitor at the same time.
        society_id = begin_account_scope(conn)
        if society_id is None:
            raise ValueError('Select and unlock an active society before recording entry.')

        if not visitor_exists(
            cursor,
            visitor_id
        ):
            raise ValueError(
                "Visitor record was not found."
            )

        open_visit = visitor_has_open_visit(
            cursor,
            visitor_id
        )

        if open_visit:
            raise ValueError(
                f"Visitor is already inside under log ID {open_visit[0]}."
            )

        columns = table_columns(
            cursor,
            "visit_logs"
        )

        if "entry_gate" in columns:
            cursor.execute("""
                INSERT INTO visit_logs(
                    visitor_id,
                    flat_number,
                    entry_time,
                    exit_time,
                    status,
                    entry_gate
                )
                VALUES (?, ?, ?, NULL, ?, ?)
            """, (
                visitor_id,
                flat_number,
                entry_time,
                normalized_status,
                entry_gate
            ))
        else:
            cursor.execute("""
                INSERT INTO visit_logs(
                    visitor_id,
                    flat_number,
                    entry_time,
                    exit_time,
                    status
                )
                VALUES (?, ?, ?, NULL, ?)
            """, (
                visitor_id,
                flat_number,
                entry_time,
                normalized_status
            ))

        log_id = cursor.lastrowid
        map_visit(conn, society_id, visitor_id, log_id)
        conn.commit()
        return log_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# GET ALL VISIT LOGS
# ==========================================================

def get_all_visit_logs():
    """Return the legacy six-column rows expected by the current UI."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return []

        cursor.execute("""
            SELECT
                id,
                visitor_id,
                flat_number,
                entry_time,
                exit_time,
                status
            FROM visit_logs
 WHERE EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(visit_logs.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(visit_logs.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=visit_logs.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))))

            ORDER BY id DESC
        """, (*(()), society_id))

        return cursor.fetchall()

    finally:
        conn.close()


def get_detailed_visit_logs(limit=500):
    """Return visitor identity and gate details for upgraded screens."""

    try:
        limit = max(
            1,
            min(int(limit), 5000)
        )
    except (TypeError, ValueError):
        limit = 500

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return []

        columns = table_columns(
            cursor,
            "visit_logs"
        )

        entry_gate_column = (
            "log.entry_gate"
            if "entry_gate" in columns
            else "'Main Gate'"
        )

        exit_gate_column = (
            "log.exit_gate"
            if "exit_gate" in columns
            else "NULL"
        )

        cursor.execute(f"""
            SELECT
                log.id,
                log.visitor_id,
                visitor.name,
                visitor.phone,
                visitor.visitor_type,
                log.flat_number,
                log.entry_time,
                log.exit_time,
                log.status,
                {entry_gate_column} AS entry_gate,
                {exit_gate_column} AS exit_gate,
                visitor.image_path,
                visitor.vehicle_number
            FROM visit_logs log
            LEFT JOIN visitors visitor
              ON visitor.id = log.visitor_id
 WHERE EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(log.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(log.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(log.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(log.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=log.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(log.visitor_id AS TEXT)))))

            ORDER BY log.id DESC
            LIMIT ?
        """, (society_id, limit))

        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# GET VISIT LOG BY ID
# ==========================================================

def get_visit_log_by_id(log_id):
    """Return one legacy six-column visitor entry/exit record."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return None

        cursor.execute("""
            SELECT
                id,
                visitor_id,
                flat_number,
                entry_time,
                exit_time,
                status
            FROM visit_logs
            WHERE id = ?
        
 AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(visit_logs.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(visit_logs.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=visit_logs.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))))
""", (*((log_id,)), society_id))

        return cursor.fetchone()

    finally:
        conn.close()


# ==========================================================
# GET ACTIVE VISITS
# ==========================================================

def get_active_visits():
    """Return legacy rows for visitors currently inside."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return []

        cursor.execute("""
            SELECT
                id,
                visitor_id,
                flat_number,
                entry_time,
                exit_time,
                status
            FROM visit_logs
            WHERE LOWER(status) IN ('in', 'inside')
              AND exit_time IS NULL
 AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(visit_logs.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(visit_logs.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=visit_logs.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))))

            ORDER BY id DESC
        """, (*(()), society_id))

        return cursor.fetchall()

    finally:
        conn.close()


def get_active_visit_by_visitor(visitor_id):
    """Return the latest open visit belonging to one visitor."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return None

        cursor.execute("""
            SELECT
                id,
                visitor_id,
                flat_number,
                entry_time,
                exit_time,
                status
            FROM visit_logs
            WHERE visitor_id = ?
              AND LOWER(status) IN ('in', 'inside')
              AND exit_time IS NULL
 AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(visit_logs.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(visit_logs.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=visit_logs.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))))

            ORDER BY id DESC
            LIMIT 1
        """, (*((visitor_id,)), society_id))

        return cursor.fetchone()

    finally:
        conn.close()


# ==========================================================
# MARK VISITOR EXIT
# ==========================================================

def mark_exit(
    log_id,
    exit_time=None,
    exit_gate="Main Gate"
):
    """Close one active visit using canonical status OUT."""

    exit_time = clean_text(
        exit_time,
        current_time_text()
    )

    exit_gate = clean_text(
        exit_gate,
        "Main Gate"
    )

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return False



        columns = table_columns(
            cursor,
            "visit_logs"
        )

        if "exit_gate" in columns:
            cursor.execute("""
                UPDATE visit_logs
                SET exit_time = ?,
                    exit_gate = ?,
                    status = 'OUT'
                WHERE id = ?
                  AND exit_time IS NULL
                  AND LOWER(status) IN ('in', 'inside')
            
 AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(visit_logs.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(visit_logs.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=visit_logs.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))))
""", (*((
                exit_time,
                exit_gate,
                log_id
            )), society_id))
        else:
            cursor.execute("""
                UPDATE visit_logs
                SET exit_time = ?,
                    status = 'OUT'
                WHERE id = ?
                  AND exit_time IS NULL
                  AND LOWER(status) IN ('in', 'inside')
            
 AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(visit_logs.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(visit_logs.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=visit_logs.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))))
""", (*((
                exit_time,
                log_id
            )), society_id))

        exit_updated = cursor.rowcount
        conn.commit()
        return exit_updated > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def mark_visitor_exit(
    visitor_id,
    exit_time=None,
    exit_gate="Main Gate"
):
    """Close the latest open visit belonging to a visitor."""

    active_visit = get_active_visit_by_visitor(
        visitor_id
    )

    if active_visit is None:
        return False

    return mark_exit(
        log_id=active_visit[0],
        exit_time=exit_time,
        exit_gate=exit_gate
    )


# ==========================================================
# SEARCH VISIT LOGS
# ==========================================================

def search_visit_logs(keyword):
    """Search visit logs by visitor, flat, phone, vehicle, or date."""

    keyword = clean_text(
        keyword
    )

    if not keyword:
        return get_all_visit_logs()

    pattern = f"%{keyword}%"

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return []

        cursor.execute("""
            SELECT
                log.id,
                log.visitor_id,
                log.flat_number,
                log.entry_time,
                log.exit_time,
                log.status
            FROM visit_logs log
            LEFT JOIN visitors visitor
              ON visitor.id = log.visitor_id
            WHERE (CAST(log.id AS TEXT) LIKE ?
               OR CAST(log.visitor_id AS TEXT) LIKE ?
               OR log.flat_number LIKE ?
               OR log.entry_time LIKE ?
               OR log.exit_time LIKE ?
               OR log.status LIKE ?
               OR visitor.name LIKE ?
               OR visitor.phone LIKE ?
               OR visitor.vehicle_number LIKE ?
            ) AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(log.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(log.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(log.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(log.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=log.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(log.visitor_id AS TEXT)))))
            ORDER BY log.id DESC
        """, (*((pattern,) * 9), society_id))

        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# DELETE VISIT LOG
# ==========================================================

def delete_visit_log(log_id):
    """Delete only a completed visit; active security records are protected."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return False

        cursor.execute("""
            SELECT status, exit_time
            FROM visit_logs
            WHERE id = ?
        
 AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(visit_logs.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(visit_logs.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=visit_logs.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))))
""", (*((log_id,)), society_id))

        record = cursor.fetchone()

        if record is None:
            return False

        if (
            record[1] is None
            and clean_text(record[0]).lower()
                in ("in", "inside")
        ):
            raise ValueError(
                "An active visit cannot be deleted. Mark exit first."
            )

        cursor.execute("""
            DELETE FROM visit_logs
            WHERE id = ?
        
 AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(visit_logs.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(visit_logs.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=visit_logs.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))))
""", (*((log_id,)), society_id))

        deleted = cursor.rowcount
        if deleted:
            conn.execute("DELETE FROM sentinel_society_records WHERE table_name='visit_logs' AND record_key=? AND society_id=?", (str(log_id), society_id))
        conn.commit()
        return deleted > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# STATISTICS
# ==========================================================

def visit_count():
    """Return the total number of visit records."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0

        cursor.execute("""SELECT COUNT(*) FROM visit_logs
 WHERE EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(visit_logs.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(visit_logs.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=visit_logs.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))))
""", (*(()), society_id))
        return cursor.fetchone()[0]

    finally:
        conn.close()


def active_visit_count():
    """Return the number of visitors currently inside."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0

        cursor.execute("""
            SELECT COUNT(*)
            FROM visit_logs
            WHERE LOWER(status) IN ('in', 'inside')
              AND exit_time IS NULL
        
 AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(visit_logs.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(visit_logs.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=visit_logs.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))))
""", (*(()), society_id))

        return cursor.fetchone()[0]

    finally:
        conn.close()


def todays_visit_count():
    """Return visitor entries created today."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0

        cursor.execute("""
            SELECT COUNT(*)
            FROM visit_logs
            WHERE DATE(entry_time)
                = DATE('now', 'localtime')
        
 AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(visit_logs.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(visit_logs.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=visit_logs.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))))
""", (*(()), society_id))

        return cursor.fetchone()[0]

    finally:
        conn.close()


def todays_visitor_exit_count():
    """Return visitor exits completed today."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0

        cursor.execute("""
            SELECT COUNT(*)
            FROM visit_logs
            WHERE DATE(exit_time)
                = DATE('now', 'localtime')
        
 AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST(visit_logs.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST(visit_logs.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id=visit_logs.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT)))))
""", (*(()), society_id))

        return cursor.fetchone()[0]

    finally:
        conn.close()
