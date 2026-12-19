"""Database workflow for Manager-approved Society Staff registration.

Project destination:
    database/staff_registration_request_db.py

Public registration creates only a pending request. A Security or Service
Staff profile is created only after Manager approval, and face enrollment is
completed before the profile can be used by recognition workflows.
"""

import sqlite3

from database.create_database import get_connection
from database.society_session import begin_account_scope, get_current_society
from database.staff_registration_scope import (
    begin_registration_write,
    bind_existing_registration_request,
    map_new_registration_request,
    registration_request_condition,
)
from database.staff_scope import staff_condition
from database.visit_scope import legacy_available


SECURITY = "SECURITY"
SERVICE_STAFF = "SERVICE_STAFF"

PENDING = "PENDING"
APPROVED = "APPROVED"
REJECTED = "REJECTED"
CANCELLED = "CANCELLED"

FACE_NOT_STARTED = "NOT_STARTED"
FACE_IN_PROGRESS = "IN_PROGRESS"
FACE_COMPLETED = "COMPLETED"
FACE_FAILED = "FAILED"

VALID_GROUPS = {SECURITY, SERVICE_STAFF}
VALID_REQUEST_STATUSES = {PENDING, APPROVED, REJECTED, CANCELLED}
VALID_FACE_STATUSES = {
    FACE_NOT_STARTED,
    FACE_IN_PROGRESS,
    FACE_COMPLETED,
    FACE_FAILED,
}

REQUEST_COLUMNS = """
    id,
    full_name,
    phone,
    email,
    staff_group,
    staff_type,
    skills,
    address,
    photo_path,
    id_proof_path,
    request_status,
    manager_id,
    manager_name,
    review_notes,
    approved_profile_id,
    face_enrollment_status,
    face_folder,
    submitted_time,
    reviewed_time,
    face_enrolled_time
"""


# ==========================================================
# NORMALISATION / VALIDATION
# ==========================================================

def _clean(value):
    return str(value or "").strip()


def _upper(value):
    return _clean(value).upper()


def _required(value, field_name):
    value = _clean(value)
    if not value:
        raise ValueError(f"{field_name} is required.")
    return value


def _normalise_group(staff_group):
    value = _upper(staff_group).replace(" ", "_")

    aliases = {
        "SECURITY_STAFF": SECURITY,
        "SECURITY_GUARD": SECURITY,
        "GUARD": SECURITY,
        "SERVICE": SERVICE_STAFF,
        "SERVICE_WORKER": SERVICE_STAFF,
    }
    value = aliases.get(value, value)

    if value not in VALID_GROUPS:
        raise ValueError("Staff group must be SECURITY or SERVICE_STAFF.")

    return value


def _normalise_request_status(status):
    value = _upper(status) or PENDING
    if value not in VALID_REQUEST_STATUSES:
        raise ValueError("Invalid staff registration request status.")
    return value


def _normalise_face_status(status):
    value = _upper(status) or FACE_NOT_STARTED
    if value not in VALID_FACE_STATUSES:
        raise ValueError("Invalid face-enrollment status.")
    return value


def _request_to_dict(row):
    if row is None:
        return None

    keys = [
        "id",
        "full_name",
        "phone",
        "email",
        "staff_group",
        "staff_type",
        "skills",
        "address",
        "photo_path",
        "id_proof_path",
        "request_status",
        "manager_id",
        "manager_name",
        "review_notes",
        "approved_profile_id",
        "face_enrollment_status",
        "face_folder",
        "submitted_time",
        "reviewed_time",
        "face_enrolled_time",
    ]
    return dict(zip(keys, row))


# ==========================================================
# SUBMIT / LOOKUP
# ==========================================================

