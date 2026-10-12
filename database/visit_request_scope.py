"""Society and flat-owner checks for resident visitor review and Guest Passes.

The reviewer context carries the resident ID from the existing portal route;
it is not a replacement for account login. Review rechecks the active resident,
flat, visitor and request in one SQLite write transaction. Old unmapped gate
requests are accepted only with exactly one active legacy society.
"""
from contextlib import contextmanager, closing
from contextvars import ContextVar
from database.society_session import begin_account_scope, get_current_society
from database.resident_scope import owns_record
from database.society_db import _connect

_reviewer = ContextVar('sentinel_request_reviewer', default=None)


@contextmanager
def resident_request_reviewer(resident_id):
    resident_id = int(resident_id)
    if resident_id <= 0:
        raise ValueError('A valid resident ID is required.')
    token = _reviewer.set(resident_id)
    try:
        yield
    finally:
        _reviewer.reset(token)


def child_condition(table, alias):
    if (table, alias) not in (('visitor_visit_requests','req'),
                             ('guest_pass_history','guest_pass_history')):
        raise ValueError('Unsupported request scope.')
    return f"""EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records child_owner
                WHERE child_owner.table_name='{table}' AND child_owner.record_key=CAST({alias}.id AS TEXT)
                  AND child_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records other_child
                  WHERE other_child.table_name='{table}' AND other_child.record_key=CAST({alias}.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST({alias}.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records other_visitor
                  WHERE other_visitor.table_name='visitors' AND other_visitor.record_key=CAST({alias}.visitor_id AS TEXT)))))"""


def verified_resident_on(conn, resident_id, expected_flat=None):
    society_id = get_current_society()
    if not owns_record(conn, society_id, 'residents', resident_id):
        return None
    state = conn.execute('SELECT status FROM sentinel_societies WHERE id=?', (society_id,)).fetchone()
    if not state or state[0] != 'ACTIVE':
        return None
    row = conn.execute('''SELECT id,name,flat_number,phone,email,block,status
        FROM residents WHERE id=? AND LOWER(status)='active' ''', (resident_id,)).fetchone()
    if row and (expected_flat is None or str(row[2]).strip().lower()==str(expected_flat).strip().lower()):
        return row
    return None


def request_belongs_on(conn, request_id, visitor_id, resident_id, require_pending=True):
    if verified_resident_on(conn, resident_id) is None:
        return None
    query = f'''SELECT req.id,req.visitor_id,req.flat_number,req.approval_status,
        req.purpose,v.name,v.visitor_type,v.status
        FROM visitor_visit_requests req JOIN visitors v ON v.id=req.visitor_id
        JOIN residents resident ON LOWER(TRIM(resident.flat_number))=LOWER(TRIM(req.flat_number))
        WHERE req.id=? AND req.visitor_id=? AND resident.id=? AND LOWER(resident.status)='active'
          AND {child_condition('visitor_visit_requests','req')}'''
    if require_pending:
        query += " AND UPPER(req.approval_status)='PENDING'"
    return conn.execute(query+' LIMIT 1', (request_id,visitor_id,resident_id,get_current_society())).fetchone()


def require_request_review(conn, request_id, visitor_id):
    resident_id = _reviewer.get()
    if resident_id is None:
        raise PermissionError('An authenticated resident review route is required.')
    row = request_belongs_on(conn, request_id, visitor_id, resident_id)
    if row is None:
        raise ValueError('Request is unavailable, no longer pending, or belongs to another flat/society.')
    return row


def latest_request_on(conn, visitor_id):
    owner = verified_resident_on(conn, _reviewer.get())
    if owner is None:
        return None
    row = conn.execute(f'''SELECT req.id FROM visitor_visit_requests req
        WHERE req.visitor_id=? AND LOWER(TRIM(req.flat_number))=LOWER(TRIM(?))
          AND {child_condition('visitor_visit_requests','req')} ORDER BY req.id DESC LIMIT 1''',
        (visitor_id,owner[2],get_current_society())).fetchone()
    return row[0] if row else None


def pending_requests_on(conn, resident_id):
    if verified_resident_on(conn, resident_id) is None:
        return []
    return conn.execute(f'''SELECT req.id,req.visitor_id,visitor.name,visitor.phone,
        visitor.company,visitor.visitor_type,req.flat_number,req.request_time,req.approval_status,
        COALESCE(req.purpose,visitor.purpose),visitor.image_path,visitor.vehicle_number,
        visitor.id_proof,visitor.status FROM visitor_visit_requests req
        JOIN visitors visitor ON req.visitor_id=visitor.id
        JOIN residents owner ON LOWER(TRIM(owner.flat_number))=LOWER(TRIM(req.flat_number))
        WHERE owner.id=? AND LOWER(owner.status)='active' AND UPPER(req.approval_status)='PENDING'
          AND {child_condition('visitor_visit_requests','req')} ORDER BY req.id DESC''',
        (resident_id,get_current_society())).fetchall()


