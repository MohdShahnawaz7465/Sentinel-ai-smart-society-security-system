"""Secure login-account operations for Sentinel AI security staff.

Project destination:
    database/security_staff_account_db.py

Passwords are stored with PBKDF2-HMAC-SHA256, a unique random salt,
and constant-time verification. Plain-text passwords are never stored.
"""

import hashlib
import hmac
import os

from database.create_database import get_connection
from database.society_session import begin_account_scope, require_profile_owner, map_new_account
from database.staff_account_scope import account_scope_condition, owned_account_id, remove_account_ownership


PASSWORD_ITERATIONS = 260_000
MIN_PASSWORD_LENGTH = 8
VALID_ACCOUNT_STATUSES = ("ACTIVE", "INACTIVE", "LOCKED")
DEFAULT_ROLE = "SECURITY"


def _clean_text(value):
    """Convert None to an empty string and trim surrounding whitespace."""
    return "" if value is None else str(value).strip()


def _normalise_account_status(status):
    value = _clean_text(status or "ACTIVE").upper()

    if value not in VALID_ACCOUNT_STATUSES:
        raise ValueError("Account status must be ACTIVE, INACTIVE, or LOCKED.")

    return value


def _validate_password(password):
    """Enforce the minimum password rules used by staff accounts."""
    if not isinstance(password, str):
        raise ValueError("Password must be text.")

    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(
            f"Password must contain at least {MIN_PASSWORD_LENGTH} characters."
        )

    if not any(character.isalpha() for character in password):
        raise ValueError("Password must contain at least one letter.")

    if not any(character.isdigit() for character in password):
        raise ValueError("Password must contain at least one number.")


# ==========================================================
# ACCOUNT TABLE AND COMPATIBILITY MIGRATION
# ==========================================================

