"""Society ownership and transactional guards for maintenance billing."""
from database.society_session import get_current_society, begin_account_scope
from database.staff_work_scope import _owner_condition, require_work_manager
from database.security_operations_scope import guard_operation_delete
from database.resident_scope import remove_deleted_maps

TABLES = ('maintenance_bills', 'maintenance_payments', 'maintenance_bill_history')


def _owned(table, alias):
    if table not in TABLES:
        raise ValueError('Unsupported maintenance table.')
    sid = get_current_society()
    if sid is None:
        return '0=1'
    sid = int(sid)
    return f"""EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id={sid} AND selected.status='ACTIVE'
        AND (EXISTS (SELECT 1 FROM sentinel_society_records owned
            WHERE owned.table_name='{table}'
              AND owned.record_key=CAST({alias}.id AS TEXT)
              AND owned.society_id=selected.id)
        OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
                WHERE any_owner.table_name='{table}'
                  AND any_owner.record_key=CAST({alias}.id AS TEXT)))))"""


def maintenance_condition(table, alias=None):
    alias = alias or table
    if table not in TABLES or alias not in TABLES + ('b', 'p', 'h', 'linked_bill', 'linked_payment'):
        raise ValueError('Unsupported maintenance ownership predicate.')
    condition = _owned(table, alias)
    if table == 'maintenance_bills':
        condition += f""" AND EXISTS (SELECT 1 FROM residents r
            WHERE r.id={alias}.resident_id AND {_owner_condition('residents', 'r')})"""
    elif table == 'maintenance_payments':
        condition += f""" AND EXISTS (SELECT 1 FROM maintenance_bills linked_bill
            WHERE linked_bill.id={alias}.bill_id
              AND linked_bill.resident_id={alias}.resident_id
              AND {maintenance_condition('maintenance_bills', 'linked_bill')})"""
    else:
        condition += f""" AND EXISTS (SELECT 1 FROM maintenance_bills linked_bill
            WHERE linked_bill.id={alias}.bill_id
              AND {maintenance_condition('maintenance_bills', 'linked_bill')})
            AND ({alias}.payment_id IS NULL OR EXISTS
                (SELECT 1 FROM maintenance_payments linked_payment
                 WHERE linked_payment.id={alias}.payment_id
                   AND linked_payment.bill_id={alias}.bill_id
                   AND {maintenance_condition('maintenance_payments', 'linked_payment')}))"""
    return '(' + condition + ')'


def require_maintenance_record(conn, table, record_id):
    if not conn.execute(f'SELECT 1 FROM {table} WHERE id=? AND {maintenance_condition(table)}', (record_id,)).fetchone():
        raise PermissionError('Maintenance record is unavailable in the selected society.')


def begin_maintenance_write(conn, table=None, record_id=None, manager_id=None):
    sid = begin_account_scope(conn)
    if sid is None:
        raise PermissionError('Select and unlock an active society before changing maintenance records.')
    if manager_id is not None:
        require_work_manager(conn, manager_id)
    if table is not None:
        require_maintenance_record(conn, table, record_id)
        conn.execute('INSERT OR IGNORE INTO sentinel_society_records VALUES(?,?,?)', (table, str(record_id), sid))
    return sid


def require_maintenance_resident(conn, resident_id):
    if not conn.execute(f"""SELECT 1 FROM residents r WHERE r.id=?
        AND {_owner_condition('residents', 'r')}
        AND LOWER(COALESCE(r.status,'active'))='active'""", (resident_id,)).fetchone():
        raise PermissionError('Resident is unavailable in the selected active society.')


def map_maintenance_record(conn, table, record_id):
    if table not in TABLES or not conn.in_transaction or get_current_society() is None:
        raise PermissionError('A maintenance society transaction is required.')
    conn.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)', (table, str(record_id), get_current_society()))


def guard_bill_children(conn, bill_id):
    """Inspect all linked rows before financial decisions or cascading deletion."""
    for table in ('maintenance_payments', 'maintenance_bill_history'):
        for row in conn.execute(f'SELECT id FROM {table} WHERE bill_id=?', (bill_id,)).fetchall():
            require_maintenance_record(conn, table, row[0])


def guard_bill_delete(conn, bill_id):
    guard_bill_children(conn, bill_id)
    guard_operation_delete(conn, 'maintenance_bills', bill_id)


def cleanup_maintenance_maps(conn):
    remove_deleted_maps(conn, get_current_society())
