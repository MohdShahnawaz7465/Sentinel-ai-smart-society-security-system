"""Database operations for Society Announcements and Meetings.

This module is shared by the Society Manager, Resident and Security Staff
portals. All write operations use transactions and all recipient queries are
restricted to the authenticated recipient type and ID supplied by the UI.
"""

from datetime import datetime

from database.create_database import get_connection


RESIDENT = "RESIDENT"
SECURITY_STAFF = "SECURITY_STAFF"

ANNOUNCEMENT_STATUSES = {
    "DRAFT",
    "PUBLISHED",
    "ARCHIVED",
}

MEETING_STATUSES = {
    "SCHEDULED",
    "CANCELLED",
    "COMPLETED",
}

RESPONSE_STATUSES = {
    "PENDING",
    "ACCEPTED",
    "DECLINED",
    "TENTATIVE",
}

AUDIENCE_TYPES = {
    "EVERYONE",
    "ALL_RESIDENTS",
    "BLOCK",
    "FLAT",
    "RESIDENT",
    "ALL_SECURITY_STAFF",
    "SECURITY_STAFF",
}


# ==========================================================
# INTERNAL HELPERS
# ==========================================================

def _clean(value):
    return str(value or "").strip()


def _upper(value):
    return _clean(value).upper()


def _require_text(value, field_name):
    cleaned = _clean(value)

    if not cleaned:
        raise ValueError(f"{field_name} is required.")

    return cleaned


def _normalise_audience(audience_type, target_value=None):
    audience = _upper(audience_type) or "EVERYONE"

    if audience not in AUDIENCE_TYPES:
        raise ValueError("Invalid audience type.")

    target = _clean(target_value) or None

    if audience in {
        "BLOCK",
        "FLAT",
        "RESIDENT",
        "SECURITY_STAFF",
    } and target is None:
        raise ValueError("A target is required for the selected audience.")

    return audience, target


def _normalise_priority(priority):
    value = _upper(priority) or "NORMAL"

    if value not in {"LOW", "NORMAL", "HIGH", "URGENT"}:
        raise ValueError("Invalid priority.")

    return value


def _validate_date_time(meeting_date, start_time, end_time=None):
    meeting_date = _require_text(meeting_date, "Meeting date")
    start_time = _require_text(start_time, "Start time")
    end_time = _clean(end_time) or None

    try:
        datetime.strptime(meeting_date, "%Y-%m-%d")
        datetime.strptime(start_time, "%H:%M")

        if end_time:
            datetime.strptime(end_time, "%H:%M")

    except ValueError as error:
        raise ValueError(
            "Use YYYY-MM-DD for the date and HH:MM for time."
        ) from error

    if end_time and end_time <= start_time:
        raise ValueError("End time must be later than start time.")

    return meeting_date, start_time, end_time


def _resolve_recipients(cursor, audience_type, target_value=None):
    """Return unique (recipient_type, recipient_id) pairs."""

    audience, target = _normalise_audience(
        audience_type,
        target_value,
    )

    recipients = []

    if audience in {"EVERYONE", "ALL_RESIDENTS"}:
        cursor.execute("""
            SELECT id
            FROM residents
            WHERE LOWER(COALESCE(status, 'active')) = 'active'
        """)

        recipients.extend(
            (RESIDENT, row[0])
            for row in cursor.fetchall()
        )

    elif audience == "BLOCK":
        cursor.execute("""
            SELECT id
            FROM residents
            WHERE LOWER(TRIM(COALESCE(block, '')))
                    = LOWER(TRIM(?))
              AND LOWER(COALESCE(status, 'active')) = 'active'
        """, (target,))

        recipients.extend(
            (RESIDENT, row[0])
            for row in cursor.fetchall()
        )

    elif audience == "FLAT":
        cursor.execute("""
            SELECT id
            FROM residents
            WHERE LOWER(TRIM(flat_number)) = LOWER(TRIM(?))
              AND LOWER(COALESCE(status, 'active')) = 'active'
        """, (target,))

        recipients.extend(
            (RESIDENT, row[0])
            for row in cursor.fetchall()
        )

    elif audience == "RESIDENT":
        cursor.execute("""
            SELECT id
            FROM residents
            WHERE id = ?
              AND LOWER(COALESCE(status, 'active')) = 'active'
        """, (int(target),))

        recipients.extend(
            (RESIDENT, row[0])
            for row in cursor.fetchall()
        )

    if audience in {"EVERYONE", "ALL_SECURITY_STAFF"}:
        cursor.execute("""
            SELECT id
            FROM security_staff
            WHERE UPPER(COALESCE(status, 'ACTIVE')) = 'ACTIVE'
        """)

        recipients.extend(
            (SECURITY_STAFF, row[0])
            for row in cursor.fetchall()
        )

    elif audience == "SECURITY_STAFF":
        cursor.execute("""
            SELECT id
            FROM security_staff
            WHERE id = ?
              AND UPPER(COALESCE(status, 'ACTIVE')) = 'ACTIVE'
        """, (int(target),))

        recipients.extend(
            (SECURITY_STAFF, row[0])
            for row in cursor.fetchall()
        )

    return list(dict.fromkeys(recipients))


