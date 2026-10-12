from database.create_database import get_connection
from database.resident_notification_db import create_resident_notification
from database.complaint_scope import (
    complaint_condition, complaint_update_condition, begin_complaint_write,
    bind_complaint, map_complaint, require_complaint_actor, guard_complaint_work,
)
from database.staff_work_scope import _owner_condition, map_work_record, bind_work_order



# ==========================================================
# COMPLAINT CONSTANTS
# ==========================================================

COMPLAINT_CATEGORIES = (
    "WATER",
    "ELECTRICITY",
    "LIFT",
    "CLEANLINESS",
    "PARKING",
    "NOISE",
    "SECURITY",
    "MAINTENANCE",
    "OTHER",
)

COMPLAINT_PRIORITIES = (
    "LOW",
    "NORMAL",
    "HIGH",
    "URGENT",
)

COMPLAINT_STATUSES = (
    "OPEN",
    "ASSIGNED",
    "IN_PROGRESS",
    "AWAITING_MANAGER_APPROVAL",
    "RESOLVED",
    "CLOSED",
    "REOPENED",
    "REJECTED",
)

ACTIVE_COMPLAINT_STATUSES = (
    "OPEN",
    "ASSIGNED",
    "IN_PROGRESS",
    "AWAITING_MANAGER_APPROVAL",
    "REOPENED",
)

COMPLAINT_COLUMNS = """
    c.id,
    c.resident_id,
    COALESCE(c.resident_name, r.name, '-'),
    c.flat_number,
    c.category,
    c.subject,
    c.description,
    c.priority,
    c.location,
    c.attachment_path,
    c.status,
    c.assigned_staff_id,
    COALESCE(c.assigned_staff_name, s.name),
    c.assigned_by,
    c.resolution_notes,
    c.created_time,
    c.updated_time,
    c.resolved_time,
    c.closed_time
    ,c.assigned_to_type
    ,c.assigned_to_id
    ,c.assigned_to_name
    ,c.manager_approval_status
    ,c.manager_review_notes
    ,c.manager_reviewed_time
"""

UPDATE_COLUMNS = """
    id,
    complaint_id,
    update_type,
    old_status,
    new_status,
    message,
    actor_type,
    actor_id,
    actor_name,
    attachment_path,
    created_time
"""


# ==========================================================
# INTERNAL HELPERS
# ==========================================================

def _clean_text(value):
    return str(value or "").strip()


def _notify_complaint_resident(
    complaint,
    title,
    message,
    reference_id=None,
):
    """Notify the complaint owner without undoing a committed action."""
    if complaint is None or complaint[1] is None:
        return None

    try:
        current = get_complaint_by_id(complaint[0])
        if current is None or current[1] != complaint[1]:
            return None
        return create_resident_notification(
            resident_id=complaint[1],
            notification_type="STAFF_WORK",
            title=title,
            message=message,
            reference_type="SERVICE_WORK_ORDER",
            reference_id=reference_id or complaint[0],
        )
    except Exception as error:
        print("Complaint resident notification error:", error)
        return None


def _normalize_choice(value, allowed, default):
    normalized = _clean_text(value).upper()
    return normalized if normalized in allowed else default


def _normalize_category(category):
    return _normalize_choice(category, COMPLAINT_CATEGORIES, "OTHER")


def _normalize_priority(priority):
    return _normalize_choice(priority, COMPLAINT_PRIORITIES, "NORMAL")


def _normalize_status(status):
    normalized = _clean_text(status).upper()
    if normalized not in COMPLAINT_STATUSES:
        raise ValueError(f"Invalid complaint status: {status}")
    return normalized


def _normalize_actor_type(actor_type):
    normalized = _clean_text(actor_type).upper()
    allowed = {
        "RESIDENT", "SECURITY", "SERVICE_STAFF", "MANAGER", "SYSTEM"
    }
    if normalized not in allowed:
        raise ValueError(f"Invalid complaint actor type: {actor_type}")
    return normalized


def _resident_details(cursor, resident_id):
    cursor.execute(f"""
        SELECT id, name, flat_number
        FROM residents
        WHERE {_owner_condition('residents','residents')} AND id = ?
          AND LOWER(COALESCE(status, 'active')) = 'active'
    """, (resident_id,))
    return cursor.fetchone()


def _staff_details(cursor, staff_id):
    cursor.execute(f"""
        SELECT id, name
        FROM security_staff
        WHERE {_owner_condition('security_staff','security_staff')} AND id = ?
          AND UPPER(COALESCE(status, 'ACTIVE')) = 'ACTIVE'
    """, (staff_id,))
    return cursor.fetchone()


