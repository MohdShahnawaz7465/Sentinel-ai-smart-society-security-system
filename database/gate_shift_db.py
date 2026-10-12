"""Gate, guard-shift assignment, and duty-attendance database API.

Project destination:
    database/gate_shift_db.py
"""

from datetime import datetime

from database.create_database import get_connection
from database.security_operations_scope import (
    operations_condition, begin_operations, require_operations_parent,
    map_operation, guard_operation_delete, cleanup_operation_maps,
    shift_conflict_on, patrol_progress_on,
)



GATE_STATUSES = ("ACTIVE", "INACTIVE")
SHIFT_STATUSES = ("ASSIGNED", "ON_DUTY", "COMPLETED", "CANCELLED", "ABSENT")


def _clean(value):
    return "" if value is None else str(value).strip()


def _status(value, allowed, default):
    normalized = _clean(value or default).upper()
    if normalized not in allowed:
        raise ValueError(f"Status must be one of: {', '.join(allowed)}")
    return normalized


def _date(value):
    value = _clean(value)
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as error:
        raise ValueError("Duty date must use YYYY-MM-DD format.") from error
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

def create_gate_shift_tables():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("PRAGMA foreign_keys = ON")

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS security_gates(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                gate_name TEXT NOT NULL UNIQUE,
                location TEXT,
                description TEXT,
                status TEXT DEFAULT 'ACTIVE',
                created_time TEXT DEFAULT (datetime('now', 'localtime'))
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS security_staff_shifts(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                staff_id INTEGER NOT NULL,
                gate_id INTEGER NOT NULL,
                shift_name TEXT NOT NULL,
                duty_date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                status TEXT DEFAULT 'ASSIGNED',
                assigned_by TEXT,
                notes TEXT,
                check_in_time TEXT,
                check_out_time TEXT,
                created_time TEXT DEFAULT (datetime('now', 'localtime')),
                updated_time TEXT,
                FOREIGN KEY (staff_id)
                    REFERENCES security_staff(id)
                    ON DELETE CASCADE,
                FOREIGN KEY (gate_id)
                    REFERENCES security_gates(id)
                    ON DELETE RESTRICT,
                UNIQUE(staff_id, duty_date, shift_name)
            )
        """)

        cursor.execute("PRAGMA table_info(security_gates)")
        gate_columns = {row[1] for row in cursor.fetchall()}
        for name, definition in {
            "location": "TEXT",
            "description": "TEXT",
            "status": "TEXT DEFAULT 'ACTIVE'",
            "created_time": "TEXT",
        }.items():
            if name not in gate_columns:
                cursor.execute(
                    f"ALTER TABLE security_gates ADD COLUMN {name} {definition}"
                )

        cursor.execute("PRAGMA table_info(security_staff_shifts)")
        shift_columns = {row[1] for row in cursor.fetchall()}
        for name, definition in {
            "shift_name": "TEXT",
            "duty_date": "TEXT",
            "start_time": "TEXT",
            "end_time": "TEXT",
            "status": "TEXT DEFAULT 'ASSIGNED'",
            "assigned_by": "TEXT",
            "notes": "TEXT",
            "check_in_time": "TEXT",
            "check_out_time": "TEXT",
            "created_time": "TEXT",
            "updated_time": "TEXT",
        }.items():
            if name not in shift_columns:
                cursor.execute(
                    f"ALTER TABLE security_staff_shifts ADD COLUMN {name} {definition}"
                )

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_security_gates_status
            ON security_gates(status)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_staff_shifts_staff
            ON security_staff_shifts(staff_id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_staff_shifts_gate
            ON security_staff_shifts(gate_id)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_staff_shifts_date
            ON security_staff_shifts(duty_date)
        """)
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_staff_shifts_status
            ON security_staff_shifts(status)
        """)

        cursor.execute("""
            INSERT OR IGNORE INTO security_gates(
                gate_name, location, description, status
            )
            VALUES (
                'Main Gate',
                'Society Main Entrance',
                'Primary visitor and resident access gate',
                'ACTIVE'
            )
        """)

        conn.commit()
        return True

    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _ensure_tables():
    create_gate_shift_tables()


# ==========================================================
# GATE MANAGEMENT
# ==========================================================

def add_security_gate(
    gate_name,
    location="",
    description="",
    status="ACTIVE",
):
    _ensure_tables()
    gate_name = _clean(gate_name)
    location = _clean(location)
    description = _clean(description)
    status = _status(status, GATE_STATUSES, "ACTIVE")

    if not gate_name:
        raise ValueError("Gate name is required.")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'security_gates') is None:
            raise PermissionError("Select an active society before this operation.")
        cursor.execute("""
            INSERT INTO security_gates(
                gate_name, location, description, status
            ) VALUES (?, ?, ?, ?)
        """, (gate_name, location, description, status))
        gate_id = cursor.lastrowid
        map_operation(conn, 'security_gates', gate_id)
        conn.commit()
        return gate_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_security_gate_by_id(gate_id):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            SELECT id, gate_name, location, description, status, created_time
            FROM security_gates
            WHERE {operations_condition('security_gates', 'security_gates')} AND id = ?
        """, (gate_id,))
        return cursor.fetchone()
    finally:
        conn.close()


