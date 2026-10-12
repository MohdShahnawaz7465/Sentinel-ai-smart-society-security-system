"""Compatibility database helpers for Sentinel AI.

Older UI modules import visitor and dashboard functions from this module.
The canonical visitor rules now live in ``database.visitor_db``.  These
wrappers keep old imports working while avoiding a second conflicting copy
of the gate-entry logic.
"""

from database.create_database import get_connection
from database.guest_pass_scope import admit_guest_on
from database.society_session import begin_account_scope, get_current_society
from database.visit_request_scope import child_condition, latest_request_on, require_request_review
from database.visitor_db import (
    allow_visitor_entry as _allow_visitor_entry,
    get_visitor_by_id as _get_visitor_by_id,
    total_residents as _total_residents,
    total_visitors as _total_visitors,
    visitors_inside as _visitors_inside,
    visitors_outside as _visitors_outside,
    todays_entries as _todays_entries,
    todays_exits as _todays_exits
)


# ==========================================================
# INTERNAL HELPERS
# ==========================================================

def _clean(value):
    if value is None:
        return ""
    return str(value).strip()


def _table_columns(cursor, table_name):
    cursor.execute(
        f"PRAGMA table_info({table_name})"
    )
    return {
        row[1]
        for row in cursor.fetchall()
    }


