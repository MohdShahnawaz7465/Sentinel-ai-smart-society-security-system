import sqlite3
from pathlib import Path


# ==========================================================
# Database Configuration
# ==========================================================

# Project root:
# Face-Recognition-Attendance-System/
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Database will always be created in the project root.
DB_NAME = str(PROJECT_ROOT / "society.db")


# ==========================================================
# Database Connection
# ==========================================================

def get_connection():
    """
    Create and return a SQLite database connection.

    Foreign-key checking is enabled for every connection.
    A timeout helps prevent temporary 'database is locked' errors.
    """

    conn = sqlite3.connect(
        DB_NAME,
        timeout=30
    )

    conn.execute("PRAGMA foreign_keys = ON")

    return conn


# ==========================================================
# Migration Helpers
# ==========================================================

def column_exists(cursor, table_name, column_name):
    """
    Check whether a column already exists in a table.
    """

    cursor.execute(f"PRAGMA table_info({table_name})")
    columns = cursor.fetchall()

    return any(column[1] == column_name for column in columns)


def add_column_if_missing(
    cursor,
    table_name,
    column_name,
    column_definition
):
    """
    Safely add a new column to an existing table.

    CREATE TABLE IF NOT EXISTS does not update old tables,
    so this helper handles small schema upgrades.
    """

    if not column_exists(cursor, table_name, column_name):
        cursor.execute(
            f"""
            ALTER TABLE {table_name}
            ADD COLUMN {column_name} {column_definition}
            """
        )

        print(
            f"✅ Added column: "
            f"{table_name}.{column_name}"
        )


# ==========================================================
# Create Database Tables
# ==========================================================

