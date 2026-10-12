"""Read-only ownership predicates shared by reports and dashboard queries.

Read operations never claim records. Missing ownership fails closed when
multiple societies exist. Existing adapters supply their own linked-row rules.
"""
from database.society_session import get_current_society
from database.staff_work_scope import require_work_manager, work_condition
from database.staff_scope import staff_condition
from database.security_operations_scope import operations_condition
from database.maintenance_scope import maintenance_condition
from database.emergency_sos_scope import sos_condition
from database.complaint_scope import complaint_condition
from database.security_event_scope import event_condition, identity_table

TABLES = frozenset((
    'residents', 'family_members', 'visitors', 'face_logs', 'visit_logs',
    'security_events', 'society_complaints', 'complaints', 'maintenance_bills',
    'maintenance_payments', 'emergency_sos_requests', 'security_staff_activity_logs',
    'admin_activity_logs', 'visitor_visit_requests', 'resident_update_requests',
    'security_staff_shifts', 'security_incidents', 'incidents', 'patrol_assignments',
    'service_staff_visit_sessions', 'service_work_orders', 'security_staff',
    'society_service_staff', 'security_gates', 'patrol_routes', 'blacklist',
))


def _columns(conn, table):
    if table not in TABLES and table not in ('sentinel_societies', 'sentinel_society_records',
                                             'sentinel_society_managers', 'society_admins'):
        raise ValueError('Unsupported report table.')
    return {row[1] for row in conn.execute(f'PRAGMA table_info({table})')}


def _owned(table, alias=None, legacy=True):
    if table not in TABLES:
        raise ValueError('Unsupported report table.')
    alias = alias or table
    if alias not in (table, 'report_person', 'report_parent'):
        raise ValueError('Unsupported report alias.')
    sid = get_current_society()
    if type(sid) is not int or sid < 1:
        return '0=1'
    bridge = f"""OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
        AND NOT EXISTS (SELECT 1 FROM sentinel_society_records other_owner
          WHERE other_owner.table_name='{table}'
            AND other_owner.record_key=CAST({alias}.id AS TEXT)))""" if legacy else ''
    return f"""EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id={sid} AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records report_owner
            WHERE report_owner.table_name='{table}'
              AND report_owner.record_key=CAST({alias}.id AS TEXT)
              AND report_owner.society_id=selected.id) {bridge}))"""


def _profile(conn, table, reference, historical=True):
    if 'id' not in _columns(conn, table):
        return '0=1'
    owned = _owned(table, 'report_person', legacy=table not in ('residents','family_members','visitors'))
    if table == 'family_members':
        if 'resident_id' not in _columns(conn, table) or 'id' not in _columns(conn, 'residents'):
            return '0=1'
        owned += f""" AND EXISTS (SELECT 1 FROM residents report_parent
            WHERE report_parent.id=report_person.resident_id
              AND {_owned('residents','report_parent',False)})"""
    present = f'EXISTS (SELECT 1 FROM {table} report_person WHERE report_person.id={reference} AND {owned})'
    if not historical:
        return present
    return f'(NOT EXISTS (SELECT 1 FROM {table} report_person WHERE report_person.id={reference}) OR {present})'