def create_security_staff_account_table():
    """Create and safely upgrade the security_staff_accounts table."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("PRAGMA foreign_keys = ON")

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS security_staff_accounts(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                staff_id INTEGER NOT NULL UNIQUE,
                username TEXT UNIQUE,
                password_hash TEXT NOT NULL,
                role TEXT DEFAULT 'SECURITY',
                account_status TEXT DEFAULT 'ACTIVE',
                failed_attempts INTEGER DEFAULT 0,
                created_time TEXT
                    DEFAULT (datetime('now', 'localtime')),
                updated_time TEXT,
                last_login TEXT,
                FOREIGN KEY (staff_id)
                    REFERENCES security_staff(id)
                    ON DELETE CASCADE
            )
        """)

        cursor.execute("PRAGMA table_info(security_staff_accounts)")
        existing_columns = {row[1] for row in cursor.fetchall()}

        columns_to_add = {
            "username": "TEXT",
            "role": "TEXT DEFAULT 'SECURITY'",
            "account_status": "TEXT DEFAULT 'ACTIVE'",
            "failed_attempts": "INTEGER DEFAULT 0",
            "created_time": "TEXT",
            "updated_time": "TEXT",
            "last_login": "TEXT",
        }

        for column_name, definition in columns_to_add.items():
            if column_name not in existing_columns:
                cursor.execute(
                    f"ALTER TABLE security_staff_accounts "
                    f"ADD COLUMN {column_name} {definition}"
                )

        cursor.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_security_staff_accounts_staff
            ON security_staff_accounts(staff_id)
        """)

        cursor.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
            idx_security_staff_accounts_username
            ON security_staff_accounts(username)
            WHERE username IS NOT NULL
              AND TRIM(username) != ''
        """)

        cursor.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_security_staff_accounts_status
            ON security_staff_accounts(account_status)
        """)

        conn.commit()
        return True

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def _ensure_table():
    """Keep imports safe even before create_database.py is upgraded."""
    create_security_staff_account_table()


# ==========================================================
# SECURE PASSWORD HELPERS
# ==========================================================

def hash_staff_password(password):
    """Return an encoded PBKDF2 password value."""
    _validate_password(password)

    salt = os.urandom(16)
    derived_key = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS,
    )

    return "pbkdf2_sha256${}${}${}".format(
        PASSWORD_ITERATIONS,
        salt.hex(),
        derived_key.hex(),
    )


def verify_staff_password(password, stored_password):
    """Verify a password against the encoded PBKDF2 value."""
    if not password or not stored_password:
        return False

    try:
        algorithm, iterations, salt_hex, expected_hex = stored_password.split(
            "$",
            3,
        )

        if algorithm != "pbkdf2_sha256":
            return False

        calculated = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            bytes.fromhex(salt_hex),
            int(iterations),
        ).hex()

        return hmac.compare_digest(calculated, expected_hex)

    except (TypeError, ValueError):
        return False


# Backward-friendly name for pages that import hash_password.
hash_password = hash_staff_password


# ==========================================================
# AVAILABILITY CHECKS
# ==========================================================

def staff_account_exists(staff_id):
    _ensure_table()

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        scoped_account_id = owned_account_id(conn, society_id, 'security_staff_accounts', staff_id)
        if scoped_account_id is None:
            return False
        cursor.execute("""
            SELECT 1
            FROM security_staff_accounts
            WHERE staff_id = ?
            LIMIT 1
        """, (staff_id,))

        return cursor.fetchone() is not None

    finally:
        conn.close()


def staff_username_exists(username, exclude_staff_id=None):
    _ensure_table()
    username = _clean_text(username).lower()

    if not username:
        return False

    conn = get_connection()
    cursor = conn.cursor()

    try:
        if exclude_staff_id is None:
            cursor.execute("""
                SELECT 1
                FROM security_staff_accounts
                WHERE LOWER(TRIM(username)) = ?
                LIMIT 1
            """, (username,))
        else:
            cursor.execute("""
                SELECT 1
                FROM security_staff_accounts
                WHERE LOWER(TRIM(username)) = ?
                  AND staff_id != ?
                LIMIT 1
            """, (username, exclude_staff_id))

        return cursor.fetchone() is not None

    finally:
        conn.close()


# ==========================================================
# CREATE STAFF ACCOUNT
# ==========================================================

def create_security_staff_account(
    staff_id,
    password,
    username="",
    role=DEFAULT_ROLE,
    account_status="ACTIVE",
):
    """Create an account for an existing active staff member."""
    _ensure_table()

    username = _clean_text(username).lower()
    role = _clean_text(role or DEFAULT_ROLE).upper()
    account_status = _normalise_account_status(account_status)
    password_hash = hash_staff_password(password)

    if staff_account_exists(staff_id):
        raise ValueError("This security staff member already has an account.")

    if staff_username_exists(username):
        raise ValueError("This username is already in use.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        require_profile_owner(conn, society_id, 'security_staff', staff_id)
        cursor.execute("""
            SELECT id, status
            FROM security_staff
            WHERE id = ?
        """, (staff_id,))

        staff = cursor.fetchone()

        if staff is None:
            raise ValueError("Security staff record was not found.")

        if str(staff[1] or "ACTIVE").upper() != "ACTIVE":
            raise ValueError("Activate this staff member before creating an account.")

        cursor.execute("""
            INSERT INTO security_staff_accounts(
                staff_id,
                username,
                password_hash,
                role,
                account_status,
                failed_attempts,
                created_time
            )
            VALUES (
                ?, ?, ?, ?, ?, 0,
                datetime('now', 'localtime')
            )
        """, (
            staff_id,
            username or None,
            password_hash,
            role,
            account_status,
        ))

        account_id = cursor.lastrowid
        map_new_account(conn, society_id, 'security_staff_accounts', account_id)
        conn.commit()
        return account_id

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# Compatibility alias.
create_staff_account = create_security_staff_account


# ==========================================================
# VERIFY STAFF LOGIN
# ==========================================================

def verify_security_staff_login(login_value, password):
    """Verify username or phone and return safe staff/session information."""
    _ensure_table()
    login_value = _clean_text(login_value)

    if not login_value or not password:
        return None

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return None
        cursor.execute("""
            SELECT
                s.id,
                s.name,
                s.phone,
                s.shift,
                s.photo,
                s.status,
                a.role,
                a.account_status,
                a.password_hash,
                a.id
            FROM security_staff s
            JOIN security_staff_accounts a
                ON a.staff_id = s.id
            WHERE (
                LOWER(TRIM(COALESCE(a.username, ''))) = LOWER(TRIM(?))
                OR TRIM(COALESCE(s.phone, '')) = TRIM(?)
            )
                AND EXISTS (SELECT 1 FROM sentinel_society_records own_profile
                    WHERE own_profile.table_name='security_staff'
                      AND own_profile.record_key=CAST(s.id AS TEXT)
                      AND own_profile.society_id=?)
                AND EXISTS (SELECT 1 FROM sentinel_society_records own_account
                    WHERE own_account.table_name='security_staff_accounts'
                      AND own_account.record_key=CAST(a.id AS TEXT)
                      AND own_account.society_id=?)
            LIMIT 1
        """, (login_value, login_value, society_id, society_id))

        row = cursor.fetchone()

        if row is None:
            return None

        staff_status = str(row[5] or "ACTIVE").upper()
        account_status = str(row[7] or "ACTIVE").upper()
        account_id = row[9]

        if staff_status != "ACTIVE" or account_status != "ACTIVE":
            return None

        if not verify_staff_password(password, row[8]):
            cursor.execute("""
                UPDATE security_staff_accounts
                SET failed_attempts = COALESCE(failed_attempts, 0) + 1,
                    updated_time = datetime('now', 'localtime')
                WHERE id = ?
            """, (account_id,))
            conn.commit()
            return None

        cursor.execute("""
            UPDATE security_staff_accounts
            SET
                failed_attempts = 0,
                last_login = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (account_id,))
        conn.commit()

        # Stable login result:
        # 0 staff_id, 1 name, 2 phone, 3 shift, 4 photo,
        # 5 staff_status, 6 role, 7 account_status
        return row[:8]

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# Compatibility alias expected by a simple login page.
verify_staff_login = verify_security_staff_login


