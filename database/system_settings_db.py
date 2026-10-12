"""Manager-controlled settings, safe backups and data exports."""

from __future__ import annotations

import csv
import hashlib
import os
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

from database.create_database import get_connection


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATABASE_PATH = PROJECT_ROOT / "society.db"
BACKUP_DIRECTORY = PROJECT_ROOT / "backups"
EXPORT_DIRECTORY = PROJECT_ROOT / "exports"

DEFAULT_SETTINGS = {
    "society_name": ("Sentinel Smart Society", "GENERAL", "Society display name"),
    "society_address": ("", "GENERAL", "Society postal address"),
    "manager_contact": ("", "CONTACT", "Manager contact number"),
    "security_contact": ("", "CONTACT", "Security desk contact number"),
    "emergency_contact": ("112", "CONTACT", "Primary emergency contact"),
    "main_gate_name": ("Main Gate", "SECURITY", "Primary society gate"),
    "recognition_threshold": ("55", "AI", "LBPH recognition distance threshold"),
    "unknown_capture_cooldown": ("30", "AI", "Seconds between unknown snapshots"),
    "visitor_approval_required": ("YES", "SECURITY", "Require resident approval for visitors"),
    "backup_retention_days": ("30", "BACKUP", "Recommended backup retention period"),
}

EXPORT_TABLES = (
    "residents",
    "family_members",
    "visitors",
    "visit_logs",
    "face_logs",
    "security_events",
    "society_complaints",
    "maintenance_bills",
    "maintenance_payments",
    "emergency_sos_requests",
    "security_staff_activity_logs",
    "admin_activity_logs",
    "society_announcements",
    "society_meetings",
    "society_documents",
)


