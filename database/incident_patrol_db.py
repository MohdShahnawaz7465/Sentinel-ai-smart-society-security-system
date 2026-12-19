"""Emergency incident and Security Staff patrol database API.

Project destination:
    database/incident_patrol_db.py
"""

from datetime import datetime

from database.create_database import get_connection
from database.security_operations_scope import (
    operations_condition, begin_operations, require_operations_parent,
    map_operation, guard_operation_delete, cleanup_operation_maps,
    shift_conflict_on, patrol_progress_on,
)



INCIDENT_SEVERITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
INCIDENT_STATUSES = ("OPEN", "REVIEWING", "RESOLVED", "CLOSED")
ROUTE_STATUSES = ("ACTIVE", "INACTIVE")
CHECKPOINT_STATUSES = ("ACTIVE", "INACTIVE")
PATROL_STATUSES = (
    "ASSIGNED",
    "IN_PROGRESS",
    "COMPLETED",
    "MISSED",
    "CANCELLED",
)
CHECK_RESULTS = ("CLEAR", "ISSUE_FOUND", "SKIPPED")


def _clean(value):
    return "" if value is None else str(value).strip()


def _choice(value, allowed, field_name, default=None):
    value = _clean(value or default).upper()
    if value not in allowed:
        raise ValueError(f"{field_name} must be one of: {', '.join(allowed)}")
    return value


def _date(value):
    value = _clean(value)
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as error:
        raise ValueError("Patrol date must use YYYY-MM-DD format.") from error
    return value


def _time(value, field_name):
    value = _clean(value)
    try:
        datetime.strptime(value, "%H:%M")
    except ValueError as error:
        raise ValueError(f"{field_name} must use HH:MM format.") from error
    return value


# ==========================================================
# SCHEMA
# ==========================================================