def report_condition(conn, table):
    """Return a safe predicate for a fixed, whitelisted outer table name.

    Optional missing tables/columns yield zero rows, never an unscoped fallback.
    The current integer society context is not an account-role permission.
    """
    if table not in TABLES:
        raise ValueError('Unsupported report table.')
    if get_current_society() is None:
        return '0=1'
    if not {'id','status','is_legacy'}.issubset(_columns(conn,'sentinel_societies')):
        return '0=1'
    if not {'table_name','record_key','society_id'}.issubset(_columns(conn,'sentinel_society_records')):
        return '0=1'
    columns = _columns(conn, table)
    if 'id' not in columns:
        return '0=1'
    condition = _owned(table, legacy=table not in ('residents','family_members','visitors','security_events'))

    if table == 'security_events':
        if 'person_id' in columns and 'person_type' not in columns:
            return '0=1'
        return '(' + event_condition(conn.cursor()) + ')'
    if table in ('maintenance_bills','maintenance_payments'):
        required = {'resident_id'} if table == 'maintenance_bills' else {'resident_id','bill_id'}
        if not required.issubset(columns) or 'id' not in _columns(conn,'residents'):
            return '0=1'
        if table == 'maintenance_payments' and not {'id','resident_id'}.issubset(_columns(conn,'maintenance_bills')):
            return '0=1'
        return maintenance_condition(table)
    if table == 'emergency_sos_requests':
        if not {'reporter_type','reporter_id','assigned_staff_group','assigned_staff_id'}.issubset(columns):
            return '0=1'
        if any('id' not in _columns(conn,t) for t in ('residents','security_staff','society_service_staff')):
            return '0=1'
        return sos_condition()
    if table == 'society_complaints':
        if not {'resident_id','assigned_staff_id','assigned_to_type','assigned_to_id'}.issubset(columns):
            return '0=1'
        if any('id' not in _columns(conn,t) for t in ('residents','security_staff','society_service_staff')):
            return '0=1'
        return complaint_condition(table)
    if table in ('security_staff_activity_logs','service_staff_visit_sessions'):
        required = {'staff_id'} if table == 'security_staff_activity_logs' else {'staff_id','staff_group'}
        profiles = ('security_staff',) if table == 'security_staff_activity_logs' else ('security_staff','society_service_staff')
        if not required.issubset(columns) or any('id' not in _columns(conn,t) for t in profiles):
            return '0=1'
        return staff_condition(table)
    if table in ('security_staff_shifts','security_incidents','patrol_assignments'):
        requirements = {'security_staff_shifts':{'staff_id','gate_id'},
                        'security_incidents':{'staff_id','gate_id'},
                        'patrol_assignments':{'staff_id','route_id'}}
        parent = 'patrol_routes' if table == 'patrol_assignments' else 'security_gates'
        if not requirements[table].issubset(columns) or any('id' not in _columns(conn,t) for t in ('security_staff',parent)):
            return '0=1'
        return operations_condition(table)
    if table == 'service_work_orders':
        if not {'staff_group','staff_id','resident_id','society_visit_id','complaint_id','flat_number'}.issubset(columns):
            return '0=1'
        if any('id' not in _columns(conn,t) for t in ('residents','security_staff','society_service_staff','service_staff_visit_sessions')):
            return '0=1'
        if not {'id','resident_id','flat_number'}.issubset(_columns(conn,'society_complaints')):
            return '0=1'
        return work_condition()
    if table == 'family_members':
        if 'resident_id' not in columns:
            return '0=1'
        condition += ' AND ' + _profile(conn,'residents',table+'.resident_id',False)
    if table in ('visit_logs','visitor_visit_requests','blacklist'):
        if 'visitor_id' not in columns:
            return '0=1'
        condition += ' AND ' + _profile(conn,'visitors',table+'.visitor_id',table=='visit_logs')
        if table == 'visitor_visit_requests' and 'resident_id' in columns:
            condition += f' AND ({table}.resident_id IS NULL OR ' + _profile(conn,'residents',table+'.resident_id',False) + ')'
    if table in ('resident_update_requests','complaints') and 'resident_id' in columns:
        condition += ' AND ' + _profile(conn,'residents',table+'.resident_id',table=='complaints')
    if table == 'face_logs' and 'person_id' in columns:
        if 'person_type' not in columns:
            return '0=1'
        choices = []
        for kind in ('resident','family member','familymember','family','visitor','blacklisted','guest',
                     'staff','service staff','society staff','security staff'):
            choices.append(f"(LOWER(TRIM(face_logs.person_type))='{kind}' AND "
                           + _profile(conn,identity_table(kind),'face_logs.person_id') + ')')
        condition += ' AND (face_logs.person_id IS NULL OR ' + ' OR '.join(choices) + ')'
    if table == 'admin_activity_logs' and 'admin_id' in columns:
        if not {'manager_id','society_id'}.issubset(_columns(conn,'sentinel_society_managers')):
            return '0=1'
        sid = int(get_current_society())
        condition += f""" AND (admin_activity_logs.admin_id IS NULL OR EXISTS
            (SELECT 1 FROM sentinel_society_managers report_manager
              WHERE report_manager.manager_id=admin_activity_logs.admin_id
                AND report_manager.society_id={sid}))"""
    if table == 'incidents' and 'staff_id' in columns:
        condition += f' AND ({table}.staff_id IS NULL OR ' + _profile(conn,'security_staff',table+'.staff_id') + ')'
    return '(' + condition + ')'


def require_report_manager(conn, manager_id):
    require_work_manager(conn, manager_id)
    return get_current_society()