def get_security_gates(status="ALL", keyword=""):
    _ensure_tables()
    status = _clean(status or "ALL").upper()
    keyword = _clean(keyword)

    if status not in ("ALL",) + GATE_STATUSES:
        raise ValueError("Gate filter must be ALL, ACTIVE, or INACTIVE.")

    query = f"""
        SELECT id, gate_name, location, description, status, created_time
        FROM security_gates
        WHERE {operations_condition('security_gates', 'security_gates')} AND 1 = 1
    """
    parameters = []
    if status != "ALL":
        query += " AND UPPER(status) = ?"
        parameters.append(status)
    if keyword:
        query += " AND (gate_name LIKE ? OR location LIKE ? OR description LIKE ?)"
        pattern = f"%{keyword}%"
        parameters.extend((pattern, pattern, pattern))
    query += " ORDER BY gate_name"

    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(query, parameters)
        return cursor.fetchall()
    finally:
        conn.close()


def get_active_security_gates():
    return get_security_gates(status="ACTIVE")


def update_security_gate(
    gate_id,
    gate_name,
    location="",
    description="",
    status="ACTIVE",
):
    _ensure_tables()
    gate_name = _clean(gate_name)
    if not gate_name:
        raise ValueError("Gate name is required.")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'security_gates', gate_id) is None:
            conn.rollback()
            return False
        cursor.execute("""
            UPDATE security_gates
            SET gate_name = ?, location = ?, description = ?, status = ?
            WHERE id = ?
        """, (
            gate_name,
            _clean(location),
            _clean(description),
            _status(status, GATE_STATUSES, "ACTIVE"),
            gate_id,
        ))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_security_gate_status(gate_id, status):
    gate = get_security_gate_by_id(gate_id)
    if not gate:
        return False
    return update_security_gate(
        gate_id, gate[1], gate[2], gate[3], status
    )


def delete_security_gate(gate_id):
    """Delete an unused gate; assignments protect referenced gates."""
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'security_gates', gate_id) is None:
            conn.rollback()
            return False
        guard_operation_delete(conn, 'security_gates', gate_id)
        cursor.execute("DELETE FROM security_gates WHERE id = ?", (gate_id,))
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
# SHIFT ASSIGNMENTS
# ==========================================================

SHIFT_SELECT = """
    sh.id,
    sh.staff_id,
    st.name,
    sh.gate_id,
    g.gate_name,
    sh.shift_name,
    sh.duty_date,
    sh.start_time,
    sh.end_time,
    sh.status,
    sh.assigned_by,
    sh.notes,
    sh.check_in_time,
    sh.check_out_time,
    sh.created_time,
    sh.updated_time
"""


def assignment_conflict(staff_id, duty_date, shift_name, exclude_id=None):
    _ensure_tables()
    duty_date = _date(duty_date)
    shift_name = _clean(shift_name)

    conn = get_connection()
    cursor = conn.cursor()
    try:
        query = f"""
            SELECT 1
            FROM security_staff_shifts
            WHERE {operations_condition('security_staff_shifts', 'security_staff_shifts')} AND staff_id = ?
              AND duty_date = ?
              AND LOWER(TRIM(shift_name)) = LOWER(TRIM(?))
              AND status != 'CANCELLED'
        """
        parameters = [staff_id, duty_date, shift_name]
        if exclude_id is not None:
            query += " AND id != ?"
            parameters.append(exclude_id)
        query += " LIMIT 1"
        cursor.execute(query, parameters)
        return cursor.fetchone() is not None
    finally:
        conn.close()