def create_incident_patrol_tables():
    """Create and safely upgrade all incident and patrol tables."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("PRAGMA foreign_keys = ON")

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS security_incidents(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                staff_id INTEGER,
                staff_name TEXT,
                gate_id INTEGER,
                gate_name TEXT,
                incident_type TEXT NOT NULL,
                severity TEXT DEFAULT 'MEDIUM',
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                location TEXT,
                snapshot_path TEXT,
                status TEXT DEFAULT 'OPEN',
                reported_time TEXT DEFAULT (datetime('now', 'localtime')),
                reviewed_by TEXT,
                reviewed_time TEXT,
                resolution_notes TEXT,
                resolved_time TEXT,
                FOREIGN KEY (staff_id)
                    REFERENCES security_staff(id)
                    ON DELETE SET NULL,
                FOREIGN KEY (gate_id)
                    REFERENCES security_gates(id)
                    ON DELETE SET NULL
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS patrol_routes(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                route_name TEXT NOT NULL,
                description TEXT,
                estimated_minutes INTEGER DEFAULT 30,
                status TEXT DEFAULT 'ACTIVE',
                created_time TEXT DEFAULT (datetime('now', 'localtime')),
                updated_time TEXT
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS patrol_checkpoints(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                route_id INTEGER NOT NULL,
                checkpoint_name TEXT NOT NULL,
                location TEXT,
                sequence_number INTEGER NOT NULL,
                instructions TEXT,
                status TEXT DEFAULT 'ACTIVE',
                created_time TEXT DEFAULT (datetime('now', 'localtime')),
                FOREIGN KEY (route_id)
                    REFERENCES patrol_routes(id)
                    ON DELETE CASCADE,
                UNIQUE(route_id, sequence_number)
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS patrol_assignments(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                route_id INTEGER NOT NULL,
                staff_id INTEGER NOT NULL,
                patrol_date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                status TEXT DEFAULT 'ASSIGNED',
                assigned_by TEXT,
                notes TEXT,
                actual_start_time TEXT,
                actual_end_time TEXT,
                created_time TEXT DEFAULT (datetime('now', 'localtime')),
                updated_time TEXT,
                FOREIGN KEY (route_id)
                    REFERENCES patrol_routes(id)
                    ON DELETE RESTRICT,
                FOREIGN KEY (staff_id)
                    REFERENCES security_staff(id)
                    ON DELETE CASCADE,
                UNIQUE(route_id, staff_id, patrol_date, start_time)
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS patrol_checkpoint_logs(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                assignment_id INTEGER NOT NULL,
                checkpoint_id INTEGER NOT NULL,
                staff_id INTEGER NOT NULL,
                result TEXT DEFAULT 'CLEAR',
                notes TEXT,
                snapshot_path TEXT,
                checked_time TEXT DEFAULT (datetime('now', 'localtime')),
                FOREIGN KEY (assignment_id)
                    REFERENCES patrol_assignments(id)
                    ON DELETE CASCADE,
                FOREIGN KEY (checkpoint_id)
                    REFERENCES patrol_checkpoints(id)
                    ON DELETE CASCADE,
                FOREIGN KEY (staff_id)
                    REFERENCES security_staff(id)
                    ON DELETE CASCADE,
                UNIQUE(assignment_id, checkpoint_id)
            )
        """)

        indexes = (
            ("idx_incidents_status", "security_incidents", "status"),
            ("idx_incidents_severity", "security_incidents", "severity"),
            ("idx_incidents_staff", "security_incidents", "staff_id"),
            ("idx_incidents_time", "security_incidents", "reported_time"),
            ("idx_patrol_routes_status", "patrol_routes", "status"),
            ("idx_patrol_checkpoints_route", "patrol_checkpoints", "route_id"),
            ("idx_patrol_assignments_staff", "patrol_assignments", "staff_id"),
            ("idx_patrol_assignments_date", "patrol_assignments", "patrol_date"),
            ("idx_patrol_assignments_status", "patrol_assignments", "status"),
            ("idx_patrol_logs_assignment", "patrol_checkpoint_logs", "assignment_id"),
        )
        for index_name, table_name, columns in indexes:
            cursor.execute(
                f"CREATE INDEX IF NOT EXISTS {index_name} "
                f"ON {table_name}({columns})"
            )

        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_tables():
    create_incident_patrol_tables()


# ==========================================================
# INCIDENT REPORTING
# ==========================================================

INCIDENT_SELECT = """
    i.id,
    i.staff_id,
    COALESCE(i.staff_name, s.name, 'System'),
    i.gate_id,
    COALESCE(i.gate_name, g.gate_name, 'Unknown Gate'),
    i.incident_type,
    i.severity,
    i.title,
    i.description,
    i.location,
    i.snapshot_path,
    i.status,
    i.reported_time,
    i.reviewed_by,
    i.reviewed_time,
    i.resolution_notes,
    i.resolved_time
"""