def _replace_announcement_recipients(
    cursor,
    announcement_id,
    audience_type,
    target_value,
):
    recipients = _resolve_recipients(
        cursor,
        audience_type,
        target_value,
    )

    cursor.execute("""
        DELETE FROM announcement_recipients
        WHERE announcement_id = ?
    """, (announcement_id,))

    cursor.executemany("""
        INSERT INTO announcement_recipients(
            announcement_id,
            recipient_type,
            recipient_id
        )
        VALUES (?, ?, ?)
    """, [
        (announcement_id, recipient_type, recipient_id)
        for recipient_type, recipient_id in recipients
    ])

    return len(recipients)


def _replace_meeting_participants(
    cursor,
    meeting_id,
    audience_type,
    target_value,
):
    participants = _resolve_recipients(
        cursor,
        audience_type,
        target_value,
    )

    cursor.execute("""
        DELETE FROM meeting_participants
        WHERE meeting_id = ?
    """, (meeting_id,))

    cursor.executemany("""
        INSERT INTO meeting_participants(
            meeting_id,
            participant_type,
            participant_id
        )
        VALUES (?, ?, ?)
    """, [
        (meeting_id, participant_type, participant_id)
        for participant_type, participant_id in participants
    ])

    return len(participants)


def _create_resident_notifications(
    cursor,
    resident_ids,
    notification_type,
    title,
    message,
    reference_id,
):
    """Create notifications inside the caller's active transaction.

    An exact type/reference/message match is treated as a duplicate. This
    makes publish and status actions safe to retry while still allowing a
    genuinely changed meeting or announcement to create a fresh notification.
    """

    created = 0

    for resident_id in dict.fromkeys(resident_ids):
        cursor.execute("""
            INSERT INTO resident_notifications(
                resident_id,
                notification_type,
                title,
                message,
                reference_id,
                is_read
            )
            SELECT ?, ?, ?, ?, ?, 0
            WHERE NOT EXISTS (
                SELECT 1
                FROM resident_notifications
                WHERE resident_id = ?
                  AND notification_type = ?
                  AND reference_id = ?
                  AND message = ?
            )
        """, (
            resident_id,
            notification_type,
            title,
            message,
            reference_id,
            resident_id,
            notification_type,
            reference_id,
            message,
        ))
        created += cursor.rowcount

    return created


def _announcement_resident_ids(cursor, announcement_id):
    cursor.execute("""
        SELECT recipient_id
        FROM announcement_recipients
        WHERE announcement_id = ?
          AND recipient_type = 'RESIDENT'
    """, (announcement_id,))
    return [row[0] for row in cursor.fetchall()]


def _meeting_resident_ids(cursor, meeting_id):
    cursor.execute("""
        SELECT participant_id
        FROM meeting_participants
        WHERE meeting_id = ?
          AND participant_type = 'RESIDENT'
    """, (meeting_id,))
    return [row[0] for row in cursor.fetchall()]


def _announcement_notification(
    cursor,
    announcement_id,
    title,
    message,
):
    return _create_resident_notifications(
        cursor,
        _announcement_resident_ids(cursor, announcement_id),
        "ANNOUNCEMENT",
        f"Society Announcement: {title}",
        message,
        announcement_id,
    )


