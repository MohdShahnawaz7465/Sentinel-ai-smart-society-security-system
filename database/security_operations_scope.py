"""Ownership and transactional guards for gates, shifts, incidents and patrols."""
from database.society_session import get_current_society, begin_account_scope
from database.staff_scope import require_related_owner
from database.resident_scope import remove_deleted_maps
from database.society_db import _quote_identifier

TABLES = ('security_gates','security_staff_shifts','security_incidents',
          'patrol_routes','patrol_checkpoints','patrol_assignments','patrol_checkpoint_logs')
PARENTS = {
    'security_staff_shifts': (('security_staff','staff_id'),('security_gates','gate_id')),
    'patrol_checkpoints': (('patrol_routes','route_id'),),
    'patrol_assignments': (('patrol_routes','route_id'),('security_staff','staff_id')),
    'patrol_checkpoint_logs': (('patrol_assignments','assignment_id'),('patrol_checkpoints','checkpoint_id')),
}


def _owned(table, alias):
    if table not in TABLES + ('security_staff',):
        raise ValueError('Unsupported security operations table.')
    sid=get_current_society()
    if sid is None:
        return '0=1'
    sid=int(sid)
    return f"""EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id={sid} AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owner
            WHERE owner.table_name='{table}' AND owner.record_key=CAST({alias}.id AS TEXT)
              AND owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
              AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
                WHERE any_owner.table_name='{table}'
                  AND any_owner.record_key=CAST({alias}.id AS TEXT)))))"""


def operations_condition(table, alias=None):
    if table not in TABLES + ('security_staff',):
        raise ValueError('Unsupported security operations table.')
    alias=alias or table
    if alias not in TABLES + ('security_staff','sh','i','a','l',
                             'linked_shift_staff','linked_shift_gate',
                             'linked_route','linked_staff','linked_checkpoint','linked_assignment'):
        raise ValueError('Unsupported security operations alias.')
    result=_owned(table,alias)
    parent_aliases={'security_staff':'linked_staff','security_gates':'linked_shift_gate',
                    'patrol_routes':'linked_route','patrol_checkpoints':'linked_checkpoint',
                    'patrol_assignments':'linked_assignment'}
    for parent, column in PARENTS.get(table,()):
        pa=parent_aliases[parent]
        result+=f""" AND EXISTS (SELECT 1 FROM {parent} {pa}
            WHERE {pa}.id={alias}.{column} AND {operations_condition(parent,pa)})"""
    if table=='security_incidents':
        for parent,column in (('security_staff','staff_id'),('security_gates','gate_id')):
            pa=parent_aliases[parent]
            result+=f""" AND ({alias}.{column} IS NULL OR NOT EXISTS
                (SELECT 1 FROM {parent} {pa} WHERE {pa}.id={alias}.{column})
                OR EXISTS (SELECT 1 FROM {parent} {pa} WHERE {pa}.id={alias}.{column}
                    AND {_owned(parent,pa)}))"""
    if table=='patrol_checkpoint_logs':
        result+=f""" AND EXISTS (SELECT 1 FROM patrol_assignments linked_assignment
            JOIN patrol_checkpoints linked_checkpoint
              ON linked_checkpoint.route_id=linked_assignment.route_id
            WHERE linked_assignment.id={alias}.assignment_id
              AND linked_checkpoint.id={alias}.checkpoint_id
              AND linked_assignment.staff_id={alias}.staff_id)"""
    return '('+result+')'


def begin_operations(conn, table, record_id=None):
    if table not in TABLES:
        raise ValueError('Unsupported security operation.')
    sid=begin_account_scope(conn)
    if sid is None:
        return None
    if record_id is not None:
        if not conn.execute(f'SELECT 1 FROM {table} WHERE id=? AND {operations_condition(table)}',(record_id,)).fetchone():
            return None
        conn.execute('INSERT OR IGNORE INTO sentinel_society_records VALUES(?,?,?)',(table,str(record_id),sid))
    return sid


def require_operations_parent(conn, table, record_id):
    if not conn.execute(f'SELECT 1 FROM {table} WHERE id=? AND {operations_condition(table)}',(record_id,)).fetchone():
        raise PermissionError('Related record is unavailable in the selected society.')


def map_operation(conn, table, record_id):
    if table not in TABLES or not conn.in_transaction or get_current_society() is None:
        raise PermissionError('An active society operation transaction is required.')
    conn.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)',(table,str(record_id),get_current_society()))


def guard_operation_delete(conn, table, record_id, visited=None):
    """Check every descendant before a FK cascade or SET NULL changes it."""
    visited=set() if visited is None else visited
    if (table,str(record_id)) in visited:
        return
    visited.add((table,str(record_id)))
    sid=get_current_society()
    for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        child=row[0]
        if child.startswith('sentinel_'):
            continue
        quoted=_quote_identifier(child)
        columns=conn.execute(f'PRAGMA table_info({quoted})').fetchall()
        keys=[c[1] for c in columns if c[5]]
        for fk in conn.execute(f'PRAGMA foreign_key_list({quoted})').fetchall():
            if fk[2]!=table or fk[4] not in (None,'','id'):
                continue
            rows=conn.execute(f'SELECT * FROM {quoted} WHERE {_quote_identifier(fk[3])}=?',(record_id,)).fetchall()
            if rows and len(keys)!=1:
                raise PermissionError('Related security records require a supported primary key.')
            if len(keys)==1:
                index=next(i for i,c in enumerate(columns) if c[1]==keys[0])
                for child_row in rows:
                    key=child_row[index]
                    require_related_owner(conn,sid,child,key)
                    if child in TABLES:
                        require_operations_parent(conn,child,key)
                    guard_operation_delete(conn,child,key,visited)


def cleanup_operation_maps(conn):
    remove_deleted_maps(conn,get_current_society())


def shift_conflict_on(conn,staff_id,duty_date,shift_name,exclude_id=None):
    query="""SELECT id FROM security_staff_shifts WHERE staff_id=? AND duty_date=?
        AND LOWER(TRIM(shift_name))=LOWER(TRIM(?)) AND status!='CANCELLED'"""
    args=[staff_id,duty_date,shift_name]
    if exclude_id is not None:
        query+=' AND id<>?';args.append(exclude_id)
    rows=conn.execute(query,args).fetchall()
    for row in rows:
        require_operations_parent(conn,'security_staff_shifts',row[0])
    return bool(rows)


def patrol_progress_on(conn,assignment_id):
    row=conn.execute(f'SELECT route_id FROM patrol_assignments WHERE id=? AND {operations_condition("patrol_assignments")}',(assignment_id,)).fetchone()
    if row is None:
        return {'TOTAL':0,'CHECKED':0,'PERCENT':0}
    # Validate unfiltered children before counting, so hidden ownership cannot
    # make a patrol appear complete.
    checkpoints=conn.execute("SELECT id FROM patrol_checkpoints WHERE route_id=? AND status='ACTIVE'",(row[0],)).fetchall()
    for checkpoint in checkpoints:
        require_operations_parent(conn,'patrol_checkpoints',checkpoint[0])
    logs=conn.execute('SELECT id,checkpoint_id FROM patrol_checkpoint_logs WHERE assignment_id=?',(assignment_id,)).fetchall()
    for log in logs:
        require_operations_parent(conn,'patrol_checkpoint_logs',log[0])
    active={checkpoint[0] for checkpoint in checkpoints}
    checked=len(active.intersection(log[1] for log in logs))
    total=len(active)
    return {'TOTAL':total,'CHECKED':checked,'PERCENT':round(checked/total*100) if total else 0}