def report_security_incident(
    staff_id,
    incident_type,
    title,
    description,
    severity="MEDIUM",
    gate_id=None,
    location="",
    snapshot_path="",
    staff_name=None,
    gate_name=None,
):
    """Create an emergency/security incident and return its ID."""
    _ensure_tables()
    incident_type = _clean(incident_type)
    title = _clean(title)
    description = _clean(description)
    severity = _choice(severity, INCIDENT_SEVERITIES, "Severity", "MEDIUM")

    if not incident_type:
        raise ValueError("Incident type is required.")
    if not title:
        raise ValueError("Incident title is required.")
    if not description:
        raise ValueError("Incident description is required.")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'security_incidents') is None:
            raise PermissionError("Select an active society before this operation.")
        if staff_id is not None:
            require_operations_parent(conn, "security_staff", staff_id)
        if gate_id is not None:
            require_operations_parent(conn, "security_gates", gate_id)
        if staff_id is not None and not _clean(staff_name):
            cursor.execute(f"""SELECT name FROM security_staff WHERE {operations_condition('security_staff', 'security_staff')} AND id = ?""", (staff_id,))
            row = cursor.fetchone()
            staff_name = row[0] if row else f"Staff #{staff_id}"

        if gate_id is not None and not _clean(gate_name):
            cursor.execute(f"""SELECT gate_name FROM security_gates WHERE {operations_condition('security_gates', 'security_gates')} AND id = ?""", (gate_id,))
            row = cursor.fetchone()
            gate_name = row[0] if row else f"Gate #{gate_id}"

        cursor.execute("""
            INSERT INTO security_incidents(
                staff_id, staff_name, gate_id, gate_name, incident_type,
                severity, title, description, location, snapshot_path, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN')
        """, (
            staff_id, _clean(staff_name) or "System", gate_id,
            _clean(gate_name), incident_type, severity, title, description,
            _clean(location), _clean(snapshot_path),
        ))
        incident_id = cursor.lastrowid
        map_operation(conn, 'security_incidents', incident_id)
        conn.commit()
        return incident_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_security_incident_by_id(incident_id):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            SELECT {INCIDENT_SELECT}
            FROM security_incidents i
            LEFT JOIN security_staff s ON s.id = i.staff_id
            LEFT JOIN security_gates g ON g.id = i.gate_id
            WHERE {operations_condition('security_incidents', 'i')} AND i.id = ?
        """, (incident_id,))
        return cursor.fetchone()
    finally:
        conn.close()


def get_security_incidents(
    status="ALL",
    severity="ALL",
    staff_id=None,
    keyword="",
    limit=300,
):
    _ensure_tables()
    status = _clean(status or "ALL").upper()
    severity = _clean(severity or "ALL").upper()
    if status != "ALL":
        status = _choice(status, INCIDENT_STATUSES, "Incident status")
    if severity != "ALL":
        severity = _choice(severity, INCIDENT_SEVERITIES, "Severity")

    query = f"""
        SELECT {INCIDENT_SELECT}
        FROM security_incidents i
        LEFT JOIN security_staff s ON s.id = i.staff_id
        LEFT JOIN security_gates g ON g.id = i.gate_id
        WHERE {operations_condition('security_incidents', 'i')} AND 1 = 1
    """
    parameters = []
    if status != "ALL":
        query += " AND UPPER(i.status) = ?"
        parameters.append(status)
    if severity != "ALL":
        query += " AND UPPER(i.severity) = ?"
        parameters.append(severity)
    if staff_id is not None:
        query += " AND i.staff_id = ?"
        parameters.append(staff_id)
    if keyword:
        pattern = f"%{_clean(keyword)}%"
        query += """
            AND (
                i.title LIKE ? OR i.description LIKE ?
                OR i.incident_type LIKE ? OR i.location LIKE ?
                OR i.staff_name LIKE ? OR i.gate_name LIKE ?
            )
        """
        parameters.extend((pattern,) * 6)
    query += " ORDER BY i.id DESC"
    if limit is not None:
        query += " LIMIT ?"
        parameters.append(int(limit))

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(query, parameters)
        return cursor.fetchall()
    finally:
        conn.close()


def update_incident_status(
    incident_id,
    status,
    reviewed_by="Administrator",
    resolution_notes="",
):
    _ensure_tables()
    status = _choice(status, INCIDENT_STATUSES, "Incident status")
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'security_incidents', incident_id) is None:
            conn.rollback()
            return False
        resolved_time = (
            "datetime('now', 'localtime')"
            if status in ("RESOLVED", "CLOSED")
            else "NULL"
        )
        cursor.execute(f"""
            UPDATE security_incidents
            SET status = ?, reviewed_by = ?,
                reviewed_time = datetime('now', 'localtime'),
                resolution_notes = ?, resolved_time = {resolved_time}
            WHERE id = ?
        """, (
            status, _clean(reviewed_by) or "Administrator",
            _clean(resolution_notes), incident_id,
        ))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_security_incident(incident_id):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'security_incidents', incident_id) is None:
            conn.rollback()
            return False
        guard_operation_delete(conn, 'security_incidents', incident_id)
        cursor.execute("DELETE FROM security_incidents WHERE id = ?", (incident_id,))
        changed = cursor.rowcount
        cleanup_operation_maps(conn)
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# PATROL ROUTES AND CHECKPOINTS
# ==========================================================

def add_patrol_route(route_name, description="", estimated_minutes=30, status="ACTIVE"):
    _ensure_tables()
    route_name = _clean(route_name)
    if not route_name:
        raise ValueError("Patrol route name is required.")
    minutes = int(estimated_minutes)
    if minutes <= 0:
        raise ValueError("Estimated minutes must be greater than zero.")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'patrol_routes') is None:
            raise PermissionError("Select an active society before this operation.")
        cursor.execute(f"""
         SELECT 1
    FROM patrol_routes
    WHERE {operations_condition('patrol_routes', 'patrol_routes')}
      AND LOWER(TRIM(route_name)) = LOWER(TRIM(?))
    LIMIT 1
     """, (route_name,))

        if cursor.fetchone():
          raise ValueError("A patrol route with this name already exists in this society.")
        cursor.execute("""
            INSERT INTO patrol_routes(
                route_name, description, estimated_minutes, status
            ) VALUES (?, ?, ?, ?)
        """, (
            route_name, _clean(description), minutes,
            _choice(status, ROUTE_STATUSES, "Route status", "ACTIVE"),
        ))
        route_id = cursor.lastrowid
        map_operation(conn, 'patrol_routes', route_id)
        conn.commit()
        return route_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_patrol_routes(status="ALL", keyword=""):
    _ensure_tables()
    status = _clean(status or "ALL").upper()
    if status != "ALL":
        status = _choice(status, ROUTE_STATUSES, "Route status")
    query = f"""
        SELECT id, route_name, description, estimated_minutes,
               status, created_time, updated_time
        FROM patrol_routes WHERE {operations_condition('patrol_routes', 'patrol_routes')} AND 1 = 1
    """
    parameters = []
    if status != "ALL":
        query += " AND status = ?"
        parameters.append(status)
    if keyword:
        query += " AND (route_name LIKE ? OR description LIKE ?)"
        pattern = f"%{_clean(keyword)}%"
        parameters.extend((pattern, pattern))
    query += " ORDER BY route_name"
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(query, parameters)
        return cursor.fetchall()
    finally:
        conn.close()


def get_patrol_route_by_id(route_id):
    rows = get_patrol_routes()
    return next((row for row in rows if row[0] == route_id), None)


def update_patrol_route(
    route_id, route_name, description="", estimated_minutes=30, status="ACTIVE"
):
    _ensure_tables()
    route_name = _clean(route_name)
    if not route_name:
        raise ValueError("Patrol route name is required.")
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'patrol_routes', route_id) is None:
            conn.rollback()
            return False
        cursor.execute(f"""
    SELECT 1
    FROM patrol_routes
    WHERE {operations_condition('patrol_routes', 'patrol_routes')}
      AND LOWER(TRIM(route_name)) = LOWER(TRIM(?))
      AND id != ?
    LIMIT 1
