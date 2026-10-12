"""Society Manager authentication and audit database helpers.

Project destination:
    database/society_admin_account_db.py

The legacy setup supports one primary Society Manager account. Passwords are
stored with salted PBKDF2-SHA256 hashes and are never stored as plain text.
"""

import hashlib
import hmac
import secrets

from database.create_database import get_connection
from database.society_session import (get_current_society, begin_account_scope,
    set_current_society, clear_current_society)
from database.manager_scope import (manager_condition, begin_manager_write,
    require_activity_actor, map_manager_activity)
from database.staff_work_scope import require_work_manager


PBKDF2_ALGORITHM = "sha256"
PBKDF2_ITERATIONS = 310_000
PASSWORD_SCHEME = "pbkdf2_sha256"
MAX_FAILED_ATTEMPTS = 5
_active_admin_session = None
_active_admin_society = None

ADMIN_COLUMNS = """
    id,
    full_name,
    username,
    email,
    phone,
    role,
    account_status,
    failed_attempts,
    created_time,
    updated_time,
    last_login
"""


# ==========================================================
# NORMALISATION AND VALIDATION
# ==========================================================

def _clean(value):
    return str(value or "").strip()


def validate_admin_password(password):
    """Return ``(valid, message)`` for a proposed manager password."""
    password = str(password or "")

    if len(password) < 8:
        return False, "Password must contain at least 8 characters."
    if not any(character.isupper() for character in password):
        return False, "Password must contain an uppercase letter."
    if not any(character.islower() for character in password):
        return False, "Password must contain a lowercase letter."
    if not any(character.isdigit() for character in password):
        return False, "Password must contain a number."
    if not any(not character.isalnum() for character in password):
        return False, "Password must contain a special character."

    return True, "Password is valid."


# ==========================================================
# PASSWORD SECURITY
# ==========================================================

def hash_admin_password(password):
    """Create a salted PBKDF2-SHA256 password representation."""
    valid, message = validate_admin_password(password)
    if not valid:
        raise ValueError(message)

    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        PBKDF2_ALGORITHM,
        str(password).encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()

    return (
        f"{PASSWORD_SCHEME}$"
        f"{PBKDF2_ITERATIONS}$"
        f"{salt}$"
        f"{digest}"
    )


def verify_admin_password(password, stored_password):
    """Safely compare a password with its stored PBKDF2 representation."""
    try:
        scheme, iterations_text, salt, expected_digest = (
            str(stored_password).split("$", 3)
        )
        if scheme != PASSWORD_SCHEME:
            return False

        iterations = int(iterations_text)
        calculated_digest = hashlib.pbkdf2_hmac(
            PBKDF2_ALGORITHM,
            str(password or "").encode("utf-8"),
            salt.encode("utf-8"),
            iterations,
        ).hex()

        return hmac.compare_digest(calculated_digest, expected_digest)
    except (AttributeError, TypeError, ValueError):
        return False


# ==========================================================
# ADMIN AUDIT LOG
# ==========================================================

def log_admin_activity(
    admin_id,
    action_type,
    action_details="",
    target_type=None,
    target_id=None,
    result="SUCCESS",
    admin_name=None,
):
    """Atomically write one owned Society Manager audit entry and its mapping."""
    conn = get_connection()
    try:
        begin_manager_write(conn)
        activity_id = _log_admin_activity_on(conn, admin_id, action_type, action_details,
                                             target_type, target_id, result, admin_name)
        conn.commit()
        return activity_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _log_admin_activity_on(conn, admin_id, action_type, action_details="", target_type=None,
                           target_id=None, result="SUCCESS", admin_name=None):
    require_activity_actor(conn, admin_id)
    action_type = _clean(action_type).upper()
    result = _clean(result or "SUCCESS").upper()
    if not action_type:
        raise ValueError("Admin action type is required.")
    cursor = conn.cursor()
    name_snapshot = _clean(admin_name)
    if not name_snapshot and admin_id is not None:
        row = cursor.execute(
            f"SELECT full_name FROM society_admins WHERE id = ? AND {manager_condition()}",
            (admin_id,),
        ).fetchone()
        if row:
            name_snapshot = row[0]

    cursor.execute("""
        INSERT INTO admin_activity_logs(
            admin_id,
            admin_name,
            action_type,
            action_details,
            target_type,
            target_id,
            result,
            event_time
        )
        VALUES (
            ?, ?, ?, ?, ?, ?, ?,
            datetime('now', 'localtime')
        )
    """, (
        admin_id,
        name_snapshot or None,
        action_type,
        _clean(action_details),
        _clean(target_type) or None,
        target_id,
        result,
    ))

    activity_id = cursor.lastrowid
    map_manager_activity(conn, activity_id)
    return activity_id