def _meeting_message(meeting_date, start_time, venue=None):
    location = _clean(venue) or "Online meeting"
    return (
        f"Scheduled for {meeting_date} at {start_time}. "
        f"Venue: {location}. Open Communications to respond."
    )


def _meeting_notification(
    cursor,
    meeting_id,
    notification_type,
    notification_title,
    message,
):
    return _create_resident_notifications(
        cursor,
        _meeting_resident_ids(cursor, meeting_id),
        notification_type,
        notification_title,
        message,
        meeting_id,
    )


# ==========================================================
# ANNOUNCEMENT MANAGER OPERATIONS
# ==========================================================

def create_announcement(
    title,
    message,
    category="GENERAL",
    priority="NORMAL",
    audience_type="EVERYONE",
    target_value=None,
    publish_time=None,
    expiry_time=None,
    status="DRAFT",
    created_by=None,
):
    title = _require_text(title, "Announcement title")
    message = _require_text(message, "Announcement message")
    category = _upper(category) or "GENERAL"
    priority = _normalise_priority(priority)
    audience_type, target_value = _normalise_audience(
        audience_type,
        target_value,
    )
    status = _upper(status) or "DRAFT"

    if status not in ANNOUNCEMENT_STATUSES:
        raise ValueError("Invalid announcement status.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO society_announcements(
                title,
                message,
                category,
                priority,
                audience_type,
                target_value,
                publish_time,
                expiry_time,
                status,
                created_by
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            title,
            message,
            category,
            priority,
            audience_type,
            target_value,
            _clean(publish_time) or None,
            _clean(expiry_time) or None,
            status,
            created_by,
        ))

        announcement_id = cursor.lastrowid
        recipient_count = 0

        if status == "PUBLISHED":
            cursor.execute("""
                UPDATE society_announcements
                SET publish_time = COALESCE(
                    publish_time,
                    datetime('now', 'localtime')
                )
                WHERE id = ?
            """, (announcement_id,))

            recipient_count = _replace_announcement_recipients(
                cursor,
                announcement_id,
                audience_type,
                target_value,
            )
            _announcement_notification(
                cursor,
                announcement_id,
                title,
                message,
            )

        conn.commit()

        return announcement_id, recipient_count

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def update_announcement(
    announcement_id,
    title,
    message,
    category="GENERAL",
    priority="NORMAL",
    audience_type="EVERYONE",
    target_value=None,
    publish_time=None,
    expiry_time=None,
):
    title = _require_text(title, "Announcement title")
    message = _require_text(message, "Announcement message")
    category = _upper(category) or "GENERAL"
    priority = _normalise_priority(priority)
    audience_type, target_value = _normalise_audience(
        audience_type,
        target_value,
    )

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT status
            FROM society_announcements
            WHERE id = ?
        """, (announcement_id,))

        current = cursor.fetchone()

        if current is None:
            return False

        if current[0] == "ARCHIVED":
            raise ValueError("Archived announcements cannot be edited.")

        cursor.execute("""
            UPDATE society_announcements
            SET title = ?,
                message = ?,
                category = ?,
                priority = ?,
                audience_type = ?,
                target_value = ?,
                publish_time = ?,
                expiry_time = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (
            title,
            message,
            category,
            priority,
            audience_type,
            target_value,
            _clean(publish_time) or None,
            _clean(expiry_time) or None,
            announcement_id,
        ))

        if current[0] == "PUBLISHED":
            _replace_announcement_recipients(
                cursor,
                announcement_id,
                audience_type,
                target_value,
            )
            _announcement_notification(
                cursor,
                announcement_id,
                title,
                message,
            )

        conn.commit()
        return True

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def publish_announcement(announcement_id):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT
                audience_type,
                target_value,
                status,
                title,
                message
            FROM society_announcements
            WHERE id = ?
        """, (announcement_id,))

        row = cursor.fetchone()

        if row is None:
            return False, 0

        if row[2] == "ARCHIVED":
            raise ValueError("Archived announcements cannot be published.")

        recipient_count = _replace_announcement_recipients(
            cursor,
            announcement_id,
            row[0],
            row[1],
        )
        _announcement_notification(
            cursor,
            announcement_id,
            row[3],
            row[4],
        )

        cursor.execute("""
            UPDATE society_announcements
            SET status = 'PUBLISHED',
                publish_time = COALESCE(
                    publish_time,
                    datetime('now', 'localtime')
                ),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (announcement_id,))

        conn.commit()
        return True, recipient_count

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def archive_announcement(announcement_id):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            UPDATE society_announcements
            SET status = 'ARCHIVED',
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (announcement_id,))

        changed = cursor.rowcount > 0
        conn.commit()
        return changed

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def delete_announcement(announcement_id):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            DELETE FROM society_announcements
            WHERE id = ?
        """, (announcement_id,))

        changed = cursor.rowcount > 0
        conn.commit()
        return changed

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def get_announcement_by_id(announcement_id):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT
                a.id,
                a.title,
                a.message,
                a.category,
                a.priority,
                a.audience_type,
                a.target_value,
                a.publish_time,
                a.expiry_time,
                a.status,
                a.created_by,
                a.created_time,
                a.updated_time,
                COALESCE(sa.full_name, '-') AS manager_name
            FROM society_announcements a
            LEFT JOIN society_admins sa
                ON a.created_by = sa.id
            WHERE a.id = ?
        """, (announcement_id,))

        return cursor.fetchone()

    finally:
        conn.close()