def _service_staff_details(cursor, staff_id):
    cursor.execute(f"""
        SELECT id, name, staff_type
        FROM society_service_staff
        WHERE {_owner_condition('society_service_staff','society_service_staff')} AND id = ?
          AND UPPER(COALESCE(status, 'ACTIVE')) = 'ACTIVE'
    """, (staff_id,))
    return cursor.fetchone()


def _worker_matches(complaint, actor_type, actor_id):
    assigned_type = _clean_text(complaint[19]).upper()
    assigned_id = complaint[20]
    return assigned_type == actor_type and assigned_id == actor_id


def _insert_update(
    cursor,
    complaint_id,
    update_type,
    actor_type,
    actor_id=None,
    actor_name="",
    message="",
    old_status=None,
    new_status=None,
    attachment_path=None,
):
    bind_complaint(cursor.connection, complaint_id)
    cursor.execute("""
        INSERT INTO complaint_updates(
            complaint_id,
            update_type,
            old_status,
            new_status,
            message,
            actor_type,
            actor_id,
            actor_name,
            attachment_path
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        complaint_id,
        _clean_text(update_type).upper() or "COMMENT",
        old_status,
        new_status,
        _clean_text(message),
        _normalize_actor_type(actor_type),
        actor_id,
        _clean_text(actor_name),
        _clean_text(attachment_path) or None,
    ))
    update_id = cursor.lastrowid
    map_work_record(cursor.connection, 'complaint_updates', update_id)
    return update_id


def _insert_work_history(
    cursor,
    work_order_id,
    complaint,
    worker_type,
    worker_id,
    worker_name,
    action_type,
    actor_type,
    actor_id=None,
    actor_name="",
    old_status=None,
    new_status=None,
    details="",
):
    """Insert one flat-work audit event in the current transaction."""
    bind_work_order(cursor.connection, work_order_id)
    cursor.execute("""
        INSERT INTO service_work_history(
            work_order_id,
            society_visit_id,
            staff_group,
            staff_id,
            staff_name,
            resident_id,
            flat_number,
            action_type,
            old_status,
            new_status,
            action_details,
            performed_by_type,
            performed_by_id,
            performed_by_name,
            event_time
        )
        VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                datetime('now', 'localtime'))
    """, (
        work_order_id,
        worker_type,
        worker_id,
        worker_name,
        complaint[1],
        complaint[3],
        action_type,
        old_status,
        new_status,
        _clean_text(details),
        actor_type,
        actor_id,
        _clean_text(actor_name),
    ))
    history_id = cursor.lastrowid
    map_work_record(cursor.connection, 'service_work_history', history_id)
    return history_id


def _cancel_open_complaint_work_orders(
    cursor,
    complaint,
    manager_id,
    manager_name,
    reason,
):
    """Cancel unfinished work orders before unassignment or reassignment."""
    guard_complaint_work(cursor.connection, complaint[0])
    cursor.execute("""
        SELECT
            id,
            staff_group,
            staff_id,
            staff_name,
            status
        FROM service_work_orders
        WHERE complaint_id = ?
          AND UPPER(COALESCE(status, 'ASSIGNED')) NOT IN (
              'COMPLETED',
              'CANCELLED'
          )
        ORDER BY id
    """, (complaint[0],))

    rows = cursor.fetchall()

    for work_order_id, group, worker_id, worker_name, old_status in rows:
        cursor.execute("""
            UPDATE service_work_orders
            SET status = 'CANCELLED',
                cancelled_time = datetime('now', 'localtime'),
                manager_approval = 'REJECTED',
                manager_notes = ?,
                manager_reviewed_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (_clean_text(reason), work_order_id))

        _insert_work_history(
            cursor,
            work_order_id,
            complaint,
            group,
            worker_id,
            worker_name,
            "WORK_CANCELLED",
            "MANAGER",
            manager_id,
            manager_name,
            old_status,
            "CANCELLED",
            reason,
        )

    return len(rows)


