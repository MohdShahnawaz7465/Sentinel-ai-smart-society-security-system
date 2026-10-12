"""Society ownership for staff profiles, attendance and immutable activity.

Role permissions remain in the existing portals. Unmapped legacy rows are
accepted only while the migrated society is the sole registered society.
"""
from database.society_session import get_current_society, begin_account_scope
from database.visit_scope import legacy_available
from database.society_db import _quote_identifier
from database.resident_scope import remove_deleted_maps

TABLES = ('security_staff', 'society_service_staff',
          'service_staff_visit_sessions', 'security_staff_activity_logs')


def staff_condition(table, alias=None):
    if table not in TABLES or alias not in (None, table, 'l', 's', 'p'):
        raise ValueError('Unsupported staff ownership predicate.')
    alias = alias or table
    sid = get_current_society()
    if sid is None:
        return '0=1'
    sid = int(sid)
    condition = f"""EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id={sid} AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owned
            WHERE owned.table_name='{table}'
              AND owned.record_key=CAST({alias}.id AS TEXT)
              AND owned.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
              AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
                WHERE any_owner.table_name='{table}'
                  AND any_owner.record_key=CAST({alias}.id AS TEXT)))))"""
    if table == 'security_staff_activity_logs':
        condition += f""" AND ({alias}.staff_id IS NULL OR NOT EXISTS
            (SELECT 1 FROM security_staff p WHERE p.id={alias}.staff_id)
            OR EXISTS (SELECT 1 FROM security_staff p
                WHERE p.id={alias}.staff_id AND {staff_condition('security_staff', 'p')}))"""
    elif table == 'service_staff_visit_sessions':
        groups = []
        for group, profile in (('SECURITY', 'security_staff'), ('SERVICE_STAFF', 'society_service_staff')):
            groups.append(f"""({alias}.staff_group='{group}' AND (NOT EXISTS
                (SELECT 1 FROM {profile} p WHERE p.id={alias}.staff_id)
                OR EXISTS (SELECT 1 FROM {profile} p WHERE p.id={alias}.staff_id
                  AND {staff_condition(profile, 'p')})))""")
        condition += ' AND (' + ' OR '.join(groups) + ')'
    return '(' + condition + ')'


def map_staff_record(conn, sid, table, record_id):
    if table not in TABLES or sid is None:
        raise ValueError('Select and unlock an active society first.')
    conn.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)',
                 (table, str(record_id), sid))


def begin_staff_write(conn, table, record_id=None):
    if table not in TABLES:
        raise ValueError('Unsupported staff ownership table.')
    sid = begin_account_scope(conn)
    if sid is None:
        return None
    if record_id is not None:
        if not conn.execute(f'SELECT 1 FROM {table} WHERE id=? AND {staff_condition(table)}',
                            (record_id,)).fetchone():
            return None
        conn.execute('INSERT OR IGNORE INTO sentinel_society_records VALUES(?,?,?)',
                     (table, str(record_id), sid))
    return sid


def duplicate_staff(conn, table, field, value, exclude_id=None):
    if table not in TABLES[:2] or field not in ('phone', 'email'):
        raise ValueError('Unsupported staff duplicate check.')
    if not value:
        return False
    query = f'SELECT 1 FROM {table} WHERE LOWER(TRIM({field}))=LOWER(TRIM(?)) AND {staff_condition(table)}'
    parameters = [value]
    if exclude_id is not None:
        query += ' AND id<>?'
        parameters.append(exclude_id)
    return conn.execute(query + ' LIMIT 1', parameters).fetchone() is not None


def require_related_owner(conn, sid, table, record_id):
    owner = conn.execute('SELECT society_id FROM sentinel_society_records WHERE table_name=? AND record_key=?',
                         (table, str(record_id))).fetchone()
    if (owner and owner[0] != sid) or (not owner and not legacy_available(conn, sid)):
        raise PermissionError('Related staff record has unverified society ownership.')


def guard_staff_delete(conn, sid, table, record_id):
    """Validate FK effects and polymorphic face/attendance children before deletion."""
    group = 'SECURITY' if table == 'security_staff' else 'SERVICE_STAFF'
    for name_row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        name = name_row[0]
        if name.startswith('sentinel_'):
            continue
        quoted = _quote_identifier(name)
        columns = conn.execute(f'PRAGMA table_info({quoted})').fetchall()
        primary = [c[1] for c in columns if c[5]]
        predicates = [(_quote_identifier(fk[3]) + '=?', (record_id,))
                      for fk in conn.execute(f'PRAGMA foreign_key_list({quoted})').fetchall()
                      if fk[2] == table and fk[4] in (None, '', 'id')]
        if name in ('service_staff_visit_sessions', 'service_work_orders', 'service_work_history'):
            if {'staff_group', 'staff_id'}.issubset({c[1] for c in columns}):
                predicates.append(('staff_group=? AND staff_id=?', (group, record_id)))
        if name == 'face_registry':
            kind = 'securitystaff' if group == 'SECURITY' else 'servicestaff'
            predicates.append(("LOWER(REPLACE(REPLACE(person_type,' ',''),'_',''))=? AND person_id=?", (kind, record_id)))
        for predicate, args in predicates:
            rows = conn.execute(f'SELECT * FROM {quoted} WHERE {predicate}', args).fetchall()
            if rows and len(primary) != 1:
                raise PermissionError('Related staff records require a supported primary key.')
            if len(primary) == 1:
                index = next(i for i, c in enumerate(columns) if c[1] == primary[0])
                for row in rows:
                    require_related_owner(conn, sid, name, row[index])


def cleanup_staff_maps(conn, sid):
    remove_deleted_maps(conn, sid)
