"""Society-owned profile requests with atomic submit/review operations.

Resident UI keeps validation, activity logging and notifications. Manager review
requires an active linked Manager session. Importing this module writes nothing.
"""
from contextlib import closing
from database.society_session import begin_account_scope
from database.resident_scope import owns_record
from database.society_db import _connect
from database.society_admin_account_db import get_active_admin_session


REQUEST_CONDITION = """EXISTS (SELECT 1 FROM sentinel_society_records request_owner
    WHERE request_owner.table_name='resident_update_requests'
      AND request_owner.record_key=CAST(ur.id AS TEXT) AND request_owner.society_id=?)
    AND EXISTS (SELECT 1 FROM sentinel_society_records resident_owner
      WHERE resident_owner.table_name='residents'
        AND resident_owner.record_key=CAST(ur.resident_id AS TEXT) AND resident_owner.society_id=?)"""


def request_scope(conn):
    return begin_account_scope(conn)


def _require_manager(conn, society_id):
    session = get_active_admin_session()
    if society_id is None or not session:
        raise PermissionError('An active linked Manager login is required.')
    row = conn.execute('''SELECT 1 FROM society_admins a
        JOIN sentinel_society_managers m ON m.manager_id=a.id
        WHERE a.id=? AND m.society_id=? AND m.status='ACTIVE'
          AND UPPER(a.role)='SOCIETY_MANAGER' AND UPPER(a.account_status)='ACTIVE' ''',
        (session[0],society_id)).fetchone()
    if not row:
        raise PermissionError('Manager is unavailable in the selected society.')


def submit_profile_request(conn,resident_id,phone,email,vehicle,emergency,reason):
    society_id=request_scope(conn)
    if not owns_record(conn,society_id,'residents',resident_id):
        raise PermissionError('Resident is unavailable in the selected society.')
    # Include unowned legacy pending rows to avoid silently creating duplicates.
    if conn.execute("SELECT 1 FROM resident_update_requests WHERE resident_id=? AND request_status='PENDING'",
                    (resident_id,)).fetchone():
        return None
    cursor=conn.execute('''INSERT INTO resident_update_requests(
        resident_id,phone,email,vehicle_number,emergency_contact,reason,request_status)
        VALUES(?,?,?,?,?,?,'PENDING')''',(resident_id,phone,email,vehicle,emergency,reason))
    request_id=cursor.lastrowid
    conn.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)',
                 ('resident_update_requests',str(request_id),society_id))
    return request_id


def review_profile_request(conn,request_id,resident_id,approved,rejection_reason=''):
    society_id=request_scope(conn)
    _require_manager(conn,society_id)
    if not isinstance(approved,bool):
        raise ValueError('Review decision must be a boolean.')
    if not approved and not str(rejection_reason or '').strip():
        raise ValueError('A rejection reason is required.')
    row=conn.execute(f'''SELECT ur.request_status,ur.phone,ur.email,
        ur.vehicle_number,ur.emergency_contact FROM resident_update_requests ur
        JOIN residents r ON r.id=ur.resident_id
        WHERE ur.id=? AND ur.resident_id=? AND {REQUEST_CONDITION}''',
        (request_id,resident_id,society_id,society_id)).fetchone()
    if not row or row[0]!='PENDING':
        return False
    if approved:
        # Use the current database request, not stale values supplied by UI buttons.
        conn.execute('''UPDATE residents SET phone=?,email=?,vehicle_number=?,emergency_contact=?
            WHERE id=?''',(*row[1:],resident_id))
        conn.execute("""UPDATE resident_update_requests SET request_status='APPROVED',
            reviewed_time=datetime('now','localtime'),reviewed_by='ADMIN'
            WHERE id=? AND request_status='PENDING'""",(request_id,))
    else:
        conn.execute("""UPDATE resident_update_requests SET request_status='REJECTED',
            reviewed_time=datetime('now','localtime'),reviewed_by='ADMIN',rejection_reason=?
            WHERE id=? AND request_status='PENDING'""",(str(rejection_reason).strip(),request_id))
    return True


def pending_profile_update_count(database_path=None):
    with closing(_connect(database_path)) as conn:
        society_id=request_scope(conn)
        if society_id is None:
            return 0
        return conn.execute(f'''SELECT COUNT(*) FROM resident_update_requests ur
            JOIN residents r ON r.id=ur.resident_id
            WHERE ur.request_status='PENDING' AND {REQUEST_CONDITION}''',
            (society_id,society_id)).fetchone()[0]