def assign_security_staff_shift(
    staff_id,
    gate_id,
    shift_name,
    duty_date,
    start_time,
    end_time,
    assigned_by="Administrator",
    notes="",
):
    _ensure_tables()
    shift_name = _clean(shift_name)
    duty_date = _date(duty_date)
    start_time = _time(start_time, "Start time")
    end_time = _time(end_time, "End time")

    if not shift_name:
        raise ValueError("Shift name is required.")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'security_staff_shifts') is None:
            raise PermissionError("Select an active society before this operation.")
        require_operations_parent(conn, 'security_staff', staff_id)
        require_operations_parent(conn, 'security_gates', gate_id)
        cursor.execute(
            f"""SELECT status FROM security_staff WHERE {operations_condition('security_staff', 'security_staff')} AND id = ?""",
            (staff_id,),
        )
        staff = cursor.fetchone()
        if not staff:
            raise ValueError("Security staff record was not found.")
        if str(staff[0] or "ACTIVE").upper() != "ACTIVE":
            raise ValueError("Only active security staff can receive a shift.")

        cursor.execute(
            f"""SELECT status FROM security_gates WHERE {operations_condition('security_gates', 'security_gates')} AND id = ?""",
            (gate_id,),
        )
        gate = cursor.fetchone()
        if not gate:
            raise ValueError("Security gate was not found.")
        if str(gate[0] or "ACTIVE").upper() != "ACTIVE":
            raise ValueError("Only active gates can receive a shift assignment.")

        if shift_conflict_on(conn, staff_id, duty_date, shift_name):
            raise ValueError("This guard already has the selected shift on this date.")

        cursor.execute("""
            INSERT INTO security_staff_shifts(
                staff_id, gate_id, shift_name, duty_date,
                start_time, end_time, status, assigned_by, notes
            )
            VALUES (?, ?, ?, ?, ?, ?, 'ASSIGNED', ?, ?)
        """, (
            staff_id, gate_id, shift_name, duty_date,
            start_time, end_time, _clean(assigned_by), _clean(notes),
        ))
        assignment_id = cursor.lastrowid
        map_operation(conn, 'security_staff_shifts', assignment_id)
        conn.commit()
        return assignment_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _shift_row_on(conn, assignment_id):
    return conn.execute(f"""
        SELECT {SHIFT_SELECT} FROM security_staff_shifts sh
        JOIN security_staff st ON st.id=sh.staff_id
        JOIN security_gates g ON g.id=sh.gate_id
        WHERE sh.id=? AND {operations_condition('security_staff_shifts', 'sh')}
    """, (assignment_id,)).fetchone()


def _active_shift_parents_on(conn, assignment):
    return bool(conn.execute(f"""SELECT 1 FROM security_staff s
        JOIN security_gates g ON g.id=?
        WHERE s.id=? AND UPPER(COALESCE(s.status,'ACTIVE'))='ACTIVE'
          AND UPPER(COALESCE(g.status,'ACTIVE'))='ACTIVE'
    """, (assignment[3], assignment[1])).fetchone())


def get_shift_assignment_by_id(assignment_id):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(f"""
            SELECT {SHIFT_SELECT}
            FROM security_staff_shifts sh
            JOIN security_staff st ON st.id = sh.staff_id
            JOIN security_gates g ON g.id = sh.gate_id
            WHERE {operations_condition('security_staff_shifts', 'sh')} AND sh.id = ?
        """, (assignment_id,))
        return cursor.fetchone()
    finally:
        conn.close()


def get_security_staff_shifts(
    staff_id=None,
    gate_id=None,
    duty_date=None,
    status="ALL",
    keyword="",
    limit=300,
):
    _ensure_tables()
    status = _clean(status or "ALL").upper()
    if status not in ("ALL",) + SHIFT_STATUSES:
        raise ValueError("Invalid shift-status filter.")

    query = f"""
        SELECT {SHIFT_SELECT}
        FROM security_staff_shifts sh
        JOIN security_staff st ON st.id = sh.staff_id
        JOIN security_gates g ON g.id = sh.gate_id
        WHERE {operations_condition('security_staff_shifts', 'sh')} AND 1 = 1
    """
    parameters = []
    if staff_id is not None:
        query += " AND sh.staff_id = ?"
        parameters.append(staff_id)
    if gate_id is not None:
        query += " AND sh.gate_id = ?"
        parameters.append(gate_id)
    if duty_date:
        query += " AND sh.duty_date = ?"
        parameters.append(_date(duty_date))
    if status != "ALL":
        query += " AND sh.status = ?"
        parameters.append(status)
    if keyword:
        pattern = f"%{_clean(keyword)}%"
        query += """
            AND (
                st.name LIKE ? OR g.gate_name LIKE ?
                OR sh.shift_name LIKE ? OR sh.notes LIKE ?
            )
        """
        parameters.extend((pattern,) * 4)
    query += " ORDER BY sh.duty_date DESC, sh.start_time DESC, sh.id DESC"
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