def active_guest_pass_on(conn, visitor_id, request_id=None):
    condition = child_condition('guest_pass_history','guest_pass_history')
    query = f'''SELECT id,qr_path,expiry_time,pass_status FROM guest_pass_history
        WHERE visitor_id=? AND UPPER(pass_status)='ACTIVE'
          AND (expiry_time IS NULL OR datetime(expiry_time)>=datetime('now','localtime'))
          AND {condition}'''
    parameters=[visitor_id,get_current_society()]
    if request_id is not None:
        query+=' AND request_id=?'; parameters.append(request_id)
    query+=f''' AND EXISTS (SELECT 1 FROM visitor_visit_requests req
        WHERE req.id=guest_pass_history.request_id AND req.visitor_id=guest_pass_history.visitor_id
          AND LOWER(TRIM(req.flat_number))=LOWER(TRIM(guest_pass_history.flat_number))
          AND UPPER(req.approval_status)='APPROVED'
          AND {child_condition('visitor_visit_requests','req')})'''
    parameters.append(get_current_society())
    return conn.execute(query+' ORDER BY id DESC LIMIT 1',parameters).fetchone()


def save_guest_pass_on(conn, visitor_id, flat_number, request_id, qr_path):
    society_id=begin_account_scope(conn)
    if society_id is None:
        raise PermissionError('Select and unlock an active society first.')
    request=conn.execute(f'''SELECT req.flat_number,req.approval_status,v.visitor_type,v.status
        FROM visitor_visit_requests req JOIN visitors v ON v.id=req.visitor_id
        WHERE req.id=? AND req.visitor_id=? AND {child_condition('visitor_visit_requests','req')}''',
        (request_id,visitor_id,society_id)).fetchone()
    if not request or str(request[0]).strip().lower()!=str(flat_number).strip().lower():
        raise ValueError('Guest Pass must match its own society, visitor, request and flat.')
    if str(request[1]).upper()!='APPROVED' or str(request[2]).lower()!='guest' or str(request[3]).lower()!='registered':
        raise ValueError('An approved request for a registered Guest is required.')
    reviewer=verified_resident_on(conn, _reviewer.get(), flat_number)
    if reviewer is None:
        raise PermissionError('Only the active owner of this flat can create its Guest Pass.')
    owner=conn.execute('''SELECT r.id FROM residents r JOIN sentinel_society_records own
        ON own.table_name='residents' AND own.record_key=CAST(r.id AS TEXT) AND own.society_id=?
        WHERE LOWER(TRIM(r.flat_number))=LOWER(TRIM(?)) AND LOWER(r.status)='active' LIMIT 1''',
        (society_id,flat_number)).fetchone()
    if not owner:
        raise ValueError('The requested flat has no active owner in this society.')
    active=active_guest_pass_on(conn,visitor_id,request_id)
    if active:
        return active[0]
    if not str(qr_path or '').strip():
        raise ValueError('Guest QR path is required.')
    conn.execute(f'''UPDATE guest_pass_history SET pass_status='EXPIRED'
        WHERE visitor_id=? AND UPPER(pass_status)='ACTIVE' AND expiry_time IS NOT NULL
          AND datetime(expiry_time)<datetime('now','localtime')
          AND {child_condition('guest_pass_history','guest_pass_history')}''',(visitor_id,society_id))
    cursor=conn.execute('''INSERT INTO guest_pass_history(visitor_id,flat_number,request_id,
        qr_path,created_time,expiry_time,pass_status) VALUES(?,?,?,?,
        datetime('now','localtime'),datetime('now','localtime','+1 day'),'ACTIVE')''',
        (visitor_id,flat_number,request_id,qr_path))
    pass_id=cursor.lastrowid
    conn.execute("INSERT INTO sentinel_society_records VALUES('guest_pass_history',?,?)",(str(pass_id),society_id))
    return pass_id


def restore_request_on(conn, request_id, visitor_id):
    society_id=begin_account_scope(conn)
    if society_id is None:
        return False
    reviewer_id=_reviewer.get()
    if reviewer_id is None or request_belongs_on(conn,request_id,visitor_id,reviewer_id,False) is None:
        raise PermissionError('Only the active request owner can restore a failed Guest approval.')
    request=conn.execute(f'''SELECT req.id FROM visitor_visit_requests req
        WHERE req.id=? AND req.visitor_id=? AND UPPER(req.approval_status)='APPROVED'
          AND {child_condition('visitor_visit_requests','req')}
          AND NOT EXISTS (SELECT 1 FROM guest_pass_history pass
            WHERE pass.request_id=req.id AND UPPER(pass.pass_status)='ACTIVE')''',
        (request_id,visitor_id,society_id)).fetchone()
    if not request:
        return False
    conn.execute('''UPDATE visitor_visit_requests SET approval_status='PENDING',approved_by=NULL,
        approval_time=NULL,rejection_reason=NULL WHERE id=? AND visitor_id=?
          AND UPPER(approval_status)='APPROVED' ''',(request_id,visitor_id))
    # A newer approved request must not be overwritten by an older QR failure.
    conn.execute('''UPDATE visitors SET approval_status='PENDING',approved_by=NULL,approval_time=NULL
        WHERE id=? AND UPPER(approval_status)='APPROVED'
          AND NOT EXISTS (SELECT 1 FROM visitor_visit_requests newer
            WHERE newer.visitor_id=? AND newer.id<>? AND UPPER(newer.approval_status)='APPROVED')''',
        (visitor_id,visitor_id,request_id))
    return True


