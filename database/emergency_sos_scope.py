"""Society ownership and atomic workflow guards for Emergency/SOS requests."""
from database.society_session import get_current_society, begin_account_scope
from database.staff_work_scope import _owner_condition, require_work_manager

TABLES = ('emergency_sos_requests', 'emergency_sos_history')
STAFF_TABLES = {'SECURITY':'security_staff', 'SERVICE_STAFF':'society_service_staff'}


def _owned(table, alias):
    if table not in TABLES:
        raise ValueError('Unsupported SOS ownership table.')
    sid = get_current_society()
    if sid is None:
        return '0=1'
    sid = int(sid)
    return f"""EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id={sid} AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owned
            WHERE owned.table_name='{table}' AND owned.record_key=CAST({alias}.id AS TEXT)
              AND owned.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='{table}'
                AND any_owner.record_key=CAST({alias}.id AS TEXT)))))"""


def _profile_condition(table, reference):
    if table not in ('residents', 'security_staff', 'society_service_staff'):
        raise ValueError('Unsupported SOS identity.')
    # Historical requests retain their cached identity after a profile is deleted.
    return f"""(NOT EXISTS (SELECT 1 FROM {table} p WHERE p.id={reference})
        OR EXISTS (SELECT 1 FROM {table} p WHERE p.id={reference}
          AND {_owner_condition(table, 'p')}))"""


def _generic_staff_condition(reference):
    # This legacy reporter type stores no staff group. It cannot safely choose
    # between overlapping Security and Service IDs, including across societies.
    return f"""((SELECT COUNT(*) FROM security_staff WHERE id={reference})
        + (SELECT COUNT(*) FROM society_service_staff WHERE id={reference}) <= 1
        AND {_profile_condition('security_staff', reference)}
        AND {_profile_condition('society_service_staff', reference)})"""


def sos_condition(alias='emergency_sos_requests'):
    if alias not in ('emergency_sos_requests', 'sos_parent'):
        raise ValueError('Unsupported SOS request alias.')
    reporter = f"""(({alias}.reporter_type='RESIDENT'
        AND {_profile_condition('residents', alias+'.reporter_id')})
        OR ({alias}.reporter_type='SOCIETY_STAFF'
        AND {_generic_staff_condition(alias+'.reporter_id')}))"""
    assigned = [f'({alias}.assigned_staff_group IS NULL AND {alias}.assigned_staff_id IS NULL)']
    for group, table in STAFF_TABLES.items():
        assigned.append(f"""({alias}.assigned_staff_group='{group}'
            AND {alias}.assigned_staff_id IS NOT NULL
            AND {_profile_condition(table, alias+'.assigned_staff_id')})""")
    return '(' + _owned('emergency_sos_requests', alias) + ' AND ' + reporter + ' AND (' + ' OR '.join(assigned) + '))'


def sos_history_condition(alias='emergency_sos_history'):
    if alias != 'emergency_sos_history':
        raise ValueError('Unsupported SOS history alias.')
    actors = [f"""({alias}.actor_type='MANAGER' AND (NOT EXISTS
        (SELECT 1 FROM society_admins actor_manager WHERE actor_manager.id={alias}.actor_id)
        OR EXISTS (SELECT 1 FROM sentinel_society_managers manager_owner
          WHERE manager_owner.manager_id={alias}.actor_id
            AND manager_owner.society_id={int(get_current_society() or 0)})))"""]
    for group, table in STAFF_TABLES.items():
        actors.append(f"({alias}.actor_type='{group}' AND {_profile_condition(table, alias+'.actor_id')})")
    actors.append(f"""({alias}.actor_type='RESIDENT'
        AND sos_parent.reporter_type='RESIDENT'
        AND {alias}.actor_id=sos_parent.reporter_id
        AND {_profile_condition('residents', alias+'.actor_id')})""")
    actors.append(f"""({alias}.actor_type='SOCIETY_STAFF'
        AND sos_parent.reporter_type='SOCIETY_STAFF'
        AND {alias}.actor_id=sos_parent.reporter_id
        AND {_generic_staff_condition(alias+'.actor_id')})""")
    return f"""({_owned('emergency_sos_history', alias)} AND EXISTS
        (SELECT 1 FROM emergency_sos_requests sos_parent
          WHERE sos_parent.id={alias}.sos_id AND {sos_condition('sos_parent')}
            AND ({' OR '.join(actors)})))"""


def require_sos_record(conn, sos_id):
    if not conn.execute(f'SELECT 1 FROM emergency_sos_requests WHERE id=? AND {sos_condition()}', (sos_id,)).fetchone():
        raise PermissionError('SOS request is unavailable in the selected society.')


def begin_sos_write(conn, sos_id=None, manager_id=None):
    sid = begin_account_scope(conn)
    if sid is None:
        raise PermissionError('Select and unlock an active society before changing SOS records.')
    if manager_id is not None:
        require_work_manager(conn, manager_id)
    if sos_id is not None:
        require_sos_record(conn, sos_id)
        conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('emergency_sos_requests',?,?)", (str(sos_id), sid))
        guard_sos_history(conn, sos_id)
    return sid


def map_sos_record(conn, table, record_id):
    if table not in TABLES or not conn.in_transaction or get_current_society() is None:
        raise PermissionError('An SOS society transaction is required.')
    conn.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)', (table, str(record_id), get_current_society()))


def require_sos_profile(conn, table, profile_id):
    if table not in ('residents', 'security_staff', 'society_service_staff'):
        raise ValueError('Unsupported SOS identity table.')
    if not conn.execute(f"""SELECT 1 FROM {table} p WHERE p.id=?
        AND {_owner_condition(table, 'p')}
        AND UPPER(COALESCE(p.status,'ACTIVE'))='ACTIVE'""", (profile_id,)).fetchone():
        raise PermissionError('SOS identity is unavailable in the selected active society.')


def require_sos_reporter(conn, reporter_type, reporter_id):
    if reporter_type == 'RESIDENT':
        require_sos_profile(conn, 'residents', reporter_id)
        return
    if reporter_type != 'SOCIETY_STAFF':
        raise ValueError('Unsupported SOS reporter type.')
    candidates = [table for table in STAFF_TABLES.values()
        if conn.execute(f'SELECT 1 FROM {table} WHERE id=?', (reporter_id,)).fetchone()]
    if len(candidates) != 1:
        raise PermissionError('The legacy staff reporter ID is missing or ambiguous; a staff group is required.')
    require_sos_profile(conn, candidates[0], reporter_id)


def guard_sos_history(conn, sos_id):
    for row in conn.execute('SELECT id FROM emergency_sos_history WHERE sos_id=?', (sos_id,)).fetchall():
        if not conn.execute(f'SELECT 1 FROM emergency_sos_history WHERE id=? AND {sos_history_condition()}', (row[0],)).fetchone():
            raise PermissionError('SOS contains an unavailable or foreign audit record.')