def _create_complaint_work_order(
    cursor,
    complaint,
    worker_type,
    worker_id,
    worker_name,
    manager_id,
    manager_name,
    note,
):
    """Create the linked flat-wise work order in the same transaction."""
    description_parts = [
        _clean_text(complaint[5]),
        _clean_text(complaint[6]),
    ]
    description = " - ".join(part for part in description_parts if part)

    cursor.execute("""
        INSERT INTO service_work_orders(
            complaint_id,
            staff_group,
            staff_id,
            staff_name,
            resident_id,
            resident_name,
            flat_number,
            work_type,
            description,
            priority,
            status,
            assigned_by,
            assigned_by_name,
            resident_confirmation,
            resident_access_confirmation,
            manager_approval,
            created_time,
            updated_time
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ASSIGNED', ?, ?,
                'PENDING', 'PENDING', 'PENDING',
                datetime('now', 'localtime'), datetime('now', 'localtime'))
    """, (
        complaint[0],
        worker_type,
        worker_id,
        worker_name,
        complaint[1],
        complaint[2],
        complaint[3],
        complaint[4] or "OTHER",
        description,
        complaint[7] or "NORMAL",
        manager_id,
        _clean_text(manager_name),
    ))

    work_order_id = cursor.lastrowid
    map_work_record(cursor.connection, 'service_work_orders', work_order_id)

    _insert_work_history(
        cursor,
        work_order_id,
        complaint,
        worker_type,
        worker_id,
        worker_name,
        "WORK_ASSIGNED",
        "MANAGER",
        manager_id,
        manager_name,
        None,
        "ASSIGNED",
        _clean_text(note)
        or f"Complaint assigned to {worker_name} for Flat {complaint[3]}.",
    )

    return work_order_id


def _fetch_complaint(cursor, complaint_id):
    cursor.execute(f"""
        SELECT {COMPLAINT_COLUMNS}
        FROM society_complaints c
        LEFT JOIN residents r
            ON r.id = c.resident_id
        LEFT JOIN security_staff s
            ON s.id = c.assigned_staff_id
        WHERE {complaint_condition()} AND c.id = ?
    """, (complaint_id,))
    return cursor.fetchone()


# ==========================================================
# CREATE COMPLAINT
# ==========================================================

