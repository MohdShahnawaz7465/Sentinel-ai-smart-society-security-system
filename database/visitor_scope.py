"""Ownership checks for visitor profile adapters; no role/session replacement.

The single active legacy society may still read old unmapped registrations.
With multiple societies, missing ownership fails closed. Existing foreign
ownership is never overwritten. Gate recognition remains separately guarded.
"""
from database.society_session import begin_account_scope
from database.visit_scope import visitor_available, legacy_available
from database.society_db import _quote_identifier
from database.resident_scope import remove_deleted_maps


def record_condition(table):
    if table not in ('visitors', 'face_logs', 'residents'):
        raise ValueError('Unsupported visitor scope table.')
    return f"""EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
            WHERE owner.table_name='{table}' AND owner.record_key=CAST({table}.id AS TEXT)
              AND owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='{table}' AND any_owner.record_key=CAST({table}.id AS TEXT)))))"""


def begin_visitor_scope(conn, visitor_id):
    society_id = begin_account_scope(conn)
    if society_id is None or not visitor_available(conn, visitor_id):
        return None
    # Bind a legacy registration only after validating its existing ownership.
    conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('visitors',?,?)", (str(visitor_id), society_id))
    return society_id


def map_new_visitor(conn, society_id, visitor_id):
    if society_id is None:
        raise ValueError('Select and unlock an active society before visitor registration.')
    conn.execute("INSERT INTO sentinel_society_records VALUES('visitors',?,?)", (str(visitor_id), society_id))


def duplicate_on_connection(conn, society_id, phone='', id_proof='', exclude_id=None):
    conditions=[]; parameters=[]
    phone=str(phone or '').strip(); id_proof=str(id_proof or '').strip()
    if phone:
        conditions.append('TRIM(phone)=TRIM(?)'); parameters.append(phone)
    if id_proof:
        conditions.append('LOWER(TRIM(id_proof))=LOWER(TRIM(?))'); parameters.append(id_proof)
    if not conditions:
        return None
    query='SELECT * FROM visitors WHERE ('+' OR '.join(conditions)+')'
    if exclude_id is not None:
        query+=' AND id<>?'; parameters.append(exclude_id)
    query+=' AND '+record_condition('visitors')+' ORDER BY id DESC LIMIT 1'
    parameters.append(society_id)
    return conn.execute(query,parameters).fetchone()


def guard_visitor_delete(conn, society_id, visitor_id):
    """Prevent SQLite cascades or face cleanup from touching foreign children."""
    def check(table, key):
        owner=conn.execute('SELECT society_id FROM sentinel_society_records WHERE table_name=? AND record_key=?', (table,str(key))).fetchone()
        if owner and owner[0] != society_id:
            raise ValueError('Visitor has a related record owned by another society.')
        if not owner and not legacy_available(conn,society_id):
            raise ValueError('Visitor has a related record without verified ownership.')
    for row in conn.execute("SELECT id FROM face_registry WHERE LOWER(person_type)='visitor' AND person_id=?", (visitor_id,)):
        check('face_registry',row[0])
    tables=conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
    for table_row in tables:
        table=table_row[0]
        if table.startswith('sentinel_'):
            continue
        quoted=_quote_identifier(table)
        columns=conn.execute(f'PRAGMA table_info({quoted})').fetchall()
        primary=[column[1] for column in columns if column[5]]
        for fk in conn.execute(f'PRAGMA foreign_key_list({quoted})').fetchall():
            if fk[2]!='visitors' or fk[4] not in (None,'','id'):
                continue
            matching=conn.execute(f'SELECT * FROM {quoted} WHERE {_quote_identifier(fk[3])}=?', (visitor_id,)).fetchall()
            if matching and len(primary)!=1:
                raise ValueError('Related visitor records require a supported primary key.')
            if len(primary)==1:
                index=next(i for i,c in enumerate(columns) if c[1]==primary[0])
                for row in matching:check(table,row[index])


def cleanup_deleted_visitor_maps(conn, society_id, visitor_id, face_ids):
    conn.execute("DELETE FROM sentinel_society_records WHERE table_name='visitors' AND record_key=? AND society_id=?", (str(visitor_id),society_id))
    for key in face_ids:
        conn.execute("DELETE FROM sentinel_society_records WHERE table_name='face_registry' AND record_key=? AND society_id=?", (str(key),society_id))
    remove_deleted_maps(conn, society_id)