# ==========================================================
# GET ACCOUNT DETAILS
# ==========================================================

def get_security_staff_account(staff_id):
    """Return non-secret account details for one staff member."""
    _ensure_table()

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        scoped_account_id = owned_account_id(conn, society_id, 'security_staff_accounts', staff_id)
        if scoped_account_id is None:
            return None
        cursor.execute("""
            SELECT
                a.id,
                a.staff_id,
                s.name,
                s.phone,
                s.shift,
                a.username,
                a.role,
                a.account_status,
                a.failed_attempts,
                a.created_time,
                a.updated_time,
                a.last_login
            FROM security_staff_accounts a
            JOIN security_staff s
                ON s.id = a.staff_id
            WHERE a.staff_id = ?
        """, (staff_id,))

        return cursor.fetchone()

    finally:
        conn.close()


def get_all_security_staff_accounts(status="ALL"):
    """Return all non-secret staff account details."""
    _ensure_table()
    status = _clean_text(status or "ALL").upper()

    if status not in ("ALL",) + VALID_ACCOUNT_STATUSES:
        raise ValueError("Invalid account-status filter.")

    query = """
        SELECT
            a.id,
            a.staff_id,
            s.name,
            s.phone,
            s.shift,
            a.username,
            a.role,
            a.account_status,
            a.failed_attempts,
            a.created_time,
            a.updated_time,
            a.last_login
        FROM security_staff_accounts a
        JOIN security_staff s
            ON s.id = a.staff_id
    """
    parameters = []

    if status != "ALL":
        query += " WHERE UPPER(a.account_status) = ?"
        parameters.append(status)

    query += " ORDER BY a.id DESC"

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return []
        condition = account_scope_condition('security_staff_accounts')
        connector = " WHERE " if status == "ALL" else " AND "
        query = query.replace(" ORDER BY a.id DESC", connector + condition + " ORDER BY a.id DESC")
        parameters.extend((society_id, society_id))
        cursor.execute(query, parameters)
        return cursor.fetchall()

    finally:
        conn.close()


# ==========================================================
# PASSWORD MANAGEMENT
# ==========================================================

def change_security_staff_password(staff_id, current_password, new_password):
    """Change a password after confirming the current password."""
    _ensure_table()
    new_hash = hash_staff_password(new_password)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        scoped_account_id = owned_account_id(conn, society_id, 'security_staff_accounts', staff_id)
        if scoped_account_id is None:
            return False
        cursor.execute("""
            SELECT password_hash
            FROM security_staff_accounts
            WHERE staff_id = ?
        """, (staff_id,))
        row = cursor.fetchone()

        if row is None:
            raise ValueError("Security staff account was not found.")

        if not verify_staff_password(current_password, row[0]):
            return False

        cursor.execute("""
            UPDATE security_staff_accounts
            SET
                password_hash = ?,
                failed_attempts = 0,
                updated_time = datetime('now', 'localtime')
            WHERE staff_id = ?
        """, (new_hash, staff_id))

        conn.commit()
        return cursor.rowcount > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def reset_security_staff_password(staff_id, new_password):
    """Administrator password reset; returns True when updated."""
    _ensure_table()
    new_hash = hash_staff_password(new_password)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        scoped_account_id = owned_account_id(conn, society_id, 'security_staff_accounts', staff_id)
        if scoped_account_id is None:
            return False
        cursor.execute("""
            UPDATE security_staff_accounts
            SET
                password_hash = ?,
                failed_attempts = 0,
                updated_time = datetime('now', 'localtime')
            WHERE staff_id = ?
        """, (new_hash, staff_id))

        changed = cursor.rowcount
        conn.commit()
        return changed > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# ACCOUNT SETTINGS / STATUS
