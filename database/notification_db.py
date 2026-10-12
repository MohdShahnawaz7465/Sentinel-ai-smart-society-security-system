from database.create_database import get_connection


# ==========================================================
# CREATE NOTIFICATION
# ==========================================================

def create_notification(
    resident_id,
    notification_type,
    title,
    message,
    reference_id=None
):
    """Create one notification for a resident."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO resident_notifications(
                resident_id,
                notification_type,
                title,
                message,
                reference_id
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            resident_id,
            notification_type,
            title,
            message,
            reference_id
        ))

        notification_id = cursor.lastrowid

        conn.commit()

        return notification_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# GET RESIDENT NOTIFICATIONS
# ==========================================================

def get_resident_notifications(resident_id):
    """Return a resident's notifications, newest first."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT
                id,
                resident_id,
                notification_type,
                title,
                message,
                reference_id,
                is_read,
                created_time
            FROM resident_notifications
            WHERE resident_id = ?
            ORDER BY id DESC
        """, (resident_id,))

        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# GET UNREAD NOTIFICATION COUNT
# ==========================================================

def get_unread_notification_count(resident_id):
    """Return the number of unread notifications."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT COUNT(*)
            FROM resident_notifications
            WHERE resident_id = ?
              AND is_read = 0
        """, (resident_id,))

        return cursor.fetchone()[0]

    finally:
        conn.close()


# ==========================================================
# MARK ONE NOTIFICATION AS READ
# ==========================================================

def mark_notification_read(notification_id):
    """Mark one notification as read."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            UPDATE resident_notifications
            SET is_read = 1
            WHERE id = ?
        """, (notification_id,))

        updated = cursor.rowcount

        conn.commit()

        return updated > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# MARK ALL NOTIFICATIONS AS READ
# ==========================================================

def mark_all_notifications_read(resident_id):
    """Mark all unread notifications for one resident as read."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            UPDATE resident_notifications
            SET is_read = 1
            WHERE resident_id = ?
              AND is_read = 0
        """, (resident_id,))

        updated = cursor.rowcount

        conn.commit()

        return updated

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# DELETE NOTIFICATION
# ==========================================================

def delete_notification(notification_id):
    """Delete one notification."""

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            DELETE FROM resident_notifications
            WHERE id = ?
        """, (notification_id,))

        deleted = cursor.rowcount

        conn.commit()

        return deleted > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
