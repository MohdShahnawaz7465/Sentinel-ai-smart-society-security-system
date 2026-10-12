"""Controlled Emergency/SOS workflow for Sentinel AI Smart Society."""

import sqlite3
import uuid
from datetime import datetime

from database.create_database import get_connection
from database.resident_notification_db import create_resident_notification
from database.emergency_sos_scope import (
    sos_condition, sos_history_condition, begin_sos_write, map_sos_record,
    require_sos_record, require_sos_profile, require_sos_reporter, STAFF_TABLES,
)
from database.staff_work_scope import _owner_condition, require_work_manager


SOS_STATUSES = (
    "RAISED",
    "ACKNOWLEDGED",
    "ASSIGNED",
    "DISPATCHED",
    "ARRIVED",
    "RESOLUTION_SUBMITTED",
    "RESOLVED",
    "CANCELLED",
)

ACTIVE_STATUSES = (
    "RAISED",
    "ACKNOWLEDGED",
    "ASSIGNED",
    "DISPATCHED",
    "ARRIVED",
    "RESOLUTION_SUBMITTED",
)

EMERGENCY_TYPES = (
    "MEDICAL",
    "FIRE",
    "SECURITY_THREAT",
    "ACCIDENT",
    "ELECTRICAL",
    "GAS_LEAK",
    "LIFT_EMERGENCY",
    "WATER_EMERGENCY",
    "OTHER",
)

PRIORITIES = (
    "CRITICAL",
    "HIGH",
    "MEDIUM",
    "LOW",
)

REPORTER_TYPES = (
    "RESIDENT",
    "SOCIETY_STAFF",
)

STAFF_GROUPS = (
    "SECURITY",
    "SERVICE_STAFF",
)


def _connect():
    conn = get_connection()
    conn.row_factory = sqlite3.Row
    return conn


def _clean(value):
    return str(value or "").strip()


def _positive_id(value, field_name):
    try:
        value = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field_name} must be a valid ID.") from error
    if value <= 0:
        raise ValueError(f"{field_name} must be greater than zero.")
    return value


def _normalise(value, allowed, field_name):
    value = _clean(value).upper().replace(" ", "_")
    if value not in allowed:
        raise ValueError(
            f"Invalid {field_name}: {value or 'EMPTY'}. "
            f"Allowed values: {', '.join(allowed)}."
        )
    return value


def _row(row):
    return dict(row) if row is not None else None


def _get_request(cursor, sos_id):
    sos_id = _positive_id(sos_id, "SOS request ID")
    request = cursor.execute(
        f"""SELECT * FROM emergency_sos_requests WHERE {sos_condition()} AND id = ?""",
        (sos_id,),
    ).fetchone()
    if request is None:
        raise ValueError("Emergency/SOS request was not found.")
    return request


def _request_number(cursor):
    # A random suffix avoids cross-society sequence collisions and remains safe
    # after deletions. The existing database UNIQUE constraint is retained.
    date_part = datetime.now().strftime("%Y%m%d")
    return f"SOS-{date_part}-{uuid.uuid4().hex.upper()}"


def _history(
    cursor,
    sos_id,
    action_type,
    actor_type,
    actor_id=None,
    actor_name="",
    old_status=None,
    new_status=None,
    details="",
    attachment_path="",
):
    conn = cursor.connection
    require_sos_record(conn, sos_id)
    request = _get_request(cursor, sos_id)
    actor = _clean(actor_type).upper()
    if actor == 'MANAGER':
        require_work_manager(conn, actor_id)
    elif actor in ('RESIDENT', 'SOCIETY_STAFF'):
        if request['reporter_type'] != actor or request['reporter_id'] != int(actor_id):
            raise PermissionError('Only the SOS reporter may record a reporter action.')
        require_sos_reporter(conn, actor, actor_id)
    elif actor in STAFF_TABLES:
        require_sos_profile(conn, STAFF_TABLES[actor], actor_id)
        if request['assigned_staff_group'] != actor or request['assigned_staff_id'] != int(actor_id):
            raise PermissionError('Only the assigned responder may record a staff action.')
    else:
        raise PermissionError('Unsupported SOS audit actor.')
    cursor.execute(
        """
        INSERT INTO emergency_sos_history(
            sos_id, action_type, old_status, new_status,
            action_details, actor_type, actor_id, actor_name,
            attachment_path, event_time
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now', 'localtime'))
        """,
        (
            _positive_id(sos_id, "SOS request ID"),
            _clean(action_type).upper(),
            old_status,
            new_status,
            _clean(details),
            _clean(actor_type).upper(),
            actor_id,
            _clean(actor_name),
            _clean(attachment_path),
        ),
    )
    history_id = cursor.lastrowid
    map_sos_record(conn, "emergency_sos_history", history_id)
    return history_id


