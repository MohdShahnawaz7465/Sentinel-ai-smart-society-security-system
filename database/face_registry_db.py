from database.create_database import get_connection
from database.society_session import get_current_society


# ==========================================================
# ADD OR UPDATE FACE REGISTRY
# ==========================================================

def save_face_registry(
    person_name,
    person_type,
    person_id,
    dataset_path,
    society_id=None
):

    conn = get_connection()
    cursor = conn.cursor()
    resolved_society_id = society_id if society_id is not None else get_current_society()

    try:

        cursor.execute(
            """
            SELECT id
            FROM face_registry
            WHERE person_type = ?
            AND person_id = ?
            """,
            (
                person_type,
                person_id
            )
        )

        existing = cursor.fetchone()

        if existing:

            cursor.execute(
                """
                UPDATE face_registry
                SET
                    person_name = ?,
                    dataset_path = ?
                WHERE person_type = ?
                AND person_id = ?
                """,
                (
                    person_name,
                    dataset_path,
                    person_type,
                    person_id
                )
            )

            registry_id = existing[0]

        else:

            cursor.execute(
                """
                INSERT INTO face_registry
                (
                    person_name,
                    person_type,
                    person_id,
                    dataset_path
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    person_name,
                    person_type,
                    person_id,
                    dataset_path
                )
            )

            registry_id = cursor.lastrowid

        # Bind society ownership if context is present
        if resolved_society_id is not None:
            cursor.execute(
                """
                INSERT OR IGNORE INTO sentinel_society_records
                (table_name, record_key, society_id)
                VALUES ('face_registry', ?, ?)
                """,
                (str(registry_id), int(resolved_society_id))
            )

        conn.commit()

        return registry_id

    except Exception:

        conn.rollback()
        raise

    finally:

        conn.close()


# ==========================================================
# GET FACE REGISTRY BY PERSON
# ==========================================================

def get_face_registry(
    person_type,
    person_id
):

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        """
        SELECT
            id,
            person_name,
            person_type,
            person_id,
            dataset_path
        FROM face_registry
        WHERE person_type = ?
        AND person_id = ?
        """,
        (
            person_type,
            person_id
        )
    )

    row = cursor.fetchone()

    conn.close()

    return row


# ==========================================================
# CHECK FACE REGISTERED
# ==========================================================

def face_registered(
    person_type,
    person_id
):

    return (
        get_face_registry(
            person_type,
            person_id
        )
        is not None
    )


# ==========================================================
# DELETE FACE REGISTRY
# ==========================================================

def delete_face_registry(
    person_type,
    person_id
):

    conn = get_connection()
    cursor = conn.cursor()

    try:

        cursor.execute(
            """
            SELECT id
            FROM face_registry
            WHERE person_type = ?
            AND person_id = ?
            """,
            (
                person_type,
                person_id
            )
        )
        existing = cursor.fetchone()

        if existing:
            registry_id = existing[0]
            cursor.execute(
                """
                DELETE FROM face_registry
                WHERE id = ?
                """,
                (registry_id,)
            )
            cursor.execute(
                """
                DELETE FROM sentinel_society_records
                WHERE table_name = 'face_registry'
                AND record_key = ?
                """,
                (str(registry_id),)
            )

        conn.commit()

    except Exception:

        conn.rollback()
        raise

    finally:

        conn.close()