def get_all_announcements(status=None, keyword=None, limit=200):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        clauses = []
        params = []

        if status and _upper(status) != "ALL":
            clauses.append("a.status = ?")
            params.append(_upper(status))

        if _clean(keyword):
            clauses.append("(a.title LIKE ? OR a.message LIKE ?)")
            search = f"%{_clean(keyword)}%"
            params.extend((search, search))

        where_sql = (
            "WHERE " + " AND ".join(clauses)
            if clauses
            else ""
        )

        params.append(max(1, int(limit)))

        cursor.execute(f"""
            SELECT
                a.id,
                a.title,
                a.category,
                a.priority,
                a.audience_type,
                a.target_value,
                a.publish_time,
                a.expiry_time,
                a.status,
                a.created_time,
                COALESCE(sa.full_name, '-') AS manager_name,
                COUNT(ar.id) AS recipients,
                COALESCE(SUM(ar.is_read), 0) AS reads
            FROM society_announcements a
            LEFT JOIN society_admins sa
                ON a.created_by = sa.id
            LEFT JOIN announcement_recipients ar
                ON a.id = ar.announcement_id
            {where_sql}
            GROUP BY a.id
            ORDER BY a.id DESC
            LIMIT ?
        """, params)

        return cursor.fetchall()

    finally:
        conn.close()