def create_complaint(
    resident_id,
    category,
    subject,
    description,
    priority="NORMAL",
    location="",
    attachment_path=None,
):
    subject = _clean_text(subject)
    description = _clean_text(description)

    if not subject:
        raise ValueError("Complaint subject is required.")
    if not description:
        raise ValueError("Complaint description is required.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        begin_complaint_write(conn)
        resident = _resident_details(cursor, resident_id)
        if resident is None:
            raise ValueError("Active resident account was not found.")

        _, resident_name, flat_number = resident

        cursor.execute("""
            INSERT INTO society_complaints(
                resident_id,
                resident_name,
                flat_number,
                category,
                subject,
                description,
                priority,
                location,
                attachment_path,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN')
        """, (
            resident_id,
            resident_name,
            flat_number,
            _normalize_category(category),
            subject,
            description,
            _normalize_priority(priority),
            _clean_text(location),
            _clean_text(attachment_path) or None,
        ))

        complaint_id = cursor.lastrowid
        map_complaint(conn, complaint_id)

        _insert_update(
            cursor,
            complaint_id=complaint_id,
            update_type="CREATED",
            actor_type="RESIDENT",
            actor_id=resident_id,
            actor_name=resident_name,
            message="Complaint submitted by resident.",
            new_status="OPEN",
            attachment_path=attachment_path,
        )

        conn.commit()
        return complaint_id

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# GET COMPLAINTS
# ==========================================================

def get_complaint_by_id(complaint_id):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        return _fetch_complaint(cursor, complaint_id)
    finally:
        conn.close()


def get_resident_complaint(complaint_id, resident_id):
    complaint = get_complaint_by_id(complaint_id)
    if complaint is None or complaint[1] != resident_id:
        return None
    return complaint


def get_complaints(
    resident_id=None,
    assigned_staff_id=None,
    status="ALL",
    category="ALL",
    priority="ALL",
    keyword="",
    limit=200,
):
    status = _clean_text(status).upper() or "ALL"
    category = _clean_text(category).upper() or "ALL"
    priority = _clean_text(priority).upper() or "ALL"
    keyword = _clean_text(keyword)

    query = f"""
        SELECT {COMPLAINT_COLUMNS}
        FROM society_complaints c
        LEFT JOIN residents r
            ON r.id = c.resident_id
        LEFT JOIN security_staff s
            ON s.id = c.assigned_staff_id
        WHERE {complaint_condition()} AND 1 = 1
    """
    parameters = []

    if resident_id is not None:
        query += " AND c.resident_id = ?"
        parameters.append(resident_id)

    if assigned_staff_id is not None:
        query += " AND c.assigned_staff_id = ?"
        parameters.append(assigned_staff_id)

    if status == "ACTIVE":
        placeholders = ", ".join("?" for _ in ACTIVE_COMPLAINT_STATUSES)
        query += f" AND UPPER(c.status) IN ({placeholders})"
        parameters.extend(ACTIVE_COMPLAINT_STATUSES)
    elif status != "ALL":
        query += " AND UPPER(c.status) = ?"
        parameters.append(_normalize_status(status))

    if category != "ALL":
        query += " AND UPPER(c.category) = ?"
        parameters.append(_normalize_category(category))

    if priority != "ALL":
        query += " AND UPPER(c.priority) = ?"
        parameters.append(_normalize_priority(priority))

    if keyword:
        pattern = f"%{keyword}%"
        query += """
            AND (
                c.subject LIKE ?
                OR c.description LIKE ?
                OR c.resident_name LIKE ?
                OR c.flat_number LIKE ?
                OR c.location LIKE ?
                OR c.assigned_staff_name LIKE ?
            )
        """
        parameters.extend((pattern,) * 6)

    query += " ORDER BY c.id DESC"

    if limit is not None:
        limit = max(1, min(int(limit), 1000))
        query += " LIMIT ?"
        parameters.append(limit)

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(query, parameters)
        return cursor.fetchall()
    finally:
        conn.close()


def get_all_complaints(limit=500):
    return get_complaints(limit=limit)


def get_resident_complaints(resident_id, limit=200):
    return get_complaints(resident_id=resident_id, limit=limit)


def get_staff_assigned_complaints(staff_id, active_only=False, limit=200):
    return get_worker_assigned_complaints(
        "SECURITY", staff_id, active_only=active_only, limit=limit
    )


def get_worker_assigned_complaints(
    worker_type,
    worker_id,
    active_only=False,
    limit=200,
):
    worker_type = _clean_text(worker_type).upper()
    if worker_type not in {"SECURITY", "SERVICE_STAFF"}:
        raise ValueError("Invalid complaint worker type.")

    query = f"""
        SELECT {COMPLAINT_COLUMNS}
        FROM society_complaints c
        LEFT JOIN residents r ON r.id = c.resident_id
        LEFT JOIN security_staff s ON s.id = c.assigned_staff_id
        WHERE {complaint_condition()} AND UPPER(COALESCE(c.assigned_to_type, '')) = ?
          AND c.assigned_to_id = ?
    """
    parameters = [worker_type, worker_id]

    if active_only:
        placeholders = ", ".join("?" for _ in ACTIVE_COMPLAINT_STATUSES)
        query += f" AND UPPER(c.status) IN ({placeholders})"
        parameters.extend(ACTIVE_COMPLAINT_STATUSES)

    query += " ORDER BY c.id DESC LIMIT ?"
    parameters.append(max(1, min(int(limit), 1000)))

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(query, parameters)
        return cursor.fetchall()
    finally:
        conn.close()


# ==========================================================
# COMPLAINT HISTORY / COMMENTS
# ==========================================================

def get_complaint_updates(complaint_id):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            SELECT {UPDATE_COLUMNS}
            FROM complaint_updates
            WHERE {complaint_update_condition()} AND complaint_id = ?
            ORDER BY id ASC
        """, (complaint_id,))
        return cursor.fetchall()
    finally:
        conn.close()


def add_complaint_comment(
    complaint_id,
    message,
    actor_type,
    actor_id=None,
    actor_name="",
    attachment_path=None,
):
    message = _clean_text(message)
    if not message and not _clean_text(attachment_path):
        raise ValueError("A comment or attachment is required.")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        begin_complaint_write(conn, complaint_id)
        require_complaint_actor(conn, actor_type, actor_id)
        complaint = _fetch_complaint(cursor, complaint_id)
        if complaint is None:
            raise ValueError("Complaint was not found.")

        normalized_actor = _normalize_actor_type(actor_type)
        if normalized_actor == "RESIDENT" and complaint[1] != actor_id:
            raise PermissionError("This complaint belongs to another resident.")
        if normalized_actor in {"SECURITY", "SERVICE_STAFF"} and not _worker_matches(
            complaint, normalized_actor, actor_id
        ):
            raise PermissionError("This complaint is not assigned to this worker.")

        update_id = _insert_update(
            cursor,
            complaint_id=complaint_id,
            update_type="COMMENT",
            actor_type=actor_type,
            actor_id=actor_id,
            actor_name=actor_name,
            message=message,
            attachment_path=attachment_path,
        )

        cursor.execute("""
            UPDATE society_complaints
            SET updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (complaint_id,))

        conn.commit()
        return update_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# MANAGER ASSIGNMENT
# ==========================================================

def assign_complaint(
    complaint_id,
    staff_id,
    assigned_by,
    manager_name="",
    note="",
):
    """Compatibility wrapper for Manager assignment to Security Staff."""
    return assign_complaint_to_worker(
        complaint_id,
        "SECURITY",
        staff_id,
        assigned_by,
        manager_name,
        note,
    )


