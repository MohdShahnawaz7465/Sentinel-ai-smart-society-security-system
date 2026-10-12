"""Scoped Guest Pass reads, owner revocation and atomic legacy gate admission.

Society context is supplied by the existing PIN-authenticated app route.
Resident IDs come from the existing logged-in portal; they are rechecked here.
Admission stays limited to the single migrated society until the remaining
gate, model and file workflows support multiple societies. No import writes.
"""
from database.society_session import begin_account_scope, get_current_society
from database.visit_request_scope import child_condition, verified_resident_on


def pass_condition():
    """Three society parameters: the pass/visitor and its linked request."""
    return child_condition('guest_pass_history', 'guest_pass_history') + """ AND (
        (guest_pass_history.request_id IS NULL
         AND (SELECT COUNT(*) FROM sentinel_societies)=1
         AND EXISTS (SELECT 1 FROM sentinel_societies WHERE id=? AND is_legacy=1 AND status='ACTIVE'))
        OR EXISTS (SELECT 1 FROM visitor_visit_requests req
          WHERE req.id=guest_pass_history.request_id
            AND req.visitor_id=guest_pass_history.visitor_id
            AND LOWER(TRIM(req.flat_number))=LOWER(TRIM(guest_pass_history.flat_number))
            AND """ + child_condition('visitor_visit_requests','req') + "))"


def scope_params():
    sid = get_current_society()
    return (sid, sid, sid)


def resident_passes_on(conn, resident_id, expected_flat=None, pass_id=None):
    owner = verified_resident_on(conn, resident_id, expected_flat)
    if owner is None:
        return []
    query = """SELECT guest_pass_history.id,guest_pass_history.visitor_id,
        v.name,v.phone,v.email,v.company,guest_pass_history.qr_path,
        guest_pass_history.created_time,guest_pass_history.pass_status
        FROM guest_pass_history JOIN visitors v ON v.id=guest_pass_history.visitor_id
        WHERE LOWER(TRIM(guest_pass_history.flat_number))=LOWER(TRIM(?)) AND """ + pass_condition()
    params = (owner[2],) + scope_params()
    if pass_id is not None:
        query += ' AND guest_pass_history.id=?'
        params += (pass_id,)
    return conn.execute(query+' ORDER BY guest_pass_history.created_time DESC,guest_pass_history.id DESC', params).fetchall()


def revoke_pass_on(conn, resident_id, pass_id, expected_flat=None):
    if begin_account_scope(conn) is None:
        return 0
    if not resident_passes_on(conn, resident_id, expected_flat, pass_id):
        return 0
    return conn.execute("""UPDATE guest_pass_history SET pass_status='REVOKED'
        WHERE id=? AND UPPER(pass_status)='ACTIVE'""", (pass_id,)).rowcount


def latest_pass_on(conn, visitor_id, qr_path=None):
    """Seven-column preview format. Supplied QR paths must match exactly."""
    query = """SELECT guest_pass_history.id,guest_pass_history.pass_status,
        guest_pass_history.created_time,guest_pass_history.expiry_time,
        guest_pass_history.qr_path,guest_pass_history.flat_number,
        CASE WHEN expiry_time IS NOT NULL AND datetime(expiry_time)<datetime('now','localtime')
             THEN 1 ELSE 0 END
        FROM guest_pass_history JOIN visitors v ON v.id=guest_pass_history.visitor_id
        WHERE guest_pass_history.visitor_id=? AND """ + pass_condition()
    params = (visitor_id,) + scope_params()
    if qr_path is not None:
        query += " AND REPLACE(guest_pass_history.qr_path, char(92), '/')=REPLACE(?,char(92),'/')"
        params += (str(qr_path),)
    return conn.execute(query+' ORDER BY guest_pass_history.id DESC LIMIT 1',params).fetchone()


def expire_pass_on(conn, pass_id):
    if begin_account_scope(conn) is None:
        return 0
    return conn.execute("""UPDATE guest_pass_history SET pass_status='EXPIRED'
        WHERE id=? AND UPPER(pass_status)='ACTIVE' AND expiry_time IS NOT NULL
          AND datetime(expiry_time)<datetime('now','localtime') AND """ + pass_condition(),
        (pass_id,)+scope_params()).rowcount


def consumed_pass_on(conn, visitor_id):
    """Read-only notification callback: it never consumes or creates an entry."""
    row = latest_pass_on(conn,visitor_id)
    if row and str(row[1]).upper() == 'USED':
        return row
    return None


