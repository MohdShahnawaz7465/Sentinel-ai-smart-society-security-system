from database.create_database import get_connection
from database.resident_scope import begin_account_scope, owned_condition, scope_parameters, owns_record, map_record, guard_household, remove_deleted_maps


def connect():
    """Backward-compatible connection helper."""

    return get_connection()


def _sync_family_member_count(cursor, resident_id):
    """Synchronize residents.family_members with active database rows."""

    cursor.execute("""
        SELECT COUNT(*)
        FROM family_members
        WHERE resident_id = ?
          AND LOWER(status) = 'active'
    """, (resident_id,))

    total = cursor.fetchone()[0]

    cursor.execute("""
        UPDATE residents
        SET family_members = ?
        WHERE id = ?
    """, (
        total,
        resident_id
    ))

    return total


# ==========================================================
# ADD FAMILY MEMBER
# ==========================================================

def add_family_member(
    resident_id,
    name,
    relation="",
    phone="",
    age=None,
    gender="",
    photo="",
    face_folder="",
    status="Active"
):

    conn = connect()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            raise ValueError("Select and unlock an active society before registration.")
        if not owns_record(conn,society_id,"residents",resident_id):
            raise ValueError("Resident is unavailable in this society.")
        guard_household(conn,society_id,resident_id)
        cursor.execute("""
            INSERT INTO family_members(
                resident_id,
                name,
                relation,
                phone,
                age,
                gender,
                photo,
                face_folder,
                status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            resident_id,
            name,
            relation,
            phone,
            age,
            gender,
            photo,
            face_folder,
            status
        ))

        member_id = cursor.lastrowid
        map_record(conn,society_id,"family_members",member_id)

        _sync_family_member_count(
            cursor,
            resident_id
        )

        conn.commit()

        return member_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# GET FAMILY MEMBERS OF ONE RESIDENT
# ==========================================================

def get_family_members(resident_id):

    conn = connect()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if not owns_record(conn,society_id,'residents',resident_id):
            return []
        cursor.execute(f"""
            SELECT *
            FROM family_members
            WHERE resident_id = ? AND {owned_condition("family_members")}
            ORDER BY id
        """, (resident_id,society_id,society_id))

        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# GET ONE FAMILY MEMBER
# ==========================================================

def get_family_member_by_id(
    member_id,
    resident_id=None
):

    conn = connect()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if not owns_record(conn,society_id,'family_members',member_id):
            return None
        if resident_id is None:
            cursor.execute("""
                SELECT *
                FROM family_members
                WHERE id = ?
            """, (member_id,))

        else:
            cursor.execute("""
                SELECT *
                FROM family_members
                WHERE id = ?
                  AND resident_id = ?
            """, (
                member_id,
                resident_id
            ))

        return cursor.fetchone()

    finally:
        conn.close()


# ==========================================================
# COUNT ACTIVE FAMILY MEMBERS
# ==========================================================

def family_member_count(resident_id):

    conn = connect()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if not owns_record(conn,society_id,'residents',resident_id):
            return 0
        cursor.execute(f"""
            SELECT COUNT(*)
            FROM family_members
            WHERE resident_id = ? AND {owned_condition("family_members")}
              AND LOWER(status) = 'active'
        """, (resident_id,society_id,society_id))

        return cursor.fetchone()[0]

    finally:
        conn.close()


# ==========================================================
# DELETE FAMILY MEMBER
# ==========================================================

def delete_family_member(
    member_id,
    resident_id=None
):
    """
    Delete a family member and their active Face Registry mapping.

    Historical face_logs records are retained for security history.
    The function returns 1 when deleted and 0 when not found.
    """

    conn = connect()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if not owns_record(conn,society_id,'family_members',member_id):
            return 0
        parent = conn.execute('SELECT resident_id FROM family_members WHERE id=?',(member_id,)).fetchone()[0]
        guard_household(conn,society_id,parent)
        if resident_id is None:
            cursor.execute("""
                SELECT resident_id
                FROM family_members
                WHERE id = ?
            """, (member_id,))

        else:
            cursor.execute("""
                SELECT resident_id
                FROM family_members
                WHERE id = ?
                  AND resident_id = ?
            """, (
                member_id,
                resident_id
            ))

        member = cursor.fetchone()

        if member is None:
            return 0

        owner_id = member[0]

        cursor.execute("""
            DELETE FROM face_registry
            WHERE person_id = ?
              AND LOWER(
                    REPLACE(person_type, ' ', '')
                  ) = 'familymember'
        """, (member_id,))

        cursor.execute("""
            DELETE FROM family_members
            WHERE id = ?
              AND resident_id = ?
        """, (
            member_id,
            owner_id
        ))

        deleted = cursor.rowcount

        if deleted:
            _sync_family_member_count(
                cursor,
                owner_id
            )

        remove_deleted_maps(conn,society_id)
        conn.commit()

        return deleted

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# UPDATE FAMILY MEMBER
# ==========================================================

def update_family_member(
    member_id,
    name,
    relation="",
    phone="",
    age=None,
    gender="",
    photo="",
    face_folder="",
    status="Active",
    resident_id=None
):

    conn = connect()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if not owns_record(conn,society_id,'family_members',member_id):
            return 0
        parent = conn.execute('SELECT resident_id FROM family_members WHERE id=?',(member_id,)).fetchone()[0]
        guard_household(conn,society_id,parent)
        sql = """
            UPDATE family_members
            SET
                name = ?,
                relation = ?,
                phone = ?,
                age = ?,
                gender = ?,
                photo = ?,
                face_folder = ?,
                status = ?
            WHERE id = ?
        """

        parameters = [
            name,
            relation,
            phone,
            age,
            gender,
            photo,
            face_folder,
            status,
            member_id
        ]

        if resident_id is not None:
            sql += " AND resident_id = ?"
            parameters.append(resident_id)

        cursor.execute(
            sql,
            tuple(parameters)
        )

        updated = cursor.rowcount

        if updated:
            # Keep a previously registered face label synchronized.
            cursor.execute("""
                UPDATE face_registry
                SET person_name = ?
                WHERE person_id = ?
                  AND LOWER(
                        REPLACE(person_type, ' ', '')
                      ) = 'familymember'
            """, (
                name,
                member_id
            ))

            cursor.execute("""
                SELECT resident_id
                FROM family_members
                WHERE id = ?
            """, (member_id,))

            member = cursor.fetchone()

            if member:
                _sync_family_member_count(
                    cursor,
                    member[0]
                )

        conn.commit()

        return updated

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# UPDATE FAMILY MEMBER FACE FOLDER
# ==========================================================

def update_family_member_face_folder(
    member_id,
    face_folder,
    resident_id=None
):

    conn = connect()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if not owns_record(conn,society_id,'family_members',member_id):
            return 0
        sql = """
            UPDATE family_members
            SET face_folder = ?
            WHERE id = ?
        """

        parameters = [
            face_folder,
            member_id
        ]

        if resident_id is not None:
            sql += " AND resident_id = ?"
            parameters.append(resident_id)

        cursor.execute(
            sql,
            tuple(parameters)
        )

        updated = cursor.rowcount

        conn.commit()

        return updated

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