def assign_complaint_to_worker(
    complaint_id,
    worker_type,
    worker_id,
    assigned_by,
    manager_name="",
    note="",
):
    worker_type = _clean_text(worker_type).upper()
    if worker_type not in {"SECURITY", "SERVICE_STAFF"}:
        raise ValueError("Manager selected an invalid worker type.")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        begin_complaint_write(conn, complaint_id)
        require_complaint_actor(conn, 'MANAGER', assigned_by)
        complaint = _fetch_complaint(cursor, complaint_id)
        if complaint is None:
            raise ValueError("Complaint was not found.")
        if complaint[10] in ("RESOLVED", "CLOSED", "REJECTED"):
            raise ValueError("A completed complaint cannot be assigned.")

        if worker_type == "SECURITY":
            worker = _staff_details(cursor, worker_id)
            if worker is None:
                raise ValueError("Active security staff member was not found.")
            worker_id, worker_name = worker
        else:
            worker = _service_staff_details(cursor, worker_id)
            if worker is None:
                raise ValueError("Active service worker was not found.")
            worker_id, worker_name, _staff_type = worker

        old_status = complaint[10]

        # A complaint has only one active flat-wise work order. If the
        # Manager changes the worker, close the previous assignment first.
        _cancel_open_complaint_work_orders(
            cursor,
            complaint,
            assigned_by,
            manager_name,
            _clean_text(note)
            or "Previous work order cancelled because the complaint was reassigned.",
        )

        cursor.execute("""
            UPDATE society_complaints
            SET assigned_staff_id = CASE WHEN ? = 'SECURITY' THEN ? ELSE NULL END,
                assigned_staff_name = CASE WHEN ? = 'SECURITY' THEN ? ELSE NULL END,
                assigned_by = ?,
                assigned_to_type = ?,
                assigned_to_id = ?,
                assigned_to_name = ?,
                manager_approval_status = 'NOT_SUBMITTED',
                manager_review_notes = NULL,
                manager_reviewed_time = NULL,
                status = 'ASSIGNED',
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (
            worker_type, worker_id, worker_type, worker_name,
            assigned_by, worker_type, worker_id, worker_name, complaint_id,
        ))

        _insert_update(
            cursor,
            complaint_id=complaint_id,
            update_type="ASSIGNED",
            actor_type="MANAGER",
            actor_id=assigned_by,
            actor_name=manager_name,
            message=_clean_text(note) or f"Assigned to {worker_name}.",
            old_status=old_status,
            new_status="ASSIGNED",
        )

        work_order_id = _create_complaint_work_order(
            cursor,
            complaint,
            worker_type,
            worker_id,
            worker_name,
            assigned_by,
            manager_name,
            note,
        )

        conn.commit()
        _notify_complaint_resident(
            complaint,
            "Society Staff Assigned",
            f"{worker_name} was assigned to your {complaint[4]} complaint "
            f"for Flat {complaint[3]}.",
            work_order_id,
        )
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def unassign_complaint(complaint_id, manager_id, manager_name="", note=""):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        begin_complaint_write(conn, complaint_id)
        require_complaint_actor(conn, 'MANAGER', manager_id)
        complaint = _fetch_complaint(cursor, complaint_id)
        if complaint is None:
            raise ValueError("Complaint was not found.")

        old_status = complaint[10]
        previous_staff = complaint[21] or complaint[12] or "worker"

        _cancel_open_complaint_work_orders(
            cursor,
            complaint,
            manager_id,
            manager_name,
            _clean_text(note)
            or f"Complaint unassigned from {previous_staff}.",
        )

        cursor.execute("""
            UPDATE society_complaints
            SET assigned_staff_id = NULL,
                assigned_staff_name = NULL,
                assigned_by = NULL,
                assigned_to_type = NULL,
                assigned_to_id = NULL,
                assigned_to_name = NULL,
                manager_approval_status = 'NOT_SUBMITTED',
                manager_review_notes = NULL,
                manager_reviewed_time = NULL,
                status = 'OPEN',
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (complaint_id,))

        _insert_update(
            cursor,
            complaint_id=complaint_id,
            update_type="UNASSIGNED",
            actor_type="MANAGER",
            actor_id=manager_id,
            actor_name=manager_name,
            message=_clean_text(note) or f"Unassigned from {previous_staff}.",
            old_status=old_status,
            new_status="OPEN",
        )

        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# STATUS MANAGEMENT
# ==========================================================

