"""
Sentinel AI database setup launcher.

The complete authoritative database schema is located in:

    database/create_database.py

This file does not define duplicate tables and does not insert
sample residents, visitors, visit logs or blacklist records.
"""

from database.create_database import create_database


# ==========================================================
# SET UP SOCIETY DATABASE
# ==========================================================

def setup_society_database():
    """
    Create all missing Sentinel AI database tables using the
    authoritative schema initializer.
    """

    try:
        create_database()

        print(
            "✅ Society database setup completed successfully"
        )

        return True

    except Exception as error:

        print(
            "❌ Society database setup failed"
        )

        print(
            f"Error: {error}"
        )

        return False


# ==========================================================
# RUN DIRECTLY
# ==========================================================

if __name__ == "__main__":
    setup_society_database()