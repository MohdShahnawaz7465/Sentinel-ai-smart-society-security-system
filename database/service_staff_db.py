"""Database operations for general Sentinel AI society service staff.

Project destination:
    database/service_staff_db.py

This module manages non-security workers stored in society_service_staff.
Login accounts remain managed by database/service_staff_account_db.py.
"""

from database.create_database import get_connection
from database.staff_scope import (
    staff_condition, begin_staff_write, duplicate_staff, map_staff_record,
    guard_staff_delete, cleanup_staff_maps, require_related_owner,
)


VALID_STATUSES = ("ACTIVE", "INACTIVE")

SERVICE_STAFF_TYPES = (
    "ELECTRICIAN",
    "PLUMBER",
    "CLEANER",
    "MAINTENANCE",
    "CARPENTER",
    "GARDENER",
    "LIFT TECHNICIAN",
    "OTHER",
)


def _clean_text(value):
    return "" if value is None else str(value).strip()


def _normalize_status(status):
    status = _clean_text(status or "ACTIVE").upper()
    if status not in VALID_STATUSES:
        raise ValueError("Status must be ACTIVE or INACTIVE.")
    return status


def _normalize_staff_type(staff_type):
    staff_type = _clean_text(staff_type).upper()
    if not staff_type:
        raise ValueError("Service staff type is required.")
    if staff_type not in SERVICE_STAFF_TYPES:
        raise ValueError("Invalid service staff type.")
    return staff_type


def _validate_service_staff(
    name,
    phone,
    email,
    staff_type,
    skills,
    photo,
    status,
):
    name = _clean_text(name)
    phone = _clean_text(phone)
    email = _clean_text(email).lower()
    staff_type = _normalize_staff_type(staff_type)
    skills = _clean_text(skills)
    photo = _clean_text(photo)
    status = _normalize_status(status)

    if not name:
        raise ValueError("Service staff name is required.")
    if len(name) > 100:
        raise ValueError("Service staff name is too long.")
    if len(phone) > 30:
        raise ValueError("Phone number is too long.")
    if email and ("@" not in email or "." not in email.rsplit("@", 1)[-1]):
        raise ValueError("Enter a valid email address.")
    if len(email) > 150:
        raise ValueError("Email address is too long.")
    if len(skills) > 500:
        raise ValueError("Skills description is too long.")

    return name, phone, email, staff_type, skills, photo, status


def service_staff_phone_exists(phone, exclude_staff_id=None):
    phone = _clean_text(phone)
    if not phone:
        return False

    conn = get_connection()
    cursor = conn.cursor()
    try:
        query = f"""
            SELECT 1
            FROM society_service_staff
            WHERE {staff_condition('society_service_staff')} AND TRIM(phone) = ?
        """
        parameters = [phone]
        if exclude_staff_id is not None:
            query += " AND id != ?"
            parameters.append(exclude_staff_id)
        query += " LIMIT 1"
        cursor.execute(query, parameters)
        return cursor.fetchone() is not None
    finally:
        conn.close()


def service_staff_email_exists(email, exclude_staff_id=None):
    email = _clean_text(email).lower()
    if not email:
        return False

    conn = get_connection()
    cursor = conn.cursor()
    try:
        query = f"""
            SELECT 1
            FROM society_service_staff
            WHERE {staff_condition('society_service_staff')} AND LOWER(TRIM(email)) = ?
        """
        parameters = [email]
        if exclude_staff_id is not None:
            query += " AND id != ?"
            parameters.append(exclude_staff_id)
        query += " LIMIT 1"
        cursor.execute(query, parameters)
        return cursor.fetchone() is not None
    finally:
        conn.close()