def _resident_notification(request, title, message):
    if request is None or request["reporter_type"] != "RESIDENT":
        return None
    try:
        conn = _connect()
        try:
            request = _get_request(conn.cursor(), request['id'])
        finally:
            conn.close()
        if request['reporter_type'] != 'RESIDENT':
            return None
        return create_resident_notification(
            resident_id=request["reporter_id"],
            notification_type="EMERGENCY",
            title=title,
            message=message,
            reference_type="EMERGENCY_SOS",
            reference_id=request["id"],
        )
    except Exception as error:
        print("SOS resident notification error:", error)
        return None


def _assert_manager(manager_id):
    return _positive_id(manager_id, "Manager ID")


def _assert_assigned_staff(request, staff_group, staff_id):
    staff_group = _normalise(staff_group, STAFF_GROUPS, "staff group")
    staff_id = _positive_id(staff_id, "Staff ID")
    if (
        request["assigned_staff_group"] != staff_group
        or request["assigned_staff_id"] != staff_id
    ):
        raise PermissionError(
            "Only the Society Staff member assigned by the Manager can update this SOS."
        )
    return staff_group, staff_id


def _staff_identity(cursor, staff_group, staff_id):
    staff_group = _normalise(staff_group, STAFF_GROUPS, "staff group")
    staff_id = _positive_id(staff_id, "Staff ID")
    require_sos_profile(cursor.connection, STAFF_TABLES[staff_group], staff_id)
    if staff_group == "SECURITY":
        row = cursor.execute(
            f"""
            SELECT id, name, phone, 'SECURITY' AS staff_group, status
            FROM security_staff WHERE {_owner_condition('security_staff', 'security_staff')} AND id = ?
            """,
            (staff_id,),
        ).fetchone()
    else:
        row = cursor.execute(
            f"""
            SELECT id, name, phone, 'SERVICE_STAFF' AS staff_group, status
            FROM society_service_staff WHERE {_owner_condition('society_service_staff', 'society_service_staff')} AND id = ?
            """,
            (staff_id,),
        ).fetchone()
    if row is None:
        raise ValueError("Selected Society Staff record was not found.")
    if _clean(row["status"]).upper() != "ACTIVE":
        raise ValueError("The selected Society Staff member is not active.")
    return row


# ==========================================================
# CREATE AND REPORTER ACTIONS
# ==========================================================