""", (route_name, route_id))

        if cursor.fetchone():
         raise ValueError("A patrol route with this name already exists in this society.")
        cursor.execute("""
            UPDATE patrol_routes
            SET route_name = ?, description = ?, estimated_minutes = ?,
                status = ?, updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (
            route_name, _clean(description), int(estimated_minutes),
            _choice(status, ROUTE_STATUSES, "Route status"), route_id,
        ))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_patrol_route(route_id):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'patrol_routes', route_id) is None:
            conn.rollback()
            return False
        guard_operation_delete(conn, 'patrol_routes', route_id)
        cursor.execute("DELETE FROM patrol_routes WHERE id = ?", (route_id,))
        changed = cursor.rowcount
        cleanup_operation_maps(conn)
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def add_patrol_checkpoint(
    route_id,
    checkpoint_name,
    location="",
    sequence_number=None,
    instructions="",
    status="ACTIVE",
):
    _ensure_tables()
    checkpoint_name = _clean(checkpoint_name)
    if not checkpoint_name:
        raise ValueError("Checkpoint name is required.")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'patrol_checkpoints') is None:
            raise PermissionError("Select an active society before this operation.")
        require_operations_parent(conn, 'patrol_routes', route_id)
        if sequence_number is None:
            cursor.execute(
                f"""SELECT COALESCE(MAX(sequence_number), 0) + 1 FROM patrol_checkpoints WHERE {operations_condition('patrol_checkpoints', 'patrol_checkpoints')} AND route_id = ?""",
                (route_id,),
            )
            sequence_number = cursor.fetchone()[0]
        sequence_number = int(sequence_number)
        if sequence_number <= 0:
            raise ValueError("Checkpoint sequence must be greater than zero.")

        cursor.execute("""
            INSERT INTO patrol_checkpoints(
                route_id, checkpoint_name, location, sequence_number,
                instructions, status
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (
            route_id, checkpoint_name, _clean(location), sequence_number,
            _clean(instructions),
            _choice(status, CHECKPOINT_STATUSES, "Checkpoint status", "ACTIVE"),
        ))
        checkpoint_id = cursor.lastrowid
        map_operation(conn, 'patrol_checkpoints', checkpoint_id)
        conn.commit()
        return checkpoint_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_patrol_checkpoints(route_id, active_only=False):
    _ensure_tables()
    query = f"""
        SELECT id, route_id, checkpoint_name, location, sequence_number,
               instructions, status, created_time
        FROM patrol_checkpoints
        WHERE {operations_condition('patrol_checkpoints', 'patrol_checkpoints')} AND route_id = ?
    """
    parameters = [route_id]
    if active_only:
        query += " AND status = 'ACTIVE'"
    query += " ORDER BY sequence_number, id"
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(query, parameters)
        return cursor.fetchall()
    finally:
        conn.close()


def update_patrol_checkpoint(
    checkpoint_id,
    checkpoint_name,
    location,
    sequence_number,
    instructions="",
    status="ACTIVE",
):
    _ensure_tables()
    checkpoint_name = _clean(checkpoint_name)
    if not checkpoint_name:
        raise ValueError("Checkpoint name is required.")
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'patrol_checkpoints', checkpoint_id) is None:
            conn.rollback()
            return False
        cursor.execute("""
            UPDATE patrol_checkpoints
            SET checkpoint_name = ?, location = ?, sequence_number = ?,
                instructions = ?, status = ?
            WHERE id = ?
        """, (
            checkpoint_name, _clean(location), int(sequence_number),
            _clean(instructions),
            _choice(status, CHECKPOINT_STATUSES, "Checkpoint status"),
            checkpoint_id,
        ))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_patrol_checkpoint(checkpoint_id):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'patrol_checkpoints', checkpoint_id) is None:
            conn.rollback()
            return False
        guard_operation_delete(conn, 'patrol_checkpoints', checkpoint_id)
        cursor.execute("DELETE FROM patrol_checkpoints WHERE id = ?", (checkpoint_id,))
        changed = cursor.rowcount
        cleanup_operation_maps(conn)
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# PATROL ASSIGNMENTS
# ==========================================================

PATROL_ASSIGNMENT_SELECT = """
    a.id, a.route_id, r.route_name, a.staff_id, s.name,
    a.patrol_date, a.start_time, a.end_time, a.status,
    a.assigned_by, a.notes, a.actual_start_time, a.actual_end_time,
    a.created_time, a.updated_time
"""


def assign_staff_patrol(
    route_id,
    staff_id,
    patrol_date,
    start_time,
    end_time,
    assigned_by="Administrator",
    notes="",
):
    _ensure_tables()
    patrol_date = _date(patrol_date)
    start_time = _time(start_time, "Start time")
    end_time = _time(end_time, "End time")
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'patrol_assignments') is None:
            raise PermissionError("Select an active society before this operation.")
        require_operations_parent(conn, 'patrol_routes', route_id)
        require_operations_parent(conn, 'security_staff', staff_id)
        cursor.execute(f"""SELECT status FROM patrol_routes WHERE {operations_condition('patrol_routes', 'patrol_routes')} AND id = ?""", (route_id,))
        route = cursor.fetchone()
        if not route or str(route[0]).upper() != "ACTIVE":
            raise ValueError("Select an active patrol route.")
        cursor.execute(f"""SELECT status FROM security_staff WHERE {operations_condition('security_staff', 'security_staff')} AND id = ?""", (staff_id,))
        staff = cursor.fetchone()
        if not staff or str(staff[0]).upper() != "ACTIVE":
            raise ValueError("Select an active Security Staff member.")

        cursor.execute("""
            INSERT INTO patrol_assignments(
                route_id, staff_id, patrol_date, start_time, end_time,
                status, assigned_by, notes
            ) VALUES (?, ?, ?, ?, ?, 'ASSIGNED', ?, ?)
        """, (
            route_id, staff_id, patrol_date, start_time, end_time,
            _clean(assigned_by) or "Administrator", _clean(notes),
        ))
        assignment_id = cursor.lastrowid
        map_operation(conn, 'patrol_assignments', assignment_id)
        conn.commit()
        return assignment_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _patrol_row_on(conn, assignment_id):
    return conn.execute(f"""
        SELECT {PATROL_ASSIGNMENT_SELECT} FROM patrol_assignments a
        JOIN patrol_routes r ON r.id=a.route_id
        JOIN security_staff s ON s.id=a.staff_id
        WHERE a.id=? AND {operations_condition('patrol_assignments', 'a')}
    """, (assignment_id,)).fetchone()


def _active_patrol_parents_on(conn, assignment):
    return bool(conn.execute("""SELECT 1 FROM security_staff s
        JOIN patrol_routes r ON r.id=? WHERE s.id=?
        AND UPPER(COALESCE(s.status,'ACTIVE'))='ACTIVE'
        AND UPPER(COALESCE(r.status,'ACTIVE'))='ACTIVE'
    """, (assignment[1], assignment[3])).fetchone())


def get_patrol_assignment_by_id(assignment_id):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            SELECT {PATROL_ASSIGNMENT_SELECT}
            FROM patrol_assignments a
            JOIN patrol_routes r ON r.id = a.route_id
            JOIN security_staff s ON s.id = a.staff_id
            WHERE {operations_condition('patrol_assignments', 'a')} AND a.id = ?
        """, (assignment_id,))
        return cursor.fetchone()
    finally:
        conn.close()


