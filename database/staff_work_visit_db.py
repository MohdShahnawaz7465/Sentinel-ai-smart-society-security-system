"""Database operations for flat-wise Society Staff work visits.

Workflow:
    Manager assigns work -> Staff accepts -> Staff arrives at flat ->
    Staff starts/completes work -> Resident confirms -> Manager reviews.

Security and Service Staff share this module. Their numeric IDs may overlap,
so every staff lookup is scoped by both ``staff_group`` and ``staff_id``.
"""

from database.create_database import get_connection
from database.resident_notification_db import create_resident_notification
from database.staff_scope import staff_condition
from database.staff_work_scope import (
    work_condition, history_condition, begin_work_write, bind_work_order,
    map_work_record, require_work_identity, require_work_manager, bind_work_visit,
)


SECURITY = "SECURITY"
SERVICE_STAFF = "SERVICE_STAFF"

ASSIGNED = "ASSIGNED"
ACCEPTED = "ACCEPTED"
AT_FLAT = "AT_FLAT"
IN_PROGRESS = "IN_PROGRESS"
SUBMITTED = "SUBMITTED"
COMPLETED = "COMPLETED"
REWORK_REQUIRED = "REWORK_REQUIRED"
CANCELLED = "CANCELLED"

PENDING = "PENDING"
CONFIRMED = "CONFIRMED"
REJECTED = "REJECTED"
APPROVED = "APPROVED"

ACTIVE_STATUSES = (
    ASSIGNED,
    ACCEPTED,
    AT_FLAT,
    IN_PROGRESS,
    SUBMITTED,
    REWORK_REQUIRED,
)


def _clean(value):
    return str(value or "").strip()


def _required(value, field_name):
    value = _clean(value)
    if not value:
        raise ValueError(f"{field_name} is required.")
    return value


def _positive_id(value, field_name):
    try:
        value = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field_name} must be a valid ID.") from error
    if value <= 0:
        raise ValueError(f"{field_name} must be greater than zero.")
    return value


def _normalise_staff_group(staff_group):
    value = _required(staff_group, "Staff group").upper().replace(" ", "_")
    aliases = {
        "SECURITY_STAFF": SECURITY,
        "SECURITY_GUARD": SECURITY,
        "GUARD": SECURITY,
        "SERVICE": SERVICE_STAFF,
        "SOCIETY_SERVICE_STAFF": SERVICE_STAFF,
    }
    value = aliases.get(value, value)
    if value not in (SECURITY, SERVICE_STAFF):
        raise ValueError("Staff group must be SECURITY or SERVICE_STAFF.")
    return value


def _normalise_status(value):
    return _clean(value).upper().replace(" ", "_")


def _row_to_dict(row):
    return dict(row) if row is not None else None


def _connect():
    conn = get_connection()
    conn.row_factory = __import__("sqlite3").Row
    return conn


def _get_work_order(cursor, work_order_id):
    cursor.execute(
        f"SELECT * FROM service_work_orders WHERE id = ? AND {work_condition()}",
        (_positive_id(work_order_id, "Work order ID"),),
    )
    row = cursor.fetchone()
    if row is None:
        raise PermissionError("Work order is unavailable in the selected society.")
    return row


def _assert_worker(row, staff_group, staff_id):
    group = _normalise_staff_group(staff_group)
    staff_id = _positive_id(staff_id, "Staff ID")
    if _normalise_staff_group(row["staff_group"]) != group:
        raise PermissionError("This work order belongs to another staff group.")
    if int(row["staff_id"]) != staff_id:
        raise PermissionError("This work order belongs to another staff member.")
    return group, staff_id


def _assert_resident(row, resident_id):
    resident_id = _positive_id(resident_id, "Resident ID")
    if row["resident_id"] is None or int(row["resident_id"]) != resident_id:
        raise PermissionError("This work order does not belong to this resident.")
    return resident_id


def _require_status(row, allowed_statuses, action_name):
    current = _normalise_status(row["status"])
    allowed = {_normalise_status(status) for status in allowed_statuses}
    if current not in allowed:
        raise ValueError(
            f"Cannot {action_name} while the work status is {current or 'UNKNOWN'}."
        )
    return current


