from database.create_database import get_connection


# ==========================================================
# ADD OR UPDATE FACE REGISTRY
# ==========================================================

def save_face_registry(
    person_name,
    person_type,
    person_id,
    dataset_path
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
            DELETE FROM face_registry
            WHERE person_type = ?
            AND person_id = ?
            """,
            (
                person_type,
                person_id
            )
        )

        conn.commit()

    except Exception:

        conn.rollback()
        raise

    finally:

        conn.close()