def update_complaint_status(
    complaint_id,
    new_status,
    actor_type,
    actor_id=None,
    actor_name="",
    message="",
):
    new_status = _normalize_status(new_status)
    actor_type = _normalize_actor_type(actor_type)

    conn = get_connection()
    cursor = conn.cursor()
    try:
        begin_complaint_write(conn, complaint_id)
        require_complaint_actor(conn, actor_type, actor_id)
        complaint = _fetch_complaint(cursor, complaint_id)
        if complaint is None:
            raise ValueError("Complaint was not found.")

        old_status = complaint[10]
        if old_status == new_status:
            return False

        if actor_type == "RESIDENT":
            if complaint[1] != actor_id:
                raise PermissionError("This complaint belongs to another resident.")
            allowed = {
                "RESOLVED": {"CLOSED", "REOPENED"},
                "CLOSED": {"REOPENED"},
            }
            if new_status not in allowed.get(old_status, set()):
                raise PermissionError("Resident cannot apply this status change.")

        if actor_type in {"SECURITY", "SERVICE_STAFF"}:
            if not _worker_matches(complaint, actor_type, actor_id):
                raise PermissionError("This complaint is not assigned to this worker.")
            if new_status != "IN_PROGRESS":
                raise PermissionError(
                    "Workers must submit completed work for Manager approval."
                )

        resolution_notes = complaint[14]
        if new_status in ("RESOLVED", "REJECTED") and _clean_text(message):
            resolution_notes = _clean_text(message)

        cursor.execute("""
            UPDATE society_complaints
            SET status = ?,
                resolution_notes = ?,
                updated_time = datetime('now', 'localtime'),
                resolved_time = CASE
                    WHEN ? = 'RESOLVED'
                    THEN datetime('now', 'localtime')
                    WHEN ? = 'REOPENED' THEN NULL
                    ELSE resolved_time
                END,
                closed_time = CASE
                    WHEN ? = 'CLOSED'
                    THEN datetime('now', 'localtime')
                    WHEN ? = 'REOPENED' THEN NULL
                    ELSE closed_time
                END
            WHERE id = ?
        """, (
            new_status,
            resolution_notes,
            new_status,
            new_status,
            new_status,
            new_status,
            complaint_id,
        ))

        _insert_update(
            cursor,
            complaint_id=complaint_id,
            update_type="STATUS_CHANGED",
            actor_type=actor_type,
            actor_id=actor_id,
            actor_name=actor_name,
            message=_clean_text(message),
            old_status=old_status,
            new_status=new_status,
        )

        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def start_complaint_work(complaint_id, staff_id, staff_name="", note=""):
    return update_complaint_status(
        complaint_id,
        "IN_PROGRESS",
        "SECURITY",
        staff_id,
        staff_name,
        note,
    )


def start_worker_complaint(
    complaint_id,
    worker_type,
    worker_id,
    worker_name="",
    note="",
):
    return update_complaint_status(
        complaint_id,
        "IN_PROGRESS",
        worker_type,
        worker_id,
        worker_name,
        note,
    )


def resolve_complaint(complaint_id, staff_id, staff_name="", resolution=""):
    """Compatibility wrapper: Security submits work for Manager approval."""
    return submit_complaint_resolution(
        complaint_id,
        "SECURITY",
        staff_id,
        staff_name,
        resolution,
    )