def set_active_admin_session(admin_session):
    """Store a live, active Manager identity bound to the selected society."""
    global _active_admin_session, _active_admin_society
    clear_active_admin_session()
    if not isinstance(admin_session, (tuple, list)) or len(admin_session) < 7:
        return None
    conn = get_connection()
    try:
        conn.execute('BEGIN')
        require_work_manager(conn, admin_session[0])
        row = conn.execute("SELECT id,full_name,username,email,phone,role,account_status FROM society_admins WHERE id=?",
                           (admin_session[0],)).fetchone()
        _active_admin_session = tuple(row)
        _active_admin_society = get_current_society()
        return _active_admin_session
    except (PermissionError, TypeError, ValueError):
        return None
    finally:
        conn.close()


def clear_active_admin_session():
    """Clear the process-local Manager audit identity and its society binding."""
    global _active_admin_session, _active_admin_society
    _active_admin_session = None
    _active_admin_society = None


def get_active_admin_session():
    if not _active_admin_session or _active_admin_society != get_current_society():
        return None
    conn = get_connection()
    try:
        conn.execute('BEGIN')
        require_work_manager(conn, _active_admin_session[0])
        row = conn.execute("SELECT id,full_name,username,email,phone,role,account_status FROM society_admins WHERE id=?",
                           (_active_admin_session[0],)).fetchone()
        return tuple(row)
    except PermissionError:
        return None
    finally:
        conn.close()


def log_current_admin_activity(
    action_type,
    action_details="",
    target_type=None,
    target_id=None,
    result="SUCCESS",
):
    """Log an action for the currently authenticated Society Manager."""
    session = get_active_admin_session()

    if not session:
        return None

    return log_admin_activity(
        admin_id=session[0],
        admin_name=session[1],
        action_type=action_type,
        action_details=action_details,
        target_type=target_type,
        target_id=target_id,
        result=result,
    )


def safe_log_current_admin_activity(*args, **kwargs):
    """Audit a Manager action without breaking its primary operation."""
    try:
        return log_current_admin_activity(*args, **kwargs)
    except Exception as error:
        print("Manager activity logging error:", error)
        return None


# ==========================================================
# CREATE THE SINGLE MANAGER ACCOUNT
# ==========================================================

def create_society_admin(
    full_name,
    username,
    password,
    email="",
    phone="",
):
    """Create the one primary manager and return ``(status, value)``."""
    full_name = _clean(full_name)
    username = _clean(username)
    email = _clean(email)
    phone = _clean(phone)

    if not full_name:
        return "INVALID", "Manager name is required."
    if len(username) < 4:
        return "INVALID", "Username must contain at least 4 characters."

    valid, message = validate_admin_password(password)
    if not valid:
        return "INVALID", message

    conn = get_connection()
    cursor = conn.cursor()

    bootstrap_context = False
    try:
        conn.execute('BEGIN IMMEDIATE')
        sid = get_current_society()
        if sid is None:
            # Initial installation has no Manager and no configured Society PIN.
            # This bootstrap is limited to the sole migrated active society.
            rows = conn.execute('SELECT id,is_legacy,status FROM sentinel_societies').fetchall()
            exists = conn.execute('SELECT 1 FROM society_admins LIMIT 1').fetchone()
            if exists or len(rows) != 1 or tuple(rows[0])[1:] != (1, 'ACTIVE'):
                return "INVALID", "Select and unlock an active society before Manager setup."
            sid = rows[0][0]
            set_current_society(sid)
            bootstrap_context = True
        if not conn.execute("SELECT 1 FROM sentinel_societies WHERE id=? AND status='ACTIVE'",(sid,)).fetchone():
            return "INVALID", "Select and unlock an active society before Manager setup."
        societies = conn.execute("SELECT id,is_legacy FROM sentinel_societies").fetchall()
        if len(societies) != 1 or tuple(societies[0]) != (sid, 1):
            return "INVALID", "New society Manager registration requires the society registration workflow."
        if cursor.execute(
            "SELECT id FROM society_admins LIMIT 1"
        ).fetchone():
            return "EXISTS", "A Society Manager account already exists."

        password_hash = hash_admin_password(password)
        cursor.execute("""
            INSERT INTO society_admins(
                singleton_key,
                full_name,
                username,
                email,
                phone,
                password_hash,
                role,
                account_status,
                failed_attempts
            )
            VALUES (1, ?, ?, ?, ?, ?, 'SOCIETY_MANAGER', 'ACTIVE', 0)
        """, (
            full_name,
            username,
            email or None,
            phone or None,
            password_hash,
        ))

        admin_id = cursor.lastrowid
        conn.execute("INSERT INTO sentinel_society_managers(society_id,manager_id) VALUES(?,?)", (sid,admin_id))
        conn.execute("INSERT INTO sentinel_society_records VALUES(?,?,?)", ("society_admins",str(admin_id),sid))

        _log_admin_activity_on(
            conn,
            admin_id,
            "ACCOUNT_CREATED",
            "Primary Society Manager account created.",
            target_type="SOCIETY_ADMIN",
            target_id=admin_id,
            admin_name=full_name,
        )
        conn.commit()
        return "CREATED", admin_id

    except Exception as error:
        conn.rollback()
        if "UNIQUE constraint failed" in str(error):
            return "EXISTS", "A Society Manager account already exists."
        raise
    finally:
        conn.close()
        if bootstrap_context:
            clear_current_society()