def create_emergency_sos(
    reporter_type,
    reporter_id,
    reporter_name,
    emergency_type,
    description,
    location,
    priority="HIGH",
    reporter_phone="",
    flat_number="",
    attachment_path="",
):
    reporter_type = _normalise(reporter_type, REPORTER_TYPES, "reporter type")
    reporter_id = _positive_id(reporter_id, "Reporter ID")
    emergency_type = _normalise(
        emergency_type, EMERGENCY_TYPES, "emergency type"
    )
    priority = _normalise(priority, PRIORITIES, "priority")
    reporter_name = _clean(reporter_name)
    description = _clean(description)
    location = _clean(location)
    if not reporter_name:
        raise ValueError("Reporter name is required.")
    if len(description) < 5:
        raise ValueError("Please provide a clear emergency description.")
    if not location:
        raise ValueError("Emergency location is required.")

    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_sos_write(conn)
        require_sos_reporter(conn, reporter_type, reporter_id)
        number = _request_number(cursor)
        cursor.execute(
            """
            INSERT INTO emergency_sos_requests(
                request_number, reporter_type, reporter_id, reporter_name,
                reporter_phone, flat_number, emergency_type, priority,
                description, location, status, created_time, updated_time
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'RAISED',
                    datetime('now', 'localtime'), datetime('now', 'localtime'))
            """,
            (
                number, reporter_type, reporter_id, reporter_name,
                _clean(reporter_phone), _clean(flat_number), emergency_type,
                priority, description, location,
            ),
        )
        sos_id = cursor.lastrowid
        map_sos_record(conn, "emergency_sos_requests", sos_id)
        _history(
            cursor, sos_id, "SOS_RAISED", reporter_type, reporter_id,
            reporter_name, None, "RAISED",
            f"{emergency_type.replace('_', ' ').title()} emergency reported at {location}.",
            attachment_path,
        )
        request = _get_request(cursor, sos_id)
        conn.commit()
        _resident_notification(
            request,
            "Emergency SOS Raised",
            f"Your SOS {number} was sent to the Society Manager and response team.",
        )
        return sos_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def acknowledge_sos(sos_id, manager_id, manager_name=""):
    manager_id = _assert_manager(manager_id)
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_sos_write(conn, sos_id, manager_id=manager_id)
        request = _get_request(cursor, sos_id)
        if request["status"] != "RAISED":
            raise ValueError("Only a newly raised SOS can be acknowledged.")
        cursor.execute(
            """
            UPDATE emergency_sos_requests
            SET status = 'ACKNOWLEDGED', acknowledged_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (request["id"],),
        )
        _history(
            cursor, request["id"], "SOS_ACKNOWLEDGED", "MANAGER",
            manager_id, manager_name, "RAISED", "ACKNOWLEDGED",
            "The Society Manager acknowledged the emergency request.",
        )
        updated = _get_request(cursor, request["id"])
        conn.commit()
        _resident_notification(
            updated, "SOS Acknowledged",
            f"SOS {request['request_number']} has been acknowledged by the Manager.",
        )
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def cancel_reporter_sos(sos_id, reporter_type, reporter_id, reason=""):
    reporter_type = _normalise(reporter_type, REPORTER_TYPES, "reporter type")
    reporter_id = _positive_id(reporter_id, "Reporter ID")
    reason = _clean(reason)
    if not reason:
        raise ValueError("Cancellation reason is required.")
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_sos_write(conn, sos_id)
        require_sos_reporter(conn, reporter_type, reporter_id)
        request = _get_request(cursor, sos_id)
        if (
            request["reporter_type"] != reporter_type
            or request["reporter_id"] != reporter_id
        ):
            raise PermissionError("This emergency request belongs to another user.")
        if request["status"] not in ("RAISED", "ACKNOWLEDGED"):
            raise ValueError("This SOS can no longer be cancelled by its reporter.")
        cursor.execute(
            """
            UPDATE emergency_sos_requests
            SET status = 'CANCELLED', cancellation_reason = ?,
                cancelled_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (reason, request["id"]),
        )
        _history(
            cursor, request["id"], "SOS_CANCELLED", reporter_type,
            reporter_id, request["reporter_name"], request["status"],
            "CANCELLED", reason,
        )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# MANAGER ASSIGNMENT AND CLOSURE
# ==========================================================