def _ensure_tables():
    conn = get_connection()
    try:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS system_settings(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                setting_key TEXT NOT NULL UNIQUE,
                setting_value TEXT,
                category TEXT NOT NULL DEFAULT 'GENERAL',
                description TEXT,
                updated_by INTEGER,
                updated_by_name TEXT,
                updated_time TEXT DEFAULT (datetime('now', 'localtime'))
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS database_backups(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                backup_name TEXT NOT NULL,
                backup_path TEXT NOT NULL,
                file_size INTEGER NOT NULL DEFAULT 0,
                checksum_sha256 TEXT,
                backup_status TEXT NOT NULL DEFAULT 'COMPLETED',
                created_by INTEGER,
                created_by_name TEXT,
                created_time TEXT DEFAULT (datetime('now', 'localtime'))
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_system_settings_category ON system_settings(category)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_database_backups_time ON database_backups(created_time)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_database_backups_status ON database_backups(backup_status)")
        for key, (value, category, description) in DEFAULT_SETTINGS.items():
            conn.execute(
                """INSERT OR IGNORE INTO system_settings(
                       setting_key, setting_value, category, description
                   ) VALUES (?, ?, ?, ?)""",
                (key, value, category, description),
            )
        conn.commit()
    finally:
        conn.close()


def get_system_settings():
    _ensure_tables()
    conn = get_connection()
    try:
        rows = conn.execute(
            """SELECT setting_key, setting_value, category, description,
                      updated_by, updated_by_name, updated_time
               FROM system_settings
               ORDER BY category, setting_key"""
        ).fetchall()
        return {
            row[0]: {
                "value": row[1] or "",
                "category": row[2] or "GENERAL",
                "description": row[3] or "",
                "updated_by": row[4],
                "updated_by_name": row[5] or "",
                "updated_time": row[6] or "",
            }
            for row in rows
        }
    finally:
        conn.close()


def get_setting(setting_key, default=None):
    settings = get_system_settings()
    return settings.get(str(setting_key), {}).get("value", default)


def _validate_settings(values):
    cleaned = {str(key).strip(): str(value or "").strip() for key, value in values.items()}
    try:
        threshold = float(cleaned.get("recognition_threshold", "55"))
        cooldown = int(cleaned.get("unknown_capture_cooldown", "30"))
        retention = int(cleaned.get("backup_retention_days", "30"))
    except ValueError as error:
        raise ValueError("Threshold, cooldown and retention must be numeric.") from error
    if not 1 <= threshold <= 200:
        raise ValueError("Recognition threshold must be between 1 and 200.")
    if not 1 <= cooldown <= 3600:
        raise ValueError("Unknown capture cooldown must be between 1 and 3600 seconds.")
    if not 1 <= retention <= 3650:
        raise ValueError("Backup retention must be between 1 and 3650 days.")
    approval = cleaned.get("visitor_approval_required", "YES").upper()
    if approval not in {"YES", "NO"}:
        raise ValueError("Visitor approval must be YES or NO.")
    cleaned["visitor_approval_required"] = approval
    return cleaned


def update_system_settings(values, manager_id=None, manager_name=""):
    _ensure_tables()
    cleaned = _validate_settings(values)
    conn = get_connection()
    try:
        for key, value in cleaned.items():
            default = DEFAULT_SETTINGS.get(key, ("", "GENERAL", ""))
            conn.execute(
                """INSERT INTO system_settings(
                       setting_key, setting_value, category, description,
                       updated_by, updated_by_name, updated_time
                   ) VALUES (?, ?, ?, ?, ?, ?, datetime('now','localtime'))
                   ON CONFLICT(setting_key) DO UPDATE SET
                       setting_value=excluded.setting_value,
                       category=excluded.category,
                       description=excluded.description,
                       updated_by=excluded.updated_by,
                       updated_by_name=excluded.updated_by_name,
                       updated_time=excluded.updated_time""",
                (key, value, default[1], default[2], manager_id, manager_name),
            )
        conn.commit()
        return len(cleaned)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _sha256(file_path):
    digest = hashlib.sha256()
    with open(file_path, "rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_database_backup(manager_id=None, manager_name="", destination_directory=None):
    """Create a consistent SQLite backup without modifying the live database."""
    _ensure_tables()
    target_directory = Path(destination_directory) if destination_directory else BACKUP_DIRECTORY
    target_directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    backup_name = f"society_backup_{timestamp}.db"
    backup_path = target_directory / backup_name

    source = sqlite3.connect(str(DATABASE_PATH), timeout=30)
    destination = sqlite3.connect(str(backup_path), timeout=30)
    try:
        source.backup(destination)
    except Exception:
        destination.close()
        source.close()
        if backup_path.exists():
            backup_path.unlink()
        raise
    else:
        destination.close()
        source.close()

    check = sqlite3.connect(str(backup_path))
    try:
        integrity = check.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        check.close()
    if str(integrity).lower() != "ok":
        backup_path.unlink(missing_ok=True)
        raise RuntimeError(f"Backup integrity check failed: {integrity}")

    size = backup_path.stat().st_size
    checksum = _sha256(backup_path)
    conn = get_connection()
    try:
        cursor = conn.execute(
            """INSERT INTO database_backups(
                   backup_name, backup_path, file_size, checksum_sha256,
                   backup_status, created_by, created_by_name
               ) VALUES (?, ?, ?, ?, 'COMPLETED', ?, ?)""",
            (backup_name, str(backup_path), size, checksum, manager_id, manager_name),
        )
        backup_id = cursor.lastrowid
        conn.commit()
    finally:
        conn.close()
    return {
        "id": backup_id,
        "backup_name": backup_name,
        "backup_path": str(backup_path),
        "file_size": size,
        "checksum_sha256": checksum,
        "integrity": integrity,
    }


def get_backup_history(limit=100):
    _ensure_tables()
    conn = get_connection()
    try:
        rows = conn.execute(
            """SELECT id, backup_name, backup_path, file_size,
                      checksum_sha256, backup_status, created_by,
                      created_by_name, created_time
               FROM database_backups ORDER BY id DESC LIMIT ?""",
            (max(1, int(limit)),),
        ).fetchall()
        return [
            {
                "id": row[0], "backup_name": row[1], "backup_path": row[2],
                "file_size": int(row[3] or 0), "checksum_sha256": row[4] or "",
                "backup_status": row[5] or "", "created_by": row[6],
                "created_by_name": row[7] or "", "created_time": row[8] or "",
                "file_exists": Path(row[2]).is_file() if row[2] else False,
            }
            for row in rows
        ]
    finally:
        conn.close()


def export_society_data(manager_id=None, manager_name="", output_path=None):
    """Export approved operational tables to CSV files inside one ZIP archive."""
    EXPORT_DIRECTORY.mkdir(parents=True, exist_ok=True)
    if output_path:
        archive_path = Path(output_path)
    else:
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        archive_path = EXPORT_DIRECTORY / f"sentinel_data_export_{timestamp}.zip"
    archive_path.parent.mkdir(parents=True, exist_ok=True)

    conn = get_connection()
    exported = []
    try:
        available = {
            row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }
        with tempfile.TemporaryDirectory(prefix="sentinel_export_") as temp_dir:
            temp_path = Path(temp_dir)
            for table in EXPORT_TABLES:
                if table not in available:
                    continue
                cursor = conn.execute(f'SELECT * FROM "{table}"')
                columns = [item[0] for item in cursor.description]
                csv_path = temp_path / f"{table}.csv"
                with open(csv_path, "w", newline="", encoding="utf-8-sig") as file:
                    writer = csv.writer(file)
                    writer.writerow(columns)
                    writer.writerows(cursor.fetchall())
                exported.append(table)
            manifest = temp_path / "export_manifest.txt"
            manifest.write_text(
                "Sentinel AI data export\n"
                f"Generated: {datetime.now():%Y-%m-%d %H:%M:%S}\n"
                f"Manager: {manager_name or manager_id or '-'}\n"
                f"Tables: {', '.join(exported)}\n",
                encoding="utf-8",
            )
            with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
                for file_path in sorted(temp_path.iterdir()):
                    archive.write(file_path, file_path.name)
    finally:
        conn.close()
    return {
        "export_path": str(archive_path),
        "tables": exported,
        "file_size": archive_path.stat().st_size,
    }


def system_settings_counts():
    _ensure_tables()
    conn = get_connection()
    try:
        return {
            "SETTINGS": conn.execute("SELECT COUNT(*) FROM system_settings").fetchone()[0],
            "BACKUPS": conn.execute("SELECT COUNT(*) FROM database_backups").fetchone()[0],
            "BACKUP_FILES_AVAILABLE": sum(1 for item in get_backup_history() if item["file_exists"]),
        }
    finally:
        conn.close()