# ==========================================================

def update_security_staff_account(staff_id, username, role=DEFAULT_ROLE):
    """Update username and role without changing the password."""
    _ensure_table()
    username = _clean_text(username).lower()
    role = _clean_text(role or DEFAULT_ROLE).upper()

    if staff_username_exists(username, exclude_staff_id=staff_id):
        raise ValueError("This username is already in use.")

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        scoped_account_id = owned_account_id(conn, society_id, 'security_staff_accounts', staff_id)
        if scoped_account_id is None:
            return False
        cursor.execute("""
            UPDATE security_staff_accounts
            SET
                username = ?,
                role = ?,
                updated_time = datetime('now', 'localtime')
            WHERE staff_id = ?
        """, (username or None, role, staff_id))

        changed = cursor.rowcount
        conn.commit()
        return changed > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def update_security_staff_account_status(staff_id, account_status):
    """Set account status to ACTIVE, INACTIVE, or LOCKED."""
    _ensure_table()
    account_status = _normalise_account_status(account_status)

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        scoped_account_id = owned_account_id(conn, society_id, 'security_staff_accounts', staff_id)
        if scoped_account_id is None:
            return False
        cursor.execute("""
            UPDATE security_staff_accounts
            SET
                account_status = ?,
                failed_attempts = CASE
                    WHEN ? = 'ACTIVE' THEN 0
                    ELSE failed_attempts
                END,
                updated_time = datetime('now', 'localtime')
            WHERE staff_id = ?
        """, (account_status, account_status, staff_id))

        changed = cursor.rowcount
        conn.commit()
        return changed > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


def activate_security_staff_account(staff_id):
    return update_security_staff_account_status(staff_id, "ACTIVE")


def deactivate_security_staff_account(staff_id):
    return update_security_staff_account_status(staff_id, "INACTIVE")


def lock_security_staff_account(staff_id):
    return update_security_staff_account_status(staff_id, "LOCKED")


def delete_security_staff_account(staff_id):
    """Delete only login access; the staff profile remains available."""
    _ensure_table()

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        scoped_account_id = owned_account_id(conn, society_id, 'security_staff_accounts', staff_id)
        if scoped_account_id is None:
            return False
        cursor.execute("""
            DELETE FROM security_staff_accounts
            WHERE staff_id = ?
        """, (staff_id,))

        deleted = cursor.rowcount
        remove_account_ownership(conn, society_id, 'security_staff_accounts', scoped_account_id)
        conn.commit()
        return deleted > 0

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# ACCOUNT COUNTS
# ==========================================================

def security_staff_account_counts():
    """Return total, active, inactive, and locked account counts."""
    _ensure_table()

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return {'ALL': 0, 'ACTIVE': 0, 'INACTIVE': 0, 'LOCKED': 0}
        condition = account_scope_condition('security_staff_accounts', 'security_staff_accounts')
        cursor.execute(f"""
            SELECT
                COUNT(*),
                SUM(CASE WHEN UPPER(account_status) = 'ACTIVE' THEN 1 ELSE 0 END),
                SUM(CASE WHEN UPPER(account_status) = 'INACTIVE' THEN 1 ELSE 0 END),
                SUM(CASE WHEN UPPER(account_status) = 'LOCKED' THEN 1 ELSE 0 END)
            FROM security_staff_accounts
            WHERE {condition}
        """, (society_id, society_id))
        row = cursor.fetchone() or (0, 0, 0, 0)

        return {
            "ALL": int(row[0] or 0),
            "ACTIVE": int(row[1] or 0),
            "INACTIVE": int(row[2] or 0),
            "LOCKED": int(row[3] or 0),
        }

    finally:
        conn.close()


# Create the table when this module is run directly.
if __name__ == "__main__":
    create_security_staff_account_table()
    print("Security staff account table is ready.")
    print("Account counts:", security_staff_account_counts())