def admit_guest_on(conn, visitor_id, gate='Main Gate'):
    """Caller commits once: live checks, pass consumption, request and visit log.

The legacy QR encodes a visitor ID. Token-based per-pass QR payloads are a
separate migration; this function retains the established payload contract.
"""
    sid = begin_account_scope(conn)
    if sid is None:
        return 'INVALID', None
    societies = conn.execute('SELECT id,is_legacy,status FROM sentinel_societies').fetchall()
    if len(societies)!=1 or tuple(societies[0])!=(sid,1,'ACTIVE'):
        return 'GATE_UNAVAILABLE', None
    row = latest_pass_on(conn,visitor_id)
    if row is None:
        return 'GUEST_PASS_NOT_FOUND', None
    pass_id,status,created,expiry,qr,flat,expired = row
    status = str(status or '').upper()
    # Terminal state takes precedence over time expiry.
    if status=='USED': return 'GUEST_PASS_USED',pass_id
    if status=='REVOKED': return 'GUEST_PASS_REVOKED',pass_id
    if status!='ACTIVE': return 'GUEST_PASS_INACTIVE',status
    if expired:
        conn.execute("UPDATE guest_pass_history SET pass_status='EXPIRED' WHERE id=? AND UPPER(pass_status)='ACTIVE'",(pass_id,))
        return 'GUEST_PASS_EXPIRED',pass_id
    visitor = conn.execute('SELECT * FROM visitors WHERE id=?',(visitor_id,)).fetchone()
    if visitor is None or str(visitor[4]).lower()!='guest': return 'INVALID',None
    if str(visitor[11]).lower()!='registered': return 'REGISTRATION_INCOMPLETE',visitor[11]
    approval = str(visitor[12] or 'PENDING').upper()
    if approval!='APPROVED':
        return ('PENDING_APPROVAL' if approval=='PENDING' else 'REJECTED' if approval=='REJECTED' else 'NOT_APPROVED'),approval
    if str(visitor[7]).strip().lower()!=str(flat).strip().lower():
        return 'NOT_APPROVED','Guest Pass flat no longer matches the visitor.'
    owner = conn.execute('''SELECT r.id FROM residents r JOIN sentinel_society_records own
        ON own.table_name='residents' AND own.record_key=CAST(r.id AS TEXT) AND own.society_id=?
        WHERE LOWER(TRIM(r.flat_number))=LOWER(TRIM(?)) AND LOWER(r.status)='active' LIMIT 1''',(sid,flat)).fetchone()
    if owner is None: return 'NOT_APPROVED','No active resident owns this flat.'
    request_id = conn.execute('SELECT request_id FROM guest_pass_history WHERE id=?',(pass_id,)).fetchone()[0]
    if request_id is not None:
        request = conn.execute('SELECT approval_status FROM visitor_visit_requests WHERE id=?',(request_id,)).fetchone()
        if not request or str(request[0]).upper()!='APPROVED': return 'NOT_APPROVED',None
    columns = {r[1] for r in conn.execute('PRAGMA table_info(blacklist)')}
    condition = " AND LOWER(COALESCE(status,'active'))='active'" if 'status' in columns else ''
    blocked = conn.execute('SELECT reason FROM blacklist WHERE visitor_id=?'+condition+' ORDER BY id DESC LIMIT 1',(visitor_id,)).fetchone()
    if blocked: return 'BLACKLISTED',blocked[0]
    inside = conn.execute("SELECT id FROM visit_logs WHERE visitor_id=? AND LOWER(status) IN ('in','inside') AND exit_time IS NULL LIMIT 1",(visitor_id,)).fetchone()
    if inside: return 'ALREADY_INSIDE',None
    columns = {r[1] for r in conn.execute('PRAGMA table_info(visit_logs)')}
    fields='visitor_id,flat_number,entry_time,exit_time,status'
    values="?,?,datetime('now','localtime'),NULL,'IN'"
    params=(visitor_id,flat)
    if 'entry_gate' in columns:
        fields+=',entry_gate';values+=',?';params+=(str(gate).strip(),)
    cursor=conn.execute('INSERT INTO visit_logs('+fields+') VALUES('+values+')',params)
    log_id=cursor.lastrowid
    conn.execute("INSERT INTO sentinel_society_records VALUES('visit_logs',?,?)",(str(log_id),sid))
    for table,key in [('visitors',visitor_id),('guest_pass_history',pass_id)]:
        conn.execute('INSERT OR IGNORE INTO sentinel_society_records VALUES(?,?,?)',(table,str(key),sid))
    if conn.execute("UPDATE guest_pass_history SET pass_status='USED' WHERE id=? AND UPPER(pass_status)='ACTIVE'",(pass_id,)).rowcount!=1:
        raise RuntimeError('Guest Pass changed during entry.')
    if request_id is not None:
        conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('visitor_visit_requests',?,?)",(str(request_id),sid))
        if conn.execute("UPDATE visitor_visit_requests SET approval_status='USED' WHERE id=? AND UPPER(approval_status)='APPROVED'",(request_id,)).rowcount!=1:
            raise RuntimeError('Resident approval changed during entry.')
    conn.execute("UPDATE visitors SET approval_status='PENDING',approved_by=NULL,approval_time=NULL WHERE id=?",(visitor_id,))
    return 'ALLOWED',log_id