def get_patrol_assignments(
    staff_id=None,
    patrol_date=None,
    status="ALL",
    keyword="",
    limit=300,
):
    _ensure_tables()
    status = _clean(status or "ALL").upper()
    if status != "ALL":
        status = _choice(status, PATROL_STATUSES, "Patrol status")
    query = f"""
        SELECT {PATROL_ASSIGNMENT_SELECT}
        FROM patrol_assignments a
        JOIN patrol_routes r ON r.id = a.route_id
        JOIN security_staff s ON s.id = a.staff_id
        WHERE {operations_condition('patrol_assignments', 'a')} AND 1 = 1
    """
    parameters = []
    if staff_id is not None:
        query += " AND a.staff_id = ?"
        parameters.append(staff_id)
    if patrol_date:
        query += " AND a.patrol_date = ?"
        parameters.append(_date(patrol_date))
    if status != "ALL":
        query += " AND a.status = ?"
        parameters.append(status)
    if keyword:
        pattern = f"%{_clean(keyword)}%"
        query += " AND (r.route_name LIKE ? OR s.name LIKE ? OR a.notes LIKE ?)"
        parameters.extend((pattern, pattern, pattern))
    query += " ORDER BY a.patrol_date DESC, a.start_time DESC, a.id DESC"
    if limit is not None:
        query += " LIMIT ?"
        parameters.append(int(limit))
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(query, parameters)
        return cursor.fetchall()
    finally:
        conn.close()


