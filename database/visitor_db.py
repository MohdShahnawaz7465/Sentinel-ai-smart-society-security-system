"""Database operations for Sentinel AI visitors.

This module keeps the function names used by older pages while providing
the complete visitor registration, approval, entry, exit, and CRUD workflow.
"""

from datetime import datetime

from database.create_database import get_connection
from database.society_session import begin_account_scope
from database.visit_scope import visit_condition
from database.visitor_scope import (
    record_condition, begin_visitor_scope, map_new_visitor, duplicate_on_connection,
    guard_visitor_delete, cleanup_deleted_visitor_maps,
)


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _clean(value):
    if value is None:
        return ""
    return str(value).strip()


def _column_exists(cursor, table_name, column_name):
    cursor.execute(f"PRAGMA table_info({table_name})")
    return any(row[1] == column_name for row in cursor.fetchall())


# ==========================================================
# ADD VISITOR
# ==========================================================

def add_visitor(
    name,
    phone="",
    company="",
    visitor_type="Guest",
    image_path="",
    purpose="",
    visiting_flat="",
    vehicle_number="",
    id_proof="",
    face_folder="",
    status="Pending",
    email=""
):
    """Create one visitor and return its generated database ID."""

    name = _clean(name)
    phone = _clean(phone)
    company = _clean(company)
    visitor_type = _clean(visitor_type) or "Guest"
    image_path = _clean(image_path)
    purpose = _clean(purpose)
    visiting_flat = _clean(visiting_flat)
    vehicle_number = _clean(vehicle_number)
    id_proof = _clean(id_proof)
    face_folder = _clean(face_folder)
    status = _clean(status) or "Pending"
    email = _clean(email)

    if not name:
        raise ValueError("Visitor name is required.")

    if not visiting_flat:
        raise ValueError("Visiting flat number is required.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            raise ValueError('Select and unlock an active society before visitor registration.')

        cursor.execute("""
            INSERT INTO visitors(
                name,
                phone,
                company,
                visitor_type,
                image_path,
                purpose,
                visiting_flat,
                vehicle_number,
                id_proof,
                face_folder,
                status,
                email
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            name,
            phone,
            company,
            visitor_type,
            image_path,
            purpose,
            visiting_flat,
            vehicle_number,
            id_proof,
            face_folder,
            status,
            email
        ))

        visitor_id = cursor.lastrowid
        map_new_visitor(conn, society_id, visitor_id)
        conn.commit()
        return visitor_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# SEARCH / READ VISITORS
# ==========================================================

def search_visitor_by_qr(visitor_id):
    """Return the visitor whose ID was encoded in a QR code."""
    return get_visitor_by_id(visitor_id)


def get_all_visitors():
    """Return all visitors, newest first, in confirmed schema order."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return []

        cursor.execute("""
            SELECT *
            FROM visitors WHERE EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
            WHERE owner.table_name='visitors' AND owner.record_key=CAST(visitors.id AS TEXT)
              AND owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='visitors' AND any_owner.record_key=CAST(visitors.id AS TEXT)))))

            ORDER BY id DESC
        """, (*(()), society_id))
        return cursor.fetchall()

    finally:
        conn.close()


def get_visitor_by_id(visitor_id):
    """Return one visitor in the confirmed visitors-column order."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return None

        cursor.execute("""
            SELECT *
            FROM visitors
            WHERE id = ?
         AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
            WHERE owner.table_name='visitors' AND owner.record_key=CAST(visitors.id AS TEXT)
              AND owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='visitors' AND any_owner.record_key=CAST(visitors.id AS TEXT)))))
