"""Database operations for Sentinel AI security staff.

Destination in the project:
    database/security_staff_db.py

The module uses the existing security_staff table:
    id, name, phone, shift, photo, status, created_time
"""

from database.create_database import get_connection
from database.staff_scope import (
    staff_condition, begin_staff_write, duplicate_staff, map_staff_record,
    guard_staff_delete, cleanup_staff_maps, require_related_owner,
)


VALID_STATUSES = ("ACTIVE", "INACTIVE")


def _clean_text(value):
    """Return a trimmed string; convert None to an empty string."""
    return "" if value is None else str(value).strip()


def _normalise_status(status):
    """Validate and normalize a security-staff status."""
    value = _clean_text(status or "ACTIVE").upper()

    if value not in VALID_STATUSES:
        raise ValueError("Status must be ACTIVE or INACTIVE.")

    return value


def _validate_staff(name, phone, shift, status):
    """Validate common staff fields and return cleaned values."""
    clean_name = _clean_text(name)
    clean_phone = _clean_text(phone)
    clean_shift = _clean_text(shift)
    clean_status = _normalise_status(status)

    if not clean_name:
        raise ValueError("Security staff name is required.")

    if len(clean_name) > 100:
        raise ValueError("Security staff name is too long.")

    if len(clean_phone) > 30:
        raise ValueError("Phone number is too long.")

    if len(clean_shift) > 50:
        raise ValueError("Shift name is too long.")

    return clean_name, clean_phone, clean_shift, clean_status


# ==========================================================
# PHONE DUPLICATE CHECK
# ==========================================================

def security_staff_phone_exists(phone, exclude_staff_id=None):
    """Return True when a non-empty phone belongs to another staff record."""
    phone = _clean_text(phone)

    if not phone:
        return False

    conn = get_connection()
    cursor = conn.cursor()

    try:
        if exclude_staff_id is None:
            cursor.execute(f"""
                SELECT 1
                FROM security_staff
                WHERE {staff_condition('security_staff')} AND TRIM(phone) = ?
                LIMIT 1
            """, (phone,))
        else:
            cursor.execute(f"""
                SELECT 1
                FROM security_staff
                WHERE {staff_condition('security_staff')} AND TRIM(phone) = ?
                  AND id != ?
                LIMIT 1
            """, (phone, exclude_staff_id))

        return cursor.fetchone() is not None

    finally:
        conn.close()


# ==========================================================
# ADD SECURITY STAFF
# ==========================================================

def add_security_staff(
    name,
    phone="",
    shift="",
    photo="",
    status="ACTIVE"
):
    """Create a security-staff record and return its new ID."""
    name, phone, shift, status = _validate_staff(
        name,
        phone,
        shift,
        status
    )
    photo = _clean_text(photo)


    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_staff_write(conn, 'security_staff')
        if society_id is None:
            conn.rollback()
            raise ValueError('Select and unlock an active society before staff registration.')
        if duplicate_staff(conn, 'security_staff', 'phone', phone):
            raise ValueError('This phone belongs to another security worker in this society.')
        cursor.execute("""
            INSERT INTO security_staff(
                name,
                phone,
                shift,
                photo,
                status,
                created_time
            )
            VALUES (
                ?, ?, ?, ?, ?,
                datetime('now', 'localtime')
            )
        """, (name, phone, shift, photo, status))

        staff_id = cursor.lastrowid
        map_staff_record(conn, society_id, 'security_staff', staff_id)
        conn.commit()
        return staff_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# Compatibility alias used by some page naming styles.
create_security_staff = add_security_staff


# ==========================================================
# GET ONE SECURITY STAFF RECORD
# ==========================================================

def get_security_staff_by_id(staff_id):
    """Return one staff row in a stable seven-column order."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT
                id,
                name,
                phone,
                shift,
                photo,
                status,
                created_time
            FROM security_staff
            WHERE {staff_condition('security_staff')} AND id = ?
        """, (staff_id,))

        return cursor.fetchone()

    finally:
        conn.close()


# ==========================================================
# GET / SEARCH SECURITY STAFF
# ==========================================================

def get_all_security_staff(status="ALL", keyword="", limit=None):
    """Return staff newest first, optionally filtered by status/search text."""
    status = _clean_text(status or "ALL").upper()
    keyword = _clean_text(keyword)

    if status not in ("ALL",) + VALID_STATUSES:
        raise ValueError("Filter must be ALL, ACTIVE, or INACTIVE.")

    query = f"""
        SELECT
            id,
            name,
            phone,
            shift,
            photo,
            status,
            created_time
        FROM security_staff
        WHERE {staff_condition('security_staff')} AND 1 = 1
    """
    parameters = []

    if status != "ALL":
        query += " AND UPPER(COALESCE(status, 'ACTIVE')) = ?"
        parameters.append(status)

    if keyword:
        pattern = f"%{keyword}%"
        query += """
            AND (
                name LIKE ?
                OR phone LIKE ?
                OR shift LIKE ?
            )
        """
        parameters.extend((pattern, pattern, pattern))

    query += " ORDER BY id DESC"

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


