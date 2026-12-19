"""Manager-controlled settings, safe backups and data exports."""

from __future__ import annotations

import csv
import hashlib
import os
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from datetime import datetime
from pathlib import Path

from database.create_database import get_connection
from database.society_session import get_current_society
from database.settings_scope import (selected_society, authorize_settings,
    owned_metadata_condition, export_condition, backup_history_condition,
    checked_output_path, snapshot_table)
from uuid import uuid4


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
        conn.execute("BEGIN IMMEDIATE")
        selected=selected_society(conn)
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
        conn.execute("""CREATE TABLE IF NOT EXISTS sentinel_society_settings(
            society_id INTEGER NOT NULL, setting_key TEXT NOT NULL, setting_value TEXT,
            category TEXT NOT NULL DEFAULT 'GENERAL', description TEXT, updated_by INTEGER,
            updated_by_name TEXT, updated_time TEXT,
            PRIMARY KEY(society_id,setting_key),
            FOREIGN KEY(society_id) REFERENCES sentinel_societies(id))""")
        conn.execute("""CREATE TABLE IF NOT EXISTS sentinel_backup_scopes(
            backup_id INTEGER PRIMARY KEY, society_id INTEGER NOT NULL,
            backup_kind TEXT NOT NULL,
            FOREIGN KEY(backup_id) REFERENCES database_backups(id),
            FOREIGN KEY(society_id) REFERENCES sentinel_societies(id))""")
        if selected[3]:
            conn.execute(f"""INSERT OR IGNORE INTO sentinel_society_settings
                SELECT ?,setting_key,setting_value,category,description,updated_by,
                    updated_by_name,updated_time FROM system_settings
                WHERE ({owned_metadata_condition('system_settings')})
                  AND NOT EXISTS (SELECT 1 FROM sentinel_society_settings already
                    WHERE already.society_id=? AND already.setting_key=system_settings.setting_key)""",(selected[0],selected[0]))
        for key,(value,category,description) in DEFAULT_SETTINGS.items():
            if key=='society_name':value=selected[1]
            elif key=='society_address':value=selected[2] or ''
            if conn.execute('SELECT 1 FROM sentinel_society_settings WHERE society_id=? AND setting_key=?',(selected[0],key)).fetchone():
                continue
            conn.execute("""INSERT OR IGNORE INTO sentinel_society_settings
                (society_id,setting_key,setting_value,category,description,updated_time)
                VALUES(?,?,?,?,?,datetime('now','localtime'))""",(selected[0],key,value,category,description))
        conn.commit()
    finally:
        conn.close()


def get_system_settings():
    if get_current_society() is None:
        return {}
    _ensure_tables()
    conn = get_connection()
    try:
        selected = selected_society(conn)
        rows = conn.execute("""SELECT setting_key,setting_value,category,description,
            updated_by,updated_by_name,updated_time FROM sentinel_society_settings
            WHERE society_id=? ORDER BY category,setting_key""",(selected[0],)).fetchall()
        configured = {row[0] for row in rows}
        legacy = conn.execute(f"""SELECT setting_key,setting_value,category,description,
            updated_by,updated_by_name,updated_time FROM system_settings
            WHERE ({owned_metadata_condition('system_settings')})""").fetchall() if selected[3] else []
        for row in legacy:
            if row[0] not in configured:
                rows.append(row);configured.add(row[0])
        for key,(value,category,description) in DEFAULT_SETTINGS.items():
            if key not in configured:
                if key=='society_name':value=selected[1]
                elif key=='society_address':value=selected[2] or ''
                rows.append((key,value,category,description,None,'',''))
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
    cleaned = _validate_settings(values)
    conn = get_connection()
    try:
        authorize_settings(conn,manager_id)
    finally:
        conn.close()
    _ensure_tables()
    conn=get_connection()
    try:
        conn.execute('BEGIN IMMEDIATE')
        sid=authorize_settings(conn,manager_id)
        for key,value in cleaned.items():
            default=DEFAULT_SETTINGS.get(key,('', 'GENERAL', ''))
            conn.execute("""INSERT INTO sentinel_society_settings(
                society_id,setting_key,setting_value,category,description,
                updated_by,updated_by_name,updated_time)
                VALUES(?,?,?,?,?,?,?,datetime('now','localtime'))
                ON CONFLICT(society_id,setting_key) DO UPDATE SET
                setting_value=excluded.setting_value,category=excluded.category,
                description=excluded.description,updated_by=excluded.updated_by,
                updated_by_name=excluded.updated_by_name,updated_time=excluded.updated_time""",
                (sid,key,value,default[1],default[2],manager_id,manager_name))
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
    """Full backup for sole legacy use; operational snapshot for multi-society use."""
    conn=get_connection()
    try:
        sid=authorize_settings(conn,manager_id)
    finally:
        conn.close()
    _ensure_tables()
    target_directory=Path(destination_directory) if destination_directory else BACKUP_DIRECTORY/('society_'+str(sid))
    backup_name=f"society_{sid}_backup_{datetime.now():%Y%m%d_%H%M%S_%f}_{uuid4().hex}.db"
    backup_path=checked_output_path(target_directory/backup_name,'.db',BACKUP_DIRECTORY,EXPORT_DIRECTORY,sid)
    backup_path.parent.mkdir(parents=True,exist_ok=True)
    temporary=backup_path.with_name(backup_path.name+'.tmp')
    source=get_connection()
    try:
        source.execute('BEGIN')
        authorize_settings(source,manager_id)
        societies=source.execute('SELECT id,is_legacy FROM sentinel_societies').fetchall()
        full=len(societies)==1 and tuple(societies[0])==(sid,1)
        kind='FULL_INSTALLATION' if full else 'SOCIETY_SNAPSHOT'
        with closing(sqlite3.connect(temporary)) as destination:
            if full:
                source.backup(destination)
            else:
                for table in EXPORT_TABLES:
                    if source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(table,)).fetchone():
                        snapshot_table(source,destination,table,export_condition(source,table))
                snapshot_table(source,destination,'sentinel_society_settings','society_id='+str(sid))
                destination.execute('CREATE TABLE snapshot_metadata(society_id INTEGER,backup_kind TEXT,created_time TEXT)')
                destination.execute('INSERT INTO snapshot_metadata VALUES(?,?,?)',(sid,kind,datetime.now().isoformat()))
            destination.commit()
            integrity=destination.execute('PRAGMA integrity_check').fetchone()[0]
        if str(integrity).lower()!='ok':raise RuntimeError('Backup integrity check failed: '+str(integrity))
        size=temporary.stat().st_size;checksum=_sha256(temporary)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    finally:
        source.close()
    conn=get_connection()
    try:
        conn.execute('BEGIN IMMEDIATE')
        if authorize_settings(conn,manager_id)!=sid:raise PermissionError('Society changed during backup.')
        if full and conn.execute('SELECT COUNT(*) FROM sentinel_societies').fetchone()[0]!=1:
            raise PermissionError('Society registry changed during full backup. Retry the operation.')
        cursor=conn.execute("""INSERT INTO database_backups(backup_name,backup_path,file_size,
            checksum_sha256,backup_status,created_by,created_by_name)
            VALUES(?,?,?,?,'COMPLETED',?,?)""",(backup_name,str(backup_path),size,checksum,manager_id,manager_name))
        backup_id=cursor.lastrowid
        conn.execute("INSERT INTO sentinel_society_records VALUES('database_backups',?,?)",(str(backup_id),sid))
        conn.execute('INSERT INTO sentinel_backup_scopes VALUES(?,?,?)',(backup_id,sid,kind))
        os.replace(temporary,backup_path)
        conn.commit()
    except Exception:
        conn.rollback();temporary.unlink(missing_ok=True);backup_path.unlink(missing_ok=True)
        raise
    finally:
        conn.close()
    return {'id':backup_id,'backup_name':backup_name,'backup_path':str(backup_path),
        'file_size':size,'checksum_sha256':checksum,'integrity':integrity,'backup_kind':kind}


