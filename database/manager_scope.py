"""Manager identity and audit ownership checks without import-time writes."""
from database.society_session import get_current_society, begin_account_scope
from database.staff_work_scope import require_work_manager
from database.resident_scope import remove_deleted_maps


def manager_condition(alias='society_admins'):
    if alias not in ('society_admins','a'):
        raise ValueError('Unsupported Manager alias.')
    sid=get_current_society()
    if sid is None:
        return '0=1'
    return f"""EXISTS (SELECT 1 FROM sentinel_society_managers manager_owner
        JOIN sentinel_societies selected ON selected.id=manager_owner.society_id
        WHERE manager_owner.manager_id={alias}.id AND manager_owner.society_id={int(sid)}
          AND manager_owner.status='ACTIVE' AND selected.status='ACTIVE')
        AND UPPER(COALESCE({alias}.role,''))='SOCIETY_MANAGER'"""


def activity_condition(alias='admin_activity_logs'):
    if alias not in ('admin_activity_logs','l'):
        raise ValueError('Unsupported Manager activity alias.')
    sid=get_current_society()
    if sid is None:
        return '0=1'
    sid=int(sid)
    # Immutable snapshots remain readable after the Manager has been deleted.
    # Existing foreign/unlinked actors never expose mixed-ownership records.
    return f"""EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id={sid} AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records activity_owner
            WHERE activity_owner.table_name='admin_activity_logs'
              AND activity_owner.record_key=CAST({alias}.id AS TEXT)
              AND activity_owner.society_id=selected.id)
          OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
            AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
              WHERE any_owner.table_name='admin_activity_logs'
                AND any_owner.record_key=CAST({alias}.id AS TEXT))))
          AND ({alias}.admin_id IS NULL OR NOT EXISTS
            (SELECT 1 FROM society_admins report_actor WHERE report_actor.id={alias}.admin_id)
            OR EXISTS (SELECT 1 FROM sentinel_society_managers manager_owner
              WHERE manager_owner.manager_id={alias}.admin_id
                AND manager_owner.society_id=selected.id)))"""


def begin_manager_write(conn, manager_id=None, active=False):
    sid=begin_account_scope(conn)
    if sid is None:
        raise PermissionError('Select and unlock an active society first.')
    if manager_id is not None:
        if active:
            require_work_manager(conn,manager_id)
        elif not conn.execute(f'SELECT 1 FROM society_admins WHERE id=? AND {manager_condition()}',(manager_id,)).fetchone():
            raise PermissionError('Manager is unavailable in the selected society.')
    return sid


def require_activity_actor(conn, manager_id):
    if manager_id is not None and not conn.execute(f'SELECT 1 FROM society_admins WHERE id=? AND {manager_condition()}',(manager_id,)).fetchone():
        raise PermissionError('Audit actor is unavailable in the selected society.')


def map_manager_activity(conn, activity_id):
    sid=get_current_society()
    if sid is None or not conn.in_transaction:
        raise PermissionError('A society audit transaction is required.')
    conn.execute("INSERT INTO sentinel_society_records VALUES('admin_activity_logs',?,?)",(str(activity_id),sid))


def cleanup_manager_activity_maps(conn):
    remove_deleted_maps(conn,get_current_society())
