"""Resident notification database operations for Sentinel AI.

This module keeps every legacy function name used by older pages while also
providing the newer descriptive API used by visitor approval and gate flows.
"""

from database.create_database import get_connection
from database.society_session import begin_account_scope
from database.resident_scope import owned_condition
from database.resident_message_scope import (
    begin_resident_scope, resident_available, map_child, cleanup_notification_maps,
)


# =========================================================
# INTERNAL HELPERS
# =========================================================

def clean_text(value, fallback=""):
    if value is None:
        return fallback

    value = str(value).strip()
    return value if value else fallback


def normalize_limit(limit, default=50, maximum=500):
    try:
        limit = int(limit)
    except (TypeError, ValueError):
        return default

    return max(
        1,
        min(limit, maximum)
    )


def table_columns(cursor, table_name):
    cursor.execute(
        f"PRAGMA table_info({table_name})"
    )

    return {
        row[1]
        for row in cursor.fetchall()
    }


def active_resident_exists(cursor, resident_id):
    if not resident_available(cursor.connection, resident_id):
        return False
    cursor.execute("""
        SELECT id
        FROM residents
        WHERE id = ?
          AND LOWER(status) = 'active'
        LIMIT 1
    """, (resident_id,))

    return cursor.fetchone() is not None


# =========================================================
# CREATE NOTIFICATION - CANONICAL API
# =========================================================

def create_resident_notification(
    resident_id,
    notification_type,
    title,
    message,
    reference_type=None,
    reference_id=None
):
    """Create one notification for an active resident."""

    notification_type = clean_text(
        notification_type
    ).upper()
    title = clean_text(title)
    message = clean_text(message)
    reference_type = clean_text(
        reference_type
    ).upper() or None

    if not notification_type:
        raise ValueError(
            "Notification type is required."
        )

    if not title:
        raise ValueError(
            "Notification title is required."
        )

    if not message:
        raise ValueError(
            "Notification message is required."
        )

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            raise ValueError('Resident is unavailable in the selected society.')

        if not active_resident_exists(
            cursor,
            resident_id
        ):
            raise ValueError(
                "Active resident was not found."
            )

        columns = table_columns(
            cursor,
            "resident_notifications"
        )

        if "reference_type" in columns:
            cursor.execute("""
                INSERT INTO resident_notifications(
                    resident_id,
                    notification_type,
                    title,
                    message,
                    reference_type,
                    reference_id,
                    is_read
                )
                VALUES (?, ?, ?, ?, ?, ?, 0)
            """, (
                resident_id,
                notification_type,
                title,
                message,
                reference_type,
                reference_id
            ))
        else:
            cursor.execute("""
                INSERT INTO resident_notifications(
                    resident_id,
                    notification_type,
                    title,
                    message,
                    reference_id,
                    is_read
                )
                VALUES (?, ?, ?, ?, ?, 0)
            """, (
                resident_id,
                notification_type,
                title,
                message,
                reference_id
            ))

        notification_id = cursor.lastrowid
        map_child(conn, society_id, "resident_notifications", notification_id)
        conn.commit()
        return notification_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# =========================================================
# CREATE NOTIFICATION - LEGACY API
# =========================================================

def create_notification(
    resident_id,
    notification_type,
    title,
    message,
    reference_id=None,
    reference_type=None
):
    """Backward-compatible wrapper used by older project files."""

    return create_resident_notification(
        resident_id=resident_id,
        notification_type=notification_type,
        title=title,
        message=message,
        reference_type=reference_type,
        reference_id=reference_id
    )


# =========================================================
# FIND RESIDENT BY FLAT
# =========================================================

def get_resident_by_flat(flat_number):
    """Return the active primary resident for a normalized flat number."""

    flat_number = clean_text(
        flat_number
    )

    if not flat_number:
        return None

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return None
        cursor.execute(f"""
            SELECT
                id,
                name,
                flat_number,
                block,
                phone,
                email
            FROM residents
            WHERE LOWER(TRIM(flat_number)) = LOWER(TRIM(?))
              AND LOWER(status) = 'active'
              AND {owned_condition("residents")}
            ORDER BY id ASC
            LIMIT 1
        """, (flat_number, society_id))

        return cursor.fetchone()

    finally:
        conn.close()


