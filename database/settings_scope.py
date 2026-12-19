"""Society-owned configuration and safe operational export predicates."""
from pathlib import Path
from database.society_session import get_current_society
from database.staff_work_scope import require_work_manager
from database.report_scope import report_condition, TABLES as REPORT_TABLES
from database.document_scope import document_condition
from database.manager_scope import activity_condition


def selected_society(conn):
    sid=get_current_society()
    row=conn.execute("SELECT id,name,address,is_legacy FROM sentinel_societies WHERE id=? AND status='ACTIVE'",(sid,)).fetchone()
    if row is None:
        raise PermissionError('Select and unlock an active society first.')
    return tuple(row)


def authorize_settings(conn, manager_id):
    selected_society(conn)
    if manager_id is None:
        raise PermissionError('An active Society Manager is required.')
    require_work_manager(conn,manager_id)
    return get_current_society()


def owned_metadata_condition(table):
    if table not in ('system_settings','database_backups','society_announcements','society_meetings'):
        raise ValueError('Unsupported configuration/export table.')
    sid=get_current_society()
    if sid is None:return '0=1'
    return f"""EXISTS (SELECT 1 FROM sentinel_society_records owner
        WHERE owner.table_name='{table}' AND owner.record_key=CAST({table}.id AS TEXT)
          AND owner.society_id={int(sid)}) OR
        ((SELECT COUNT(*) FROM sentinel_societies)=1 AND EXISTS
          (SELECT 1 FROM sentinel_societies selected WHERE selected.id={int(sid)}
            AND selected.is_legacy=1 AND selected.status='ACTIVE')
         AND NOT EXISTS (SELECT 1 FROM sentinel_society_records other_owner
           WHERE other_owner.table_name='{table}'
             AND other_owner.record_key=CAST({table}.id AS TEXT)))"""


def export_condition(conn, table):
    selected_society(conn)
    if table == 'society_documents':return document_condition()
    if table == 'admin_activity_logs':return activity_condition()
    if table in REPORT_TABLES:return report_condition(conn,table)
    if table not in ('society_announcements','society_meetings'):
        raise ValueError('Unsupported operational export table.')
    result='('+owned_metadata_condition(table)+')'
    columns={r[1] for r in conn.execute(f'PRAGMA table_info({table})')}
    if 'created_by' in columns:
        result+=f""" AND ({table}.created_by IS NULL OR EXISTS
          (SELECT 1 FROM sentinel_society_managers manager_owner
            WHERE manager_owner.manager_id={table}.created_by
              AND manager_owner.society_id={int(get_current_society())}))"""
    return '('+result+')'


def backup_history_condition():
    sid=get_current_society()
    if sid is None:return '0=1'
    # Older full-installation backups are visible only during sole legacy use.
    return f"""(({owned_metadata_condition('database_backups')}) AND (database_backups.created_by IS NULL
        OR NOT EXISTS (SELECT 1 FROM society_admins creator WHERE creator.id=database_backups.created_by)
        OR EXISTS (SELECT 1 FROM sentinel_society_managers creator_owner
          WHERE creator_owner.manager_id=database_backups.created_by AND creator_owner.society_id={int(sid)}))
        AND (EXISTS (SELECT 1 FROM sentinel_backup_scopes scope
        WHERE scope.backup_id=database_backups.id AND scope.society_id={int(sid)}
          AND (scope.backup_kind='SOCIETY_SNAPSHOT'
               OR (SELECT COUNT(*) FROM sentinel_societies)=1))
        OR ((SELECT COUNT(*) FROM sentinel_societies)=1
          AND ({owned_metadata_condition('database_backups')})
          AND NOT EXISTS (SELECT 1 FROM sentinel_backup_scopes any_scope
             WHERE any_scope.backup_id=database_backups.id))))"""


def checked_output_path(path, kind, backup_root, export_root, sid):
    path=Path(path).resolve()
    for root in (Path(backup_root).resolve(),Path(export_root).resolve()):
        if root in path.parents and root/('society_'+str(sid)) not in path.parents:
            raise PermissionError('Output cannot use another society or shared storage folder.')
    if path.suffix.lower()!=kind:
        raise ValueError('Output must use the '+kind+' extension.')
    return path


def snapshot_table(conn, destination, table, condition):
    """Copy whitelisted operational rows, with original column names and values.

    This portable data snapshot deliberately has no restore procedure or account
    secrets. It does not pretend to be a full installation backup.
    """
    cursor=conn.execute(f'SELECT * FROM "{table}" WHERE {condition}')
    columns=[r[0] for r in cursor.description]
    def quote(value):return '"'+value.replace('"','""')+'"'
    types={r[1]:r[2] for r in conn.execute(f'PRAGMA table_info("{table}")')}
    # Preserve affinity without copying triggers, views or unrelated schema data.
    supported={'INTEGER','REAL','TEXT','BLOB','NUMERIC'}
    definition=','.join(quote(c)+' '+(types.get(c,'').upper() if types.get(c,'').upper() in supported else 'BLOB') for c in columns)
    destination.execute('CREATE TABLE '+quote(table)+'('+definition+')')
    rows=cursor.fetchall()
    if rows:destination.executemany('INSERT INTO '+quote(table)+' VALUES('+','.join('?' for _ in columns)+')',rows)