""", (*((visitor_id,)), society_id))
        return cursor.fetchone()

    finally:
        conn.close()


def search_visitors(keyword):
    """Search visitor identity, contact, purpose, flat, or vehicle."""

    keyword = _clean(keyword)
    pattern = f"%{keyword}%"

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return []

        cursor.execute("""
            SELECT *
            FROM visitors
            WHERE (name LIKE ?
               OR phone LIKE ?
               OR email LIKE ?
               OR company LIKE ?
               OR visitor_type LIKE ?
               OR purpose LIKE ?
               OR visiting_flat LIKE ?
               OR vehicle_number LIKE ?
               OR id_proof LIKE ?
            ) AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
            WHERE owner.table_name='visitors' AND owner.record_key=CAST(visitors.id AS TEXT)
              AND owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='visitors' AND any_owner.record_key=CAST(visitors.id AS TEXT)))))
            ORDER BY id DESC
        """, (*((pattern,) * 9), society_id))
        return cursor.fetchall()

    finally:
        conn.close()


def find_duplicate_visitor(phone="", id_proof="", exclude_id=None):
    """Return a matching visitor without treating blank values as duplicates."""

    phone = _clean(phone)
    id_proof = _clean(id_proof)

    if not phone and not id_proof:
        return None

    conditions = []
    parameters = []

    if phone:
        conditions.append("TRIM(phone) = TRIM(?)")
        parameters.append(phone)

    if id_proof:
        conditions.append("LOWER(TRIM(id_proof)) = LOWER(TRIM(?))")
        parameters.append(id_proof)

    query = f"""
        SELECT *
        FROM visitors
        WHERE ({' OR '.join(conditions)})
    """

    if exclude_id is not None:
        query += " AND id <> ?"
        parameters.append(exclude_id)

    query += " ORDER BY id DESC LIMIT 1"

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return None

        query = query.replace(' ORDER BY id DESC LIMIT 1', ' AND ' + record_condition('visitors') + ' ORDER BY id DESC LIMIT 1')
        parameters.append(society_id)
        cursor.execute(query, tuple(parameters))
        return cursor.fetchone()

    finally:
        conn.close()


# Backward-compatible singular function name.
def search_visitor(keyword):
    return search_visitors(keyword)


# ==========================================================
# UPDATE VISITOR
# ==========================================================

def update_visitor(
    visitor_id,
    name,
    phone="",
    company="",
    visitor_type="Guest",
    image_path="",
    purpose="",
    visiting_flat="",
    vehicle_number="",
    id_proof="",
    face_folder="",
    status="Registered",
    email=""
):
    """Update visitor profile data without changing approval fields."""

    name = _clean(name)
    visiting_flat = _clean(visiting_flat)

    if not name:
        raise ValueError("Visitor name is required.")

    if not visiting_flat:
        raise ValueError("Visiting flat number is required.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_visitor_scope(conn, visitor_id)
        if society_id is None:
            return 0

        duplicate = duplicate_on_connection(conn, society_id, phone, id_proof, visitor_id)
        if duplicate:
            raise ValueError('Another visitor already uses this phone number or ID proof.')

        cursor.execute("""
            UPDATE visitors
            SET name = ?,
                phone = ?,
                company = ?,
                visitor_type = ?,
                image_path = ?,
                purpose = ?,
                visiting_flat = ?,
                vehicle_number = ?,
                id_proof = ?,
                face_folder = ?,
                status = ?,
                email = ?
            WHERE id = ?
        """, (
            name,
            _clean(phone),
            _clean(company),
            _clean(visitor_type) or "Guest",
            _clean(image_path),
            _clean(purpose),
            visiting_flat,
            _clean(vehicle_number),
            _clean(id_proof),
            _clean(face_folder),
            _clean(status) or "Registered",
            _clean(email),
            visitor_id
        ))

        updated = cursor.rowcount
        conn.commit()
        return updated

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def update_visitor_face_folder(visitor_id, face_folder):
    """Save the dataset folder created for a visitor."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_visitor_scope(conn, visitor_id)
        if society_id is None:
            return 0

        cursor.execute("""
            UPDATE visitors
            SET face_folder = ?
            WHERE id = ?
        """, (_clean(face_folder), visitor_id))

        updated = cursor.rowcount
        conn.commit()
        return updated

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def update_visitor_status(visitor_id, status):
    """Update registration/profile status without altering approval status."""

    status = _clean(status)

    if not status:
        raise ValueError("Visitor status is required.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_visitor_scope(conn, visitor_id)
        if society_id is None:
            return 0

        cursor.execute("""
            UPDATE visitors
            SET status = ?
            WHERE id = ?
        """, (status, visitor_id))

        updated = cursor.rowcount
        conn.commit()
        return updated

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# DELETE VISITOR
# ==========================================================

def delete_visitor(visitor_id):
    """Delete a visitor only when they are not currently inside."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_visitor_scope(conn, visitor_id)
        if society_id is None:
            return 0

        cursor.execute("""
            SELECT id
            FROM visit_logs
            WHERE visitor_id = ?
              AND LOWER(status) IN ('in', 'inside')
              AND exit_time IS NULL
            LIMIT 1
        """, (visitor_id,))

        if cursor.fetchone():
            raise ValueError(
                "Visitor cannot be deleted while currently inside."
            )

        guard_visitor_delete(conn, society_id, visitor_id)
        face_ids = [row[0] for row in conn.execute("SELECT id FROM face_registry WHERE LOWER(person_type)='visitor' AND person_id=?", (visitor_id,))]

        # Remove records that represent visitor configuration rather than
        # historical gate activity. Visit logs remain protected as history.
        cursor.execute("""
            DELETE FROM face_registry
            WHERE LOWER(person_type) = 'visitor'
              AND person_id = ?
        """, (visitor_id,))

        cursor.execute("""
            DELETE FROM visitors
            WHERE id = ?
              AND NOT EXISTS (
                  SELECT 1
                  FROM visit_logs
                  WHERE visitor_id = ?
              )
        """, (visitor_id, visitor_id))

        deleted = cursor.rowcount

        if not deleted:
            raise ValueError(
                "Visitor has visit history and cannot be permanently deleted. "
                "Set the visitor status to Inactive instead."
            )

        cleanup_deleted_visitor_maps(conn, society_id, visitor_id, face_ids)
        conn.commit()
        return deleted

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# APPROVAL WORKFLOW
# ==========================================================

def approve_visitor(visitor_id, approved_by):
    """Approve a registered visitor and return whether a row changed."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_visitor_scope(conn, visitor_id)
        if society_id is None:
            return 0

        cursor.execute("""
            UPDATE visitors
            SET approval_status = 'APPROVED',
                approved_by = ?,
                approval_time = datetime('now', 'localtime')
            WHERE id = ?
              AND LOWER(status) = 'registered'
        """, (_clean(approved_by), visitor_id))

        updated = cursor.rowcount
        conn.commit()
        return updated

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def reject_visitor(visitor_id, approved_by, reason=""):
    """Reject a visitor without overwriting registration status."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_visitor_scope(conn, visitor_id)
        if society_id is None:
            return 0

        cursor.execute("""
            UPDATE visitors
            SET approval_status = 'REJECTED',
                approved_by = ?,
                approval_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (_clean(approved_by), visitor_id))

        updated = cursor.rowcount
        conn.commit()
        return updated

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def reset_visitor_approval(visitor_id):
    """Return a visitor to PENDING approval after relevant profile changes."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_visitor_scope(conn, visitor_id)
        if society_id is None:
            return 0

        cursor.execute("""
            UPDATE visitors
            SET approval_status = 'PENDING',
                approved_by = NULL,
                approval_time = NULL
            WHERE id = ?
        """, (visitor_id,))

        updated = cursor.rowcount
        conn.commit()
        return updated

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# ENTRY / EXIT WORKFLOW
# ==========================================================

def allow_visitor_entry(visitor, gate="Main Gate"):
    """Validate registration, approval and blacklist before recording entry."""

    if visitor is None:
        return "INVALID", None

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("BEGIN IMMEDIATE")
        visitor_id = visitor[0]
        cursor.execute("SELECT * FROM visitors WHERE id = ?", (visitor_id,))
        current = cursor.fetchone()

        if current is None:
            return "INVALID", None

        visitor_name = current[1]
        flat_number = current[7]
        registration_status = _clean(current[11]).lower()
        approval_status = _clean(current[12]).upper() or "PENDING"

        if registration_status != "registered":
            return "REGISTRATION_INCOMPLETE", current[11]

        if approval_status == "PENDING":
            return "PENDING_APPROVAL", None

        if approval_status == "REJECTED":
            return "REJECTED", None

        if approval_status != "APPROVED":
            return "NOT_APPROVED", approval_status

        blacklist_status_filter = ""
        if _column_exists(cursor, "blacklist", "status"):
            blacklist_status_filter = (
                " AND LOWER(COALESCE(status, 'active')) = 'active'"
            )

        cursor.execute(f"""
            SELECT reason
            FROM blacklist
            WHERE visitor_id = ?
            {blacklist_status_filter}
            ORDER BY id DESC
            LIMIT 1
        """, (visitor_id,))

        blacklist_record = cursor.fetchone()

        if blacklist_record:
            print(
                f"BLACKLISTED VISITOR BLOCKED: {visitor_name} | "
                f"Reason: {blacklist_record[0]}"
            )
            return "BLACKLISTED", blacklist_record[0]

        cursor.execute("""
            SELECT id
            FROM visit_logs
            WHERE visitor_id = ?
              AND LOWER(status) IN ('in', 'inside')
              AND exit_time IS NULL
            ORDER BY id DESC
            LIMIT 1
        """, (visitor_id,))

        if cursor.fetchone():
            return "ALREADY_INSIDE", None

        if _column_exists(cursor, "visit_logs", "entry_gate"):
            cursor.execute("""
                INSERT INTO visit_logs(
                    visitor_id,
                    flat_number,
                    entry_time,
                    exit_time,
                    status,
                    entry_gate
                )
                VALUES (?, ?, ?, NULL, 'IN', ?)
            """, (visitor_id, flat_number, _now(), _clean(gate)))
        else:
            cursor.execute("""
                INSERT INTO visit_logs(
                    visitor_id,
                    flat_number,
                    entry_time,
                    exit_time,
                    status
                )
                VALUES (?, ?, ?, NULL, 'IN')
            """, (visitor_id, flat_number, _now()))

        log_id = cursor.lastrowid
        conn.commit()

        print(
            f"Visitor Entry Allowed: {visitor_name} | Flat {flat_number}"
        )
        return "ALLOWED", log_id

    except Exception as error:
        conn.rollback()
        print("Visitor Entry Error:", error)
        return "ERROR", str(error)

    finally:
        conn.close()


def mark_visitor_exit(visitor_id, gate="Main Gate"):
    """Close the visitor's latest open visit and return its log ID."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("BEGIN IMMEDIATE")

        cursor.execute("""
            SELECT id
            FROM visit_logs
            WHERE visitor_id = ?
              AND LOWER(status) IN ('in', 'inside')
              AND exit_time IS NULL
            ORDER BY id DESC
            LIMIT 1
        """, (visitor_id,))

        row = cursor.fetchone()

        if row is None:
            return None

        log_id = row[0]

        if _column_exists(cursor, "visit_logs", "exit_gate"):
            cursor.execute("""
                UPDATE visit_logs
                SET exit_time = ?,
                    exit_gate = ?,
                    status = 'OUT'
                WHERE id = ? AND exit_time IS NULL
                  AND LOWER(status) IN ('in', 'inside')
            """, (_now(), _clean(gate), log_id))
        else:
            cursor.execute("""
                UPDATE visit_logs
                SET exit_time = ?,
                    status = 'OUT'
                WHERE id = ? AND exit_time IS NULL
                  AND LOWER(status) IN ('in', 'inside')
            """, (_now(), log_id))

        if cursor.rowcount != 1:
            conn.rollback()
            return None
        conn.commit()
        return log_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# DASHBOARD STATISTICS
