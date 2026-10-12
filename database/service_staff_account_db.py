import hashlib
import hmac
import os

from database.create_database import get_connection
from database.society_session import begin_account_scope, require_profile_owner, map_new_account
from database.staff_account_scope import account_scope_condition, owned_account_id, remove_account_ownership


PBKDF2_ITERATIONS = 260_000
MAX_FAILED_ATTEMPTS = 5
ACCOUNT_STATUSES = ("ACTIVE", "INACTIVE")


def _clean_text(value):
    return str(value or "").strip()


def _normalize_username(username):
    username = _clean_text(username).lower()
    if len(username) < 4:
        raise ValueError("Username must contain at least 4 characters.")
    if any(character.isspace() for character in username):
        raise ValueError("Username cannot contain spaces.")
    return username


def _validate_password(password):
    password = str(password or "")
    if len(password) < 8:
        raise ValueError("Password must contain at least 8 characters.")
    if not any(character.isupper() for character in password):
        raise ValueError("Password must contain an uppercase letter.")
    if not any(character.islower() for character in password):
        raise ValueError("Password must contain a lowercase letter.")
    if not any(character.isdigit() for character in password):
        raise ValueError("Password must contain a number.")
    if not any(not character.isalnum() for character in password):
        raise ValueError("Password must contain a special character.")
    return password


def hash_password(password):
    """Return a salted PBKDF2-SHA256 password representation."""
    password = _validate_password(password)
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password, stored_hash):
    """Verify PBKDF2 hashes and support legacy plain SHA-256 hashes."""
    password = str(password or "")
    stored_hash = _clean_text(stored_hash)

    if stored_hash.startswith("pbkdf2_sha256$"):
        try:
            _algorithm, iterations, salt_hex, expected_hex = stored_hash.split("$", 3)
            calculated = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                bytes.fromhex(salt_hex),
                int(iterations),
            ).hex()
            return hmac.compare_digest(calculated, expected_hex)
        except (TypeError, ValueError):
            return False

    # Compatibility for accounts created by an older SHA-256 implementation.
    legacy_hash = hashlib.sha256(password.encode("utf-8")).hexdigest()
    return hmac.compare_digest(legacy_hash, stored_hash)


def _get_active_staff(cursor, staff_id):
    cursor.execute("""
        SELECT id, name, staff_type, phone, email, skills, photo, status
        FROM society_service_staff
        WHERE id = ?
          AND UPPER(COALESCE(status, 'ACTIVE')) = 'ACTIVE'
    """, (staff_id,))
    return cursor.fetchone()