def search_security_staff(keyword, status="ALL"):
    """Compatibility helper for the staff-management search box."""
    return get_all_security_staff(status=status, keyword=keyword)


def get_active_security_staff():
    """Return only active security staff."""
    return get_all_security_staff(status="ACTIVE")


# ==========================================================
# UPDATE SECURITY STAFF
# ==========================================================

def update_security_staff(
    staff_id,
    name,
    phone="",
    shift="",
    photo="",
    status="ACTIVE"
):
    """Update one staff record and return True when it exists."""
    name, phone, shift, status = _validate_staff(
        name,
        phone,
        shift,
        status
    )
    photo = _clean_text(photo)


    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_staff_write(conn, 'security_staff', staff_id)
        if society_id is None:
            conn.rollback()
            return False
        if duplicate_staff(conn, 'security_staff', 'phone', phone, staff_id):
            raise ValueError('This phone belongs to another security worker in this society.')
        cursor.execute("""
            UPDATE security_staff
            SET
                name = ?,
                phone = ?,
                shift = ?,
                photo = ?,
                status = ?
            WHERE id = ?
        """, (name, phone, shift, photo, status, staff_id))

        updated = cursor.rowcount
        conn.commit()
        return updated > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# STATUS MANAGEMENT
# ==========================================================

def update_security_staff_status(staff_id, status):
    """Change one staff record to ACTIVE or INACTIVE."""
    status = _normalise_status(status)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_staff_write(conn, 'security_staff', staff_id)
        if society_id is None:
            conn.rollback()
            return False
        cursor.execute("""
            UPDATE security_staff
            SET status = ?
            WHERE id = ?
        """, (status, staff_id))

        changed = cursor.rowcount
        conn.commit()
        return changed > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def activate_security_staff(staff_id):
    """Activate one security-staff record."""
    return update_security_staff_status(staff_id, "ACTIVE")


def deactivate_security_staff(staff_id):
    """Deactivate one record without deleting its history."""
    return update_security_staff_status(staff_id, "INACTIVE")


# ==========================================================
# PHOTO UPDATE
# ==========================================================

def update_security_staff_photo(staff_id, photo):
    """Update only a staff member's photo path."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_staff_write(conn, 'security_staff', staff_id)
        if society_id is None:
            conn.rollback()
            return False
        cursor.execute("""
            UPDATE security_staff
            SET photo = ?
            WHERE id = ?
        """, (_clean_text(photo), staff_id))

        changed = cursor.rowcount
        conn.commit()
        return changed > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# DELETE SECURITY STAFF
# ==========================================================

def delete_security_staff(staff_id):
    """Permanently delete one staff record; prefer deactivation normally."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_staff_write(conn, 'security_staff', staff_id)
        if society_id is None:
            conn.rollback()
            return False
        guard_staff_delete(conn, society_id, 'security_staff', staff_id)
        cursor.execute("""
            DELETE FROM security_staff
            WHERE id = ?
        """, (staff_id,))

        deleted = cursor.rowcount
        cleanup_staff_maps(conn, society_id)
        conn.commit()
        return deleted > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# COUNTS / DASHBOARD HELPERS
# ==========================================================

def security_staff_counts():
    """Return ALL, ACTIVE, and INACTIVE staff totals."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT
                COUNT(*),
                SUM(
                    CASE
                        WHEN UPPER(COALESCE(status, 'ACTIVE')) = 'ACTIVE'
                        THEN 1 ELSE 0
                    END
                ),
                SUM(
                    CASE
                        WHEN UPPER(COALESCE(status, 'ACTIVE')) = 'INACTIVE'
                        THEN 1 ELSE 0
                    END
                )
            FROM security_staff
            WHERE {staff_condition('security_staff')}
        """)

        row = cursor.fetchone() or (0, 0, 0)

        return {
            "ALL": int(row[0] or 0),
            "ACTIVE": int(row[1] or 0),
            "INACTIVE": int(row[2] or 0)
        }

    finally:
        conn.close()


def total_security_staff():
    """Return the total security-staff count."""
    return security_staff_counts()["ALL"]


def active_security_staff_count():
    """Return the active security-staff count."""
    return security_staff_counts()["ACTIVE"]


def inactive_security_staff_count():
    """Return the inactive security-staff count."""
    return security_staff_counts()["INACTIVE"]
