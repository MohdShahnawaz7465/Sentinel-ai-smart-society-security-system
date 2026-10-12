"""Unknown audit ownership; missing mappings bridge only one active legacy society."""
from database.society_session import begin_account_scope, get_current_society
from database.visit_scope import legacy_available


def unknown_condition():
    sid = get_current_society()
    if type(sid) is not int or sid < 1:
        return '0'
    # The only interpolation is a validated integer, never caller text.
    return f"""EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id={sid} AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
              WHERE owner.table_name='unknown_logs'
                AND owner.record_key=CAST(unknown_logs.id AS TEXT)
                AND owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
              AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
                  WHERE any_owner.table_name='unknown_logs'
                    AND any_owner.record_key=CAST(unknown_logs.id AS TEXT)))))"""


def begin_unknown_record(conn, log_id):
    sid = begin_account_scope(conn)
    if sid is None:
        return None
    row = conn.execute('SELECT id FROM unknown_logs WHERE id=? AND '+unknown_condition(), (log_id,)).fetchone()
    if row is None:
        return None
    conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('unknown_logs',?,?)", (str(log_id), sid))
    return sid


def begin_unknown_capture(conn):
    sid = begin_account_scope(conn)
    if sid is None:
        raise PermissionError('Select an active society before saving camera evidence.')
    if not legacy_available(conn, sid):
        raise PermissionError('Camera evidence storage requires model and file isolation before multiple societies are enabled.')
    return sid


def map_unknown(conn, society_id, log_id):
    conn.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)',
                 ('unknown_logs', str(log_id), society_id))


def snapshot_available_on(conn, image_path):
    if not image_path:
        return False
    rows = conn.execute('SELECT id FROM unknown_logs WHERE image_path=?', (image_path,)).fetchall()
    if not rows:
        return False
    # A path shared with a foreign/unowned record must never open its file.
    return all(conn.execute('SELECT 1 FROM unknown_logs WHERE id=? AND '+unknown_condition(),
                            (row[0],)).fetchone() is not None for row in rows)