def notify_resident_by_flat(
    flat_number,
    notification_type,
    title,
    message,
    reference_type=None,
    reference_id=None
):
    """Resolve an active flat owner and create their notification."""

    resident = get_resident_by_flat(
        flat_number
    )

    if resident is None:
        print(
            f"Active resident not found for Flat {flat_number}."
        )
        return None

    return create_resident_notification(
        resident_id=resident[0],
        notification_type=notification_type,
        title=title,
        message=message,
        reference_type=reference_type,
        reference_id=reference_id
    )


# =========================================================
# GET NOTIFICATIONS - LEGACY SEVEN-COLUMN FORMAT
# =========================================================

def get_resident_notifications(
    resident_id,
    limit=50,
    unread_only=False
):
    """Return the seven-column format expected by the existing UI.

    Column order:
    ``id, type, title, message, reference_id, is_read, created_time``.
    """

    limit = normalize_limit(limit)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            return []

        query = """
            SELECT
                id,
                notification_type,
                title,
                message,
                reference_id,
                is_read,
                created_time
            FROM resident_notifications
            WHERE resident_id = ? AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_notifications'
          AND child_owner.record_key=CAST(resident_notifications.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=resident_notifications.resident_id AND parent_owner.society_id=?)
        """

        parameters = [
            resident_id, society_id, society_id
        ]

        if unread_only:
            query += " AND is_read = 0"

        query += " ORDER BY created_time DESC, id DESC LIMIT ?"
        parameters.append(limit)

        cursor.execute(
            query,
            tuple(parameters)
        )

        return cursor.fetchall()

    finally:
        conn.close()


# =========================================================
# GET NOTIFICATIONS - DETAILED FORMAT
# =========================================================

def get_resident_notifications_detailed(
    resident_id,
    limit=50,
    unread_only=False
):
    """Return reference type and read time for upgraded pages."""

    limit = normalize_limit(limit)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            return []

        columns = table_columns(
            cursor,
            "resident_notifications"
        )

        reference_type_column = (
            "reference_type"
            if "reference_type" in columns
            else "NULL"
        )

        read_time_column = (
            "read_time"
            if "read_time" in columns
            else "NULL"
        )

        query = f"""
            SELECT
                id,
                notification_type,
                title,
                message,
                {reference_type_column} AS reference_type,
                reference_id,
                is_read,
                created_time,
                {read_time_column} AS read_time
            FROM resident_notifications
            WHERE resident_id = ? AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_notifications'
          AND child_owner.record_key=CAST(resident_notifications.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=resident_notifications.resident_id AND parent_owner.society_id=?)
        """

        parameters = [
            resident_id, society_id, society_id
        ]

        if unread_only:
            query += " AND is_read = 0"

        query += " ORDER BY created_time DESC, id DESC LIMIT ?"
        parameters.append(limit)

        cursor.execute(
            query,
            tuple(parameters)
        )

        return cursor.fetchall()

    finally:
        conn.close()


# =========================================================
# UNREAD COUNT
# =========================================================

def get_unread_notification_count(resident_id):
    """Return unread notifications owned by one active resident."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            return 0

        cursor.execute("""
            SELECT COUNT(*)
            FROM resident_notifications notification
            JOIN residents resident
              ON resident.id = notification.resident_id
            WHERE notification.resident_id = ?
              AND notification.is_read = 0
              AND LOWER(resident.status) = 'active'
         AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_notifications'
          AND child_owner.record_key=CAST(notification.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=notification.resident_id AND parent_owner.society_id=?)
""", (*(resident_id,), society_id, society_id))

        result = cursor.fetchone()
        return result[0] if result else 0

    finally:
        conn.close()


def count_unread_notifications(resident_id):
    """New-name compatibility wrapper."""
    return get_unread_notification_count(
        resident_id
    )


# =========================================================
# MARK ONE NOTIFICATION AS READ
# =========================================================

def mark_notification_read(
    notification_id,
    resident_id
):
    """Mark one notification read only when it belongs to the resident."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            return False

        columns = table_columns(
            cursor,
            "resident_notifications"
        )

        if "read_time" in columns:
            cursor.execute("""
                UPDATE resident_notifications
                SET is_read = 1,
                    read_time = COALESCE(
                        read_time,
                        datetime('now', 'localtime')
                    )
                WHERE id = ?
                  AND resident_id = ?
             AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_notifications'
          AND child_owner.record_key=CAST(resident_notifications.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=resident_notifications.resident_id AND parent_owner.society_id=?)
""", (*(
                notification_id,
                resident_id
            ), society_id, society_id))
        else:
            cursor.execute("""
                UPDATE resident_notifications
                SET is_read = 1
                WHERE id = ?
                  AND resident_id = ?
             AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_notifications'
          AND child_owner.record_key=CAST(resident_notifications.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=resident_notifications.resident_id AND parent_owner.society_id=?)
""", (*(
                notification_id,
                resident_id
            ), society_id, society_id))

        updated = cursor.rowcount
        conn.commit()
        return updated > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def mark_notification_as_read(
    notification_id,
    resident_id=None
):
    """Compatibility API; resident ID is required for owner protection."""

    if resident_id is None:
        raise ValueError(
            "Resident ID is required to mark a notification as read."
        )

    return mark_notification_read(
        notification_id,
        resident_id
    )