def _add_history(
    cursor,
    row,
    action_type,
    performed_by_type,
    performed_by_id=None,
    performed_by_name="",
    old_status=None,
    new_status=None,
    details="",
    attachment_path="",
):
    bind_work_order(cursor.connection, row['id'])
    cursor.execute(
        """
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
            attachment_path,
            performed_by_type,
            performed_by_id,
            performed_by_name,
            event_time
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                datetime('now', 'localtime'))
        """,
        (
            row["id"],
            row["society_visit_id"],
            row["staff_group"],
            row["staff_id"],
            row["staff_name"],
            row["resident_id"],
            row["flat_number"],
            _required(action_type, "Action type").upper(),
            old_status,
            new_status,
            _clean(details),
            _clean(attachment_path),
            _required(performed_by_type, "Performed-by type").upper(),
            performed_by_id,
            _clean(performed_by_name),
        ),
    )
    history_id = cursor.lastrowid
    map_work_record(cursor.connection, 'service_work_history', history_id)
    return history_id


def _notify_work_resident(row, title, message):
    """Notify the owning resident without breaking a completed DB action."""
    if row is None or row["resident_id"] is None:
        return None

    try:
        # Re-read after commit so stale snapshots cannot notify a foreign owner.
        conn = _connect()
        try:
            current = conn.execute(
                f'SELECT * FROM service_work_orders WHERE id=? AND {work_condition()}',
                (row['id'],),
            ).fetchone()
            if current is None or current['resident_id'] != row['resident_id']:
                return None
            row = current
        finally:
            conn.close()
        return create_resident_notification(
            resident_id=row["resident_id"],
            notification_type="STAFF_WORK",
            title=title,
            message=message,
            reference_type="SERVICE_WORK_ORDER",
            reference_id=row["id"],
        )
    except Exception as error:
        print("Resident work notification error:", error)
        return None