def announcement_counts():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT
                COUNT(*),
                SUM(CASE WHEN status = 'DRAFT' THEN 1 ELSE 0 END),
                SUM(CASE WHEN status = 'PUBLISHED' THEN 1 ELSE 0 END),
                SUM(CASE WHEN status = 'ARCHIVED' THEN 1 ELSE 0 END)
            FROM society_announcements
        """)

        row = cursor.fetchone()

        return {
            "ALL": row[0] or 0,
            "DRAFT": row[1] or 0,
            "PUBLISHED": row[2] or 0,
            "ARCHIVED": row[3] or 0,
        }

    finally:
        conn.close()


# ==========================================================
# ANNOUNCEMENT RECIPIENT OPERATIONS
# ==========================================================

def get_recipient_announcements(
    recipient_type,
    recipient_id,
    unread_only=False,
    limit=100,
):
    recipient_type = _upper(recipient_type)

    if recipient_type not in {RESIDENT, SECURITY_STAFF}:
        raise ValueError("Invalid recipient type.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        unread_sql = "AND ar.is_read = 0" if unread_only else ""

        cursor.execute(f"""
            SELECT
                a.id,
                a.title,
                a.message,
                a.category,
                a.priority,
                a.audience_type,
                a.publish_time,
                a.expiry_time,
                ar.is_read,
                ar.read_time,
                a.created_time
            FROM announcement_recipients ar
            JOIN society_announcements a
                ON ar.announcement_id = a.id
            WHERE ar.recipient_type = ?
              AND ar.recipient_id = ?
              AND a.status = 'PUBLISHED'
              AND (
                    a.expiry_time IS NULL
                    OR a.expiry_time = ''
                    OR datetime(a.expiry_time)
                        >= datetime('now', 'localtime')
              )
              {unread_sql}
            ORDER BY
                CASE a.priority
                    WHEN 'URGENT' THEN 1
                    WHEN 'HIGH' THEN 2
                    WHEN 'NORMAL' THEN 3
                    ELSE 4
                END,
                a.id DESC
            LIMIT ?
        """, (
            recipient_type,
            recipient_id,
            max(1, int(limit)),
        ))

        return cursor.fetchall()

    finally:
        conn.close()


def count_unread_announcements(recipient_type, recipient_id):
    recipient_type = _upper(recipient_type)
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT COUNT(*)
            FROM announcement_recipients ar
            JOIN society_announcements a
                ON ar.announcement_id = a.id
            WHERE ar.recipient_type = ?
              AND ar.recipient_id = ?
              AND ar.is_read = 0
              AND a.status = 'PUBLISHED'
              AND (
                    a.expiry_time IS NULL
                    OR a.expiry_time = ''
                    OR datetime(a.expiry_time)
                        >= datetime('now', 'localtime')
              )
        """, (recipient_type, recipient_id))

        return cursor.fetchone()[0]

    finally:
        conn.close()


def mark_announcement_read(
    announcement_id,
    recipient_type,
    recipient_id,
):
    recipient_type = _upper(recipient_type)
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            UPDATE announcement_recipients
            SET is_read = 1,
                read_time = COALESCE(
                    read_time,
                    datetime('now', 'localtime')
                )
            WHERE announcement_id = ?
              AND recipient_type = ?
              AND recipient_id = ?
        """, (
            announcement_id,
            recipient_type,
            recipient_id,
        ))

        changed = cursor.rowcount > 0
        conn.commit()
        return changed

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def mark_all_announcements_read(recipient_type, recipient_id):
    recipient_type = _upper(recipient_type)
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            UPDATE announcement_recipients
            SET is_read = 1,
                read_time = datetime('now', 'localtime')
            WHERE recipient_type = ?
              AND recipient_id = ?
              AND is_read = 0
        """, (recipient_type, recipient_id))

        changed = cursor.rowcount
        conn.commit()
        return changed

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# MEETING MANAGER OPERATIONS
# ==========================================================