# ==========================================================

def total_residents():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0

        cursor.execute("""
            SELECT COUNT(*)
            FROM residents
            WHERE LOWER(status) = 'active'
         AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
            WHERE owner.table_name='residents' AND owner.record_key=CAST(residents.id AS TEXT)
              AND owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='residents' AND any_owner.record_key=CAST(residents.id AS TEXT)))))
""", (*(()), society_id))
        return cursor.fetchone()[0]
    finally:
        conn.close()


def total_visitors():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0

        cursor.execute("""SELECT COUNT(*) FROM visitors WHERE EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
            WHERE owner.table_name='visitors' AND owner.record_key=CAST(visitors.id AS TEXT)
              AND owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='visitors' AND any_owner.record_key=CAST(visitors.id AS TEXT)))))
""", (*(()), society_id))
        return cursor.fetchone()[0]
    finally:
        conn.close()


def registered_visitor_count():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0

        cursor.execute("""
            SELECT COUNT(*)
            FROM visitors
            WHERE LOWER(status) = 'registered'
         AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
            WHERE owner.table_name='visitors' AND owner.record_key=CAST(visitors.id AS TEXT)
              AND owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='visitors' AND any_owner.record_key=CAST(visitors.id AS TEXT)))))
""", (*(()), society_id))
        return cursor.fetchone()[0]
    finally:
        conn.close()