def get_todays_staff_patrols(staff_id):
    return get_patrol_assignments(
        staff_id=staff_id,
        patrol_date=datetime.now().strftime("%Y-%m-%d"),
    )


def update_patrol_status(assignment_id, status):
    _ensure_tables()
    status = _choice(status, PATROL_STATUSES, "Patrol status")
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'patrol_assignments', assignment_id) is None:
            conn.rollback()
            return False
        cursor.execute("""
            UPDATE patrol_assignments
            SET status = ?, updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (status, assignment_id))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def start_patrol(assignment_id, staff_id):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'patrol_assignments', assignment_id) is None:
            conn.rollback()
            return "NOT_AUTHORIZED", None
        assignment = _patrol_row_on(conn, assignment_id)
        if not assignment or assignment[3] != staff_id:
            return "NOT_AUTHORIZED", None
        if not _active_patrol_parents_on(conn, assignment):
            return "NOT_AUTHORIZED", None
        if assignment[8] == "CANCELLED":
            return "CANCELLED", None
        if assignment[11]:
            return "ALREADY_STARTED", assignment[11]
        cursor.execute("""
            UPDATE patrol_assignments
            SET status = 'IN_PROGRESS',
                actual_start_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ? AND staff_id = ? AND actual_start_time IS NULL
        """, (assignment_id, staff_id))
        value = cursor.execute(
            f"""SELECT actual_start_time FROM patrol_assignments WHERE {operations_condition('patrol_assignments', 'patrol_assignments')} AND id = ?""",
            (assignment_id,),
        ).fetchone()[0]
        conn.commit()
        return "STARTED", value
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def log_patrol_checkpoint(
    assignment_id,
    checkpoint_id,
    staff_id,
    result="CLEAR",
    notes="",
    snapshot_path="",
):
    """Log one checkpoint only for the guard owning an active patrol."""
    result = _choice(result, CHECK_RESULTS, "Checkpoint result", "CLEAR")
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'patrol_assignments', assignment_id) is None:
            conn.rollback()
            return "NOT_AUTHORIZED", None
        assignment = _patrol_row_on(conn, assignment_id)
        if not assignment or assignment[3] != staff_id:
            return "NOT_AUTHORIZED", None
        if not _active_patrol_parents_on(conn, assignment):
            return "NOT_AUTHORIZED", None
        if assignment[8] != "IN_PROGRESS":
            return "PATROL_NOT_ACTIVE", None
        cursor.execute(
            f"""SELECT 1 FROM patrol_checkpoints WHERE {operations_condition('patrol_checkpoints', 'patrol_checkpoints')} AND id = ? AND route_id = ?""",
            (checkpoint_id, assignment[1]),
        )
        if not cursor.fetchone():
            return "INVALID_CHECKPOINT", None

        cursor.execute("""
            INSERT INTO patrol_checkpoint_logs(
                assignment_id, checkpoint_id, staff_id,
                result, notes, snapshot_path
            ) VALUES (?, ?, ?, ?, ?, ?)
        """, (
            assignment_id, checkpoint_id, staff_id, result,
            _clean(notes), _clean(snapshot_path),
        ))
        log_id = cursor.lastrowid
        map_operation(conn, "patrol_checkpoint_logs", log_id)
        conn.commit()
        return "LOGGED", log_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_patrol_checkpoint_logs(assignment_id):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            SELECT l.id, l.assignment_id, l.checkpoint_id,
                   c.checkpoint_name, c.sequence_number, l.staff_id,
                   l.result, l.notes, l.snapshot_path, l.checked_time
            FROM patrol_checkpoint_logs l
            JOIN patrol_checkpoints c ON c.id = l.checkpoint_id
            WHERE {operations_condition('patrol_checkpoint_logs', 'l')} AND l.assignment_id = ?
            ORDER BY c.sequence_number, l.id
        """, (assignment_id,))
        return cursor.fetchall()
    finally:
        conn.close()