def _active_guest_pass(visitor_id):
    """Return the latest active, non-expired pass for a Guest."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return None

        columns = _table_columns(
            cursor,
            "guest_pass_history"
        )

        expiry_expression = "0"

        if "expiry_time" in columns:
            expiry_expression = """
                CASE
                    WHEN expiry_time IS NOT NULL
                     AND datetime(expiry_time)
                         < datetime('now', 'localtime')
                    THEN 1
                    ELSE 0
                END
            """

        scope_condition = child_condition('guest_pass_history','guest_pass_history')
        parameters = [visitor_id, society_id]
        if 'request_id' in columns:
            scope_condition += """ AND (guest_pass_history.request_id IS NULL OR EXISTS (
                SELECT 1 FROM visitor_visit_requests req WHERE req.id=guest_pass_history.request_id
                  AND req.visitor_id=guest_pass_history.visitor_id
                  AND LOWER(TRIM(req.flat_number))=LOWER(TRIM(guest_pass_history.flat_number))
                  AND """ + child_condition('visitor_visit_requests','req') + "))"
            parameters.append(society_id)

        cursor.execute(f"""
            SELECT
                id,
                pass_status,
                {expiry_expression} AS is_expired
            FROM guest_pass_history
            WHERE visitor_id = ?
              AND {scope_condition}
            ORDER BY id DESC
            LIMIT 1
        """, tuple(parameters))

        return cursor.fetchone()

    finally:
        conn.close()


def _expire_guest_pass(pass_id):
    """Mark an expired pass without changing USED or REVOKED passes."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0

        cursor.execute(f"""
            UPDATE guest_pass_history
            SET pass_status = 'EXPIRED'
            WHERE id = ?
              AND UPPER(COALESCE(pass_status, '')) = 'ACTIVE'
              AND {child_condition('guest_pass_history','guest_pass_history')}
        """, (pass_id, society_id))

        updated = cursor.rowcount
        conn.commit()
        return updated

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# SEARCH VISITOR USING QR ID
# ==========================================================

def search_visitor_by_qr(visitor_id):
    """Return the current visitor row for a decoded QR visitor ID."""

    try:
        visitor_id = int(visitor_id)
    except (TypeError, ValueError):
        return None

    return _get_visitor_by_id(visitor_id)


# ==========================================================
# ALLOW APPROVED VISITOR ENTRY
# ==========================================================

def allow_visitor_entry(visitor):
    """Atomically consume Guest Passes; retain canonical non-Guest entry rules.

    Return contract retained for ``ui/visitor_verify_popup.py``:

    ``(status_code, detail)``
    """

    if visitor is None:
        return "INVALID", None

    try:
        visitor_id = int(visitor[0])
    except (TypeError, ValueError, IndexError):
        return "INVALID", None

    # Reload the row so a stale QR-popup tuple cannot bypass a status,
    # approval, blacklist, or profile update made after the popup opened.
    current_visitor = _get_visitor_by_id(
        visitor_id
    )

    if current_visitor is None:
        return "INVALID", None

    visitor_type = _clean(
        current_visitor[4]
    ).lower()

    # A Guest popup must not become a permanent-visitor entry route after
    # a concurrent profile-type edit.
    if len(visitor) > 4 and _clean(visitor[4]).lower() == "guest" and visitor_type != "guest":
        return "INVALID", None

    # A one-time Guest must have a usable pass. Permanent service visitors
    # are governed by their face registration and resident approval.
    if visitor_type == "guest":
        conn = get_connection()
        try:
            result = admit_guest_on(conn, visitor_id)
            conn.commit()
            return result
        except Exception as error:
            conn.rollback()
            print("Guest entry error:", error)
            return "ERROR", str(error)
        finally:
            conn.close()

    # Registration status, resident approval, blacklist, duplicate entry,
    # entry gate and visit-log insertion are all handled in one canonical
    # database function.
    return _allow_visitor_entry(
        current_visitor
    )


# ==========================================================
# APPROVAL WORKFLOW HELPERS
# ==========================================================

def _latest_request_id(cursor, visitor_id):

    return latest_request_on(cursor.connection, visitor_id)


def approve_visitor(
    visitor_id,
    approved_by,
    request_id=None
):
    """Approve the visitor and matching request in one transaction."""

    approved_by = _clean(approved_by)

    if not approved_by:
        raise ValueError(
            "Approved-by value is required."
        )

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            raise PermissionError('Select and unlock an active society before reviewing requests.')

        cursor.execute("""
            SELECT id, status
            FROM visitors
            WHERE id = ?
        """, (visitor_id,))

        visitor = cursor.fetchone()

        if visitor is None:
            raise ValueError(
                "Visitor was not found."
            )

        if _clean(visitor[1]).lower() != "registered":
            raise ValueError(
                "Visitor registration must be completed before approval."
            )

        if request_id is None:
            request_id = _latest_request_id(
                cursor,
                visitor_id
            )

        if request_id is None:
            raise ValueError(
                "No visit request was found for this visitor."
            )

        cursor.execute("""
            SELECT id
            FROM visitor_visit_requests
            WHERE id = ?
              AND visitor_id = ?
        """, (request_id, visitor_id))

        if cursor.fetchone() is None:
            raise ValueError(
                "The visit request does not belong to this visitor."
            )

        require_request_review(conn, request_id, visitor_id)
        conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('visitors',?,?)", (str(visitor_id),society_id))
        conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('visitor_visit_requests',?,?)", (str(request_id),society_id))

        request_columns = _table_columns(
            cursor,
            "visitor_visit_requests"
        )

        if "rejection_reason" in request_columns:
            cursor.execute("""
                UPDATE visitor_visit_requests
                SET approval_status = 'APPROVED',
                    approved_by = ?,
                    approval_time = datetime('now', 'localtime'),
                    rejection_reason = NULL
                WHERE id = ?
                  AND visitor_id = ?
                  AND UPPER(approval_status) = 'PENDING'
            """, (
                approved_by,
                request_id,
                visitor_id
            ))
        else:
            cursor.execute("""
                UPDATE visitor_visit_requests
                SET approval_status = 'APPROVED',
                    approved_by = ?,
                    approval_time = datetime('now', 'localtime')
                WHERE id = ?
                  AND visitor_id = ?
                  AND UPPER(approval_status) = 'PENDING'
            """, (
                approved_by,
                request_id,
                visitor_id
            ))

        request_updated = cursor.rowcount

        cursor.execute("""
            UPDATE visitors
            SET approval_status = 'APPROVED',
                approved_by = ?,
                approval_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (
            approved_by,
            visitor_id
        ))

        visitor_updated = cursor.rowcount

        if not request_updated or not visitor_updated:
            raise RuntimeError(
                "Visitor approval records were not updated."
            )

        conn.commit()

        return True

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def reject_visitor(
    visitor_id,
    approved_by,
    reason="",
    request_id=None
):
    """Reject the visitor and matching request in one transaction."""

    approved_by = _clean(approved_by)
    reason = _clean(reason)

    if not approved_by:
        raise ValueError(
            "Reviewed-by value is required."
        )

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            raise PermissionError('Select and unlock an active society before reviewing requests.')

        cursor.execute("""
            SELECT id
            FROM visitors
            WHERE id = ?
        """, (visitor_id,))

        if cursor.fetchone() is None:
            raise ValueError(
                "Visitor was not found."
            )

        if request_id is None:
            request_id = _latest_request_id(
                cursor,
                visitor_id
            )

        if request_id is None:
            raise ValueError(
                "No visit request was found for this visitor."
            )

        cursor.execute("""
            SELECT id
            FROM visitor_visit_requests
            WHERE id = ?
              AND visitor_id = ?
        """, (request_id, visitor_id))

        if cursor.fetchone() is None:
            raise ValueError(
                "The visit request does not belong to this visitor."
            )

        require_request_review(conn, request_id, visitor_id)
        conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('visitors',?,?)", (str(visitor_id),society_id))
        conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('visitor_visit_requests',?,?)", (str(request_id),society_id))

        request_columns = _table_columns(
            cursor,
            "visitor_visit_requests"
        )

        if "rejection_reason" in request_columns:
            cursor.execute("""
                UPDATE visitor_visit_requests
                SET approval_status = 'REJECTED',
                    approved_by = ?,
                    approval_time = datetime('now', 'localtime'),
                    rejection_reason = ?
                WHERE id = ?
                  AND visitor_id = ?
                  AND UPPER(approval_status) = 'PENDING'
            """, (
                approved_by,
                reason,
                request_id,
                visitor_id
            ))
        else:
            cursor.execute("""
                UPDATE visitor_visit_requests
                SET approval_status = 'REJECTED',
                    approved_by = ?,
                    approval_time = datetime('now', 'localtime')
                WHERE id = ?
                  AND visitor_id = ?
                  AND UPPER(approval_status) = 'PENDING'
            """, (
                approved_by,
                request_id,
                visitor_id
            ))

        request_updated = cursor.rowcount

        cursor.execute("""
            UPDATE visitors
            SET approval_status = 'REJECTED',
                approved_by = ?,
                approval_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (
            approved_by,
            visitor_id
        ))

        visitor_updated = cursor.rowcount

        if not request_updated or not visitor_updated:
            raise RuntimeError(
                "Visitor rejection records were not updated."
            )

        conn.commit()
        return True

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# DASHBOARD STATISTICS
# ==========================================================

def total_residents():
    return _total_residents()


def total_visitors():
    return _total_visitors()


def visitor_count():
    """Backward-compatible alias used by older visitor pages."""
    return _total_visitors()


def visitors_inside():
    return _visitors_inside()


def visitors_outside():
    return _visitors_outside()


def todays_entries():
    return _todays_entries()


def todays_exits():
    return _todays_exits()