def assign_sos_staff(
    sos_id,
    staff_group,
    staff_id,
    manager_id,
    manager_name="",
    assignment_note="",
):
    manager_id = _assert_manager(manager_id)
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_sos_write(conn, sos_id, manager_id=manager_id)
        request = _get_request(cursor, sos_id)
        if request["status"] not in ("RAISED", "ACKNOWLEDGED", "ASSIGNED"):
            raise ValueError(f"Staff cannot be assigned to a {request['status']} SOS.")
        staff = _staff_identity(cursor, staff_group, staff_id)
        old_status = request["status"]
        cursor.execute(
            """
            UPDATE emergency_sos_requests
            SET status = 'ASSIGNED', assigned_staff_group = ?,
                assigned_staff_id = ?, assigned_staff_name = ?, assigned_by = ?,
                assigned_by_name = ?, acknowledged_time = COALESCE(
                    acknowledged_time, datetime('now', 'localtime')
                ), updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (
                staff["staff_group"], staff["id"], staff["name"], manager_id,
                _clean(manager_name), request["id"],
            ),
        )
        details = f"Assigned to {staff['name']} ({staff['staff_group']})."
        if _clean(assignment_note):
            details += f" Note: {_clean(assignment_note)}"
        _history(
            cursor, request["id"], "STAFF_ASSIGNED", "MANAGER", manager_id,
            manager_name, old_status, "ASSIGNED", details,
        )
        updated = _get_request(cursor, request["id"])
        conn.commit()
        _resident_notification(
            updated, "Emergency Response Assigned",
            f"{staff['name']} has been assigned to SOS {request['request_number']}.",
        )
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def resolve_sos(
    sos_id,
    manager_id,
    manager_name="",
    resolution_notes="",
):
    manager_id = _assert_manager(manager_id)
    resolution_notes = _clean(resolution_notes)
    if not resolution_notes:
        raise ValueError("Final resolution notes are required.")
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_sos_write(conn, sos_id, manager_id=manager_id)
        request = _get_request(cursor, sos_id)
        if request["status"] not in (
            "ARRIVED", "RESOLUTION_SUBMITTED", "DISPATCHED"
        ):
            raise ValueError("The response must be active before Manager closure.")
        cursor.execute(
            """
            UPDATE emergency_sos_requests
            SET status = 'RESOLVED', resolution_notes = ?, resolved_by = ?,
                resolved_by_name = ?, resolved_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (resolution_notes, manager_id, _clean(manager_name), request["id"]),
        )
        _history(
            cursor, request["id"], "SOS_RESOLVED", "MANAGER", manager_id,
            manager_name, request["status"], "RESOLVED", resolution_notes,
        )
        updated = _get_request(cursor, request["id"])
        conn.commit()
        _resident_notification(
            updated, "Emergency SOS Resolved",
            f"SOS {request['request_number']} was resolved: {resolution_notes}",
        )
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def manager_cancel_sos(sos_id, manager_id, manager_name="", reason=""):
    manager_id = _assert_manager(manager_id)
    reason = _clean(reason)
    if not reason:
        raise ValueError("Cancellation reason is required.")
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_sos_write(conn, sos_id, manager_id=manager_id)
        request = _get_request(cursor, sos_id)
        if request["status"] in ("RESOLVED", "CANCELLED"):
            raise ValueError(f"A {request['status']} SOS cannot be cancelled.")
        cursor.execute(
            """
            UPDATE emergency_sos_requests
            SET status = 'CANCELLED', cancellation_reason = ?,
                cancelled_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (reason, request["id"]),
        )
        _history(
            cursor, request["id"], "SOS_CANCELLED", "MANAGER", manager_id,
            manager_name, request["status"], "CANCELLED", reason,
        )
        updated = _get_request(cursor, request["id"])
        conn.commit()
        _resident_notification(
            updated, "Emergency SOS Cancelled",
            f"SOS {request['request_number']} was cancelled: {reason}",
        )
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# ASSIGNED STAFF RESPONSE ACTIONS
# ==========================================================

def update_staff_sos_status(
    sos_id,
    staff_group,
    staff_id,
    new_status,
    staff_name="",
    notes="",
    attachment_path="",
):
    new_status = _normalise(
        new_status,
        ("DISPATCHED", "ARRIVED", "RESOLUTION_SUBMITTED"),
        "response status",
    )
    transitions = {
        "DISPATCHED": ("ASSIGNED",),
        "ARRIVED": ("DISPATCHED",),
        "RESOLUTION_SUBMITTED": ("ARRIVED",),
    }
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_sos_write(conn, sos_id)
        request = _get_request(cursor, sos_id)
        staff_group, staff_id = _assert_assigned_staff(
            request, staff_group, staff_id
        )
        _staff_identity(cursor, staff_group, staff_id)
        if request["status"] not in transitions[new_status]:
            raise ValueError(
                f"SOS cannot move from {request['status']} to {new_status}."
            )
        if new_status == "RESOLUTION_SUBMITTED" and not _clean(notes):
            raise ValueError("Response notes are required before submitting resolution.")

        time_column = {
            "DISPATCHED": "dispatched_time",
            "ARRIVED": "arrived_time",
            "RESOLUTION_SUBMITTED": None,
        }[new_status]
        if time_column:
            cursor.execute(
                f"""
                UPDATE emergency_sos_requests
                SET status = ?, {time_column} = datetime('now', 'localtime'),
                    updated_time = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (new_status, request["id"]),
            )
        else:
            cursor.execute(
                """
                UPDATE emergency_sos_requests
                SET status = 'RESOLUTION_SUBMITTED', resolution_notes = ?,
                    updated_time = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (_clean(notes), request["id"]),
            )
        _history(
            cursor, request["id"], f"SOS_{new_status}", staff_group,
            staff_id, staff_name or request["assigned_staff_name"],
            request["status"], new_status, _clean(notes), attachment_path,
        )
        updated = _get_request(cursor, request["id"])
        conn.commit()
        labels = {
            "DISPATCHED": "Response Team Dispatched",
            "ARRIVED": "Response Team Arrived",
            "RESOLUTION_SUBMITTED": "Emergency Resolution Submitted",
        }
        _resident_notification(
            updated, labels[new_status],
            f"SOS {request['request_number']} status: {new_status.replace('_', ' ').title()}.",
        )
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# QUERIES
# ==========================================================

def get_emergency_sos_by_id(sos_id):
    conn = _connect()
    try:
        return _row(_get_request(conn.cursor(), sos_id))
    finally:
        conn.close()


def get_emergency_sos_history(sos_id):
    sos_id = _positive_id(sos_id, "SOS request ID")
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM emergency_sos_history
            WHERE {sos_history_condition()} AND sos_id = ? ORDER BY event_time ASC, id ASC
            """,
            (sos_id,),
        ).fetchall()
        return [dict(item) for item in rows]
    finally:
        conn.close()


