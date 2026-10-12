from database.create_database import get_connection


def create_tables():

    conn = get_connection()
    cursor = conn.cursor()

    # ==========================================
    # Residents
    # ==========================================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS residents(

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        name TEXT NOT NULL,

        block TEXT,

        flat_no TEXT UNIQUE,

        phone TEXT,

        email TEXT,

        vehicle_number TEXT,

        emergency_contact TEXT,

        family_members INTEGER DEFAULT 1,

        photo TEXT,

        face_folder TEXT,

        status TEXT DEFAULT 'Active',

        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # ==========================================
    # Visitors
    # ==========================================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS visitors(

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        name TEXT NOT NULL,

        phone TEXT,

        company TEXT,

        purpose TEXT,

        visitor_type TEXT,

        visiting_flat TEXT,

        vehicle_number TEXT,

        id_proof TEXT,

        photo TEXT,

        face_folder TEXT,

        status TEXT DEFAULT 'Registered',

        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)

    # ==========================================
    # Security Events
    # ==========================================

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS security_events(

        id INTEGER PRIMARY KEY AUTOINCREMENT,

        person_name TEXT,

        person_type TEXT,

        confidence REAL,

        status TEXT,

        gate TEXT,

        snapshot_path TEXT,

        event_time TEXT
    )
    """)

    # ==========================================================
    # FAMILY MEMBERS
    # ==========================================================

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS family_members (
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            resident_id INTEGER NOT NULL,

            name TEXT NOT NULL,

            relation TEXT,

            phone TEXT,

            age INTEGER,

            gender TEXT,

            photo TEXT,

            face_folder TEXT,

            status TEXT DEFAULT 'Active',

            FOREIGN KEY (resident_id)
                REFERENCES residents(id)
                ON DELETE CASCADE
        )
    """)

    conn.commit()
    conn.close()

    print("All Database Tables Created Successfully!")


if __name__ == "__main__":
    create_tables()