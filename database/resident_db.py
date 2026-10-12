import sqlite3

from database.create_database import get_connection
from database.resident_scope import begin_account_scope, owned_condition, scope_parameters, owns_record, map_record, guard_household, remove_deleted_maps


# ==========================================================
# NORMALIZE RESIDENT VALUES
# ==========================================================

def _clean_text(value):
    if value is None:
        return ""

    return str(value).strip()


def _normalize_resident_values(
    name,
    block,
    flat_number,
    phone,
    email,
    vehicle_number,
    emergency_contact,
    family_members,
    photo,
    face_folder,
    status
):
    name = _clean_text(name)
    block = _clean_text(block)
    flat_number = _clean_text(flat_number)
    phone = _clean_text(phone)
    email = _clean_text(email)
    vehicle_number = _clean_text(vehicle_number)
    emergency_contact = _clean_text(
        emergency_contact
    )
    photo = _clean_text(photo)
    face_folder = _clean_text(face_folder)
    status = _clean_text(status) or "Pending"

    if not name:
        raise ValueError("Resident name is required.")

    if not flat_number:
        raise ValueError("Flat number is required.")

    try:
        family_members = int(family_members or 0)
    except (TypeError, ValueError):
        raise ValueError(
            "Family-member count must be a number."
        )

    if family_members < 0:
        raise ValueError(
            "Family-member count cannot be negative."
        )

    return (
        name,
        block,
        flat_number,
        phone,
        email,
        vehicle_number,
        emergency_contact,
        family_members,
        photo,
        face_folder,
        status
    )


# ==========================================================
# DUPLICATE RESIDENT CHECK
# ==========================================================

def _find_duplicate_resident(
    cursor,
    flat_number,
    phone,
    email,
    exclude_resident_id=None
):
    conditions = [
        "LOWER(TRIM(flat_number)) = LOWER(TRIM(?))"
    ]
    parameters = [flat_number]

    if phone:
        conditions.append("TRIM(phone) = TRIM(?)")
        parameters.append(phone)

    if email:
        conditions.append(
            "LOWER(TRIM(email)) = LOWER(TRIM(?))"
        )
        parameters.append(email)

    sql = f"""
        SELECT
            id,
            name,
            flat_number,
            phone,
            email
        FROM residents
        WHERE ({' OR '.join(conditions)})
    """

    if exclude_resident_id is not None:
        sql += " AND id != ?"
        parameters.append(exclude_resident_id)

    from database.society_session import get_current_society
    sql += " AND " + owned_condition('residents')
    parameters.append(get_current_society())
    sql += " ORDER BY id LIMIT 1"

    cursor.execute(sql, tuple(parameters))

    return cursor.fetchone()


def _raise_duplicate_error(
    duplicate,
    flat_number,
    phone,
    email
):
    if duplicate is None:
        return

    if (
        duplicate[2]
        and duplicate[2].strip().lower()
        == flat_number.strip().lower()
    ):
        field_name = "flat number"
    elif phone and duplicate[3] == phone:
        field_name = "phone number"
    else:
        field_name = "email address"

    raise ValueError(
        f"Resident {field_name} is already registered."
    )


# ==========================================================
# ADD RESIDENT
# ==========================================================

