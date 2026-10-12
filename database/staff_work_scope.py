"""Society ownership for flat work, its parent identities and audit history.

This supplements the existing portal role checks. Read operations never assign
ownership. Only the sole migrated society can bridge older unmapped records.
"""
from database.society_session import get_current_society, begin_account_scope
from database.staff_scope import require_related_owner

OWNED_TABLES = (
    'service_work_orders', 'service_work_history', 'society_complaints',
    'complaint_updates', 'residents', 'security_staff', 'society_service_staff',
    'service_staff_visit_sessions',
)


def _owner_condition(table, alias):
    if table not in OWNED_TABLES or alias not in (
        table, 'wo', 'w', 'h', 'c', 'p', 'r', 'v',
    ):
        raise ValueError('Unsupported work ownership predicate.')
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


def _identity_condition(alias):
    parts = []
    for group, table in (('SECURITY', 'security_staff'), ('SERVICE_STAFF', 'society_service_staff')):
        parts.append(f"""({alias}.staff_group='{group}' AND (NOT EXISTS
            (SELECT 1 FROM {table} p WHERE p.id={alias}.staff_id)
            OR EXISTS (SELECT 1 FROM {table} p WHERE p.id={alias}.staff_id
              AND {_owner_condition(table, 'p')})))""")
    worker = '(' + ' OR '.join(parts) + ')'
    resident = f"""({alias}.resident_id IS NULL OR NOT EXISTS
        (SELECT 1 FROM residents r WHERE r.id={alias}.resident_id)
        OR EXISTS (SELECT 1 FROM residents r WHERE r.id={alias}.resident_id
          AND {_owner_condition('residents', 'r')}))"""
    visit = f"""({alias}.society_visit_id IS NULL OR EXISTS
        (SELECT 1 FROM service_staff_visit_sessions v
          WHERE v.id={alias}.society_visit_id AND v.staff_group={alias}.staff_group
            AND v.staff_id={alias}.staff_id
            AND {_owner_condition('service_staff_visit_sessions', 'v')}))"""
    return worker + ' AND ' + resident + ' AND ' + visit


def work_condition(alias='service_work_orders'):
    if alias not in ('service_work_orders', 'wo', 'w'):
        raise ValueError('Unsupported work-order alias.')
    complaint = f"""({alias}.complaint_id IS NULL OR EXISTS
        (SELECT 1 FROM society_complaints c WHERE c.id={alias}.complaint_id
          AND c.resident_id IS {alias}.resident_id
          AND UPPER(TRIM(c.flat_number))=UPPER(TRIM({alias}.flat_number))
          AND {_owner_condition('society_complaints', 'c')}))"""
    return '(' + _owner_condition('service_work_orders', alias) + ' AND ' + _identity_condition(alias) + ' AND ' + complaint + ')'


def history_condition(alias='service_work_history'):
    if alias not in ('service_work_history', 'h'):
        raise ValueError('Unsupported work-history alias.')
    return f"""({_owner_condition('service_work_history', alias)}
        AND {_identity_condition(alias)}
        AND EXISTS (SELECT 1 FROM service_work_orders w
          WHERE w.id={alias}.work_order_id AND w.staff_group={alias}.staff_group
            AND w.staff_id={alias}.staff_id AND w.resident_id IS {alias}.resident_id
            AND {work_condition('w')}))"""


def begin_work_write(conn, work_order_id=None):
    sid = begin_account_scope(conn)
    if sid is None:
        raise PermissionError('Select and unlock an active society before changing flat work.')
    if work_order_id is not None:
        bind_work_order(conn, work_order_id)
    return sid


def bind_work_order(conn, work_order_id):
    sid = get_current_society()
    if not conn.in_transaction or sid is None:
        raise PermissionError('A society work transaction is required.')
    if not conn.execute(f'SELECT 1 FROM service_work_orders WHERE id=? AND {work_condition()}', (work_order_id,)).fetchone():
        raise PermissionError('Work order is unavailable in the selected society.')
    conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('service_work_orders',?,?)",
                 (str(work_order_id), sid))
    return sid


def map_work_record(conn, table, record_id):
    if table not in ('service_work_orders', 'service_work_history', 'complaint_updates'):
        raise ValueError('Unsupported work ownership table.')
    sid = get_current_society()
    if not conn.in_transaction or sid is None:
        raise PermissionError('A society work transaction is required.')
    conn.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)', (table, str(record_id), sid))


def require_work_identity(conn, table, record_id):
    if table not in ('residents', 'security_staff', 'society_service_staff', 'society_complaints'):
        raise ValueError('Unsupported work identity table.')
    if not conn.execute(f'SELECT 1 FROM {table} WHERE id=? AND {_owner_condition(table, table)}', (record_id,)).fetchone():
        raise PermissionError('Work identity is unavailable in the selected society.')


def require_work_manager(conn, manager_id):
    """Verify the provided portal Manager belongs to this active society."""
    sid = get_current_society()
    row = conn.execute('''SELECT 1 FROM society_admins a
        JOIN sentinel_society_managers m ON m.manager_id=a.id
        JOIN sentinel_societies selected ON selected.id=m.society_id
        WHERE a.id=? AND m.society_id=? AND m.status='ACTIVE'
          AND UPPER(COALESCE(a.account_status,''))='ACTIVE'
          AND UPPER(COALESCE(a.role,''))='SOCIETY_MANAGER'
          AND selected.status='ACTIVE' ''', (manager_id, sid)).fetchone()
    if row is None:
        raise PermissionError('Manager is unavailable in the selected society.')


def bind_work_visit(conn, visit_id):
    sid = get_current_society()
    require_related_owner(conn, sid, 'service_staff_visit_sessions', visit_id)
    conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('service_staff_visit_sessions',?,?)", (str(visit_id), sid))