def get_backup_history(limit=100):
    if get_current_society() is None:return []
    _ensure_tables()
    conn = get_connection()
    try:
        selected_society(conn)
        rows = conn.execute(
            f"""SELECT id, backup_name, backup_path, file_size,
                      checksum_sha256, backup_status, created_by,
                      created_by_name, created_time
               FROM database_backups WHERE {backup_history_condition()} ORDER BY id DESC LIMIT ?""",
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
    conn=get_connection()
    try:
        conn.execute('BEGIN')
        sid=authorize_settings(conn,manager_id)
    except Exception:
        conn.close()
        raise
    if output_path:
        archive_path=Path(output_path)
    else:
        archive_path=EXPORT_DIRECTORY/('society_'+str(sid))/f"sentinel_data_export_{datetime.now():%Y%m%d_%H%M%S_%f}_{uuid4().hex}.zip"
    try:
        archive_path=checked_output_path(archive_path,'.zip',BACKUP_DIRECTORY,EXPORT_DIRECTORY,sid)
        archive_path.parent.mkdir(parents=True,exist_ok=True)
        temporary=archive_path.with_name(archive_path.name+'.'+uuid4().hex+'.tmp')
    except Exception:
        conn.close()
        raise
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
                cursor = conn.execute(f'SELECT * FROM "{table}" WHERE {export_condition(conn, table)}')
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
                f"Society ID: {sid}\n"
                f"Tables: {', '.join(exported)}\n",
                encoding="utf-8",
            )
            with zipfile.ZipFile(temporary, "w", zipfile.ZIP_DEFLATED) as archive:
                for file_path in sorted(temp_path.iterdir()):
                    archive.write(file_path, file_path.name)
        conn.close()
        conn=get_connection()
        conn.execute('BEGIN IMMEDIATE')
        if authorize_settings(conn,manager_id)!=sid:raise PermissionError('Society changed during export.')
        os.replace(temporary,archive_path)
        conn.commit()
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    finally:
        conn.close()
    return {
        "export_path": str(archive_path),
        "tables": exported,
        "file_size": archive_path.stat().st_size,
    }


def system_settings_counts():
    if get_current_society() is None:
        return {'SETTINGS':0,'BACKUPS':0,'BACKUP_FILES_AVAILABLE':0}
    settings=get_system_settings()
    history=get_backup_history(limit=2147483647)
    return {'SETTINGS':len(settings),'BACKUPS':len(history),
            'BACKUP_FILES_AVAILABLE':sum(1 for row in history if row['file_exists'])}


def require_settings_manager(manager_id):
    conn=get_connection()
    try:
        return authorize_settings(conn,manager_id)
    finally:
        conn.close()


def get_society_backup_directory(manager_id):
    sid=require_settings_manager(manager_id)
    folder=BACKUP_DIRECTORY/('society_'+str(sid))
    checked_output_path(folder/'probe.db','.db',BACKUP_DIRECTORY,EXPORT_DIRECTORY,sid)
    folder.mkdir(parents=True,exist_ok=True)
    return folder
