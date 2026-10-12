from database.create_database import get_connection


def update_visitors_table():

    conn = get_connection()
    cursor = conn.cursor()

    # Get existing columns
    cursor.execute("PRAGMA table_info(visitors)")
    existing_columns = {
        row[1]
        for row in cursor.fetchall()
    }

    # =====================================================
    # ADD MISSING COLUMNS
    # =====================================================

    columns_to_add = {

        "purpose": "TEXT",

        "visiting_flat": "TEXT",

        "vehicle_number": "TEXT",

        "id_proof": "TEXT",

        "face_folder": "TEXT",

        "status": "TEXT DEFAULT 'Registered'"
    }

    for column_name, column_type in columns_to_add.items():

        if column_name not in existing_columns:

            cursor.execute(
                f"""
                ALTER TABLE visitors
                ADD COLUMN {column_name} {column_type}
                """
            )

            print(
                f"Added column: {column_name}"
            )

    conn.commit()
    conn.close()

    print()
    print("✅ Visitors table updated successfully!")


if __name__ == "__main__":

    update_visitors_table()