def patrol_progress(assignment_id):
    _ensure_tables()
    conn = get_connection()
    try:
        return patrol_progress_on(conn, assignment_id)
    finally:
        conn.close()


def complete_patrol(assignment_id, staff_id):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'patrol_assignments', assignment_id) is None:
            conn.rollback()
            return "NOT_AUTHORIZED", None
        assignment = _patrol_row_on(conn, assignment_id)
        if not assignment or assignment[3] != staff_id:
            return "NOT_AUTHORIZED", None
        if not _active_patrol_parents_on(conn, assignment):
            return "NOT_AUTHORIZED", None
        if assignment[8] != "IN_PROGRESS":
            return "PATROL_NOT_ACTIVE", None
        progress = patrol_progress_on(conn, assignment_id)
        if progress["TOTAL"] and progress["CHECKED"] < progress["TOTAL"]:
            return "CHECKPOINTS_PENDING", progress
        cursor.execute("""
            UPDATE patrol_assignments
            SET status = 'COMPLETED',
                actual_end_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ? AND staff_id = ?
        """, (assignment_id, staff_id))
        value = cursor.execute(
            f"""SELECT actual_end_time FROM patrol_assignments WHERE {operations_condition('patrol_assignments', 'patrol_assignments')} AND id = ?""",
            (assignment_id,),
        ).fetchone()[0]
        conn.commit()
        return "COMPLETED", value
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_patrol_assignment(assignment_id):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'patrol_assignments', assignment_id) is None:
            conn.rollback()
            return False
        guard_operation_delete(conn, 'patrol_assignments', assignment_id)
        cursor.execute("DELETE FROM patrol_assignments WHERE id = ?", (assignment_id,))
        changed = cursor.rowcount
        cleanup_operation_maps(conn)
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# DASHBOARD COUNTS
# ==========================================================