def add_resident(
    name,
    block,
    flat_number,
    phone,
    email,
    vehicle_number,
    emergency_contact,
    family_members,
    photo,
    face_folder,
    status="Pending"
):
    values = _normalize_resident_values(
        name,
        block,
        flat_number,
        phone,
        email,
        vehicle_number,
        emergency_contact,
        family_members,
        photo,
        face_folder,
        status
    )

    (
        name,
        block,
        flat_number,
        phone,
        email,
        vehicle_number,
        emergency_contact,
        family_members,
        photo,
        face_folder,
        status
    ) = values

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            raise ValueError("Select and unlock an active society before registration.")
        duplicate = _find_duplicate_resident(
            cursor,
            flat_number,
            phone,
            email
        )

        _raise_duplicate_error(
            duplicate,
            flat_number,
            phone,
            email
        )

        cursor.execute(
            """
            INSERT INTO residents
            (
                name,
                block,
                flat_number,
                phone,
                email,
                vehicle_number,
                emergency_contact,
                family_members,
                photo,
                face_folder,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            values
        )

        resident_id = cursor.lastrowid
        map_record(conn,society_id,"residents",resident_id)

        conn.commit()

        return resident_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# GET ALL RESIDENTS
# ==========================================================

def get_all_residents():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return []
        condition=owned_condition('residents')
        cursor.execute(
            f"""
            SELECT *
            FROM residents
            WHERE {condition}
            ORDER BY name
            """, (society_id,)
        )

        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# GET RESIDENT BY ID
# ==========================================================

def get_resident_by_id(resident_id):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if not owns_record(conn,society_id,'residents',resident_id):
            return None
        cursor.execute(
            """
            SELECT *
            FROM residents
            WHERE id = ?
            """,
            (resident_id,)
        )

        return cursor.fetchone()

    finally:
        conn.close()


# ==========================================================
# SEARCH RESIDENT
# ==========================================================

def search_resident(keyword):
    search_value = f"%{_clean_text(keyword)}%"

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return []
        condition=owned_condition('residents')
        cursor.execute(
            f"""
            SELECT *
            FROM residents
            WHERE (
                name LIKE ?
                OR flat_number LIKE ?
                OR phone LIKE ?
                OR email LIKE ?
                OR vehicle_number LIKE ?
            ) AND {condition}
            ORDER BY name
            """,
            (
                search_value,
                search_value,
                search_value,
                search_value,
                search_value,
                society_id
            )
        )

        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# UPDATE RESIDENT
# ==========================================================

def update_resident(
    resident_id,
    name,
    block,
    flat_number,
    phone,
    email,
    vehicle_number,
    emergency_contact,
    family_members,
    photo,
    face_folder,
    status
):
    values = _normalize_resident_values(
        name,
        block,
        flat_number,
        phone,
        email,
        vehicle_number,
        emergency_contact,
        family_members,
        photo,
        face_folder,
        status
    )

    (
        name,
        block,
        flat_number,
        phone,
        email,
        vehicle_number,
        emergency_contact,
        family_members,
        photo,
        face_folder,
        status
    ) = values

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if not owns_record(conn,society_id,'residents',resident_id):
            return 0
        guard_household(conn,society_id,resident_id)
        cursor.execute(
            "SELECT id FROM residents WHERE id = ?",
            (resident_id,)
        )

        if cursor.fetchone() is None:
            return 0

        duplicate = _find_duplicate_resident(
            cursor,
            flat_number,
            phone,
            email,
            exclude_resident_id=resident_id
        )

        _raise_duplicate_error(
            duplicate,
            flat_number,
            phone,
            email
        )

        # The database count is authoritative once family records exist.
        cursor.execute(
            """
            SELECT COUNT(*)
            FROM family_members
            WHERE resident_id = ?
              AND LOWER(status) = 'active'
            """,
            (resident_id,)
        )

        stored_family_count = cursor.fetchone()[0]

        cursor.execute(
            """
            UPDATE residents
            SET
                name = ?,
                block = ?,
                flat_number = ?,
                phone = ?,
                email = ?,
                vehicle_number = ?,
                emergency_contact = ?,
                family_members = ?,
                photo = ?,
                face_folder = ?,
                status = ?
            WHERE id = ?
            """,
            (
                name,
                block,
                flat_number,
                phone,
                email,
                vehicle_number,
                emergency_contact,
                stored_family_count,
                photo,
                face_folder,
                status,
                resident_id
            )
        )

        updated = cursor.rowcount

        if updated:
            cursor.execute(
                """
                UPDATE face_registry
                SET person_name = ?,
                    dataset_path = ?
                WHERE person_id = ?
                  AND LOWER(
                        REPLACE(person_type, ' ', '')
                      ) = 'resident'
                """,
                (
                    name,
                    face_folder,
                    resident_id
                )
            )

        conn.commit()

        return updated

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# DELETE RESIDENT
# ==========================================================

def delete_resident(resident_id):
    """
    Delete a resident only when nobody in the household is inside.

    Historical face logs are retained for the security audit trail.
    """

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if not owns_record(conn,society_id,'residents',resident_id):
            return 0
        guard_household(conn,society_id,resident_id)
        cursor.execute(
            """
            SELECT id
            FROM family_members
            WHERE resident_id = ?
            """,
            (resident_id,)
        )

        family_member_ids = [
            row[0]
            for row in cursor.fetchall()
        ]

        cursor.execute(
            """
            SELECT COUNT(*)
            FROM face_logs
            WHERE status = 'IN'
              AND (
                    (
                        person_type = 'Resident'
                        AND person_id = ?
                    )
                    OR (
                        person_type = 'Family Member'
                        AND person_id IN (
                            SELECT id
                            FROM family_members
                            WHERE resident_id = ?
                        )
                    )
                  )
            """,
            (
                resident_id,
                resident_id
            )
        )

        if cursor.fetchone()[0] > 0:
            raise ValueError(
                "Resident cannot be deleted while a household member is inside."
            )

        cursor.execute(
            """
            DELETE FROM face_registry
            WHERE person_id = ?
              AND LOWER(
                    REPLACE(person_type, ' ', '')
                  ) = 'resident'
            """,
            (resident_id,)
        )

        for member_id in family_member_ids:
            cursor.execute(
                """
                DELETE FROM face_registry
                WHERE person_id = ?
                  AND LOWER(
                        REPLACE(person_type, ' ', '')
                      ) = 'familymember'
                """,
                (member_id,)
            )

        cursor.execute(
            """
            DELETE FROM residents
            WHERE id = ?
            """,
            (resident_id,)
        )

        deleted = cursor.rowcount

        remove_deleted_maps(conn,society_id)
        conn.commit()

        return deleted

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# TOTAL RESIDENTS
# ==========================================================

def resident_count():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0
        cursor.execute(
            "SELECT COUNT(*) FROM residents WHERE " + owned_condition("residents"), (society_id,)
        )

        return cursor.fetchone()[0]

    finally:
        conn.close()


# ==========================================================
# ACTIVE RESIDENTS
# ==========================================================

def active_resident_count():
    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return 0
        cursor.execute(
            f"""
            SELECT COUNT(*)
            FROM residents
            WHERE LOWER(status) = 'active' AND {owned_condition('residents')}
            """, (society_id,)
        )

        return cursor.fetchone()[0]

    finally:
        conn.close()


# ==========================================================
# UPDATE RESIDENT STATUS
# ==========================================================

def update_resident_status(
    resident_id,
    status
):
    status = _clean_text(status)

    if not status:
        raise ValueError("Resident status is required.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if not owns_record(conn,society_id,'residents',resident_id):
            return 0
        cursor.execute(
            """
            UPDATE residents
            SET status = ?
            WHERE id = ?
            """,
            (
                status,
                resident_id
            )
        )

        updated = cursor.rowcount

        conn.commit()

        return updated

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# UPDATE RESIDENT FACE FOLDER
# ==========================================================

def update_resident_face_folder(
    resident_id,
    face_folder
):
    face_folder = _clean_text(face_folder)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if not owns_record(conn,society_id,'residents',resident_id):
            return 0
        cursor.execute(
            """
            SELECT name
            FROM residents
            WHERE id = ?
            LIMIT 1
            """,
            (resident_id,)
        )

        resident = cursor.fetchone()

        if resident is None:
            return 0

        cursor.execute(
            """
            UPDATE residents
            SET face_folder = ?
            WHERE id = ?
            """,
            (
                face_folder,
                resident_id
            )
        )

        updated = cursor.rowcount

        if face_folder:
            cursor.execute(
                """
                INSERT INTO face_registry
                (
                    person_name,
                    person_type,
                    person_id,
                    dataset_path
                )
                VALUES (?, 'Resident', ?, ?)
                ON CONFLICT(person_type, person_id)
                DO UPDATE SET
                    person_name = excluded.person_name,
                    dataset_path = excluded.dataset_path
                """,
                (
                    resident[0],
                    resident_id,
                    face_folder
                )
            )
        else:
            cursor.execute(
                """
                DELETE FROM face_registry
                WHERE person_id = ?
                  AND LOWER(
                        REPLACE(person_type, ' ', '')
                      ) = 'resident'
                """,
                (resident_id,)
            )

        conn.commit()

        return updated

    except sqlite3.IntegrityError:
        conn.rollback()
        raise

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
