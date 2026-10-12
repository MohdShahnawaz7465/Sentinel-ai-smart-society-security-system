import hashlib
import hmac
import os
import sqlite3

from database.create_database import get_connection
from database.society_session import begin_account_scope, require_profile_owner, map_new_account


# ==========================================================
# PASSWORD SECURITY SETTINGS
# ==========================================================

PASSWORD_ALGORITHM = "pbkdf2_sha256"
PASSWORD_ITERATIONS = 310_000
PASSWORD_SALT_BYTES = 16


# ==========================================================
# CREATE A SECURE PASSWORD HASH
# ==========================================================

def hash_password(password):
    """
    Create a salted PBKDF2-SHA256 password hash.

    Stored format:
        pbkdf2_sha256$iterations$salt_hex$hash_hex

    The function name is preserved because existing project files
    already import hash_password from this module.
    """

    if not isinstance(password, str):
        raise TypeError("Password must be a string.")

    if password == "":
        raise ValueError("Password cannot be empty.")

    salt = os.urandom(PASSWORD_SALT_BYTES)

    password_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PASSWORD_ITERATIONS
    )

    return (
        f"{PASSWORD_ALGORITHM}$"
        f"{PASSWORD_ITERATIONS}$"
        f"{salt.hex()}$"
        f"{password_digest.hex()}"
    )


# ==========================================================
# VERIFY MODERN PBKDF2 PASSWORD
# ==========================================================

def verify_pbkdf2_password(password, stored_hash):
    """Verify a password against the new salted hash format."""

    try:
        (
            algorithm,
            iterations_text,
            salt_hex,
            expected_hash_hex
        ) = stored_hash.split("$", 3)

        if algorithm != PASSWORD_ALGORITHM:
            return False

        iterations = int(iterations_text)

        if iterations <= 0:
            return False

        salt = bytes.fromhex(salt_hex)
        expected_hash = bytes.fromhex(
            expected_hash_hex
        )

    except (ValueError, TypeError):
        return False

    actual_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations
    )

    return hmac.compare_digest(
        actual_hash,
        expected_hash
    )


# ==========================================================
# VERIFY LEGACY SHA-256 PASSWORD
# ==========================================================

def verify_legacy_password(password, stored_hash):
    """
    Verify accounts created by the older project version.

    A successful legacy login is upgraded to PBKDF2 automatically.
    """

    if not isinstance(stored_hash, str):
        return False

    if len(stored_hash) != 64:
        return False

    try:
        int(stored_hash, 16)
    except ValueError:
        return False

    legacy_hash = hashlib.sha256(
        password.encode("utf-8")
    ).hexdigest()

    return hmac.compare_digest(
        legacy_hash,
        stored_hash.lower()
    )


# ==========================================================
# VERIFY ANY SUPPORTED PASSWORD FORMAT
# ==========================================================

def verify_password(password, stored_hash):
    """Return (password_is_valid, legacy_hash_was_used)."""

    if not isinstance(password, str):
        return False, False

    if not isinstance(stored_hash, str):
        return False, False

    if stored_hash.startswith(
        f"{PASSWORD_ALGORITHM}$"
    ):
        return (
            verify_pbkdf2_password(
                password,
                stored_hash
            ),
            False
        )

    return (
        verify_legacy_password(
            password,
            stored_hash
        ),
        True
    )


# ==========================================================
# CREATE RESIDENT ACCOUNT
# ==========================================================

def create_resident_account(
    resident_id,
    password
):
    """Create one resident login account with a salted password."""

    if not password:
        return False

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        require_profile_owner(conn, society_id, 'residents', resident_id)
        password_hash = hash_password(password)

        cursor.execute(
            """
            INSERT INTO resident_accounts
            (
                resident_id,
                password_hash
            )
            VALUES (?, ?)
            """,
            (
                resident_id,
                password_hash
            )
        )

        map_new_account(conn, society_id, 'resident_accounts', cursor.lastrowid)
        conn.commit()
        return True

    except sqlite3.IntegrityError:
        conn.rollback()
        return False

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# ==========================================================
# VERIFY RESIDENT LOGIN
# ==========================================================

def verify_resident_login(
    login_value,
    password
):
    """
    Verify an active resident account.

    Return tuple order is intentionally preserved:
        0 id
        1 name
        2 flat_number
        3 phone
        4 email
        5 block
        6 role
    """

    if not isinstance(login_value, str):
        return None

    if not isinstance(password, str):
        return None

    login_value = login_value.strip()

    if not login_value or not password:
        return None

    conn = get_connection()
    cursor = conn.cursor()

    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return None
        cursor.execute(
            """
            SELECT
                r.id,
                r.name,
                r.flat_number,
                r.phone,
                r.email,
                r.block,
                ra.role,
                ra.password_hash
            FROM residents r

            JOIN resident_accounts ra
                ON r.id = ra.resident_id

            WHERE
                (
                    TRIM(r.phone) = ?
                    OR LOWER(TRIM(r.email))
                        = LOWER(?)
                )
                AND LOWER(ra.account_status) = 'active'
                AND LOWER(r.status) = 'active'

                AND EXISTS (SELECT 1 FROM sentinel_society_records own_profile
                    WHERE own_profile.table_name='residents'
                      AND own_profile.record_key=CAST(r.id AS TEXT)
                      AND own_profile.society_id=?)
                AND EXISTS (SELECT 1 FROM sentinel_society_records own_account
                    WHERE own_account.table_name='resident_accounts'
                      AND own_account.record_key=CAST(ra.id AS TEXT)
                      AND own_account.society_id=?)

            ORDER BY r.id
            LIMIT 1
            """,
            (
                login_value,
                login_value,
                society_id,
                society_id
            )
        )

        account_row = cursor.fetchone()

        if account_row is None:
            return None

        stored_hash = account_row[7]

        (
            password_is_valid,
            legacy_hash_was_used
        ) = verify_password(
            password,
            stored_hash
        )

        if not password_is_valid:
            return None

        resident_id = account_row[0]

        if legacy_hash_was_used:
            upgraded_hash = hash_password(password)

            cursor.execute(
                """
                UPDATE resident_accounts
                SET password_hash = ?
                WHERE resident_id = ?
                """,
                (
                    upgraded_hash,
                    resident_id
                )
            )

        cursor.execute(
            """
            UPDATE resident_accounts
            SET last_login = datetime(
                'now',
                'localtime'
            )
            WHERE resident_id = ?
            """,
            (resident_id,)
        )

        conn.commit()

        # Never return the password hash to the user interface.
        return account_row[:7]

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()