# ==========================================================
# ACCOUNT LOOKUPS
# ==========================================================

def society_admin_exists():
    conn = get_connection()
    try:
        return conn.execute(
            f"SELECT 1 FROM society_admins WHERE {manager_condition()} LIMIT 1"
        ).fetchone() is not None
    finally:
        conn.close()


def installation_has_manager():
    """Startup routing only: reveal presence, never an account or authorization."""
    conn = get_connection()
    try:
        return conn.execute('SELECT 1 FROM society_admins LIMIT 1').fetchone() is not None
    finally:
        conn.close()


def get_society_admin(admin_id=None):
    """Return the manager profile without returning the password hash."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        if admin_id is None:
            cursor.execute(
                f"SELECT {ADMIN_COLUMNS} FROM society_admins WHERE {manager_condition()} LIMIT 1"
            )
        else:
            cursor.execute(
                f"SELECT {ADMIN_COLUMNS} FROM society_admins WHERE id = ? AND {manager_condition()}",
                (admin_id,),
            )
        return cursor.fetchone()
    finally:
        conn.close()


# ==========================================================
# VERIFY LOGIN
# ==========================================================

def verify_society_admin_login(login_value, password):
    """Return ``(status, admin_session)`` for a manager login attempt."""
    login_value = _clean(login_value)
    password = str(password or "")

    if not login_value or not password:
        return "INVALID", None

    conn = get_connection()
    cursor = conn.cursor()

    try:
        if begin_account_scope(conn) is None:
            return "INVALID_CREDENTIALS", None
        row = cursor.execute(f"""
            SELECT
                id,
                full_name,
                username,
                email,
                phone,
                password_hash,
                role,
                account_status,
                failed_attempts
            FROM society_admins
            WHERE {manager_condition()} AND (LOWER(username) = LOWER(?)
               OR LOWER(COALESCE(email, '')) = LOWER(?))
            LIMIT 1
        """, (login_value, login_value)).fetchone()

        if row is None:
            return "INVALID_CREDENTIALS", None

        admin_id = row[0]
        admin_name = row[1]
        account_status = _clean(row[7]).upper()

        if account_status != "ACTIVE":
            return account_status or "INACTIVE", None

        if not verify_admin_password(password, row[5]):
            failed_attempts = int(row[8] or 0) + 1
            next_status = (
                "LOCKED"
                if failed_attempts >= MAX_FAILED_ATTEMPTS
                else "ACTIVE"
            )
            cursor.execute("""
                UPDATE society_admins
                SET failed_attempts = ?,
                    account_status = ?,
                    updated_time = datetime('now', 'localtime')
                WHERE id = ?
            """, (failed_attempts, next_status, admin_id))
            _log_admin_activity_on(
                conn,
                admin_id,
                "LOGIN",
                f"Failed manager login attempt {failed_attempts}.",
                result="FAILED",
                admin_name=admin_name,
            )
            conn.commit()
            return (
                "LOCKED" if next_status == "LOCKED" else "INVALID_CREDENTIALS",
                None,
            )

        cursor.execute("""
            UPDATE society_admins
            SET failed_attempts = 0,
                last_login = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (admin_id,))
        admin_session = (
            row[0],
            row[1],
            row[2],
            row[3],
            row[4],
            row[6],
            row[7],
        )
        _log_admin_activity_on(
            conn,
            admin_id,
            "LOGIN",
            "Society Manager login successful.",
            admin_name=admin_name,
        )
        conn.commit()
        return "SUCCESS", admin_session
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def log_society_admin_logout(admin_session):
    if not admin_session:
        return None
    return log_admin_activity(
        admin_session[0],
        "LOGOUT",
        "Society Manager logged out.",
        admin_name=admin_session[1],
    )


