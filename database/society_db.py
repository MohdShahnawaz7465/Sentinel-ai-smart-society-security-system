"""Sentinel multi-society registry and PIN foundation.

This module does not change existing login screens or scope their queries yet.
Legacy records are associated with a default society through a separate
ownership map so existing columns, SELECT * results, IDs and foreign keys stay
unchanged. Phase 2 must connect society context to every data access path.

Run explicitly from the project root:
    python -m database.society_db

The command backs up society.db before its first registry migration. Importing
this module does not create files, migrate data, or select a society.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = PROJECT_ROOT / "society.db"
BACKUP_DIRECTORY = PROJECT_ROOT / "backups"
PIN_ITERATIONS = 310_000
MAX_FAILED_ATTEMPTS = 5
LOCK_SECONDS = 300
PIN_KINDS = ("SOCIETY", "CAMERA")
REGISTRY_TABLES = {
    "sentinel_societies",
    "sentinel_society_managers",
    "sentinel_society_records",
    "sentinel_pin_attempts",
    "sentinel_society_migrations",
}
PUBLIC_COLUMNS = "id, society_code, name, address, status, is_legacy, created_time"


def _connect(database_path=None):
    path = Path(database_path or DATABASE_PATH).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Existing project database not found: {path}")
    # mode=rw prevents a typo from silently creating an empty database.
    conn = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _quote_identifier(value):
    return '"' + str(value).replace('"', '""') + '"'


def _now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _validate_pin(pin):
    if not isinstance(pin, str) or not re.fullmatch(r"[0-9]{6}", pin):
        raise ValueError("PIN must contain exactly six digits, including leading zeros.")
    return pin


def _hash_pin(pin):
    pin = _validate_pin(pin)
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), PIN_ITERATIONS).hex()
    return f"pbkdf2_sha256${PIN_ITERATIONS}${salt}${digest}"


def _verify_secret(secret, stored):
    try:
        scheme, iterations, salt, expected = str(stored).split("$", 3)
        rounds = int(iterations)
        if scheme != "pbkdf2_sha256" or not 1 <= rounds <= 2_000_000:
            return False
        actual = hashlib.pbkdf2_hmac("sha256", str(secret).encode(), salt.encode(), rounds).hex()
        return hmac.compare_digest(actual, expected)
    except (TypeError, ValueError, OverflowError):
        return False


def _public(row):
    return dict(row) if row else None


def _society_id(value):
    if isinstance(value, bool):
        raise ValueError("Society ID must be a positive integer.")
    if not isinstance(value, (int, str)):
        raise ValueError("Society ID must be a positive integer.")
    try:
        number = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError("Society ID must be a positive integer.") from error
    if number <= 0:
        raise ValueError("Society ID must be a positive integer.")
    return number


def _manager_is_owner(conn, society_id, manager_id, manager_password):
    row = conn.execute(
        """
        SELECT a.password_hash
        FROM society_admins a
        JOIN sentinel_society_managers m ON m.manager_id = a.id
        JOIN sentinel_societies s ON s.id = m.society_id
        WHERE m.society_id = ? AND a.id = ? AND m.status = 'ACTIVE'
          AND UPPER(COALESCE(a.account_status, '')) = 'ACTIVE'
          AND UPPER(COALESCE(a.role, '')) = 'SOCIETY_MANAGER'
          AND s.status = 'ACTIVE'
        """,
        (society_id, manager_id),
    ).fetchone()
    return row is not None and _verify_secret(manager_password, row[0])


def initialize_societies(database_path=None, default_name="Existing Sentinel Society", backup_directory=None):
    """Idempotently associate current records with one default society.

    No business table is rebuilt, emptied or given extra columns. Ownership
    maps are migration metadata; they are NOT yet query-level access control.
    Existing dataset/model/document paths are not moved in this phase.
    """
    name = str(default_name or "").strip()
    if not name:
        raise ValueError("Default society name is required.")
    with closing(_connect(database_path)) as conn:
        existing = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sentinel_society_migrations'"
        ).fetchone()
        if existing and conn.execute(
            "SELECT 1 FROM sentinel_society_migrations WHERE migration_key='foundation_v1'"
        ).fetchone():
            row = conn.execute(f"SELECT {PUBLIC_COLUMNS} FROM sentinel_societies WHERE is_legacy=1").fetchone()
            return {"status": "ALREADY_READY", "society": _public(row), "backup_path": None}

        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("Database integrity check failed; migration cancelled.")
        if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise RuntimeError("Existing foreign-key errors must be resolved before migration.")

        backup_dir = Path(backup_directory or BACKUP_DIRECTORY)
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir / (
            "before_multi_society_" + datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".db"
        )
        with closing(sqlite3.connect(backup)) as destination:
            conn.backup(destination)

        try:
            conn.execute("BEGIN IMMEDIATE")
            statements = (
                """CREATE TABLE IF NOT EXISTS sentinel_societies(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    society_code TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    name TEXT NOT NULL,
                    address TEXT NOT NULL DEFAULT '',
                    society_pin_hash TEXT,
                    camera_pin_hash TEXT,
                    status TEXT NOT NULL DEFAULT 'ACTIVE' CHECK(status IN ('ACTIVE','INACTIVE')),
                    is_legacy INTEGER NOT NULL DEFAULT 0 CHECK(is_legacy IN (0,1)),
                    created_time TEXT NOT NULL,
                    updated_time TEXT
                )""",
                """CREATE UNIQUE INDEX IF NOT EXISTS sentinel_one_legacy_society
                    ON sentinel_societies(is_legacy) WHERE is_legacy=1""",
                """CREATE TABLE IF NOT EXISTS sentinel_society_managers(
                    society_id INTEGER NOT NULL REFERENCES sentinel_societies(id),
                    manager_id INTEGER NOT NULL REFERENCES society_admins(id),
                    status TEXT NOT NULL DEFAULT 'ACTIVE',
                    PRIMARY KEY(society_id, manager_id)
                )""",
                """CREATE TABLE IF NOT EXISTS sentinel_society_records(
                    table_name TEXT NOT NULL,
                    record_key TEXT NOT NULL,
                    society_id INTEGER NOT NULL REFERENCES sentinel_societies(id),
                    PRIMARY KEY(table_name, record_key)
                )""",
                """CREATE INDEX IF NOT EXISTS sentinel_record_society_index
                    ON sentinel_society_records(society_id, table_name)""",
                """CREATE TABLE IF NOT EXISTS sentinel_pin_attempts(
                    society_id INTEGER NOT NULL REFERENCES sentinel_societies(id),
                    pin_kind TEXT NOT NULL CHECK(pin_kind IN ('SOCIETY','CAMERA','MANAGER')),
                    failed_attempts INTEGER NOT NULL DEFAULT 0,
                    locked_until REAL NOT NULL DEFAULT 0,
                    PRIMARY KEY(society_id, pin_kind)
                )""",
                """CREATE TABLE IF NOT EXISTS sentinel_society_migrations(
                    migration_key TEXT PRIMARY KEY,
                    applied_time TEXT NOT NULL,
                    backup_path TEXT NOT NULL
                )""",
            )
            for statement in statements:
                conn.execute(statement)
            row = conn.execute("SELECT id FROM sentinel_societies WHERE is_legacy=1").fetchone()
            if row:
                legacy_id = row[0]
            else:
                cursor = conn.execute(
                    """INSERT INTO sentinel_societies(society_code,name,is_legacy,created_time)
                    VALUES(?,?,1,?)""",
                    ("SOC-" + secrets.token_hex(6).upper(), name, _now_text()),
                )
                legacy_id = cursor.lastrowid
            tables = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
            for table_row in tables:
                table_name = table_row[0]
                if table_name in REGISTRY_TABLES:
                    continue
                quoted = _quote_identifier(table_name)
                columns = conn.execute(f"PRAGMA table_info({quoted})").fetchall()
                names = {column[1] for column in columns}
                single_keys = [column[1] for column in columns if column[5]]
                key = "id" if "id" in names else single_keys[0] if len(single_keys) == 1 else None
                if key is None:
                    continue
                conn.execute(
                    f"""INSERT OR IGNORE INTO sentinel_society_records(table_name,record_key,society_id)
                    SELECT ?, CAST({_quote_identifier(key)} AS TEXT), ? FROM {quoted}""",
                    (table_name, legacy_id),
                )
            if any(row[0] == "society_admins" for row in tables):
                conn.execute(
                    """INSERT OR IGNORE INTO sentinel_society_managers(society_id,manager_id)
                    SELECT ?, id FROM society_admins
                    WHERE UPPER(COALESCE(role,''))='SOCIETY_MANAGER'""",
                    (legacy_id,),
                )
            conn.execute(
                "INSERT INTO sentinel_society_migrations VALUES('foundation_v1',?,?)",
                (_now_text(), str(backup.resolve())),
            )
            if conn.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise RuntimeError("Migration introduced a foreign-key error.")
            conn.commit()
            society = conn.execute(
                f"SELECT {PUBLIC_COLUMNS} FROM sentinel_societies WHERE id=?", (legacy_id,)
            ).fetchone()
            return {"status": "READY", "society": _public(society), "backup_path": str(backup.resolve())}
        except Exception:
            conn.rollback()
            raise


def find_societies(search="", database_path=None):
    """Public directory: return society IDs/names, never hashes or member data."""
    value = "%" + str(search or "").strip() + "%"
    with closing(_connect(database_path)) as conn:
        rows = conn.execute(
            f"""SELECT {PUBLIC_COLUMNS} FROM sentinel_societies
            WHERE status='ACTIVE' AND (name LIKE ? OR society_code LIKE ?)
            ORDER BY name,id LIMIT 100""", (value, value),
        ).fetchall()
        return [_public(row) for row in rows]


def get_society(society_id, database_path=None):
    with closing(_connect(database_path)) as conn:
        return _public(conn.execute(
            f"SELECT {PUBLIC_COLUMNS} FROM sentinel_societies WHERE id=?", (_society_id(society_id),)
        ).fetchone())


def _lock_status(conn, society_id, kind, now):
    row = conn.execute(
        "SELECT failed_attempts,locked_until FROM sentinel_pin_attempts WHERE society_id=? AND pin_kind=?",
        (society_id, kind),
    ).fetchone()
    if row and row[1] > now:
        return row[0], row[1]
    if row and row[1] and row[1] <= now:
        conn.execute(
            "DELETE FROM sentinel_pin_attempts WHERE society_id=? AND pin_kind=?", (society_id, kind)
        )
        return 0, 0
    return (row[0], 0) if row else (0, 0)


def _record_failure(conn, society_id, kind, failures, now):
    count = failures + 1
    locked_until = now + LOCK_SECONDS if count >= MAX_FAILED_ATTEMPTS else 0
    conn.execute(
        """INSERT INTO sentinel_pin_attempts VALUES(?,?,?,?)
        ON CONFLICT(society_id,pin_kind) DO UPDATE SET
        failed_attempts=excluded.failed_attempts,locked_until=excluded.locked_until""",
        (society_id, kind, count, locked_until),
    )
    return locked_until


def verify_society_pin(society_id, pin, pin_kind="SOCIETY", database_path=None):
    """Validate one PIN purpose. A success does not create a login/session.

    Lockouts persist across restarts and apply per society and PIN purpose.
    A society-wide PIN may be shared; only account permissions protect records.
    """
    society_id = _society_id(society_id)
    kind = str(pin_kind).upper()
    if kind not in PIN_KINDS:
        raise ValueError("PIN purpose must be SOCIETY or CAMERA.")
    field = "society_pin_hash" if kind == "SOCIETY" else "camera_pin_hash"
    with closing(_connect(database_path)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            f"SELECT status,{field} FROM sentinel_societies WHERE id=?", (society_id,)
        ).fetchone()
        if not row or row[0] != "ACTIVE":
            return {"status": "UNAVAILABLE"}
        if not row[1]:
            return {"status": "SETUP_REQUIRED"}
        now = time.time()
        failures, locked_until = _lock_status(conn, society_id, kind, now)
        if locked_until:
            return {"status": "LOCKED", "retry_after": max(1, int(locked_until - now) + 1)}
        valid_format = isinstance(pin, str) and re.fullmatch(r"[0-9]{6}", pin) is not None
        if valid_format and _verify_secret(pin, row[1]):
            conn.execute(
                "DELETE FROM sentinel_pin_attempts WHERE society_id=? AND pin_kind=?", (society_id, kind)
            )
            return {"status": "VERIFIED", "society_id": society_id, "pin_kind": kind}
        lock = _record_failure(conn, society_id, kind, failures, now)
        return {"status": "LOCKED" if lock else "INVALID", "attempts_remaining": max(0, MAX_FAILED_ATTEMPTS - failures - 1)}


def set_society_pins(society_id, manager_id, manager_password, society_pin, camera_pin, database_path=None):
    """Only an active linked manager with their password may set/change PINs."""
    society_id = _society_id(society_id)
    _validate_pin(society_pin)
    _validate_pin(camera_pin)
    if society_pin == camera_pin:
        raise ValueError("Society PIN and Gate Camera PIN must be different.")
    with closing(_connect(database_path)) as conn, conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute("SELECT status FROM sentinel_societies WHERE id=?", (society_id,)).fetchone()
        if not row or row[0] != "ACTIVE":
            return {"status": "UNAVAILABLE"}
        now = time.time()
        failures, locked_until = _lock_status(conn, society_id, "MANAGER", now)
        if locked_until:
            return {"status": "LOCKED"}
        if not _manager_is_owner(conn, society_id, manager_id, manager_password):
            lock = _record_failure(conn, society_id, "MANAGER", failures, now)
            return {"status": "LOCKED" if lock else "DENIED"}
        conn.execute(
            """UPDATE sentinel_societies SET society_pin_hash=?,camera_pin_hash=?,updated_time=? WHERE id=?""",
            (_hash_pin(society_pin), _hash_pin(camera_pin), _now_text(), society_id),
        )
        conn.execute("DELETE FROM sentinel_pin_attempts WHERE society_id=?", (society_id,))
        return {"status": "UPDATED"}


def get_record_society(table_name, record_key, database_path=None):
    """Read migration ownership; this alone does not authorize a data query."""
    with closing(_connect(database_path)) as conn:
        row = conn.execute(
            "SELECT society_id FROM sentinel_society_records WHERE table_name=? AND record_key=?",
            (str(table_name), str(record_key)),
        ).fetchone()
        return row[0] if row else None



def register_society_with_manager(name, address, manager_name, username,
                                  password_hash, society_pin, camera_pin,
                                  email="", phone="", database_path=None):
    """Atomically create a society, Manager account, and ownership link.

    The caller must validate/hash the Manager password using the existing
    account helper. This does not bypass the portal-isolation guard.
    """
    name, address = str(name or "").strip(), str(address or "").strip()
    manager_name, username = str(manager_name or "").strip(), str(username or "").strip()
    email, phone = str(email or "").strip(), str(phone or "").strip()
    if not name or not manager_name:
        raise ValueError("Society name and Manager name are required.")
    if len(username) < 4 or any(ch.isspace() for ch in username):
        raise ValueError("Manager username must contain at least 4 characters and no spaces.")
    if not password_hash:
        raise ValueError("A securely hashed Manager password is required.")
    society_pin, camera_pin = _validate_pin(society_pin), _validate_pin(camera_pin)
    if society_pin == camera_pin:
        raise ValueError("Society PIN and Gate Camera PIN must be different.")
    with closing(_connect(database_path)) as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            cols = {r[1] for r in conn.execute("PRAGMA table_info(society_admins)")}
            if not {"id", "singleton_key", "username", "password_hash"}.issubset(cols):
                raise RuntimeError("Manager schema is not ready for society registration.")
            for idx in conn.execute("PRAGMA index_list(society_admins)").fetchall():
                if idx[2] and [r[2] for r in conn.execute(f"PRAGMA index_info('{idx[1]}')")] == ["singleton_key"]:
                    raise RuntimeError("Database upgrade required: remove the global Manager singleton constraint first.")
            if not conn.execute("SELECT 1 FROM sentinel_societies LIMIT 1").fetchone():
                raise RuntimeError("Run the existing society foundation migration first.")
            code, now = "SOC-" + secrets.token_hex(6).upper(), _now_text()
            cur = conn.execute("""INSERT INTO sentinel_societies(
                society_code,name,address,society_pin_hash,camera_pin_hash,status,is_legacy,created_time
                ) VALUES(?,?,?,?,?,'ACTIVE',0,?)""",
                (code, name, address, _hash_pin(society_pin), _hash_pin(camera_pin), now))
            sid = cur.lastrowid
            cur = conn.execute("""INSERT INTO society_admins(
                singleton_key,full_name,username,email,phone,password_hash,role,account_status,failed_attempts
                ) VALUES(1,?,?,?,?,?,'SOCIETY_MANAGER','ACTIVE',0)""",
                (manager_name, username, email or None, phone or None, password_hash))
            mid = cur.lastrowid
            conn.execute("INSERT INTO sentinel_society_managers(society_id,manager_id,status) VALUES(?,?,'ACTIVE')", (sid, mid))
            conn.execute("INSERT INTO sentinel_society_records(table_name,record_key,society_id) VALUES('society_admins',?,?)", (str(mid), sid))
            conn.commit()
            return {"status":"CREATED", "society":{"id":sid,"society_code":code,"name":name,"address":address,"status":"ACTIVE","is_legacy":0,"created_time":now}, "manager_id":mid}
        except Exception:
            conn.rollback()
            raise


def main():
    result = initialize_societies()
    print("SENTINEL MULTI-SOCIETY FOUNDATION")
    print("Status:", result["status"])
    print("Default society:", result["society"]["name"])
    print("Society ID:", result["society"]["society_code"])
    if result["backup_path"]:
        print("Pre-migration database backup:", result["backup_path"])
    print("Existing records preserved. Portal selection and query isolation are not enabled yet.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