def get_all_emergency_sos(status=None, priority=None, keyword="", limit=500):
    clauses = ["1 = 1"]
    params = []
    if status and _clean(status).upper() != "ALL":
        clauses.append("status = ?")
        params.append(_normalise(status, SOS_STATUSES, "SOS status"))
    if priority and _clean(priority).upper() != "ALL":
        clauses.append("priority = ?")
        params.append(_normalise(priority, PRIORITIES, "priority"))
    if _clean(keyword):
        value = f"%{_clean(keyword)}%"
        clauses.append(
            "(request_number LIKE ? OR reporter_name LIKE ? OR flat_number LIKE ? "
            "OR location LIKE ? OR emergency_type LIKE ? OR assigned_staff_name LIKE ?)"
        )
        params.extend((value,) * 6)
    params.append(max(1, min(int(limit), 2000)))
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM emergency_sos_requests
            WHERE {sos_condition()} AND {' AND '.join(clauses)}
            ORDER BY
                CASE priority WHEN 'CRITICAL' THEN 1 WHEN 'HIGH' THEN 2
                    WHEN 'MEDIUM' THEN 3 ELSE 4 END,
                CASE status WHEN 'RAISED' THEN 1 WHEN 'ACKNOWLEDGED' THEN 2
                    WHEN 'ASSIGNED' THEN 3 WHEN 'DISPATCHED' THEN 4
                    WHEN 'ARRIVED' THEN 5 WHEN 'RESOLUTION_SUBMITTED' THEN 6
                    ELSE 7 END,
                created_time DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
        return [dict(item) for item in rows]
    finally:
        conn.close()


def get_reporter_emergency_sos(reporter_type, reporter_id, limit=300):
    reporter_type = _normalise(reporter_type, REPORTER_TYPES, "reporter type")
    reporter_id = _positive_id(reporter_id, "Reporter ID")
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM emergency_sos_requests
            WHERE {sos_condition()} AND reporter_type = ? AND reporter_id = ?
            ORDER BY created_time DESC, id DESC LIMIT ?
            """,
            (reporter_type, reporter_id, max(1, min(int(limit), 1000))),
        ).fetchall()
        return [dict(item) for item in rows]
    finally:
        conn.close()


def get_assigned_staff_sos(staff_group, staff_id, active_only=False, limit=300):
    staff_group = _normalise(staff_group, STAFF_GROUPS, "staff group")
    staff_id = _positive_id(staff_id, "Staff ID")
    clauses = ["assigned_staff_group = ?", "assigned_staff_id = ?"]
    params = [staff_group, staff_id]
    if active_only:
        placeholders = ",".join("?" for _ in ACTIVE_STATUSES)
        clauses.append(f"status IN ({placeholders})")
        params.extend(ACTIVE_STATUSES)
    params.append(max(1, min(int(limit), 1000)))
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM emergency_sos_requests
            WHERE {sos_condition()} AND {' AND '.join(clauses)}
            ORDER BY created_time DESC, id DESC LIMIT ?
            """,
            tuple(params),
        ).fetchall()
        return [dict(item) for item in rows]
    finally:
        conn.close()