def create_tables():

    conn = get_connection()
    cursor = conn.cursor()

    try:

        # ==================================================
        # Residents
        # ==================================================

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS residents(
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            name TEXT NOT NULL,
            flat_number TEXT NOT NULL,

            phone TEXT,
            email TEXT,
            block TEXT,
            vehicle_number TEXT,
            emergency_contact TEXT,

            family_members INTEGER DEFAULT 1,

            photo TEXT,
            face_folder TEXT,

            status TEXT DEFAULT 'Active',

            created_time TEXT
                DEFAULT (datetime('now', 'localtime'))
        )
        """)

        # ==================================================
        # Family Members
        # ==================================================

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS family_members(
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

            created_time TEXT
                DEFAULT (datetime('now', 'localtime')),

            FOREIGN KEY (resident_id)
                REFERENCES residents(id)
                ON DELETE CASCADE
        )
        """)

        # ==================================================
        # Visitors
        # ==================================================

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS visitors(
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            name TEXT NOT NULL,
            phone TEXT,
            email TEXT,
            company TEXT,
            visitor_type TEXT,

            image_path TEXT,
            purpose TEXT,
            visiting_flat TEXT,
            vehicle_number TEXT,
            id_proof TEXT,
            face_folder TEXT,

            status TEXT DEFAULT 'Active',

            approval_status TEXT DEFAULT 'PENDING',
            approved_by TEXT,
            approval_time TEXT,

            created_time TEXT
                DEFAULT (datetime('now', 'localtime'))
        )
        """)

        # ==================================================
        # Visit Entry and Exit Logs
        # ==================================================

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS visit_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            visitor_id INTEGER NOT NULL,
            flat_number TEXT NOT NULL,

            entry_time TEXT,
            exit_time TEXT,

            entry_gate TEXT DEFAULT 'Main Gate',
            exit_gate TEXT,

            status TEXT DEFAULT 'IN',

            FOREIGN KEY (visitor_id)
                REFERENCES visitors(id)
                ON DELETE CASCADE
        )
        """)

        # ==================================================
        # Visitor Visit Requests
        # ==================================================

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS visitor_visit_requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            visitor_id INTEGER NOT NULL,
            flat_number TEXT NOT NULL,

            purpose TEXT,

            request_time TEXT
                DEFAULT (datetime('now', 'localtime')),

            approval_status TEXT DEFAULT 'PENDING',

            approved_by TEXT,
            approval_time TEXT,

            rejection_reason TEXT,

            FOREIGN KEY (visitor_id)
                REFERENCES visitors(id)
                ON DELETE CASCADE
        )
        """)

        # ==================================================
        # Guest Pass History
        # ==================================================

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS guest_pass_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            visitor_id INTEGER NOT NULL,
            flat_number TEXT NOT NULL,

            request_id INTEGER,

            qr_path TEXT,

            created_time TEXT
                DEFAULT (datetime('now', 'localtime')),

            expiry_time TEXT,

            pass_status TEXT DEFAULT 'ACTIVE',

            FOREIGN KEY (visitor_id)
                REFERENCES visitors(id)
                ON DELETE CASCADE,

            FOREIGN KEY (request_id)
                REFERENCES visitor_visit_requests(id)
                ON DELETE SET NULL
        )
        """)

        # ==================================================
        # Face Registry
        # ==================================================

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS face_registry(
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            person_name TEXT NOT NULL,
            person_type TEXT NOT NULL,
            person_id INTEGER NOT NULL,

            dataset_path TEXT NOT NULL,

            registered_time TEXT
                DEFAULT (datetime('now', 'localtime')),

            UNIQUE(person_type, person_id)
        )
        """)

        # ==================================================
        # Visitor Blacklist
        # ==================================================

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS blacklist(
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            visitor_id INTEGER NOT NULL,

            reason TEXT NOT NULL,

            blocked_date TEXT
                DEFAULT (datetime('now', 'localtime')),

            blocked_by TEXT,

            status TEXT DEFAULT 'ACTIVE',

            FOREIGN KEY (visitor_id)
                REFERENCES visitors(id)
                ON DELETE CASCADE
        )
        """)

        # ==================================================
        # Face Recognition Logs
        # ==================================================

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS face_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            person_name TEXT NOT NULL,
            person_type TEXT NOT NULL,
            person_id INTEGER,

            flat_number TEXT,

            entry_time TEXT,
            exit_time TEXT,

            entry_gate TEXT DEFAULT 'Main Gate',
            exit_gate TEXT,

            status TEXT DEFAULT 'IN',

            confidence REAL,

            image_path TEXT
        )
        """)

        # ==================================================
        # Unknown Person Logs
        # ==================================================

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS unknown_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            image_path TEXT NOT NULL,

            date TEXT NOT NULL,
            time TEXT NOT NULL,

            gate TEXT DEFAULT 'Main Gate',

            status TEXT DEFAULT 'PENDING',

            reviewed_by TEXT,
            reviewed_time TEXT,

            notes TEXT
        )
        """)

        # ==================================================
        # Security Alerts
        # ==================================================

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS security_alerts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            person_name TEXT NOT NULL,

            alert_type TEXT NOT NULL,
            reason TEXT,

            gate TEXT DEFAULT 'Main Gate',

            reference_type TEXT,
            reference_id INTEGER,

            alert_time TEXT
                DEFAULT (datetime('now', 'localtime')),

            status TEXT DEFAULT 'UNRESOLVED',

            resolved_by TEXT,
            resolved_time TEXT
        )
        """)

        # ==================================================
        # Resident Update Requests
        # ==================================================

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS resident_update_requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            resident_id INTEGER NOT NULL,

            phone TEXT,
            email TEXT,
            vehicle_number TEXT,
            emergency_contact TEXT,

            reason TEXT,

            request_status TEXT DEFAULT 'PENDING',

            created_time TEXT
                DEFAULT (datetime('now', 'localtime')),

            reviewed_time TEXT,
            reviewed_by TEXT,

            rejection_reason TEXT,

            FOREIGN KEY (resident_id)
                REFERENCES residents(id)
                ON DELETE CASCADE
        )
        """)

        # ==================================================
        # Resident Notifications
        # ==================================================

        cursor.execute("""
        CREATE TABLE IF NOT EXISTS resident_notifications(
            id INTEGER PRIMARY KEY AUTOINCREMENT,

            resident_id INTEGER NOT NULL,

            notification_type TEXT NOT NULL,

            title TEXT NOT NULL,
            message TEXT NOT NULL,

            reference_type TEXT,
            reference_id INTEGER,

            is_read INTEGER DEFAULT 0,

            created_time TEXT
                DEFAULT (datetime('now', 'localtime')),

            read_time TEXT,

            FOREIGN KEY (resident_id)
                REFERENCES residents(id)
                ON DELETE CASCADE
        )
        """)

        # ==================================================
        # Safe Upgrades for Existing Database
        # ==================================================

        # Residents
        add_column_if_missing(
            cursor,
            "residents",
            "created_time",
            "TEXT"
        )

        # Family members
        add_column_if_missing(
            cursor,
            "family_members",
            "created_time",
            "TEXT"
        )

        # Visitors
        add_column_if_missing(
            cursor,
            "visitors",
            "created_time",
            "TEXT"
        )

        # Visit logs
        add_column_if_missing(
            cursor,
            "visit_logs",
            "entry_gate",
            "TEXT DEFAULT 'Main Gate'"
        )

        add_column_if_missing(
            cursor,
            "visit_logs",
            "exit_gate",
            "TEXT"
        )

        # Visit requests
        add_column_if_missing(
            cursor,
            "visitor_visit_requests",
            "purpose",
            "TEXT"
        )

        add_column_if_missing(
            cursor,
            "visitor_visit_requests",
            "rejection_reason",
            "TEXT"
        )

        # Guest passes
        add_column_if_missing(
            cursor,
            "guest_pass_history",
            "request_id",
            "INTEGER"
        )

        add_column_if_missing(
            cursor,
            "guest_pass_history",
            "expiry_time",
            "TEXT"
        )

        # Face registry
        add_column_if_missing(
            cursor,
            "face_registry",
            "registered_time",
            "TEXT"
        )

        # Blacklist
        add_column_if_missing(
            cursor,
            "blacklist",
            "blocked_by",
            "TEXT"
        )

        add_column_if_missing(
            cursor,
            "blacklist",
            "status",
            "TEXT DEFAULT 'ACTIVE'"
        )

        # Face logs
        add_column_if_missing(
            cursor,
            "face_logs",
            "entry_gate",
            "TEXT DEFAULT 'Main Gate'"
        )

        add_column_if_missing(
            cursor,
            "face_logs",
            "exit_gate",
            "TEXT"
        )

        add_column_if_missing(
            cursor,
            "face_logs",
            "confidence",
            "REAL"
        )

        add_column_if_missing(
            cursor,
            "face_logs",
            "image_path",
            "TEXT"
        )

        # Unknown logs
        add_column_if_missing(
            cursor,
            "unknown_logs",
            "reviewed_by",
            "TEXT"
        )

        add_column_if_missing(
            cursor,
            "unknown_logs",
            "reviewed_time",
            "TEXT"
        )

        add_column_if_missing(
            cursor,
            "unknown_logs",
            "notes",
            "TEXT"
        )

        # Security alerts
        add_column_if_missing(
            cursor,
            "security_alerts",
            "reference_type",
            "TEXT"
        )

        add_column_if_missing(
            cursor,
            "security_alerts",
            "reference_id",
            "INTEGER"
        )

        add_column_if_missing(
            cursor,
            "security_alerts",
            "status",
            "TEXT DEFAULT 'UNRESOLVED'"
        )

        add_column_if_missing(
            cursor,
            "security_alerts",
            "resolved_by",
            "TEXT"
        )

        add_column_if_missing(
            cursor,
            "security_alerts",
            "resolved_time",
            "TEXT"
        )

        # Resident update requests
        add_column_if_missing(
            cursor,
            "resident_update_requests",
            "rejection_reason",
            "TEXT"
        )

        # Resident notifications
        add_column_if_missing(
            cursor,
            "resident_notifications",
            "reference_type",
            "TEXT"
        )

        add_column_if_missing(
            cursor,
            "resident_notifications",
            "read_time",
            "TEXT"
        )

        # ==================================================
        # Database Indexes
        # ==================================================

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_residents_flat
        ON residents(flat_number)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_family_resident
        ON family_members(resident_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_visitors_phone
        ON visitors(phone)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_visit_logs_visitor
        ON visit_logs(visitor_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_visit_logs_status
        ON visit_logs(status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_visit_requests_visitor
        ON visitor_visit_requests(visitor_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_visit_requests_status
        ON visitor_visit_requests(approval_status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_face_registry_person
        ON face_registry(person_type, person_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_face_logs_person
        ON face_logs(person_type, person_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_face_logs_status
        ON face_logs(status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_unknown_logs_status
        ON unknown_logs(status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_security_alerts_status
        ON security_alerts(status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_notifications_resident
        ON resident_notifications(resident_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_notifications_read
        ON resident_notifications(resident_id, is_read)
        """)

        conn.commit()

        print("✅ Sentinel AI database is ready")
        print(f"📁 Database location: {DB_NAME}")

    except sqlite3.Error as error:

        conn.rollback()

        print("❌ Database creation failed")
        print(f"Error: {error}")

        raise

    finally:
        conn.close()


# ==========================================================
# Run Directly
# ==========================================================

if __name__ == "__main__":
    create_tables()