def get_active_society_visit(staff_group, staff_id):
    group = _normalise_staff_group(staff_group)
    staff_id = _positive_id(staff_id, "Staff ID")
    conn = _connect()
    try:
        row = conn.execute(
            f"""
            SELECT *
            FROM service_staff_visit_sessions
            WHERE {staff_condition('service_staff_visit_sessions')} AND staff_group = ?
              AND staff_id = ?
              AND UPPER(COALESCE(status, 'INSIDE')) = 'INSIDE'
              AND exit_time IS NULL
            ORDER BY id DESC
            LIMIT 1
            """,
            (group, staff_id),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def create_work_order(
    staff_group,
    staff_id,
    staff_name,
    resident_id,
    resident_name,
    flat_number,
    work_type,
    description="",
    priority="NORMAL",
    scheduled_date=None,
    scheduled_start_time=None,
    scheduled_end_time=None,
    assigned_by=None,
    assigned_by_name="",
    complaint_id=None,
):
    """Create a flat assignment. This operation is reserved for the Manager."""
    group = _normalise_staff_group(staff_group)
    staff_id = _positive_id(staff_id, "Staff ID")
    resident_id = _positive_id(resident_id, "Resident ID")
    flat_number = _required(flat_number, "Flat number")
    work_type = _required(work_type, "Work type")
    priority = _normalise_status(priority or "NORMAL")
    if priority not in ("LOW", "NORMAL", "HIGH", "URGENT"):
        raise ValueError("Priority must be LOW, NORMAL, HIGH or URGENT.")

    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_work_write(conn)
        require_work_identity(conn, 'residents', resident_id)
        require_work_identity(conn, 'security_staff' if group == SECURITY else 'society_service_staff', staff_id)
        # Older trusted callers may omit assigned_by; portal role checks remain.
        if assigned_by is not None:
            require_work_manager(conn, assigned_by)
        if complaint_id is not None:
            require_work_identity(conn, 'society_complaints', _positive_id(complaint_id, 'Complaint ID'))
        resident = cursor.execute(
            "SELECT name, flat_number FROM residents WHERE id = ?",
            (resident_id,),
        ).fetchone()
        if resident is None:
            raise ValueError("Resident was not found.")
        if _clean(resident["flat_number"]).upper() != flat_number.upper():
            raise ValueError("The selected resident does not belong to this flat.")

        staff_table = (
            "security_staff" if group == SECURITY else "society_service_staff"
        )
        staff = cursor.execute(
            f"SELECT name, status FROM {staff_table} WHERE id = ?",
            (staff_id,),
        ).fetchone()
        if staff is None:
            raise ValueError("Society Staff profile was not found.")
        if _normalise_status(staff["status"]) != "ACTIVE":
            raise ValueError("Only active Society Staff can receive work.")

        if complaint_id is not None:
            complaint_id = _positive_id(complaint_id, "Complaint ID")
            complaint = cursor.execute(
                "SELECT resident_id, flat_number FROM society_complaints WHERE id = ?",
                (complaint_id,),
            ).fetchone()
            if complaint is None:
                raise ValueError("Complaint was not found.")
            if int(complaint["resident_id"]) != resident_id:
                raise ValueError("Complaint and resident do not match.")
            if _clean(complaint["flat_number"]).upper() != flat_number.upper():
                raise ValueError("Complaint and flat number do not match.")

        cursor.execute(
            """
            INSERT INTO service_work_orders(
                complaint_id, staff_group, staff_id, staff_name,
                resident_id, resident_name, flat_number, work_type,
                description, priority, scheduled_date,
                scheduled_start_time, scheduled_end_time, status,
                assigned_by, assigned_by_name, resident_confirmation,
                resident_access_confirmation, manager_approval,
                created_time, updated_time
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'ASSIGNED',
                    ?, ?, 'PENDING', 'PENDING', 'PENDING',
                    datetime('now', 'localtime'), datetime('now', 'localtime'))
            """,
            (
                complaint_id,
                group,
                staff_id,
                _clean(staff_name) or staff["name"],
                resident_id,
                _clean(resident_name) or resident["name"],
                flat_number,
                work_type,
                _clean(description),
                priority,
                _clean(scheduled_date) or None,
                _clean(scheduled_start_time) or None,
                _clean(scheduled_end_time) or None,
                assigned_by,
                _clean(assigned_by_name),
            ),
        )
        work_order_id = cursor.lastrowid
        map_work_record(conn, 'service_work_orders', work_order_id)
        row = _get_work_order(cursor, work_order_id)
        _add_history(
            cursor,
            row,
            "WORK_ASSIGNED",
            "MANAGER",
            assigned_by,
            assigned_by_name,
            new_status=ASSIGNED,
            details=description or f"{work_type} work assigned for Flat {flat_number}.",
        )

        if complaint_id is not None:
            cursor.execute(
                """
                UPDATE society_complaints
                SET assigned_to_type = ?, assigned_to_id = ?,
                    assigned_to_name = ?, assigned_by = ?, status = 'ASSIGNED',
                    updated_time = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (group, staff_id, row["staff_name"], assigned_by, complaint_id),
            )

        conn.commit()
        return work_order_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _worker_transition(
    work_order_id,
    staff_group,
    staff_id,
    allowed_statuses,
    new_status,
    action_type,
    update_sql,
    update_values=(),
    details="",
    attachment_path="",
    staff_name="",
):
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_work_write(conn, _positive_id(work_order_id, 'Work order ID'))
        row = _get_work_order(cursor, work_order_id)
        group, worker_id = _assert_worker(row, staff_group, staff_id)
        require_work_identity(conn, 'security_staff' if group == SECURITY else 'society_service_staff', worker_id)
        old_status = _require_status(row, allowed_statuses, action_type.lower())
        cursor.execute(
            f"""
            UPDATE service_work_orders
            SET {update_sql}, status = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (*update_values, new_status, row["id"]),
        )
        updated = _get_work_order(cursor, row["id"])
        _add_history(
            cursor,
            updated,
            action_type,
            group,
            worker_id,
            staff_name or row["staff_name"],
            old_status=old_status,
            new_status=new_status,
            details=details,
            attachment_path=attachment_path,
        )
        conn.commit()

        notification_messages = {
            "WORK_ACCEPTED": (
                "Staff Accepted Your Work",
                f"{updated['staff_name'] or 'Society Staff'} accepted work "
                f"for Flat {updated['flat_number']}.",
            ),
            "WORK_SUBMITTED": (
                "Work Ready for Confirmation",
                f"{updated['staff_name'] or 'Society Staff'} submitted "
                f"{updated['work_type']} work for Flat {updated['flat_number']}. "
                "Please review and confirm the completed work.",
            ),
        }
        notification = notification_messages.get(action_type)
        if notification is not None:
            _notify_work_resident(updated, notification[0], notification[1])

        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def accept_work_order(work_order_id, staff_group, staff_id, staff_name=""):
    return _worker_transition(
        work_order_id, staff_group, staff_id, (ASSIGNED, REWORK_REQUIRED),
        ACCEPTED, "WORK_ACCEPTED",
        "assignment_accepted_time = datetime('now', 'localtime')",
        details="Staff accepted the assigned work.", staff_name=staff_name,
    )


def mark_flat_arrival(work_order_id, staff_group, staff_id, staff_name=""):
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_work_write(conn, _positive_id(work_order_id, 'Work order ID'))
        row = _get_work_order(cursor, work_order_id)
        group, worker_id = _assert_worker(row, staff_group, staff_id)
        require_work_identity(conn, 'security_staff' if group == SECURITY else 'society_service_staff', worker_id)
        old_status = _require_status(row, (ACCEPTED,), "mark flat arrival")
        active_visit = cursor.execute(
            f"""
            SELECT id FROM service_staff_visit_sessions
            WHERE {staff_condition('service_staff_visit_sessions')} AND staff_group = ? AND staff_id = ?
              AND UPPER(COALESCE(status, 'INSIDE')) = 'INSIDE'
              AND exit_time IS NULL
            ORDER BY id DESC LIMIT 1
            """,
            (group, worker_id),
        ).fetchone()
        if active_visit is None:
            raise ValueError("Staff must enter the society before visiting a flat.")
        bind_work_visit(conn, active_visit["id"])
        cursor.execute(
            """
            UPDATE service_work_orders
            SET society_visit_id = ?, flat_entry_time = datetime('now', 'localtime'),
                flat_exit_time = NULL, resident_access_confirmation = 'PENDING',
                status = 'AT_FLAT', updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (active_visit["id"], row["id"]),
        )
        updated = _get_work_order(cursor, row["id"])
        _add_history(
            cursor, updated, "FLAT_ARRIVAL", group, worker_id,
            staff_name or row["staff_name"], old_status, AT_FLAT,
            f"Staff arrived at Flat {row['flat_number']}.",
        )
        conn.commit()
        _notify_work_resident(
            updated,
            "Society Staff Arrived",
            f"{updated['staff_name'] or 'Society Staff'} arrived at "
            f"Flat {updated['flat_number']} for {updated['work_type']} work. "
            "Open My Complaints to allow or deny flat access.",
        )
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def confirm_flat_access(work_order_id, resident_id, allow=True, resident_name=""):
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_work_write(conn, _positive_id(work_order_id, 'Work order ID'))
        row = _get_work_order(cursor, work_order_id)
        resident_id = _assert_resident(row, resident_id)
        require_work_identity(conn, 'residents', resident_id)
        _require_status(row, (AT_FLAT,), "confirm flat access")
        decision = CONFIRMED if allow else REJECTED
        cursor.execute(
            """
            UPDATE service_work_orders
            SET resident_access_confirmation = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (decision, row["id"]),
        )
        updated = _get_work_order(cursor, row["id"])
        _add_history(
            cursor, updated, "FLAT_ACCESS_CONFIRMED" if allow else "FLAT_ACCESS_DENIED",
            "RESIDENT", resident_id, resident_name or row["resident_name"],
            details=f"Resident {'allowed' if allow else 'denied'} flat access.",
        )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def start_work(work_order_id, staff_group, staff_id, notes="", before_photo_path="", staff_name=""):
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_work_write(conn, _positive_id(work_order_id, 'Work order ID'))
        row = _get_work_order(cursor, work_order_id)
        group, worker_id = _assert_worker(row, staff_group, staff_id)
        require_work_identity(conn, 'security_staff' if group == SECURITY else 'society_service_staff', worker_id)
        old_status = _require_status(row, (AT_FLAT,), "start work")
        if _normalise_status(row["resident_access_confirmation"]) != CONFIRMED:
            raise ValueError("Resident must confirm flat access before work starts.")
        cursor.execute(
            """
            UPDATE service_work_orders
            SET actual_start_time = COALESCE(actual_start_time, datetime('now', 'localtime')),
                worker_notes = ?, before_photo_path = ?, status = 'IN_PROGRESS',
                manager_approval = 'PENDING', resident_confirmation = 'PENDING',
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (_clean(notes), _clean(before_photo_path), row["id"]),
        )
        updated = _get_work_order(cursor, row["id"])
        _add_history(
            cursor, updated, "WORK_STARTED", group, worker_id,
            staff_name or row["staff_name"], old_status, IN_PROGRESS,
            notes or "Work started.", before_photo_path,
        )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def submit_work_completion(work_order_id, staff_group, staff_id, notes="", after_photo_path="", staff_name=""):
    return _worker_transition(
        work_order_id, staff_group, staff_id, (IN_PROGRESS,), SUBMITTED,
        "WORK_SUBMITTED",
        "actual_end_time = datetime('now', 'localtime'), "
        "completion_submitted_time = datetime('now', 'localtime'), "
        "worker_notes = ?, after_photo_path = ?, "
        "resident_confirmation = 'PENDING', manager_approval = 'PENDING'",
        (_clean(notes), _clean(after_photo_path)),
        notes or "Work submitted for resident confirmation and Manager review.",
        after_photo_path, staff_name,
    )


def mark_flat_departure(work_order_id, staff_group, staff_id, staff_name=""):
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_work_write(conn, _positive_id(work_order_id, 'Work order ID'))
        row = _get_work_order(cursor, work_order_id)
        group, worker_id = _assert_worker(row, staff_group, staff_id)
        require_work_identity(conn, 'security_staff' if group == SECURITY else 'society_service_staff', worker_id)
        _require_status(row, (SUBMITTED, COMPLETED, REWORK_REQUIRED), "mark flat departure")
        if row["flat_entry_time"] is None:
            raise ValueError("Flat arrival has not been recorded.")
        if row["flat_exit_time"] is not None:
            raise ValueError("Flat departure is already recorded.")
        cursor.execute(
            """
            UPDATE service_work_orders
            SET flat_exit_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (row["id"],),
        )
        updated = _get_work_order(cursor, row["id"])
        _add_history(
            cursor, updated, "FLAT_DEPARTURE", group, worker_id,
            staff_name or row["staff_name"], details=f"Staff left Flat {row['flat_number']}.",
        )
        conn.commit()
        _notify_work_resident(
            updated,
            "Society Staff Left Your Flat",
            f"{updated['staff_name'] or 'Society Staff'} departed from "
            f"Flat {updated['flat_number']}.",
        )
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def resident_confirm_work(work_order_id, resident_id, confirmed, feedback="", rating=None, resident_name=""):
    if rating not in (None, ""):
        rating = int(rating)
        if rating < 1 or rating > 5:
            raise ValueError("Resident rating must be between 1 and 5.")
    else:
        rating = None
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_work_write(conn, _positive_id(work_order_id, 'Work order ID'))
        row = _get_work_order(cursor, work_order_id)
        resident_id = _assert_resident(row, resident_id)
        require_work_identity(conn, 'residents', resident_id)
        old_status = _require_status(row, (SUBMITTED,), "confirm completed work")
        decision = CONFIRMED if confirmed else REJECTED
        new_status = SUBMITTED if confirmed else REWORK_REQUIRED
        cursor.execute(
            """
            UPDATE service_work_orders
            SET resident_confirmation = ?, resident_feedback = ?,
                resident_rating = ?, resident_confirmed_time = datetime('now', 'localtime'),
                status = ?, updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (decision, _clean(feedback), rating, new_status, row["id"]),
        )
        updated = _get_work_order(cursor, row["id"])
        _add_history(
            cursor, updated, "RESIDENT_CONFIRMED" if confirmed else "RESIDENT_REJECTED",
            "RESIDENT", resident_id, resident_name or row["resident_name"],
            old_status, new_status, feedback or f"Resident decision: {decision}.",
        )
        if row["complaint_id"] is not None:
            complaint_status = (
                "AWAITING_MANAGER_APPROVAL" if confirmed else "IN_PROGRESS"
            )
            cursor.execute(
                """
                UPDATE society_complaints
                SET status = ?,
                    manager_approval_status = CASE
                        WHEN ? = 'IN_PROGRESS' THEN 'NOT_SUBMITTED'
                        ELSE manager_approval_status
                    END,
                    updated_time = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (complaint_status, complaint_status, row["complaint_id"]),
            )
            cursor.execute(
                """
                INSERT INTO complaint_updates(
                    complaint_id, update_type, old_status, new_status,
                    message, actor_type, actor_id, actor_name, created_time
                )
                VALUES (?, ?, 'AWAITING_MANAGER_APPROVAL', ?, ?,
                        'RESIDENT', ?, ?, datetime('now', 'localtime'))
                """,
                (
                    row["complaint_id"],
                    "WORK_CONFIRMED" if confirmed else "WORK_RETURNED",
                    complaint_status,
                    _clean(feedback) or f"Resident decision: {decision}.",
                    resident_id,
                    _clean(resident_name) or row["resident_name"],
                ),
            )
            map_work_record(conn, 'complaint_updates', cursor.lastrowid)
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def manager_review_work(work_order_id, manager_id, manager_name, approved, notes=""):
    manager_id = _positive_id(manager_id, "Manager ID")
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_work_write(conn, _positive_id(work_order_id, 'Work order ID'))
        require_work_manager(conn, manager_id)
        row = _get_work_order(cursor, work_order_id)
        old_status = _require_status(row, (SUBMITTED,), "review completed work")
        if approved and _normalise_status(row["resident_confirmation"]) != CONFIRMED:
            raise ValueError("Resident confirmation is required before final approval.")
        decision = APPROVED if approved else REJECTED
        new_status = COMPLETED if approved else REWORK_REQUIRED
        cursor.execute(
            """
            UPDATE service_work_orders
            SET manager_approval = ?, manager_notes = ?,
                manager_reviewed_time = datetime('now', 'localtime'),
                status = ?, updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (decision, _clean(notes), new_status, row["id"]),
        )
        updated = _get_work_order(cursor, row["id"])
        _add_history(
            cursor, updated, "MANAGER_APPROVED" if approved else "MANAGER_REJECTED",
            "MANAGER", manager_id, manager_name, old_status, new_status,
            notes or f"Manager decision: {decision}.",
        )
        if row["complaint_id"] is not None:
            complaint_status = "RESOLVED" if approved else "IN_PROGRESS"
            cursor.execute(
                """
                UPDATE society_complaints
                SET manager_approval_status = ?, manager_review_notes = ?,
                    manager_reviewed_time = datetime('now', 'localtime'),
                    status = ?, resolved_time = CASE WHEN ? = 'COMPLETED'
                        THEN datetime('now', 'localtime') ELSE resolved_time END,
                    updated_time = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (
                    decision,
                    _clean(notes),
                    complaint_status,
                    new_status,
                    row["complaint_id"],
                ),
            )
        conn.commit()
        _notify_work_resident(
            updated,
            "Work Approved" if approved else "Work Returned by Manager",
            (
                f"The Manager approved {updated['work_type']} work for "
                f"Flat {updated['flat_number']}."
                if approved
                else f"The Manager returned {updated['work_type']} work for "
                f"Flat {updated['flat_number']} for correction."
            ),
        )
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def cancel_work_order(work_order_id, manager_id, manager_name, reason):
    manager_id = _positive_id(manager_id, "Manager ID")
    reason = _required(reason, "Cancellation reason")
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_work_write(conn, _positive_id(work_order_id, 'Work order ID'))
        require_work_manager(conn, manager_id)
        row = _get_work_order(cursor, work_order_id)
        old_status = _normalise_status(row["status"])
        if old_status in (COMPLETED, CANCELLED):
            raise ValueError(f"A {old_status} work order cannot be cancelled.")
        cursor.execute(
            """
            UPDATE service_work_orders
            SET status = 'CANCELLED', cancelled_time = datetime('now', 'localtime'),
                manager_notes = ?, manager_approval = 'REJECTED',
                manager_reviewed_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (reason, row["id"]),
        )
        updated = _get_work_order(cursor, row["id"])
        _add_history(
            cursor, updated, "WORK_CANCELLED", "MANAGER", manager_id,
            manager_name, old_status, CANCELLED, reason,
        )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_work_order_by_id(work_order_id):
    conn = _connect()
    try:
        row = conn.execute(
            f"SELECT * FROM service_work_orders WHERE id = ? AND {work_condition()}",
            (_positive_id(work_order_id, "Work order ID"),),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def get_complaint_work_order(complaint_id):
    """Return the newest flat-work order linked to one complaint."""
    complaint_id = _positive_id(complaint_id, "Complaint ID")
    conn = _connect()
    try:
        row = conn.execute(
            f"""
            SELECT *
            FROM service_work_orders
            WHERE {work_condition()} AND complaint_id = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (complaint_id,),
        ).fetchone()
        return _row_to_dict(row)
    finally:
        conn.close()


def _query_work_orders(where_sql="", params=(), limit=200):
    limit = max(1, min(int(limit), 1000))
    # All existing wrappers build their filters here; add ownership once.
    if where_sql:
        where_sql += " AND " + work_condition('wo')
    else:
        where_sql = "WHERE " + work_condition('wo')
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT wo.*, c.subject AS complaint_subject
            FROM service_work_orders wo
            LEFT JOIN society_complaints c ON c.id = wo.complaint_id
            {where_sql}
            ORDER BY
                CASE wo.priority WHEN 'URGENT' THEN 1 WHEN 'HIGH' THEN 2
                    WHEN 'NORMAL' THEN 3 ELSE 4 END,
                wo.id DESC
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_all_work_orders(status=None, limit=200):
    if status and _normalise_status(status) != "ALL":
        return _query_work_orders("WHERE UPPER(wo.status) = ?", (_normalise_status(status),), limit)
    return _query_work_orders(limit=limit)


def get_staff_work_orders(staff_group, staff_id, status=None, limit=200):
    group = _normalise_staff_group(staff_group)
    worker_id = _positive_id(staff_id, "Staff ID")
    where = "WHERE wo.staff_group = ? AND wo.staff_id = ?"
    params = [group, worker_id]
    if status and _normalise_status(status) != "ALL":
        where += " AND UPPER(wo.status) = ?"
        params.append(_normalise_status(status))
    return _query_work_orders(where, tuple(params), limit)


def get_resident_work_orders(resident_id, status=None, limit=200):
    resident_id = _positive_id(resident_id, "Resident ID")
    where = "WHERE wo.resident_id = ?"
    params = [resident_id]
    if status and _normalise_status(status) != "ALL":
        where += " AND UPPER(wo.status) = ?"
        params.append(_normalise_status(status))
    return _query_work_orders(where, tuple(params), limit)


def get_flat_work_orders(flat_number, status=None, limit=200):
    flat = _required(flat_number, "Flat number")
    where = "WHERE UPPER(wo.flat_number) = UPPER(?)"
    params = [flat]
    if status and _normalise_status(status) != "ALL":
        where += " AND UPPER(wo.status) = ?"
        params.append(_normalise_status(status))
    return _query_work_orders(where, tuple(params), limit)


def get_work_order_history(work_order_id):
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM service_work_history
            WHERE {history_condition()} AND work_order_id = ?
            ORDER BY event_time ASC, id ASC
            """,
            (_positive_id(work_order_id, "Work order ID"),),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_staff_work_history(staff_group, staff_id, limit=300):
    group = _normalise_staff_group(staff_group)
    worker_id = _positive_id(staff_id, "Staff ID")
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM service_work_history
            WHERE {history_condition()} AND staff_group = ? AND staff_id = ?
            ORDER BY event_time DESC, id DESC LIMIT ?
            """,
            (group, worker_id, max(1, min(int(limit), 1000))),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_resident_work_history(resident_id, limit=300):
    resident_id = _positive_id(resident_id, "Resident ID")
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM service_work_history
            WHERE {history_condition()} AND resident_id = ?
            ORDER BY event_time DESC, id DESC LIMIT ?
            """,
            (resident_id, max(1, min(int(limit), 1000))),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def work_order_counts(staff_group=None, staff_id=None, resident_id=None):
    clauses = [work_condition()]
    params = []
    if staff_group is not None or staff_id is not None:
        if staff_group is None or staff_id is None:
            raise ValueError("Both staff_group and staff_id are required.")
        clauses.extend(("staff_group = ?", "staff_id = ?"))
        params.extend((_normalise_staff_group(staff_group), _positive_id(staff_id, "Staff ID")))
    if resident_id is not None:
        clauses.append("resident_id = ?")
        params.append(_positive_id(resident_id, "Resident ID"))
    where = "WHERE " + " AND ".join(clauses) if clauses else ""
    conn = _connect()
    try:
        row = conn.execute(
            f"""
            SELECT COUNT(*) AS all_count,
                   SUM(CASE WHEN status IN ('ASSIGNED','ACCEPTED','AT_FLAT','IN_PROGRESS') THEN 1 ELSE 0 END) AS active_count,
                   SUM(CASE WHEN status = 'SUBMITTED' THEN 1 ELSE 0 END) AS submitted_count,
                   SUM(CASE
                       WHEN status = 'SUBMITTED'
                        AND UPPER(COALESCE(resident_confirmation, 'PENDING')) = 'PENDING'
                       THEN 1 ELSE 0
                   END) AS awaiting_resident_count,
                   SUM(CASE
                       WHEN status = 'SUBMITTED'
                        AND UPPER(COALESCE(resident_confirmation, 'PENDING')) = 'CONFIRMED'
                        AND UPPER(COALESCE(manager_approval, 'PENDING')) = 'PENDING'
                       THEN 1 ELSE 0
                   END) AS awaiting_manager_count,
                   SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END) AS completed_count,
                   SUM(CASE WHEN status = 'REWORK_REQUIRED' THEN 1 ELSE 0 END) AS rework_count,
                   SUM(CASE WHEN status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled_count
            FROM service_work_orders {where}
            """,
            tuple(params),
        ).fetchone()
        return {
            "ALL": row["all_count"] or 0,
            "ACTIVE": row["active_count"] or 0,
            "SUBMITTED": row["submitted_count"] or 0,
            "AWAITING_RESIDENT": row["awaiting_resident_count"] or 0,
            "AWAITING_MANAGER": row["awaiting_manager_count"] or 0,
            "COMPLETED": row["completed_count"] or 0,
            "REWORK_REQUIRED": row["rework_count"] or 0,
            "CANCELLED": row["cancelled_count"] or 0,
        }
    finally:
        conn.close()


# Compatibility names for future pages.
assign_staff_work = create_work_order
staff_accept_work = accept_work_order
staff_arrive_at_flat = mark_flat_arrival
staff_start_work = start_work
staff_submit_completion = submit_work_completion
staff_leave_flat = mark_flat_departure
resident_review_work = resident_confirm_work
manager_approve_work = manager_review_work
