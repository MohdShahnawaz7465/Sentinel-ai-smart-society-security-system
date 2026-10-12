"""Snapshot registration ownership; shared model/files remain single-society only."""
from database.society_session import begin_account_scope
from database.visit_scope import legacy_available


def begin_unknown_registration(conn):
    sid = begin_account_scope(conn)
    if sid is None:
        raise PermissionError('Select an active society before unknown registration.')
    if not legacy_available(conn, sid):
        raise PermissionError('Unknown snapshot registration requires isolated model and file storage before multiple societies can use it.')
    return sid


def require_snapshot(conn, sid, image_path, bind=False):
    if not image_path:
        raise ValueError('Unknown snapshot path is required.')
    rows = conn.execute('SELECT id,status FROM unknown_logs WHERE image_path=?', (image_path,)).fetchall()
    if not rows:
        raise PermissionError('Snapshot is unavailable in the selected society.')
    # All rows sharing this file must belong to this society before it is moved.
    for key, status in rows:
        owner = conn.execute("SELECT society_id FROM sentinel_society_records WHERE table_name='unknown_logs' AND record_key=?", (str(key),)).fetchone()
        if (owner and owner[0] != sid) or (not owner and not legacy_available(conn, sid)):
            raise PermissionError('Snapshot has unverified or foreign society ownership.')
        if str(status or 'Pending').strip().upper() not in ('PENDING', 'REVIEWED'):
            raise ValueError('This unknown snapshot has already been processed.')
    if bind:
        for key, _ in rows:
            conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('unknown_logs',?,?)", (str(key), sid))
    return [row[0] for row in rows]


def require_visitor(conn, sid, visitor_id):
    row = conn.execute('''SELECT visitors.id FROM visitors
        JOIN sentinel_society_records owner ON owner.table_name='visitors'
         AND owner.record_key=CAST(visitors.id AS TEXT)
        WHERE visitors.id=? AND owner.society_id=?''', (visitor_id, sid)).fetchone()
    if not row:
        raise PermissionError('Visitor is unavailable in the selected society.')


def require_face_rows(conn, sid, visitor_id):
    rows = conn.execute("SELECT id FROM face_registry WHERE LOWER(person_type)='visitor' AND person_id=?", (visitor_id,)).fetchall()
    for (key,) in rows:
        owner = conn.execute("SELECT society_id FROM sentinel_society_records WHERE table_name='face_registry' AND record_key=?", (str(key),)).fetchone()
        if (owner and owner[0] != sid) or (not owner and not legacy_available(conn, sid)):
            raise PermissionError('Face registry ownership does not match the visitor.')
    return [row[0] for row in rows]