def add_service_staff(
    name,
    phone="",
    email="",
    staff_type="OTHER",
    skills="",
    photo="",
    status="ACTIVE",
):
    values = _validate_service_staff(
        name, phone, email, staff_type, skills, photo, status
    )
    name, phone, email, staff_type, skills, photo, status = values


    conn = get_connection()
    cursor = conn.cursor()
    try:
        society_id = begin_staff_write(conn, 'society_service_staff')
        if society_id is None:
            conn.rollback()
            raise ValueError('Select and unlock an active society before staff registration.')
        if duplicate_staff(conn, 'society_service_staff', 'phone', phone):
            raise ValueError('This phone belongs to another service worker in this society.')
        if duplicate_staff(conn, 'society_service_staff', 'email', email):
            raise ValueError('This email belongs to another service worker in this society.')
        cursor.execute("""
            INSERT INTO society_service_staff(
                name, phone, email, staff_type, skills,
                photo, status, created_time, updated_time
            )
            VALUES (?, ?, ?, ?, ?, ?, ?,
                    datetime('now', 'localtime'),
                    datetime('now', 'localtime'))
        """, (name, phone, email, staff_type, skills, photo, status))
        staff_id = cursor.lastrowid
        map_staff_record(conn, society_id, 'society_service_staff', staff_id)
        conn.commit()
        return staff_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_service_staff_by_id(staff_id):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            SELECT
                id, name, phone, email, staff_type,
                skills, photo, status, created_time, updated_time
            FROM society_service_staff
            WHERE {staff_condition('society_service_staff')} AND id = ?
        """, (staff_id,))
        return cursor.fetchone()
    finally:
        conn.close()


def get_all_service_staff(
    status="ALL",
    staff_type="ALL",
    keyword="",
    limit=None,
):
    status = _clean_text(status or "ALL").upper()
    staff_type = _clean_text(staff_type or "ALL").upper()
    keyword = _clean_text(keyword)

    if status not in ("ALL",) + VALID_STATUSES:
        raise ValueError("Status filter must be ALL, ACTIVE, or INACTIVE.")
    if staff_type != "ALL" and staff_type not in SERVICE_STAFF_TYPES:
        raise ValueError("Invalid service staff type filter.")

    query = f"""
        SELECT
            id, name, phone, email, staff_type,
            skills, photo, status, created_time, updated_time
        FROM society_service_staff
        WHERE {staff_condition('society_service_staff')} AND 1 = 1
    """
    parameters = []

    if status != "ALL":
        query += " AND UPPER(COALESCE(status, 'ACTIVE')) = ?"
        parameters.append(status)
    if staff_type != "ALL":
        query += " AND UPPER(staff_type) = ?"
        parameters.append(staff_type)
    if keyword:
        pattern = f"%{keyword}%"
        query += """
            AND (
                name LIKE ? OR phone LIKE ? OR email LIKE ?
                OR staff_type LIKE ? OR skills LIKE ?
            )
        """
        parameters.extend((pattern,) * 5)

    query += " ORDER BY staff_type COLLATE NOCASE, name COLLATE NOCASE"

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


def get_active_service_staff(staff_type="ALL"):
    return get_all_service_staff(status="ACTIVE", staff_type=staff_type)


def search_service_staff(keyword, status="ALL", staff_type="ALL"):
    return get_all_service_staff(
        status=status,
        staff_type=staff_type,
        keyword=keyword,
    )


def update_service_staff(
    staff_id,
    name,
    phone="",
    email="",
    staff_type="OTHER",
    skills="",
    photo="",
    status="ACTIVE",
):
    values = _validate_service_staff(
        name, phone, email, staff_type, skills, photo, status
    )
    name, phone, email, staff_type, skills, photo, status = values


    conn = get_connection()
    cursor = conn.cursor()
    try:
        society_id = begin_staff_write(conn, 'society_service_staff', staff_id)
        if society_id is None:
            conn.rollback()
            return False
        if duplicate_staff(conn, 'society_service_staff', 'phone', phone, staff_id):
            raise ValueError('This phone belongs to another service worker in this society.')
        if duplicate_staff(conn, 'society_service_staff', 'email', email, staff_id):
            raise ValueError('This email belongs to another service worker in this society.')
        cursor.execute("""
            UPDATE society_service_staff
            SET name = ?, phone = ?, email = ?, staff_type = ?,
                skills = ?, photo = ?, status = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (
            name, phone, email, staff_type,
            skills, photo, status, staff_id,
        ))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_service_staff_status(staff_id, status):
    status = _normalize_status(status)
    conn = get_connection()
    cursor = conn.cursor()
    try:
        society_id = begin_staff_write(conn, 'society_service_staff', staff_id)
        if society_id is None:
            conn.rollback()
            return False
        if status == 'INACTIVE':
            for account in conn.execute('SELECT id FROM service_staff_accounts WHERE staff_id=?', (staff_id,)):
                require_related_owner(conn, society_id, 'service_staff_accounts', account[0])
        cursor.execute("""
            UPDATE society_service_staff
            SET status = ?, updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (status, staff_id))
        changed = cursor.rowcount

        # A deactivated worker must not retain portal access.
        if changed and status == "INACTIVE":
            cursor.execute("""
                UPDATE service_staff_accounts
                SET account_status = 'INACTIVE',
                    updated_time = datetime('now', 'localtime')
                WHERE staff_id = ?
            """, (staff_id,))

        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def activate_service_staff(staff_id):
    return update_service_staff_status(staff_id, "ACTIVE")


def deactivate_service_staff(staff_id):
    return update_service_staff_status(staff_id, "INACTIVE")


def delete_service_staff(staff_id):
    """Delete one service worker; linked account is removed by foreign key."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        society_id = begin_staff_write(conn, 'society_service_staff', staff_id)
        if society_id is None:
            conn.rollback()
            return False
        guard_staff_delete(conn, society_id, 'society_service_staff', staff_id)
        cursor.execute(
            "DELETE FROM society_service_staff WHERE id = ?",
            (staff_id,),
        )
        changed = cursor.rowcount
        cleanup_staff_maps(conn, society_id)
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def service_staff_counts():
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            SELECT
                COUNT(*),
                SUM(CASE WHEN UPPER(status) = 'ACTIVE' THEN 1 ELSE 0 END),
                SUM(CASE WHEN UPPER(status) = 'INACTIVE' THEN 1 ELSE 0 END)
            FROM society_service_staff
            WHERE {staff_condition('society_service_staff')}
        """)
        row = cursor.fetchone() or (0, 0, 0)

        cursor.execute(f"""
            SELECT UPPER(staff_type), COUNT(*)
            FROM society_service_staff
            WHERE {staff_condition('society_service_staff')}
            GROUP BY UPPER(staff_type)
        """)
        by_type = {
            str(staff_type or "OTHER"): int(total or 0)
            for staff_type, total in cursor.fetchall()
        }

        return {
            "ALL": int(row[0] or 0),
            "ACTIVE": int(row[1] or 0),
            "INACTIVE": int(row[2] or 0),
            "BY_TYPE": by_type,
        }
    finally:
        conn.close()


# Compatibility aliases.
create_service_staff = add_service_staff
remove_service_staff = delete_service_staff

