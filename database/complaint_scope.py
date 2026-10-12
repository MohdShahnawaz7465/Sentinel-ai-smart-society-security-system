"""Complaint ownership and linked work checks; existing role workflows remain."""
from database.society_session import begin_account_scope, get_current_society
from database.staff_work_scope import (
    _owner_condition, require_work_identity, require_work_manager, bind_work_order,
)


def complaint_condition(alias='c'):
    if alias not in ('c', 'society_complaints'):
        raise ValueError('Unsupported complaint alias.')
    result = _owner_condition('society_complaints', alias)
    result += f""" AND ({alias}.resident_id IS NULL OR NOT EXISTS
        (SELECT 1 FROM residents p WHERE p.id={alias}.resident_id)
        OR EXISTS (SELECT 1 FROM residents p WHERE p.id={alias}.resident_id
          AND {_owner_condition('residents','p')}))"""
    result += f""" AND ({alias}.assigned_staff_id IS NULL OR NOT EXISTS
        (SELECT 1 FROM security_staff p WHERE p.id={alias}.assigned_staff_id)
        OR EXISTS (SELECT 1 FROM security_staff p WHERE p.id={alias}.assigned_staff_id
          AND {_owner_condition('security_staff','p')}))"""
    groups = []
    for group, table in (('SECURITY','security_staff'),('SERVICE_STAFF','society_service_staff')):
        groups.append(f"""(UPPER({alias}.assigned_to_type)='{group}' AND (NOT EXISTS
            (SELECT 1 FROM {table} p WHERE p.id={alias}.assigned_to_id)
            OR EXISTS (SELECT 1 FROM {table} p WHERE p.id={alias}.assigned_to_id
              AND {_owner_condition(table,'p')})))""")
    result += f" AND ({alias}.assigned_to_id IS NULL OR " + ' OR '.join(groups) + ')'
    return '(' + result + ')'


def complaint_update_condition():
    return f"""({_owner_condition('complaint_updates','complaint_updates')}
        AND EXISTS (SELECT 1 FROM society_complaints c
          WHERE c.id=complaint_updates.complaint_id AND {complaint_condition()}))"""


def begin_complaint_write(conn, complaint_id=None):
    sid = begin_account_scope(conn)
    if sid is None:
        raise PermissionError('Select and unlock an active society before changing complaints.')
    if complaint_id is not None:
        bind_complaint(conn, complaint_id)
    return sid


def bind_complaint(conn, complaint_id):
    sid = get_current_society()
    if sid is None or not conn.in_transaction:
        raise PermissionError('A society complaint transaction is required.')
    if not conn.execute(f'SELECT 1 FROM society_complaints WHERE id=? AND {complaint_condition("society_complaints")}', (complaint_id,)).fetchone():
        raise PermissionError('Complaint is unavailable in the selected society.')
    conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('society_complaints',?,?)", (str(complaint_id),sid))


def map_complaint(conn, complaint_id):
    conn.execute("INSERT INTO sentinel_society_records VALUES('society_complaints',?,?)", (str(complaint_id),get_current_society()))


def require_complaint_actor(conn, actor_type, actor_id):
    actor_type = str(actor_type).strip().upper()
    if actor_type == 'MANAGER':
        require_work_manager(conn, actor_id)
    elif actor_type in ('RESIDENT','SECURITY','SERVICE_STAFF'):
        table = {'RESIDENT':'residents','SECURITY':'security_staff','SERVICE_STAFF':'society_service_staff'}[actor_type]
        require_work_identity(conn, table, actor_id)
    elif actor_type != 'SYSTEM':
        raise ValueError('Unsupported complaint actor.')


def guard_complaint_work(conn, complaint_id):
    """Do not hide foreign linked work and bypass review/cancellation rules."""
    for row in conn.execute('SELECT id FROM service_work_orders WHERE complaint_id=?', (complaint_id,)).fetchall():
        bind_work_order(conn, row[0])