def submit_complaint_resolution(
    complaint_id,
    worker_type,
    worker_id,
    worker_name="",
    resolution="",
):
    if not _clean_text(resolution):
        raise ValueError("Resolution details are required.")

    worker_type = _normalize_actor_type(worker_type)
    if worker_type not in {"SECURITY", "SERVICE_STAFF"}:
        raise PermissionError("Only an assigned worker can submit completed work.")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        begin_complaint_write(conn, complaint_id)
        require_complaint_actor(conn, worker_type, worker_id)
        complaint = _fetch_complaint(cursor, complaint_id)
        if complaint is None:
            raise ValueError("Complaint was not found.")
        if not _worker_matches(complaint, worker_type, worker_id):
            raise PermissionError("This complaint is not assigned to this worker.")
        if complaint[10] != "IN_PROGRESS":
            raise ValueError("Work must be in progress before submission.")

        cursor.execute("""
            UPDATE society_complaints
            SET status = 'AWAITING_MANAGER_APPROVAL',
                resolution_notes = ?,
                manager_approval_status = 'PENDING',
                manager_review_notes = NULL,
                manager_reviewed_time = NULL,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (_clean_text(resolution), complaint_id))

        _insert_update(
            cursor,
            complaint_id,
            "RESOLUTION_SUBMITTED",
            worker_type,
            worker_id,
            worker_name,
            resolution,
            complaint[10],
            "AWAITING_MANAGER_APPROVAL",
        )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def review_complaint_resolution(
    complaint_id,
    approved,
    manager_id,
    manager_name="",
    review_notes="",
):
    if not isinstance(approved, bool):
        raise ValueError("Manager approval decision must be True or False.")
    if not approved and not _clean_text(review_notes):
        raise ValueError("Manager rejection notes are required.")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        begin_complaint_write(conn, complaint_id)
        require_complaint_actor(conn, 'MANAGER', manager_id)
        guard_complaint_work(conn, complaint_id)
        complaint = _fetch_complaint(cursor, complaint_id)
        if complaint is None:
            raise ValueError("Complaint was not found.")
        if complaint[10] != "AWAITING_MANAGER_APPROVAL":
            raise ValueError("This complaint is not waiting for Manager approval.")

        new_status = "RESOLVED" if approved else "IN_PROGRESS"
        approval_status = "APPROVED" if approved else "REJECTED"
        work_status = "COMPLETED" if approved else "REWORK_REQUIRED"

        # A complaint and its flat-wise work order represent the same job.
        # Keep both records synchronized inside this transaction so the
        # Manager, Resident and Society Staff portals show one decision.
        cursor.execute("""
            SELECT
                id,
                staff_group,
                staff_id,
                staff_name,
                status,
                resident_confirmation
            FROM service_work_orders
            WHERE complaint_id = ?
              AND UPPER(COALESCE(status, '')) NOT IN (
                  'COMPLETED',
                  'CANCELLED'
              )
            ORDER BY id DESC
            LIMIT 1
        """, (complaint_id,))

        work_order = cursor.fetchone()

        if work_order is not None:
            current_work_status = _clean_text(work_order[4]).upper()
            resident_confirmation = _clean_text(work_order[5]).upper()

            if current_work_status != "SUBMITTED":
                raise ValueError(
                    "The linked work order is not ready for Manager review."
                )

            if approved and resident_confirmation != "CONFIRMED":
                raise ValueError(
                    "Resident confirmation is required before final approval."
                )

            cursor.execute("""
                UPDATE service_work_orders
                SET manager_approval = ?,
                    manager_notes = ?,
                    manager_reviewed_time = datetime('now', 'localtime'),
                    status = ?,
                    updated_time = datetime('now', 'localtime')
                WHERE id = ?
            """, (
                approval_status,
                _clean_text(review_notes),
                work_status,
                work_order[0],
            ))

            _insert_work_history(
                cursor,
                work_order[0],
                complaint,
                work_order[1],
                work_order[2],
                work_order[3],
                "MANAGER_APPROVED" if approved else "MANAGER_REJECTED",
                "MANAGER",
                manager_id,
                manager_name,
                current_work_status,
                work_status,
                _clean_text(review_notes)
                or (
                    "Completed work approved by Manager."
                    if approved
                    else "Work returned for correction by Manager."
                ),
            )

        cursor.execute("""
            UPDATE society_complaints
            SET status = ?,
                manager_approval_status = ?,
                manager_review_notes = ?,
                manager_reviewed_time = datetime('now', 'localtime'),
                resolved_time = CASE
                    WHEN ? = 'RESOLVED' THEN datetime('now', 'localtime')
                    ELSE NULL
                END,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (
            new_status, approval_status, _clean_text(review_notes),
            new_status, complaint_id,
        ))

        _insert_update(
            cursor,
            complaint_id,
            "MANAGER_APPROVED" if approved else "MANAGER_RETURNED",
            "MANAGER",
            manager_id,
            manager_name,
            _clean_text(review_notes) or "Completed work approved by Manager.",
            complaint[10],
            new_status,
        )
        conn.commit()
        _notify_complaint_resident(
            complaint,
            "Work Approved" if approved else "Work Returned by Manager",
            (
                f"The Manager approved the completed work for complaint "
                f"#{complaint[0]} at Flat {complaint[3]}."
                if approved
                else f"The Manager returned complaint #{complaint[0]} to "
                "the assigned worker for correction."
            ),
            work_order[0] if work_order is not None else complaint[0],
        )
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def close_complaint(complaint_id, resident_id, resident_name="", note=""):
    return update_complaint_status(
        complaint_id,
        "CLOSED",
        "RESIDENT",
        resident_id,
        resident_name,
        note,
    )


def reopen_complaint(complaint_id, resident_id, resident_name="", reason=""):
    if not _clean_text(reason):
        raise ValueError("A reopening reason is required.")
    return update_complaint_status(
        complaint_id,
        "REOPENED",
        "RESIDENT",
        resident_id,
        resident_name,
        reason,
    )