# ==========================================================
# PROFILE AND ACCOUNT MAINTENANCE
# ==========================================================

def update_society_admin_profile(admin_id, full_name, username, email="", phone=""):
    full_name = _clean(full_name)
    username = _clean(username)
    email = _clean(email)
    phone = _clean(phone)

    if not full_name or len(username) < 4:
        return False

    conn = get_connection()
    cursor = conn.cursor()
    try:
        try:
            begin_manager_write(conn, admin_id, active=True)
        except PermissionError:
            return False
        cursor.execute("""
            UPDATE society_admins
            SET full_name = ?,
                username = ?,
                email = ?,
                phone = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (full_name, username, email or None, phone or None, admin_id))
        changed = cursor.rowcount
        if changed:
            _log_admin_activity_on(
                conn,
                admin_id,
                "PROFILE_UPDATE",
                "Society Manager profile updated.",
                target_type="SOCIETY_ADMIN",
                target_id=admin_id,
                admin_name=full_name,
            )
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def change_society_admin_password(admin_id, current_password, new_password):
    valid, message = validate_admin_password(new_password)
    if not valid:
        return "INVALID", message

    conn = get_connection()
    cursor = conn.cursor()
    try:
        try:
            begin_manager_write(conn, admin_id)
        except PermissionError:
            return "NOT_FOUND", None
        row = cursor.execute(
            f"SELECT full_name, password_hash FROM society_admins WHERE id = ? AND {manager_condition()}",
            (admin_id,),
        ).fetchone()
        if row is None:
            return "NOT_FOUND", None
        if not verify_admin_password(current_password, row[1]):
            return "WRONG_PASSWORD", None

        cursor.execute("""
            UPDATE society_admins
            SET password_hash = ?,
                failed_attempts = 0,
                account_status = 'ACTIVE',
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (hash_admin_password(new_password), admin_id))
        _log_admin_activity_on(
            conn,
            admin_id,
            "PASSWORD_CHANGE",
            "Society Manager changed the account password.",
            admin_name=row[0],
        )
        conn.commit()
        return "CHANGED", None
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def unlock_society_admin_account(admin_id):
    """Administrative recovery helper for a locally verified account owner."""
    conn = get_connection()
    cursor = conn.cursor()
    try:
        try:
            begin_manager_write(conn, admin_id)
        except PermissionError:
            return False
        cursor.execute("""
            UPDATE society_admins
            SET account_status = 'ACTIVE',
                failed_attempts = 0,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (admin_id,))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def set_society_admin_status(admin_id, status):
    status = _clean(status).upper()
    if status not in ("ACTIVE", "INACTIVE", "LOCKED"):
        raise ValueError("Status must be ACTIVE, INACTIVE, or LOCKED.")

    conn = get_connection()
    cursor = conn.cursor()
    try:
        try:
            begin_manager_write(conn, admin_id)
        except PermissionError:
            return False
        cursor.execute("""
            UPDATE society_admins
            SET account_status = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
        """, (status, admin_id))
        changed = cursor.rowcount
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# Compatibility aliases for concise callers.
create_admin_account = create_society_admin
verify_admin_login = verify_society_admin_login
get_admin_account = get_society_admin
update_admin_profile = update_society_admin_profile
change_admin_password = change_society_admin_password
log_admin_logout = log_society_admin_logout