def create_meeting(
    title,
    agenda,
    meeting_date,
    start_time,
    end_time=None,
    venue=None,
    online_link=None,
    audience_type="EVERYONE",
    target_value=None,
    priority="NORMAL",
    created_by=None,
):
    title = _require_text(title, "Meeting title")
    meeting_date, start_time, end_time = _validate_date_time(
        meeting_date,
        start_time,
        end_time,
    )
    audience_type, target_value = _normalise_audience(
        audience_type,
        target_value,
    )
    priority = _normalise_priority(priority)

    if not _clean(venue) and not _clean(online_link):
        raise ValueError("Enter a venue or an online meeting link.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO society_meetings(
                title,
                agenda,
                meeting_date,
                start_time,
                end_time,
                venue,
                online_link,
                audience_type,
                target_value,
                priority,
                status,
                created_by
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'SCHEDULED', ?)
        """, (
            title,
            _clean(agenda) or None,
            meeting_date,
            start_time,
            end_time,
            _clean(venue) or None,
            _clean(online_link) or None,
            audience_type,
            target_value,
            priority,
            created_by,
        ))

        meeting_id = cursor.lastrowid
        participant_count = _replace_meeting_participants(
            cursor,
            meeting_id,
            audience_type,
            target_value,
        )
        _meeting_notification(
            cursor,
            meeting_id,
            "MEETING_INVITATION",
            f"Meeting Invitation: {title}",
            _meeting_message(
                meeting_date,
                start_time,
                venue,
            ),
        )

        conn.commit()
        return meeting_id, participant_count

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def update_meeting(
    meeting_id,
    title,
    agenda,
    meeting_date,
    start_time,
    end_time=None,
    venue=None,
    online_link=None,
    audience_type="EVERYONE",
    target_value=None,
    priority="NORMAL",
):
    title = _require_text(title, "Meeting title")
    meeting_date, start_time, end_time = _validate_date_time(
        meeting_date,
        start_time,
        end_time,
    )
    audience_type, target_value = _normalise_audience(
        audience_type,
        target_value,
    )
    priority = _normalise_priority(priority)

    if not _clean(venue) and not _clean(online_link):
        raise ValueError("Enter a venue or an online meeting link.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT status
            FROM society_meetings
            WHERE id = ?
        """, (meeting_id,))

        current = cursor.fetchone()

        if current is None:
            return False, 0

        if current[0] != "SCHEDULED":
            raise ValueError("Only scheduled meetings can be edited.")

        cursor.execute("""
            UPDATE society_meetings
            SET title = ?,
                agenda = ?,
                meeting_date = ?,
                start_time = ?,
                end_time = ?,
                venue = ?,
                online_link = ?,
                audience_type = ?,
                target_value = ?,
                priority = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (
            title,
            _clean(agenda) or None,
            meeting_date,
            start_time,
            end_time,
            _clean(venue) or None,
            _clean(online_link) or None,
            audience_type,
            target_value,
            priority,
            meeting_id,
        ))

        participant_count = _replace_meeting_participants(
            cursor,
            meeting_id,
            audience_type,
            target_value,
        )
        _meeting_notification(
            cursor,
            meeting_id,
            "MEETING_UPDATED",
            f"Meeting Updated: {title}",
            _meeting_message(
                meeting_date,
                start_time,
                venue,
            ),
        )

        conn.commit()
        return True, participant_count

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def cancel_meeting(meeting_id, reason=None):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT title, meeting_date, start_time
            FROM society_meetings
            WHERE id = ?
              AND status = 'SCHEDULED'
        """, (meeting_id,))
        meeting = cursor.fetchone()

        cursor.execute("""
            UPDATE society_meetings
            SET status = 'CANCELLED',
                cancel_reason = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
              AND status = 'SCHEDULED'
        """, (_clean(reason) or None, meeting_id))

        changed = cursor.rowcount > 0

        if changed and meeting:
            reason_text = _clean(reason) or "No reason provided"
            _meeting_notification(
                cursor,
                meeting_id,
                "MEETING_CANCELLED",
                f"Meeting Cancelled: {meeting[0]}",
                (
                    f"The meeting scheduled for {meeting[1]} at "
                    f"{meeting[2]} was cancelled. Reason: {reason_text}."
                ),
            )

        conn.commit()
        return changed

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def complete_meeting(meeting_id, completion_notes=None):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT title, meeting_date, start_time
            FROM society_meetings
            WHERE id = ?
              AND status = 'SCHEDULED'
        """, (meeting_id,))
        meeting = cursor.fetchone()

        cursor.execute("""
            UPDATE society_meetings
            SET status = 'COMPLETED',
                completion_notes = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
              AND status = 'SCHEDULED'
        """, (_clean(completion_notes) or None, meeting_id))

        changed = cursor.rowcount > 0

        if changed and meeting:
            notes = _clean(completion_notes)
            message = (
                f"The meeting held on {meeting[1]} at {meeting[2]} "
                "has been marked completed."
            )
            if notes:
                message += f" Notes: {notes}"

            _meeting_notification(
                cursor,
                meeting_id,
                "MEETING_COMPLETED",
                f"Meeting Completed: {meeting[0]}",
                message,
            )

        conn.commit()
        return changed

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def delete_meeting(meeting_id):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            DELETE FROM society_meetings
            WHERE id = ?
        """, (meeting_id,))

        changed = cursor.rowcount > 0
        conn.commit()
        return changed

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def get_meeting_by_id(meeting_id):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT
                m.id,
                m.title,
                m.agenda,
                m.meeting_date,
                m.start_time,
                m.end_time,
                m.venue,
                m.online_link,
                m.audience_type,
                m.target_value,
                m.priority,
                m.status,
                m.cancel_reason,
                m.completion_notes,
                m.created_by,
                m.created_time,
                m.updated_time,
                COALESCE(sa.full_name, '-') AS manager_name
            FROM society_meetings m
            LEFT JOIN society_admins sa
                ON m.created_by = sa.id
            WHERE m.id = ?
        """, (meeting_id,))

        return cursor.fetchone()

    finally:
        conn.close()


def get_all_meetings(status=None, keyword=None, limit=200):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        clauses = []
        params = []

        if status and _upper(status) != "ALL":
            clauses.append("m.status = ?")
            params.append(_upper(status))

        if _clean(keyword):
            clauses.append("(m.title LIKE ? OR m.agenda LIKE ?)")
            search = f"%{_clean(keyword)}%"
            params.extend((search, search))

        where_sql = (
            "WHERE " + " AND ".join(clauses)
            if clauses
            else ""
        )

        params.append(max(1, int(limit)))

        cursor.execute(f"""
            SELECT
                m.id,
                m.title,
                m.meeting_date,
                m.start_time,
                m.end_time,
                m.venue,
                m.audience_type,
                m.target_value,
                m.priority,
                m.status,
                m.created_time,
                COALESCE(sa.full_name, '-') AS manager_name,
                COUNT(mp.id) AS participants,
                SUM(CASE WHEN mp.response_status = 'ACCEPTED'
                    THEN 1 ELSE 0 END) AS accepted,
                SUM(CASE WHEN mp.response_status = 'DECLINED'
                    THEN 1 ELSE 0 END) AS declined,
                SUM(CASE WHEN mp.response_status = 'PENDING'
                    THEN 1 ELSE 0 END) AS pending
            FROM society_meetings m
            LEFT JOIN society_admins sa
                ON m.created_by = sa.id
            LEFT JOIN meeting_participants mp
                ON m.id = mp.meeting_id
            {where_sql}
            GROUP BY m.id
            ORDER BY m.meeting_date DESC, m.start_time DESC, m.id DESC
            LIMIT ?
        """, params)

        return cursor.fetchall()

    finally:
        conn.close()


def meeting_counts():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT
                COUNT(*),
                SUM(CASE WHEN status = 'SCHEDULED' THEN 1 ELSE 0 END),
                SUM(CASE WHEN status = 'CANCELLED' THEN 1 ELSE 0 END),
                SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END),
                SUM(CASE
                    WHEN status = 'SCHEDULED'
                     AND date(meeting_date) = date('now', 'localtime')
                    THEN 1 ELSE 0
                END)
            FROM society_meetings
        """)

        row = cursor.fetchone()

        return {
            "ALL": row[0] or 0,
            "SCHEDULED": row[1] or 0,
            "CANCELLED": row[2] or 0,
            "COMPLETED": row[3] or 0,
            "TODAY": row[4] or 0,
        }

    finally:
        conn.close()