def get_todays_security_staff_shifts(staff_id=None):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        query = f"""
            SELECT {SHIFT_SELECT}
            FROM security_staff_shifts sh
            JOIN security_staff st ON st.id = sh.staff_id
            JOIN security_gates g ON g.id = sh.gate_id
            WHERE {operations_condition('security_staff_shifts', 'sh')} AND sh.duty_date = DATE('now', 'localtime')
        """
        parameters = []
        if staff_id is not None:
            query += " AND sh.staff_id = ?"
            parameters.append(staff_id)
        query += " ORDER BY sh.start_time, sh.id"
        cursor.execute(query, parameters)
        return cursor.fetchall()
    finally:
        conn.close()


def get_security_staff_gate_access(staff_id):
    """Return whether a guard may perform physical gate operations now.

    Return contract:
        ("ALLOWED", assignment)
        ("NO_SHIFT", None)
        ("CHECK_IN_REQUIRED", assignment)
        ("SHIFT_COMPLETED", assignment)
        ("SHIFT_CANCELLED", assignment)
        ("MARKED_ABSENT", assignment)

    The database is checked on every call so a disabled UI button cannot be
    bypassed by calling a portal operation directly.
    """
    assignments = get_todays_security_staff_shifts(staff_id=staff_id)

    if not assignments:
        return "NO_SHIFT", None

    priority = {
        "ON_DUTY": 0,
        "ASSIGNED": 1,
        "COMPLETED": 2,
        "ABSENT": 3,
        "CANCELLED": 4,
    }
    assignments.sort(key=lambda row: priority.get(str(row[9]).upper(), 9))
    assignment = assignments[0]
    status = str(assignment[9] or "ASSIGNED").upper()
    check_in_time = assignment[12]
    check_out_time = assignment[13]

    if status == "ON_DUTY" and check_in_time and not check_out_time:
        conn = get_connection()
        try:
            live = _shift_row_on(conn, assignment[0])
            if not live or not _active_shift_parents_on(conn, live):
                return "NO_SHIFT", None
            if live[9] != "ON_DUTY" or not live[12] or live[13]:
                return "CHECK_IN_REQUIRED", live
            return "ALLOWED", live
        finally:
            conn.close()
    if status == "ASSIGNED" and not check_in_time:
        return "CHECK_IN_REQUIRED", assignment
    if status == "COMPLETED" or check_out_time:
        return "SHIFT_COMPLETED", assignment
    if status == "CANCELLED":
        return "SHIFT_CANCELLED", assignment
    if status == "ABSENT":
        return "MARKED_ABSENT", assignment

    return "CHECK_IN_REQUIRED", assignment


def security_staff_can_operate_gate(staff_id):
    """Boolean compatibility helper for gate-operation authorization."""
    access_status, _assignment = get_security_staff_gate_access(staff_id)
    return access_status == "ALLOWED"


