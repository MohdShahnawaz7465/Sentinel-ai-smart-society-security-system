from database.db import get_connection


# ==========================================================
# Find Resident Using Flat Number
# ==========================================================

def get_resident_by_flat(flat_number):
    """
    Return the active resident belonging to a flat.
    """

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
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
            ORDER BY id ASC
            LIMIT 1
        """, (flat_number,))

        return cursor.fetchone()

    finally:
        conn.close()


# ==========================================================
# Create Notification
# ==========================================================

def create_resident_notification(
    resident_id,
    notification_type,
    title,
    message,
    reference_type=None,
    reference_id=None
):
    """
    Store a notification for a resident.

    Examples of notification_type:
        GUEST_REQUEST
        GUEST_APPROVED
        GUEST_REJECTED
        GUEST_ENTRY
        GUEST_EXIT
        SECURITY_ALERT
    """

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO resident_notifications(
                resident_id,
                notification_type,
                title,
                message,
                reference_type,
                reference_id
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            resident_id,
            notification_type,
            title,
            message,
            reference_type,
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
# Notify Resident Using Flat Number
# ==========================================================

def notify_resident_by_flat(
    flat_number,
    notification_type,
    title,
    message,
    reference_type=None,
    reference_id=None
):
    """
    Find a resident using the flat number and create
    a notification for that resident.
    """

    resident = get_resident_by_flat(flat_number)

    if resident is None:
        print(
            f"⚠️ Active resident not found for flat: "
            f"{flat_number}"
        )
        return None

    resident_id = resident[0]

    notification_id = create_resident_notification(
        resident_id=resident_id,
        notification_type=notification_type,
        title=title,
        message=message,
        reference_type=reference_type,
        reference_id=reference_id
    )

    print(
        f"✅ Notification created for flat "
        f"{flat_number}"
    )

    return notification_id


# ==========================================================
# Get Resident Notifications
# ==========================================================

def get_resident_notifications(
    resident_id,
    unread_only=False,
    limit=50
):
    """
    Return notifications for a particular resident.
    Newest notifications appear first.
    """

    conn = get_connection()
    cursor = conn.cursor()

    try:
        if unread_only:
            cursor.execute("""
                SELECT
                    id,
                    notification_type,
                    title,
                    message,
                    reference_type,
                    reference_id,
                    is_read,
                    created_time,
                    read_time
                FROM resident_notifications
                WHERE resident_id = ?
                  AND is_read = 0
                ORDER BY id DESC
                LIMIT ?
            """, (
                resident_id,
                limit
            ))

        else:
            cursor.execute("""
                SELECT
                    id,
                    notification_type,
                    title,
                    message,
                    reference_type,
                    reference_id,
                    is_read,
                    created_time,
                    read_time
                FROM resident_notifications
                WHERE resident_id = ?
                ORDER BY id DESC
                LIMIT ?
            """, (
                resident_id,
                limit
            ))

        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# Count Unread Notifications
# ==========================================================

def count_unread_notifications(resident_id):
    """
    Return the number of unread notifications.
    """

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
# Mark One Notification as Read
# ==========================================================

def mark_notification_as_read(
    notification_id,
    resident_id=None
):
    """
    Mark one notification as read.

    resident_id can be supplied to ensure that one resident
    cannot modify another resident's notification.
    """

    conn = get_connection()
    cursor = conn.cursor()

    try:
        if resident_id is None:
            cursor.execute("""
                UPDATE resident_notifications
                SET
                    is_read = 1,
                    read_time = datetime(
                        'now',
                        'localtime'
                    )
                WHERE id = ?
            """, (notification_id,))

        else:
            cursor.execute("""
                UPDATE resident_notifications
                SET
                    is_read = 1,
                    read_time = datetime(
                        'now',
                        'localtime'
                    )
                WHERE id = ?
                  AND resident_id = ?
            """, (
                notification_id,
                resident_id
            ))

        updated = cursor.rowcount

        conn.commit()

        return updated > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# Mark All Notifications as Read
# ==========================================================

def mark_all_notifications_as_read(resident_id):
    """
    Mark all unread notifications belonging to a resident
    as read.
    """

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            UPDATE resident_notifications
            SET
                is_read = 1,
                read_time = datetime(
                    'now',
                    'localtime'
                )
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