"""Internal society ownership checks for resident messages and activity.

Callers retain role/session checks. A society context is not a resident login.
New child rows and their ownership must commit in one transaction.
"""
from database.society_session import begin_account_scope, get_current_society
from database.resident_scope import owns_record

TABLES = ('resident_notifications', 'resident_activity_logs')


def begin_resident_scope(conn, resident_id):
    society_id = begin_account_scope(conn)
    return society_id if owns_record(conn, society_id, 'residents', resident_id) else None


def resident_available(conn, resident_id):
    """Check an identity on the caller's connection without nesting transactions."""
    society_id = get_current_society()
    if society_id is None:
        return False
    row = conn.execute('SELECT status FROM sentinel_societies WHERE id=?', (society_id,)).fetchone()
    return bool(row and row[0] == 'ACTIVE' and owns_record(conn, society_id, 'residents', resident_id))


def owned_child_condition(table, alias=None):
    if table not in TABLES or alias not in (None, 'notification'):
        raise ValueError('Unsupported resident message scope.')
    alias = alias or table
    return f"""EXISTS (SELECT 1 FROM sentinel_society_records child_owner
        WHERE child_owner.table_name='{table}'
          AND child_owner.record_key=CAST({alias}.id AS TEXT) AND child_owner.society_id=?)
        AND EXISTS (SELECT 1 FROM residents message_resident
          JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
            AND parent_owner.record_key=CAST(message_resident.id AS TEXT)
          WHERE message_resident.id={alias}.resident_id AND parent_owner.society_id=?)"""


def map_child(conn, society_id, table, record_id):
    if table not in TABLES or society_id is None:
        raise ValueError('An active selected society is required.')
    conn.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)',
                 (table, str(record_id), society_id))


def cleanup_notification_maps(conn, society_id):
    """Delete stale notification mappings in the same deletion transaction."""
    conn.execute('''DELETE FROM sentinel_society_records
        WHERE table_name='resident_notifications' AND society_id=?
        AND NOT EXISTS (SELECT 1 FROM resident_notifications n
          WHERE CAST(n.id AS TEXT)=sentinel_society_records.record_key)''', (society_id,))


def migrate_legacy_resident_messages(database_path=None, backup_directory=None):
    """Explicitly map old messages created between earlier upgrade phases.

    Only a single active legacy society is eligible. Existing child ownership
    is never overwritten, and unowned residents are never silently claimed.
    No schema, message content, IDs or timestamps are changed.
    """
    import sqlite3
    from contextlib import closing
    from datetime import datetime
    from pathlib import Path
    from database.society_db import _connect, DATABASE_PATH

    path = Path(database_path or DATABASE_PATH).resolve()
    counts = {table: 0 for table in TABLES}
    with closing(_connect(path)) as conn:
        def legacy_society():
            rows = conn.execute('SELECT id,is_legacy,status FROM sentinel_societies').fetchall()
            if len(rows) != 1 or rows[0]['is_legacy'] != 1 or rows[0]['status'] != 'ACTIVE':
                raise ValueError('Legacy message migration requires one active legacy society.')
            return rows[0]['id']

        def missing_rows(table, society_id):
            return conn.execute(f'''SELECT message.id FROM {table} message
                JOIN residents resident ON resident.id=message.resident_id
                JOIN sentinel_society_records parent_owner ON parent_owner.table_name='residents'
                  AND parent_owner.record_key=CAST(resident.id AS TEXT) AND parent_owner.society_id=?
                WHERE NOT EXISTS (SELECT 1 FROM sentinel_society_records child_owner
                  WHERE child_owner.table_name=? AND child_owner.record_key=CAST(message.id AS TEXT))''',
                (society_id, table)).fetchall()

        society_id = legacy_society()
        if not any(missing_rows(table, society_id) for table in TABLES):
            return {'mapped': counts, 'backup': None}
        backup_dir = Path(backup_directory) if backup_directory else path.parent/'backups'
        backup_dir.mkdir(parents=True, exist_ok=True)
        backup = backup_dir/('before_resident_message_scope_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.db')
        with closing(sqlite3.connect(backup)) as destination:
            conn.backup(destination)
        try:
            conn.execute('BEGIN IMMEDIATE')
            society_id = legacy_society()
            for table in TABLES:
                for row in missing_rows(table, society_id):
                    map_child(conn, society_id, table, row['id'])
                    counts[table] += 1
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        return {'mapped': counts, 'backup': str(backup)}


if __name__ == '__main__':
    result = migrate_legacy_resident_messages()
    print('SENTINEL RESIDENT MESSAGE OWNERSHIP: READY')
    for table, count in result['mapped'].items():
        print(f'{table}: {count} legacy rows mapped')
    print('Pre-migration backup:', result['backup'] or 'Not needed; no changes')