def get_active_sos_staff():
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT id, name, phone, 'SECURITY' AS staff_group,
                   COALESCE(shift, 'Security') AS staff_type
            FROM security_staff
            WHERE {_owner_condition('security_staff', 'security_staff')} AND UPPER(COALESCE(status, 'ACTIVE')) = 'ACTIVE'
            UNION ALL
            SELECT id, name, phone, 'SERVICE_STAFF' AS staff_group, staff_type
            FROM society_service_staff
            WHERE {_owner_condition('society_service_staff', 'society_service_staff')} AND UPPER(COALESCE(status, 'ACTIVE')) = 'ACTIVE'
            ORDER BY staff_group, name
            """
        ).fetchall()
        return [dict(item) for item in rows]
    finally:
        conn.close()


def emergency_sos_counts(reporter_type=None, reporter_id=None, staff_group=None, staff_id=None):
    clauses = ["1 = 1"]
    params = []
    if reporter_type is not None:
        clauses.extend(["reporter_type = ?", "reporter_id = ?"])
        params.extend((
            _normalise(reporter_type, REPORTER_TYPES, "reporter type"),
            _positive_id(reporter_id, "Reporter ID"),
        ))
    if staff_group is not None:
        clauses.extend(["assigned_staff_group = ?", "assigned_staff_id = ?"])
        params.extend((
            _normalise(staff_group, STAFF_GROUPS, "staff group"),
            _positive_id(staff_id, "Staff ID"),
        ))
    conn = _connect()
    try:
        row = conn.execute(
            f"""
            SELECT COUNT(*) AS all_count,
                SUM(CASE WHEN status IN ('RAISED','ACKNOWLEDGED') THEN 1 ELSE 0 END) AS unassigned,
                SUM(CASE WHEN status IN ('ASSIGNED','DISPATCHED','ARRIVED','RESOLUTION_SUBMITTED') THEN 1 ELSE 0 END) AS active,
                SUM(CASE WHEN status = 'RESOLUTION_SUBMITTED' THEN 1 ELSE 0 END) AS awaiting_manager,
                SUM(CASE WHEN status = 'RESOLVED' THEN 1 ELSE 0 END) AS resolved,
                SUM(CASE WHEN status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled,
                SUM(CASE WHEN priority = 'CRITICAL' AND status NOT IN ('RESOLVED','CANCELLED') THEN 1 ELSE 0 END) AS critical,
                SUM(CASE WHEN DATE(created_time) = DATE('now','localtime') THEN 1 ELSE 0 END) AS today
            FROM emergency_sos_requests WHERE {sos_condition()} AND {' AND '.join(clauses)}
            """,
            tuple(params),
        ).fetchone()
        return {
            "ALL": int(row["all_count"] or 0),
            "UNASSIGNED": int(row["unassigned"] or 0),
            "ACTIVE": int(row["active"] or 0),
            "AWAITING_MANAGER": int(row["awaiting_manager"] or 0),
            "RESOLVED": int(row["resolved"] or 0),
            "CANCELLED": int(row["cancelled"] or 0),
            "CRITICAL": int(row["critical"] or 0),
            "TODAY": int(row["today"] or 0),
        }
    finally:
        conn.close()


# Compatibility aliases for future portal naming changes.
raise_sos = create_emergency_sos
assign_emergency_staff = assign_sos_staff
get_sos_requests = get_all_emergency_sos
get_my_sos_requests = get_reporter_emergency_sos