# ==========================================================
# MEETING PARTICIPANT OPERATIONS
# ==========================================================

def get_recipient_meetings(
    participant_type,
    participant_id,
    upcoming_only=False,
    limit=100,
):
    participant_type = _upper(participant_type)

    if participant_type not in {RESIDENT, SECURITY_STAFF}:
        raise ValueError("Invalid participant type.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        upcoming_sql = """
            AND m.status = 'SCHEDULED'
            AND date(m.meeting_date) >= date('now', 'localtime')
        """ if upcoming_only else ""

        cursor.execute(f"""
            SELECT
                m.id,
                m.title,
                m.agenda,
                m.meeting_date,
                m.start_time,
                m.end_time,
                m.venue,
                m.online_link,
                m.priority,
                m.status,
                m.cancel_reason,
                mp.response_status,
                mp.response_note,
                mp.invitation_read,
                mp.invitation_read_time,
                mp.responded_time
            FROM meeting_participants mp
            JOIN society_meetings m
                ON mp.meeting_id = m.id
            WHERE mp.participant_type = ?
              AND mp.participant_id = ?
              {upcoming_sql}
            ORDER BY
                CASE WHEN m.status = 'SCHEDULED' THEN 0 ELSE 1 END,
                m.meeting_date ASC,
                m.start_time ASC,
                m.id DESC
            LIMIT ?
        """, (
            participant_type,
            participant_id,
            max(1, int(limit)),
        ))

        return cursor.fetchall()

    finally:
        conn.close()


def count_unread_meeting_invitations(
    participant_type,
    participant_id,
):
    participant_type = _upper(participant_type)
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT COUNT(*)
            FROM meeting_participants mp
            JOIN society_meetings m
                ON mp.meeting_id = m.id
            WHERE mp.participant_type = ?
              AND mp.participant_id = ?
              AND mp.invitation_read = 0
              AND m.status = 'SCHEDULED'
        """, (participant_type, participant_id))

        return cursor.fetchone()[0]

    finally:
        conn.close()