# ==========================================================
# PRIORITY MANAGEMENT
# ==========================================================

def update_complaint_priority(
    complaint_id,
    priority,
    manager_id,
    manager_name="",
):
    priority = _normalize_priority(priority)
    conn = get_connection()
    cursor = conn.cursor()
    try:
        begin_complaint_write(conn, complaint_id)
        require_complaint_actor(conn, 'MANAGER', manager_id)
        complaint = _fetch_complaint(cursor, complaint_id)
        if complaint is None:
            raise ValueError("Complaint was not found.")

        cursor.execute("""
            UPDATE society_complaints
            SET priority = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (priority, complaint_id))

        _insert_update(
            cursor,
            complaint_id=complaint_id,
            update_type="PRIORITY_CHANGED",
            actor_type="MANAGER",
            actor_id=manager_id,
            actor_name=manager_name,
            message=f"Priority changed from {complaint[7]} to {priority}.",
        )

        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# COUNTS / BADGES
# ==========================================================

def complaint_counts(
    resident_id=None,
    assigned_staff_id=None,
    assigned_to_type=None,
    assigned_to_id=None,
):
    conditions = [complaint_condition("society_complaints")]
    parameters = []

    if resident_id is not None:
        conditions.append("resident_id = ?")
        parameters.append(resident_id)

    if assigned_staff_id is not None:
        conditions.append("assigned_staff_id = ?")
        parameters.append(assigned_staff_id)

    if assigned_to_type is not None:
        conditions.append("UPPER(assigned_to_type) = ?")
        parameters.append(_clean_text(assigned_to_type).upper())

    if assigned_to_id is not None:
        conditions.append("assigned_to_id = ?")
        parameters.append(assigned_to_id)

    where_clause = " AND ".join(conditions)

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            SELECT
                COUNT(*),
                SUM(CASE WHEN UPPER(status) = 'OPEN' THEN 1 ELSE 0 END),
                SUM(CASE WHEN UPPER(status) = 'ASSIGNED' THEN 1 ELSE 0 END),
                SUM(CASE WHEN UPPER(status) = 'IN_PROGRESS' THEN 1 ELSE 0 END),
                SUM(CASE WHEN UPPER(status) = 'RESOLVED' THEN 1 ELSE 0 END),
                SUM(CASE WHEN UPPER(status) = 'CLOSED' THEN 1 ELSE 0 END),
                SUM(CASE WHEN UPPER(status) = 'REOPENED' THEN 1 ELSE 0 END),
                SUM(CASE WHEN UPPER(status) = 'REJECTED' THEN 1 ELSE 0 END),
                SUM(CASE WHEN UPPER(status) = 'AWAITING_MANAGER_APPROVAL' THEN 1 ELSE 0 END),
                SUM(CASE
                    WHEN UPPER(status) IN (
                        'OPEN','ASSIGNED','IN_PROGRESS','REOPENED',
                        'AWAITING_MANAGER_APPROVAL'
                    )
                    THEN 1 ELSE 0
                END),
                SUM(CASE
                    WHEN UPPER(priority) = 'URGENT'
                     AND UPPER(status) IN (
                        'OPEN','ASSIGNED','IN_PROGRESS','REOPENED',
                        'AWAITING_MANAGER_APPROVAL'
                     )
                    THEN 1 ELSE 0
                END)
            FROM society_complaints
            WHERE {where_clause}
        """, parameters)

        row = cursor.fetchone() or (0,) * 11
        keys = (
            "ALL", "OPEN", "ASSIGNED", "IN_PROGRESS", "RESOLVED",
            "CLOSED", "REOPENED", "REJECTED", "AWAITING_MANAGER_APPROVAL",
            "ACTIVE", "URGENT",
        )
        return {key: int(row[index] or 0) for index, key in enumerate(keys)}
    finally:
        conn.close()


def resident_complaint_counts(resident_id):
    return complaint_counts(resident_id=resident_id)


def staff_complaint_counts(staff_id):
    return worker_complaint_counts("SECURITY", staff_id)


def worker_complaint_counts(worker_type, worker_id):
    return complaint_counts(
        assigned_to_type=worker_type,
        assigned_to_id=worker_id,
    )


def active_complaint_count():
    return complaint_counts()["ACTIVE"]


def resident_active_complaint_count(resident_id):
    return resident_complaint_counts(resident_id)["ACTIVE"]


def staff_active_complaint_count(staff_id):
    return staff_complaint_counts(staff_id)["ACTIVE"]