def incident_patrol_counts():
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        incident_row = cursor.execute(f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN status IN ('OPEN', 'REVIEWING') THEN 1 ELSE 0 END),
                   SUM(CASE WHEN severity = 'CRITICAL' AND status != 'CLOSED' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN DATE(reported_time) = DATE('now', 'localtime') THEN 1 ELSE 0 END)
            FROM security_incidents WHERE {operations_condition('security_incidents', 'security_incidents')}
        """).fetchone()
        patrol_row = cursor.execute(f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN patrol_date = DATE('now', 'localtime') THEN 1 ELSE 0 END),
                   SUM(CASE WHEN status = 'IN_PROGRESS' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN status = 'MISSED' THEN 1 ELSE 0 END)
            FROM patrol_assignments WHERE {operations_condition('patrol_assignments', 'patrol_assignments')}
        """).fetchone()
        return {
            "INCIDENTS": int(incident_row[0] or 0),
            "ACTIVE_INCIDENTS": int(incident_row[1] or 0),
            "CRITICAL_INCIDENTS": int(incident_row[2] or 0),
            "TODAY_INCIDENTS": int(incident_row[3] or 0),
            "PATROLS": int(patrol_row[0] or 0),
            "TODAY_PATROLS": int(patrol_row[1] or 0),
            "IN_PROGRESS": int(patrol_row[2] or 0),
            "COMPLETED": int(patrol_row[3] or 0),
            "MISSED": int(patrol_row[4] or 0),
        }
    finally:
        conn.close()


if __name__ == "__main__":
    create_incident_patrol_tables()
    print("Emergency incident and guard patrol tables are ready.")
    print("Counts:", incident_patrol_counts())