def pending_visit_request_count(database_path=None):
    with closing(_connect(database_path)) as conn:
        society_id=begin_account_scope(conn)
        if society_id is None:
            return 0
        return conn.execute(f'''SELECT COUNT(*) FROM visitor_visit_requests req
            JOIN visitors visitor ON visitor.id=req.visitor_id
            WHERE req.approval_status='PENDING' AND {child_condition('visitor_visit_requests','req')}''',
            (society_id,)).fetchone()[0]


def create_visit_request_on(conn, visitor_id, flat_number, purpose=None):
    """Return (request ID, owner ID, created); caller commits the mapping too.

The same pending request for the same visitor/flat is reused, even concurrently.
The selected society, registration, blacklist and active flat owner are checked
under the same write transaction. Legacy optional request columns stay optional.
"""
    from database.visitor_scope import begin_visitor_scope
    from database.blacklist_scope import blacklist_condition, validate_blacklist_children
    sid=begin_visitor_scope(conn,visitor_id)
    if sid is None:
        raise PermissionError('Visitor is unavailable in the selected active society.')
    flat=str(flat_number or '').strip()
    if not flat:
        raise ValueError('A target flat is required.')
    visitor=conn.execute('SELECT status FROM visitors WHERE id=?',(visitor_id,)).fetchone()
    if visitor is None or str(visitor[0]).strip().lower()!='registered':
        raise ValueError('Visitor registration must be complete before requesting entry.')
    validate_blacklist_children(conn,visitor_id)
    columns={r[1] for r in conn.execute('PRAGMA table_info(blacklist)')}
    active=" AND UPPER(COALESCE(b.status,'ACTIVE'))='ACTIVE'" if 'status' in columns else ''
    blocked=conn.execute('SELECT b.id FROM blacklist b WHERE b.visitor_id=?'+active+' AND '+blacklist_condition()+' LIMIT 1',
        (visitor_id,sid)).fetchone()
    if blocked:
        raise ValueError('An actively blacklisted visitor cannot request entry.')
    owner=conn.execute('''SELECT r.id,r.flat_number FROM residents r JOIN sentinel_society_records own
        ON own.table_name='residents' AND own.record_key=CAST(r.id AS TEXT) AND own.society_id=?
        WHERE LOWER(TRIM(r.flat_number))=LOWER(TRIM(?)) AND LOWER(r.status)='active'
        ORDER BY r.id LIMIT 1''',(sid,flat)).fetchone()
    if owner is None:
        raise ValueError('No active resident owns this flat in the selected society.')
    # Existing mismatched ownership must not be claimed through deduplication.
    existing=conn.execute('''SELECT id FROM visitor_visit_requests
        WHERE visitor_id=? AND LOWER(TRIM(flat_number))=LOWER(TRIM(?))
          AND UPPER(approval_status)='PENDING' ORDER BY id DESC LIMIT 1''',(visitor_id,owner[1])).fetchone()
    if existing:
        if conn.execute('SELECT req.id FROM visitor_visit_requests req WHERE req.id=? AND '+child_condition('visitor_visit_requests','req'),(existing[0],sid)).fetchone() is None:
            raise ValueError('Pending request has no verified society ownership.')
        conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('visitor_visit_requests',?,?)",(str(existing[0]),sid))
        return existing[0],owner[0],False
    columns={r[1] for r in conn.execute('PRAGMA table_info(visitor_visit_requests)')}
    fields=['visitor_id','flat_number','approval_status'];values=[visitor_id,owner[1],'PENDING']
    if purpose is not None and 'purpose' in columns:
        fields.append('purpose');values.append(str(purpose).strip())
    cursor=conn.execute('INSERT INTO visitor_visit_requests('+','.join(fields)+') VALUES('+','.join('?' for _ in values)+')',tuple(values))
    request_id=cursor.lastrowid
    conn.execute("INSERT INTO sentinel_society_records VALUES('visitor_visit_requests',?,?)",(str(request_id),sid))
    return request_id,owner[0],True