def create_service_staff_account(staff_id, username, password):
    """Create one login account for an active service worker."""
    username = _normalize_username(username)
    password_hash = hash_password(password)

    conn = get_connection()
    cursor = conn.cursor()
    try:
        society_id = begin_account_scope(conn)
        require_profile_owner(conn, society_id, 'society_service_staff', staff_id)
        staff = _get_active_staff(cursor, staff_id)
        if staff is None:
            raise ValueError("Active service staff member was not found.")

        cursor.execute("""
            SELECT id
            FROM service_staff_accounts
            WHERE staff_id = ? OR LOWER(username) = ?
            LIMIT 1
        """, (staff_id, username))
        if cursor.fetchone() is not None:
            raise ValueError("This worker or username already has an account.")

        cursor.execute("""
            INSERT INTO service_staff_accounts(
                staff_id,
                username,
                password_hash,
                role,
                account_status,
                failed_attempts,
                created_time,
                updated_time
            )
            VALUES (?, ?, ?, 'SERVICE_STAFF', 'ACTIVE', 0,
                    datetime('now', 'localtime'),
                    datetime('now', 'localtime'))
        """, (staff_id, username, password_hash))

        account_id = cursor.lastrowid
        map_new_account(conn, society_id, 'service_staff_accounts', account_id)
        conn.commit()
        return account_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def verify_service_staff_login(username, password):
    """Verify credentials and return a dictionary safe for portal sessions."""
    username = _clean_text(username).lower()
    if not username or not password:
        return None

    conn = get_connection()
    cursor = conn.cursor()
    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return None
        cursor.execute("""
            SELECT
                a.id,
                a.staff_id,
                a.username,
                a.password_hash,
                a.role,
                a.account_status,
                COALESCE(a.failed_attempts, 0),
                s.name,
                s.staff_type,
                s.phone,
                s.email,
                s.skills,
                s.photo,
                s.status
            FROM service_staff_accounts a
            JOIN society_service_staff s ON s.id = a.staff_id
            WHERE LOWER(a.username) = ?
                AND EXISTS (SELECT 1 FROM sentinel_society_records own_profile
                    WHERE own_profile.table_name='society_service_staff'
                      AND own_profile.record_key=CAST(s.id AS TEXT)
                      AND own_profile.society_id=?)
                AND EXISTS (SELECT 1 FROM sentinel_society_records own_account
                    WHERE own_account.table_name='service_staff_accounts'
                      AND own_account.record_key=CAST(a.id AS TEXT)
                      AND own_account.society_id=?)
            LIMIT 1
        """, (username, society_id, society_id))

        row = cursor.fetchone()
        if row is None:
            return None

        account_id = row[0]
        account_status = _clean_text(row[5]).upper()
        staff_status = _clean_text(row[13]).upper()

        if account_status != "ACTIVE" or staff_status != "ACTIVE":
            return None

        if not verify_password(password, row[3]):
            failed_attempts = int(row[6] or 0) + 1
            new_status = (
                "INACTIVE"
                if failed_attempts >= MAX_FAILED_ATTEMPTS
                else "ACTIVE"
            )
            cursor.execute("""
                UPDATE service_staff_accounts
                SET failed_attempts = ?,
                    account_status = ?,
                    updated_time = datetime('now', 'localtime')
                WHERE id = ?
            """, (failed_attempts, new_status, account_id))
            conn.commit()
            return None

        cursor.execute("""
            UPDATE service_staff_accounts
            SET failed_attempts = 0,
                last_login = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (account_id,))
        conn.commit()

        return {
            "account_id": account_id,
            "id": row[1],
            "staff_id": row[1],
            "username": row[2],
            "role": row[4],
            "account_status": row[5],
            "name": row[7],
            "staff_type": row[8],
            "phone": row[9],
            "email": row[10],
            "skills": row[11],
            "photo": row[12],
            "status": row[13],
        }
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_service_staff_account(staff_id):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        society_id = begin_account_scope(conn)
        scoped_account_id = owned_account_id(conn, society_id, 'service_staff_accounts', staff_id)
        if scoped_account_id is None:
            return None
        cursor.execute("""
            SELECT
                a.id,
                a.staff_id,
                a.username,
                a.role,
                a.account_status,
                a.failed_attempts,
                a.created_time,
                a.updated_time,
                a.last_login,
                s.name,
                s.staff_type,
                s.status
            FROM service_staff_accounts a
            JOIN society_service_staff s ON s.id = a.staff_id
            WHERE a.staff_id = ?
        """, (staff_id,))
        return cursor.fetchone()
    finally:
        conn.close()


def get_all_service_staff_accounts():
    conn = get_connection()
    cursor = conn.cursor()
    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return []
        condition = account_scope_condition("service_staff_accounts")
        cursor.execute(f"""
            SELECT
                a.id,
                a.staff_id,
                a.username,
                a.role,
                a.account_status,
                a.failed_attempts,
                a.created_time,
                a.updated_time,
                a.last_login,
                s.name,
                s.staff_type,
                s.status
            FROM service_staff_accounts a
            JOIN society_service_staff s ON s.id = a.staff_id
            WHERE {condition}
            ORDER BY s.staff_type COLLATE NOCASE, s.name COLLATE NOCASE
        """, (society_id, society_id))
        return cursor.fetchall()
    finally:
        conn.close()


def reset_service_staff_password(staff_id, new_password):
    password_hash = hash_password(new_password)

    conn = get_connection()
    cursor = conn.cursor()
    try:
        society_id = begin_account_scope(conn)
        scoped_account_id = owned_account_id(conn, society_id, 'service_staff_accounts', staff_id)
        if scoped_account_id is None:
            return False
        cursor.execute("""
            UPDATE service_staff_accounts
            SET password_hash = ?,
                failed_attempts = 0,
                updated_time = datetime('now', 'localtime')
            WHERE staff_id = ?
        """, (password_hash, staff_id))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def set_service_staff_account_status(staff_id, status):
    status = _clean_text(status).upper()
    if status not in ACCOUNT_STATUSES:
        raise ValueError("Account status must be ACTIVE or INACTIVE.")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        society_id = begin_account_scope(conn)
        scoped_account_id = owned_account_id(conn, society_id, 'service_staff_accounts', staff_id)
        if scoped_account_id is None:
            return False
        cursor.execute("""
            UPDATE service_staff_accounts
            SET account_status = ?,
                failed_attempts = CASE WHEN ? = 'ACTIVE' THEN 0
                                       ELSE failed_attempts END,
                updated_time = datetime('now', 'localtime')
            WHERE staff_id = ?
        """, (status, status, staff_id))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def activate_service_staff_account(staff_id):
    return set_service_staff_account_status(staff_id, "ACTIVE")


def deactivate_service_staff_account(staff_id):
    return set_service_staff_account_status(staff_id, "INACTIVE")


def delete_service_staff_account(staff_id):
    conn = get_connection()
    cursor = conn.cursor()
    try:
        society_id = begin_account_scope(conn)
        scoped_account_id = owned_account_id(conn, society_id, 'service_staff_accounts', staff_id)
        if scoped_account_id is None:
            return False
        cursor.execute(
            "DELETE FROM service_staff_accounts WHERE staff_id = ?",
            (staff_id,),
        )
        changed = cursor.rowcount
        remove_account_ownership(conn, society_id, 'service_staff_accounts', scoped_account_id)
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def service_staff_account_counts():
    conn = get_connection()
    cursor = conn.cursor()
    try:
        society_id = begin_account_scope(conn)
        if society_id is None:
            return {'ALL': 0, 'ACTIVE': 0, 'INACTIVE': 0, 'LOCKED': 0}
        condition = account_scope_condition('service_staff_accounts', 'service_staff_accounts')
        cursor.execute(f"""
            SELECT
                COUNT(*),
                SUM(CASE WHEN UPPER(account_status) = 'ACTIVE' THEN 1 ELSE 0 END),
                SUM(CASE WHEN UPPER(account_status) = 'INACTIVE' THEN 1 ELSE 0 END),
                SUM(CASE WHEN COALESCE(failed_attempts, 0) >= ? THEN 1 ELSE 0 END)
            FROM service_staff_accounts
            WHERE {condition}
        """, (MAX_FAILED_ATTEMPTS, society_id, society_id))
        row = cursor.fetchone() or (0, 0, 0, 0)
        return {
            "ALL": int(row[0] or 0),
            "ACTIVE": int(row[1] or 0),
            "INACTIVE": int(row[2] or 0),
            "LOCKED": int(row[3] or 0),
        }
    finally:
        conn.close()


# Compatibility aliases for shorter names used by portal code.
create_staff_account = create_service_staff_account
verify_staff_login = verify_service_staff_login
reset_staff_password = reset_service_staff_password