def pending_visitor_count():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0

        cursor.execute("""
            SELECT COUNT(*)
            FROM visitors
            WHERE LOWER(status) = 'pending'
         AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
            WHERE owner.table_name='visitors' AND owner.record_key=CAST(visitors.id AS TEXT)
              AND owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='visitors' AND any_owner.record_key=CAST(visitors.id AS TEXT)))))
""", (*(()), society_id))
        return cursor.fetchone()[0]
    finally:
        conn.close()


def get_pending_visitors():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return []

        cursor.execute("""
            SELECT *
            FROM visitors
            WHERE UPPER(COALESCE(approval_status, 'PENDING')) = 'PENDING' AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
            WHERE owner.table_name='visitors' AND owner.record_key=CAST(visitors.id AS TEXT)
              AND owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='visitors' AND any_owner.record_key=CAST(visitors.id AS TEXT)))))

            ORDER BY id DESC
        """, (*(()), society_id))
        return cursor.fetchall()
    finally:
        conn.close()


def get_pending_visitor_count():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0

        cursor.execute("""
            SELECT COUNT(*)
            FROM visitors
            WHERE UPPER(COALESCE(approval_status, 'PENDING')) = 'PENDING'
         AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
            WHERE owner.table_name='visitors' AND owner.record_key=CAST(visitors.id AS TEXT)
              AND owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='visitors' AND any_owner.record_key=CAST(visitors.id AS TEXT)))))
""", (*(()), society_id))
        return cursor.fetchone()[0]
    finally:
        conn.close()