def submit_staff_registration_request(
    full_name,
    phone,
    staff_group,
    staff_type,
    skills="",
    email="",
    address="",
    photo_path="",
    id_proof_path="",
):
    """Create a pending request and return its ID.

    This function never creates a login account or an active staff profile.
    """

    full_name = _required(full_name, "Full name")
    phone = _required(phone, "Phone number")
    staff_group = _normalise_group(staff_group)
    staff_type = _required(staff_type, "Staff type").upper()

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_registration_write(conn)
        cursor.execute(f"""
            SELECT id
            FROM staff_registration_requests
            WHERE {registration_request_condition()}
              AND LOWER(TRIM(phone)) = LOWER(TRIM(?))
              AND UPPER(COALESCE(request_status, 'PENDING')) = 'PENDING'
            LIMIT 1
        """, (phone,))

        if cursor.fetchone():
            raise ValueError(
                "A pending registration request already exists for this phone."
            )

        cursor.execute("""
            INSERT INTO staff_registration_requests(
                full_name,
                phone,
                email,
                staff_group,
                staff_type,
                skills,
                address,
                photo_path,
                id_proof_path,
                request_status,
                face_enrollment_status,
                submitted_time
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?,
                'PENDING',
                'NOT_STARTED',
                datetime('now', 'localtime')
            )
        """, (
            full_name,
            phone,
            _clean(email) or None,
            staff_group,
            staff_type,
            _clean(skills) or None,
            _clean(address) or None,
            _clean(photo_path) or None,
            _clean(id_proof_path) or None,
        ))

        request_id = cursor.lastrowid
        map_new_registration_request(conn, society_id, request_id)
        conn.commit()
        return request_id

    except sqlite3.IntegrityError as error:
        conn.rollback()
        # Keep the historical duplicate-phone error only for the old global
        # index during migration. Other integrity failures (including ownership
        # map failures) must not be misreported as duplicate applicants.
        if "idx_staff_registration_pending_phone" in str(error):
            raise ValueError(
                "A pending registration request already exists for this phone."
            ) from error
        raise

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def get_staff_registration_request(request_id):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT {REQUEST_COLUMNS}
            FROM staff_registration_requests
            WHERE id = ? AND {registration_request_condition()}
        """, (request_id,))
        return _request_to_dict(cursor.fetchone())
    finally:
        conn.close()


def get_staff_registration_requests(
    request_status=None,
    staff_group=None,
    keyword="",
    limit=300,
):
    """Return registration requests newest first with optional filters."""

    clauses = [registration_request_condition()]
    params = []

    if request_status and _upper(request_status) != "ALL":
        clauses.append("UPPER(request_status) = ?")
        params.append(_normalise_request_status(request_status))

    if staff_group and _upper(staff_group) != "ALL":
        clauses.append("UPPER(staff_group) = ?")
        params.append(_normalise_group(staff_group))

    keyword = _clean(keyword)
    if keyword:
        pattern = f"%{keyword}%"
        clauses.append("""
            (
                full_name LIKE ?
                OR phone LIKE ?
                OR email LIKE ?
                OR staff_type LIKE ?
                OR skills LIKE ?
            )
        """)
        params.extend([pattern] * 5)

    where_sql = "WHERE " + " AND ".join(clauses)

    params.append(max(1, min(int(limit), 1000)))

    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT {REQUEST_COLUMNS}
            FROM staff_registration_requests
            {where_sql}
            ORDER BY id DESC
            LIMIT ?
        """, params)
        return [_request_to_dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


def get_pending_staff_registration_requests(limit=300):
    return get_staff_registration_requests(PENDING, limit=limit)


def get_requests_awaiting_face_enrollment(limit=300):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT {REQUEST_COLUMNS}
            FROM staff_registration_requests
            WHERE {registration_request_condition()}
              AND UPPER(request_status) = 'APPROVED'
              AND UPPER(COALESCE(face_enrollment_status, 'NOT_STARTED'))
                    != 'COMPLETED'
            ORDER BY id DESC
            LIMIT ?
        """, (max(1, min(int(limit), 1000)),))
        return [_request_to_dict(row) for row in cursor.fetchall()]
    finally:
        conn.close()


# ==========================================================
# MANAGER DECISION
# ==========================================================

def _create_approved_profile(cursor, request):
    """Create the correct inactive profile and return its new ID."""

    if request["staff_group"] == SECURITY:
        cursor.execute("""
            INSERT INTO security_staff(
                name,
                phone,
                shift,
                photo,
                status,
                face_status,
                registration_request_id,
                created_time
            )
            VALUES (
                ?, ?, ?, ?,
                'PENDING_FACE',
                'NOT_REGISTERED',
                ?,
                datetime('now', 'localtime')
            )
        """, (
            request["full_name"],
            request["phone"],
            "Not assigned",
            request["photo_path"],
            request["id"],
        ))
    else:
        cursor.execute("""
            INSERT INTO society_service_staff(
                name,
                phone,
                email,
                staff_type,
                skills,
                photo,
                status,
                face_status,
                registration_request_id,
                created_time
            )
            VALUES (
                ?, ?, ?, ?, ?, ?,
                'PENDING_FACE',
                'NOT_REGISTERED',
                ?,
                datetime('now', 'localtime')
            )
        """, (
            request["full_name"],
            request["phone"],
            request["email"],
            request["staff_type"],
            request["skills"],
            request["photo_path"],
            request["id"],
        ))

    return cursor.lastrowid


def approve_staff_registration_request(
    request_id,
    manager_id,
    manager_name,
    review_notes="",
):
    """Approve one pending request and create its pending-face profile.

    Returns a dictionary containing request_id, profile_id and staff_group.
    Calling this again for an already approved request is idempotent.
    """

    manager_name = _required(manager_name, "Manager name")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_registration_write(conn, request_id, manager_id)
        cursor.execute(f"""
            SELECT {REQUEST_COLUMNS}
            FROM staff_registration_requests
            WHERE id = ? AND {registration_request_condition()}
        """, (request_id,))
        request = _request_to_dict(cursor.fetchone())

        if request is None:
            raise ValueError("Staff registration request was not found in this society.")

        if request["request_status"] == APPROVED:
            conn.commit()
            return {
                "request_id": request["id"],
                "profile_id": request["approved_profile_id"],
                "staff_group": request["staff_group"],
                "already_approved": True,
            }

        if request["request_status"] != PENDING:
            raise ValueError(
                f"Only pending requests can be approved. Current status: "
                f"{request['request_status']}"
            )

        profile_id = _create_approved_profile(cursor, request)
        profile_table = (
            "security_staff" if request["staff_group"] == SECURITY
            else "society_service_staff"
        )
        # This profile was created in this same transaction. Insert its ownership
        # record directly; the general-purpose mapper intentionally refuses to
        # claim unmapped rows once multiple societies exist.
        cursor.execute(
            "INSERT INTO sentinel_society_records(table_name,record_key,society_id) VALUES(?,?,?)",
            (profile_table, str(profile_id), society_id),
        )

        cursor.execute(f"""
            UPDATE staff_registration_requests
            SET
                request_status = 'APPROVED',
                manager_id = ?,
                manager_name = ?,
                review_notes = ?,
                approved_profile_id = ?,
                face_enrollment_status = 'NOT_STARTED',
                reviewed_time = datetime('now', 'localtime')
            WHERE id = ?
              AND {registration_request_condition()}
              AND request_status = 'PENDING'
        """, (
            manager_id,
            manager_name,
            _clean(review_notes) or None,
            profile_id,
            request_id,
        ))

        if cursor.rowcount != 1:
            raise RuntimeError("The request changed before approval completed.")

        conn.commit()
        return {
            "request_id": request_id,
            "profile_id": profile_id,
            "staff_group": request["staff_group"],
            "already_approved": False,
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def reject_staff_registration_request(
    request_id,
    manager_id,
    manager_name,
    review_notes,
):
    """Reject a pending request. A reason is required."""

    manager_name = _required(manager_name, "Manager name")
    review_notes = _required(review_notes, "Rejection reason")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        begin_registration_write(conn, request_id, manager_id)
        cursor.execute(f"""
            UPDATE staff_registration_requests
            SET
                request_status = 'REJECTED',
                manager_id = ?,
                manager_name = ?,
                review_notes = ?,
                reviewed_time = datetime('now', 'localtime')
            WHERE id = ?
              AND {registration_request_condition()}
              AND request_status = 'PENDING'
        """, (manager_id, manager_name, review_notes, request_id))

        changed = cursor.rowcount
        conn.commit()
        return changed > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def cancel_staff_registration_request(request_id, phone):
    """Allow the applicant to cancel only their own pending request."""

    phone = _required(phone, "Phone number")
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            conn.rollback()
            return False
        visible = cursor.execute(f"""
            SELECT id FROM staff_registration_requests
            WHERE id = ? AND {registration_request_condition()}
              AND LOWER(TRIM(phone)) = LOWER(TRIM(?))
              AND UPPER(COALESCE(request_status, 'PENDING')) = 'PENDING'
        """, (request_id, phone)).fetchone()
        if visible is None:
            conn.rollback()
            return False
        bind_existing_registration_request(conn, society_id, request_id)
        cursor.execute(f"""
            UPDATE staff_registration_requests
            SET
                request_status = 'CANCELLED',
                reviewed_time = datetime('now', 'localtime')
            WHERE id = ? AND {registration_request_condition()}
              AND LOWER(TRIM(phone)) = LOWER(TRIM(?))
              AND request_status = 'PENDING'
        """, (request_id, phone))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# FACE ENROLLMENT
# ==========================================================

def mark_staff_face_enrollment_started(request_id):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_registration_write(conn, request_id)
        if not legacy_available(conn, society_id):
            raise PermissionError(
                "Face enrollment is paused until society-specific face storage is implemented."
            )
        cursor.execute(f"""
            UPDATE staff_registration_requests
            SET face_enrollment_status = 'IN_PROGRESS'
            WHERE id = ? AND {registration_request_condition()}
              AND request_status = 'APPROVED'
              AND approved_profile_id IS NOT NULL
              AND UPPER(COALESCE(face_enrollment_status, 'NOT_STARTED'))
                    IN ('NOT_STARTED', 'FAILED')
        """, (request_id,))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except (PermissionError, ValueError):
        conn.rollback()
        return False
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def mark_staff_face_enrollment_failed(request_id, error_message=""):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_registration_write(conn, request_id)
        if not legacy_available(conn, society_id):
            raise PermissionError(
                "Face enrollment is paused until society-specific face storage is implemented."
            )
        cursor.execute(f"""
            UPDATE staff_registration_requests
            SET
                face_enrollment_status = 'FAILED',
                review_notes = CASE
                    WHEN ? = '' THEN review_notes
                    WHEN review_notes IS NULL OR TRIM(review_notes) = '' THEN ?
                    ELSE review_notes || '\nFace enrollment: ' || ?
                END
            WHERE id = ? AND {registration_request_condition()}
              AND request_status = 'APPROVED'
        """, (
            _clean(error_message),
            _clean(error_message),
            _clean(error_message),
            request_id,
        ))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except (PermissionError, ValueError):
        conn.rollback()
        return False
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def complete_staff_face_enrollment(request_id, face_folder):
    """Link the captured dataset to the approved profile and face registry."""

    face_folder = _required(face_folder, "Face dataset folder")
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_registration_write(conn, request_id)
        if not legacy_available(conn, society_id):
            raise PermissionError(
                "Face enrollment is paused until society-specific face datasets, labels and models are implemented."
            )
        cursor.execute(f"""
            SELECT {REQUEST_COLUMNS}
            FROM staff_registration_requests
            WHERE id = ? AND {registration_request_condition()}
        """, (request_id,))
        request = _request_to_dict(cursor.fetchone())

        if request is None:
            raise ValueError("Staff registration request was not found.")
        if request["request_status"] != APPROVED:
            raise ValueError("The Manager must approve this request first.")
        if request["approved_profile_id"] is None:
            raise ValueError("The approved staff profile is missing.")

        profile_id = request["approved_profile_id"]

        if request["staff_group"] == SECURITY:
            profile_table = "security_staff"
            person_type = "Security Staff"
        else:
            profile_table = "society_service_staff"
            person_type = "Service Staff"

        if not cursor.execute(
            f"SELECT 1 FROM {profile_table} WHERE id=? AND {staff_condition(profile_table)}",
            (profile_id,),
        ).fetchone():
            raise PermissionError("Approved staff profile is unavailable in this society.")

        cursor.execute(f"""
            UPDATE {profile_table}
            SET
                face_folder = ?,
                face_status = 'REGISTERED',
                status = 'ACTIVE'
            WHERE id = ? AND {staff_condition(profile_table)}
        """, (face_folder, profile_id))

        if cursor.rowcount != 1:
            raise ValueError("The approved staff profile was not found.")

        cursor.execute("""
            SELECT id
            FROM face_registry
            WHERE person_type = ?
              AND person_id = ?
        """, (person_type, profile_id))
        registry = cursor.fetchone()

        if registry:
            owner = cursor.execute(
                "SELECT society_id FROM sentinel_society_records WHERE table_name='face_registry' AND record_key=?",
                (str(registry[0]),),
            ).fetchone()
            if owner and int(owner[0]) != society_id:
                raise PermissionError("Face registry entry belongs to another society.")
            if not owner:
                if not legacy_available(conn, society_id):
                    raise PermissionError("Face registry ownership is not verified.")
                cursor.execute(
                    "INSERT INTO sentinel_society_records(table_name,record_key,society_id) VALUES('face_registry',?,?)",
                    (str(registry[0]), society_id),
                )
            cursor.execute("""
                UPDATE face_registry
                SET person_name = ?, dataset_path = ?
                WHERE id = ?
            """, (request["full_name"], face_folder, registry[0]))
        else:
            cursor.execute("""
                INSERT INTO face_registry(
                    person_name, person_type, person_id, dataset_path
                ) VALUES (?, ?, ?, ?)
            """, (request["full_name"], person_type, profile_id, face_folder))
            registry_id = cursor.lastrowid
            cursor.execute(
                "INSERT INTO sentinel_society_records(table_name,record_key,society_id) VALUES('face_registry',?,?)",
                (str(registry_id), society_id),
            )

        cursor.execute(f"""
            UPDATE staff_registration_requests
            SET
                face_enrollment_status = 'COMPLETED',
                face_folder = ?,
                face_enrolled_time = datetime('now', 'localtime')
            WHERE id = ? AND {registration_request_condition()}
        """, (face_folder, request_id))

        conn.commit()
        return {
            "request_id": request_id,
            "profile_id": profile_id,
            "staff_group": request["staff_group"],
            "person_type": person_type,
            "face_folder": face_folder,
        }

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# COUNTS / COMPATIBILITY ALIASES
# ==========================================================

def staff_registration_request_counts():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute(f"""
            SELECT
                COUNT(*),
                SUM(CASE WHEN request_status = 'PENDING' THEN 1 ELSE 0 END),
                SUM(CASE WHEN request_status = 'APPROVED' THEN 1 ELSE 0 END),
                SUM(CASE WHEN request_status = 'REJECTED' THEN 1 ELSE 0 END),
                SUM(CASE WHEN request_status = 'CANCELLED' THEN 1 ELSE 0 END),
                SUM(CASE
                    WHEN request_status = 'APPROVED'
                     AND COALESCE(face_enrollment_status, 'NOT_STARTED')
                            != 'COMPLETED'
                    THEN 1 ELSE 0
                END),
                SUM(CASE
                    WHEN face_enrollment_status = 'COMPLETED'
                    THEN 1 ELSE 0
                END)
            FROM staff_registration_requests
            WHERE {registration_request_condition()}
        """)
        row = cursor.fetchone() or (0, 0, 0, 0, 0, 0, 0)
        return {
            "ALL": int(row[0] or 0),
            "PENDING": int(row[1] or 0),
            "APPROVED": int(row[2] or 0),
            "REJECTED": int(row[3] or 0),
            "CANCELLED": int(row[4] or 0),
            "AWAITING_FACE": int(row[5] or 0),
            "FACE_COMPLETED": int(row[6] or 0),
        }
    finally:
        conn.close()


# Clear aliases for UI modules and older naming styles.
create_staff_registration_request = submit_staff_registration_request
get_all_staff_registration_requests = get_staff_registration_requests
get_registration_request_by_id = get_staff_registration_request
approve_registration_request = approve_staff_registration_request
reject_registration_request = reject_staff_registration_request
registration_request_counts = staff_registration_request_counts