def mark_meeting_invitation_read(
    meeting_id,
    participant_type,
    participant_id,
):
    participant_type = _upper(participant_type)
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            UPDATE meeting_participants
            SET invitation_read = 1,
                invitation_read_time = COALESCE(
                    invitation_read_time,
                    datetime('now', 'localtime')
                )
            WHERE meeting_id = ?
              AND participant_type = ?
              AND participant_id = ?
        """, (
            meeting_id,
            participant_type,
            participant_id,
        ))

        changed = cursor.rowcount > 0
        conn.commit()
        return changed

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def respond_to_meeting(
    meeting_id,
    participant_type,
    participant_id,
    response_status,
    response_note=None,
):
    participant_type = _upper(participant_type)
    response_status = _upper(response_status)

    if participant_type not in {RESIDENT, SECURITY_STAFF}:
        raise ValueError("Invalid participant type.")

    if response_status not in RESPONSE_STATUSES - {"PENDING"}:
        raise ValueError("Invalid meeting response.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            UPDATE meeting_participants
            SET response_status = ?,
                response_note = ?,
                responded_time = datetime('now', 'localtime'),
                invitation_read = 1,
                invitation_read_time = COALESCE(
                    invitation_read_time,
                    datetime('now', 'localtime')
                )
            WHERE meeting_id = ?
              AND participant_type = ?
              AND participant_id = ?
              AND EXISTS (
                    SELECT 1
                    FROM society_meetings m
                    WHERE m.id = meeting_participants.meeting_id
                      AND m.status = 'SCHEDULED'
              )
        """, (
            response_status,
            _clean(response_note) or None,
            meeting_id,
            participant_type,
            participant_id,
        ))

        changed = cursor.rowcount > 0
        conn.commit()
        return changed

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def get_meeting_participants(meeting_id):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT
                mp.id,
                mp.participant_type,
                mp.participant_id,
                CASE
                    WHEN mp.participant_type = 'RESIDENT'
                        THEN COALESCE(r.name, 'Unknown Resident')
                    WHEN mp.participant_type = 'SECURITY_STAFF'
                        THEN COALESCE(ss.name, 'Unknown Staff')
                    ELSE 'Unknown'
                END AS participant_name,
                CASE
                    WHEN mp.participant_type = 'RESIDENT'
                        THEN COALESCE(r.flat_number, '-')
                    ELSE '-'
                END AS flat_number,
                mp.response_status,
                mp.response_note,
                mp.invitation_read,
                mp.responded_time
            FROM meeting_participants mp
            LEFT JOIN residents r
                ON mp.participant_type = 'RESIDENT'
               AND mp.participant_id = r.id
            LEFT JOIN security_staff ss
                ON mp.participant_type = 'SECURITY_STAFF'
               AND mp.participant_id = ss.id
            WHERE mp.meeting_id = ?
            ORDER BY mp.participant_type, participant_name
        """, (meeting_id,))

        return cursor.fetchall()

    finally:
        conn.close()


def communication_counts_for_recipient(recipient_type, recipient_id):
    """Return portal badge counts for one resident or staff member."""

    return {
        "UNREAD_ANNOUNCEMENTS": count_unread_announcements(
            recipient_type,
            recipient_id,
        ),
        "UNREAD_MEETINGS": count_unread_meeting_invitations(
            recipient_type,
            recipient_id,
        ),
    }
