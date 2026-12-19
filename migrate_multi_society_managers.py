"""Safely migrate the local Sentinel DB to allow multiple Manager accounts.

Run from the Sentinel-APP project root, with the application closed:
    .\\venv\\Scripts\\python.exe migrate_multi_society_managers.py --confirm

A timestamped copy of society.db is created before any schema changes.
This script only removes the installation-wide UNIQUE singleton_key constraint;
it does not enable multi-society portal access or complete data isolation.
"""
import argparse
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / "society.db"


def migrate(database_path=DEFAULT_DB, confirm=False):
    path = Path(database_path).resolve()
    if not confirm:
        raise RuntimeError("No changes made. Re-run with --confirm after closing Sentinel AI and reviewing the database backup plan.")
    if not path.is_file():
        raise FileNotFoundError(f"Database not found: {path}")

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = path.with_name(f"{path.stem}_before_manager_migration_{timestamp}{path.suffix}")
    shutil.copy2(path, backup)

    conn = sqlite3.connect(path, timeout=30)
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute("BEGIN IMMEDIATE")
        info = conn.execute("PRAGMA table_info(society_admins)").fetchall()
        if not info:
            raise RuntimeError("society_admins table does not exist; refusing migration.")

        unique_singleton = False
        for idx in conn.execute("PRAGMA index_list(society_admins)").fetchall():
            if idx[2]:
                index_columns = [r[2] for r in conn.execute(
                    f"PRAGMA index_info('{idx[1]}')").fetchall()]
                if index_columns == ["singleton_key"]:
                    unique_singleton = True
                    break
        if not unique_singleton:
            conn.rollback()
            return {"status": "ALREADY_MIGRATED", "database": str(path), "backup": str(backup)}

        columns = [r[1] for r in info]
        expected = ["id", "singleton_key", "full_name", "username", "email", "phone",
                    "password_hash", "role", "account_status", "failed_attempts",
                    "created_time", "updated_time", "last_login"]
        if not set(expected).issubset(columns):
            raise RuntimeError("Unexpected society_admins schema; backup retained and migration aborted.")

        conn.execute("""CREATE TABLE society_admins__multi(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            singleton_key INTEGER NOT NULL DEFAULT 1,
            full_name TEXT NOT NULL,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            email TEXT UNIQUE COLLATE NOCASE,
            phone TEXT,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'SOCIETY_MANAGER',
            account_status TEXT NOT NULL DEFAULT 'ACTIVE',
            failed_attempts INTEGER NOT NULL DEFAULT 0,
            created_time TEXT DEFAULT (datetime('now','localtime')),
            updated_time TEXT,
            last_login TEXT)""")
        joined = ",".join(expected)
        conn.execute(f"INSERT INTO society_admins__multi({joined}) SELECT {joined} FROM society_admins")
        conn.execute("DROP TABLE society_admins")
        conn.execute("ALTER TABLE society_admins__multi RENAME TO society_admins")
        conn.commit()
        conn.execute("PRAGMA foreign_keys=ON")
        bad = conn.execute("PRAGMA foreign_key_check").fetchone()
        if bad:
            raise RuntimeError(f"Foreign-key check failed after migration: {bad}; backup retained at {backup}")
        return {"status": "MIGRATED", "database": str(path), "backup": str(backup)}
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm", action="store_true", help="confirm schema migration after closing the app")
    parser.add_argument("--database", type=Path, default=DEFAULT_DB, help="optional database file path")
    args = parser.parse_args()
    print(migrate(args.database, confirm=args.confirm))