def visitors_inside():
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


def visitors_outside():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0

        cursor.execute("""
            SELECT COUNT(*)
            FROM visit_logs
            WHERE LOWER(status) IN ('out', 'exited')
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


def todays_entries():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0

        cursor.execute("""
            SELECT
                (SELECT COUNT(*) FROM face_logs
                 WHERE DATE(entry_time) = DATE('now', 'localtime') AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
            WHERE owner.table_name='face_logs' AND owner.record_key=CAST(face_logs.id AS TEXT)
              AND owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='face_logs' AND any_owner.record_key=CAST(face_logs.id AS TEXT))))))
                +
                (SELECT COUNT(*) FROM visit_logs
                 WHERE DATE(entry_time) = DATE('now', 'localtime') AND EXISTS (SELECT 1 FROM sentinel_societies selected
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
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT))))))
        """, (society_id, society_id))
        return cursor.fetchone()[0]
    finally:
        conn.close()


def todays_exits():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0

        cursor.execute("""
            SELECT
                (SELECT COUNT(*) FROM face_logs
                 WHERE DATE(exit_time) = DATE('now', 'localtime') AND EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
            WHERE owner.table_name='face_logs' AND owner.record_key=CAST(face_logs.id AS TEXT)
              AND owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='face_logs' AND any_owner.record_key=CAST(face_logs.id AS TEXT))))))
                +
                (SELECT COUNT(*) FROM visit_logs
                 WHERE DATE(exit_time) = DATE('now', 'localtime') AND EXISTS (SELECT 1 FROM sentinel_societies selected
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
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST(visit_logs.visitor_id AS TEXT))))))
        """, (society_id, society_id))
        return cursor.fetchone()[0]
    finally:
        conn.close()