# =========================================================
# MARK ALL NOTIFICATIONS AS READ
# =========================================================

def mark_all_notifications_read(resident_id):
    """Mark every unread notification belonging to one resident as read."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            return 0

        columns = table_columns(
            cursor,
            "resident_notifications"
        )

        if "read_time" in columns:
            cursor.execute("""
                UPDATE resident_notifications
                SET is_read = 1,
                    read_time = datetime('now', 'localtime')
                WHERE resident_id = ?
                  AND is_read = 0
             AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_notifications'
          AND child_owner.record_key=CAST(resident_notifications.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=resident_notifications.resident_id AND parent_owner.society_id=?)
""", (*(resident_id,), society_id, society_id))
        else:
            cursor.execute("""
                UPDATE resident_notifications
                SET is_read = 1
                WHERE resident_id = ?
                  AND is_read = 0
             AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_notifications'
          AND child_owner.record_key=CAST(resident_notifications.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=resident_notifications.resident_id AND parent_owner.society_id=?)
""", (*(resident_id,), society_id, society_id))

        updated = cursor.rowcount
        conn.commit()
        return updated

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def mark_all_notifications_as_read(resident_id):
    """New-name compatibility wrapper."""
    return mark_all_notifications_read(
        resident_id
    )


# =========================================================
# DELETE NOTIFICATION
# =========================================================

def delete_notification(
    notification_id,
    resident_id
):
    """Delete one notification only when the resident owns it."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            return False

        cursor.execute("""
            DELETE FROM resident_notifications
            WHERE id = ?
              AND resident_id = ?
         AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_notifications'
          AND child_owner.record_key=CAST(resident_notifications.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=resident_notifications.resident_id AND parent_owner.society_id=?)
""", (*(
            notification_id,
            resident_id
        ), society_id, society_id))

        deleted = cursor.rowcount
        cleanup_notification_maps(conn, society_id)
        conn.commit()
        return deleted > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def delete_all_read_notifications(resident_id):
    """Delete only read notifications belonging to one resident."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            return 0

        cursor.execute("""
            DELETE FROM resident_notifications
            WHERE resident_id = ?
              AND is_read = 1
         AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_notifications'
          AND child_owner.record_key=CAST(resident_notifications.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=resident_notifications.resident_id AND parent_owner.society_id=?)
""", (*(resident_id,), society_id, society_id))

        deleted = cursor.rowcount
        cleanup_notification_maps(conn, society_id)
        conn.commit()
        return deleted

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# =========================================================
# GET ONE NOTIFICATION
# =========================================================

def get_notification_by_id(
    notification_id,
    resident_id
):
    """Return one detailed notification only to its owner."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_resident_scope(conn, resident_id)
        if society_id is None:
            return None

        columns = table_columns(
            cursor,
            "resident_notifications"
        )

        reference_type_column = (
            "reference_type"
            if "reference_type" in columns
            else "NULL"
        )

        read_time_column = (
            "read_time"
            if "read_time" in columns
            else "NULL"
        )

        cursor.execute(f"""
            SELECT
                id,
                notification_type,
                title,
                message,
                {reference_type_column} AS reference_type,
                reference_id,
                is_read,
                created_time,
                {read_time_column} AS read_time
            FROM resident_notifications
            WHERE id = ?
              AND resident_id = ?
            AND EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='resident_notifications'
          AND child_owner.record_key=CAST(resident_notifications.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id=resident_notifications.resident_id AND parent_owner.society_id=?)
            LIMIT 1
        """, (*(
            notification_id,
            resident_id
        ), society_id, society_id))

        return cursor.fetchone()

    finally:
        conn.close()