def update_shift_assignment(
    assignment_id,
    gate_id,
    shift_name,
    duty_date,
    start_time,
    end_time,
    status="ASSIGNED",
    assigned_by="Administrator",
    notes="",
):
    current = get_shift_assignment_by_id(assignment_id)
    if not current:
        return False

    shift_name = _clean(shift_name)
    duty_date = _date(duty_date)
    start_time = _time(start_time, "Start time")
    end_time = _time(end_time, "End time")
    status = _status(status, SHIFT_STATUSES, "ASSIGNED")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'security_staff_shifts', assignment_id) is None:
            conn.rollback()
            return False
        require_operations_parent(conn, 'security_gates', gate_id)
        current = _shift_row_on(conn, assignment_id)
        if shift_conflict_on(conn, current[1], duty_date, shift_name, assignment_id):
            raise ValueError("This guard already has the selected shift on this date.")
        cursor.execute("""
            UPDATE security_staff_shifts
            SET gate_id = ?, shift_name = ?, duty_date = ?,
                start_time = ?, end_time = ?, status = ?,
                assigned_by = ?, notes = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (
            gate_id, shift_name, duty_date, start_time, end_time,
            status, _clean(assigned_by), _clean(notes), assignment_id,
        ))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# DUTY ATTENDANCE
# ==========================================================

def check_in_security_staff(assignment_id):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'security_staff_shifts', assignment_id) is None:
            conn.rollback()
            return "NOT_FOUND", None
        assignment = _shift_row_on(conn, assignment_id)
        if not assignment:
            return "NOT_FOUND", None
        if not _active_shift_parents_on(conn, assignment):
            return "NOT_FOUND", None
        if assignment[9] == "CANCELLED":
            return "CANCELLED", None
        if assignment[12]:
            return "ALREADY_CHECKED_IN", assignment[12]
        cursor.execute("""
            UPDATE security_staff_shifts
            SET check_in_time = datetime('now', 'localtime'),
                status = 'ON_DUTY',
                updated_time = datetime('now', 'localtime')
            WHERE id = ? AND check_in_time IS NULL
        """, (assignment_id,))
        value = cursor.execute(
            f"""SELECT check_in_time FROM security_staff_shifts WHERE {operations_condition('security_staff_shifts', 'security_staff_shifts')} AND id = ?""",
            (assignment_id,),
        ).fetchone()[0]
        conn.commit()
        return "CHECKED_IN", value
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def check_out_security_staff(assignment_id):
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'security_staff_shifts', assignment_id) is None:
            conn.rollback()
            return "NOT_FOUND", None
        assignment = _shift_row_on(conn, assignment_id)
        if not assignment:
            return "NOT_FOUND", None
        if not assignment[12]:
            return "NOT_CHECKED_IN", None
        if assignment[13]:
            return "ALREADY_CHECKED_OUT", assignment[13]
        cursor.execute("""
            UPDATE security_staff_shifts
            SET check_out_time = datetime('now', 'localtime'),
                status = 'COMPLETED',
                updated_time = datetime('now', 'localtime')
            WHERE id = ? AND check_out_time IS NULL
        """, (assignment_id,))
        value = cursor.execute(
            f"""SELECT check_out_time FROM security_staff_shifts WHERE {operations_condition('security_staff_shifts', 'security_staff_shifts')} AND id = ?""",
            (assignment_id,),
        ).fetchone()[0]
        conn.commit()
        return "CHECKED_OUT", value
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_shift_status(assignment_id, status):
    status = _status(status, SHIFT_STATUSES, "ASSIGNED")
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'security_staff_shifts', assignment_id) is None:
            conn.rollback()
            return False
        cursor.execute("""
            UPDATE security_staff_shifts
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


def delete_shift_assignment(assignment_id):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        if begin_operations(conn, 'security_staff_shifts', assignment_id) is None:
            conn.rollback()
            return False
        guard_operation_delete(conn, 'security_staff_shifts', assignment_id)
        cursor.execute(
            "DELETE FROM security_staff_shifts WHERE id = ?",
            (assignment_id,),
        )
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
# COUNTS
# ==========================================================

def gate_shift_counts():
    _ensure_tables()
    conn = get_connection()
    cursor = conn.cursor()
    try:
        gates = cursor.execute(f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN status = 'ACTIVE' THEN 1 ELSE 0 END)
            FROM security_gates WHERE {operations_condition('security_gates', 'security_gates')}
        """).fetchone()
        shifts = cursor.execute(f"""
            SELECT COUNT(*),
                   SUM(CASE WHEN duty_date = DATE('now', 'localtime') THEN 1 ELSE 0 END),
                   SUM(CASE WHEN status = 'ON_DUTY' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN status = 'COMPLETED' THEN 1 ELSE 0 END),
                   SUM(CASE WHEN status = 'ABSENT' THEN 1 ELSE 0 END)
            FROM security_staff_shifts WHERE {operations_condition('security_staff_shifts', 'security_staff_shifts')}
        """).fetchone()
        return {
            "GATES": int(gates[0] or 0),
            "ACTIVE_GATES": int(gates[1] or 0),
            "SHIFTS": int(shifts[0] or 0),
            "TODAY": int(shifts[1] or 0),
            "ON_DUTY": int(shifts[2] or 0),
            "COMPLETED": int(shifts[3] or 0),
            "ABSENT": int(shifts[4] or 0),
        }
    finally:
        conn.close()


if __name__ == "__main__":
    create_gate_shift_tables()
    print("Gate and Security Staff shift tables are ready.")
    print("Counts:", gate_shift_counts())
