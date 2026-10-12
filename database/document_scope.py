"""Society ownership, recipient identity and stored-file guards for documents."""
from pathlib import Path
from database.society_session import get_current_society, begin_account_scope
from database.staff_work_scope import _owner_condition, require_work_manager
from database.security_operations_scope import guard_operation_delete
from database.resident_scope import remove_deleted_maps

TABLES = ('society_documents', 'society_document_receipts', 'society_document_history')
RECIPIENT_TABLES = {'RESIDENT':'residents', 'SECURITY_STAFF':'security_staff',
                    'SERVICE_STAFF':'society_service_staff'}
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DOCUMENT_STORAGE = PROJECT_ROOT / 'society_documents'


def _owned(table, alias):
    if table not in TABLES:
        raise ValueError('Unsupported document ownership table.')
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


def document_condition(alias='society_documents'):
    if alias not in ('society_documents', 'd', 'parent_document'):
        raise ValueError('Unsupported document alias.')
    return '(' + _owned('society_documents', alias) + ')'


def _historical_profile(table, reference):
    return f"""(NOT EXISTS (SELECT 1 FROM {table} p WHERE p.id={reference})
        OR EXISTS (SELECT 1 FROM {table} p WHERE p.id={reference}
          AND {_owner_condition(table, 'p')}))"""


def _recipient_condition(kind, reference):
    choices = [f"({kind}='{name}' AND {_historical_profile(table, reference)})"
        for name, table in RECIPIENT_TABLES.items()]
    choices.append(f"""({kind}='SOCIETY_STAFF'
        AND (SELECT COUNT(*) FROM security_staff WHERE id={reference})
          + (SELECT COUNT(*) FROM society_service_staff WHERE id={reference})<=1
        AND {_historical_profile('security_staff', reference)}
        AND {_historical_profile('society_service_staff', reference)})""")
    choices.append(f"""({kind}='MANAGER' AND (NOT EXISTS
        (SELECT 1 FROM society_admins p WHERE p.id={reference})
        OR EXISTS (SELECT 1 FROM sentinel_society_managers manager_owner
          WHERE manager_owner.manager_id={reference}
            AND manager_owner.society_id={int(get_current_society() or 0)})))""")
    return '(' + ' OR '.join(choices) + ')'


def receipt_condition(alias='society_document_receipts'):
    if alias not in ('society_document_receipts', 'r'):
        raise ValueError('Unsupported receipt alias.')
    return f"""({_owned('society_document_receipts', alias)} AND EXISTS
        (SELECT 1 FROM society_documents parent_document
          WHERE parent_document.id={alias}.document_id
            AND {document_condition('parent_document')})
        AND {_recipient_condition(alias+'.recipient_type', alias+'.recipient_id')})"""


def document_history_condition():
    table = 'society_document_history'
    return f"""({_owned(table, table)} AND EXISTS
        (SELECT 1 FROM society_documents parent_document
          WHERE parent_document.id={table}.document_id
            AND {document_condition('parent_document')})
        AND {_recipient_condition(table+'.actor_type', table+'.actor_id')})"""


def require_document_record(conn, document_id):
    if not conn.execute(f'SELECT 1 FROM society_documents WHERE id=? AND {document_condition()}', (document_id,)).fetchone():
        raise PermissionError('Document is unavailable in the selected society.')


def require_document_recipient(conn, recipient_type, recipient_id):
    kind = str(recipient_type or '').strip().upper().replace(' ', '_')
    if kind == 'MANAGER':
        require_work_manager(conn, recipient_id)
        return
    table = RECIPIENT_TABLES.get(kind)
    if kind == 'SOCIETY_STAFF':
        candidates = [t for t in ('security_staff','society_service_staff')
            if conn.execute(f'SELECT 1 FROM {t} WHERE id=?', (recipient_id,)).fetchone()]
        if len(candidates) != 1:
            raise PermissionError('The generic staff recipient ID is missing or ambiguous.')
        table = candidates[0]
    if table is None:
        raise PermissionError('Unsupported document recipient identity.')
    if not conn.execute(f"""SELECT 1 FROM {table} p WHERE p.id=?
        AND {_owner_condition(table, 'p')}
        AND UPPER(COALESCE(p.status,'ACTIVE'))='ACTIVE'""", (recipient_id,)).fetchone():
        raise PermissionError('Recipient is unavailable in the selected active society.')


def guard_document_children(conn, document_id):
    for table, condition in (('society_document_receipts',receipt_condition()),
                             ('society_document_history',document_history_condition())):
        for row in conn.execute(f'SELECT id FROM {table} WHERE document_id=?', (document_id,)).fetchall():
            if not conn.execute(f'SELECT 1 FROM {table} WHERE id=? AND {condition}', (row[0],)).fetchone():
                raise PermissionError('Document contains an unavailable or foreign related record.')


def begin_document_write(conn, document_id=None, manager_id=None):
    sid = begin_account_scope(conn)
    if sid is None:
        raise PermissionError('Select and unlock an active society before changing documents.')
    if manager_id is not None:
        require_work_manager(conn, manager_id)
    if document_id is not None:
        require_document_record(conn, document_id)
        conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('society_documents',?,?)", (str(document_id), sid))
    return sid


def map_document_record(conn, table, record_id):
    if table not in TABLES or not conn.in_transaction or get_current_society() is None:
        raise PermissionError('A document society transaction is required.')
    conn.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)', (table, str(record_id), get_current_society()))


def document_storage_directory(conn, manager_id):
    require_work_manager(conn, manager_id)
    storage = DOCUMENT_STORAGE.resolve()
    folder = storage / ('society_' + str(int(get_current_society())))
    if folder.resolve() != folder:
        raise PermissionError('Society document storage must not redirect to another folder.')
    return folder


def _stored_path(path):
    path = Path(str(path).replace('\\', '/'))
    return (path if path.is_absolute() else PROJECT_ROOT / path).resolve()


def validate_document_file(conn, file_path, document_id=None, new_file=False, deleting=False):
    sid = get_current_society()
    if sid is None:
        raise PermissionError('An active society is required for document files.')
    selected = conn.execute("SELECT 1 FROM sentinel_societies WHERE id=? AND status='ACTIVE'", (sid,)).fetchone()
    if selected is None:
        raise PermissionError('The selected society is inactive.')
    if document_id is not None:
        require_document_record(conn, document_id)
    path = _stored_path(file_path)
    storage = DOCUMENT_STORAGE.resolve()
    own_folder = storage / ('society_' + str(int(sid)))
    legacy = path.parent == storage
    if storage not in path.parents or (own_folder not in path.parents and not legacy):
        raise PermissionError('Document file is outside the selected society storage.')
    if new_file and own_folder not in path.parents:
        raise PermissionError('New document files must use the selected society folder.')
    for row in conn.execute('SELECT id,file_path FROM society_documents').fetchall():
        if row[0] == document_id or _stored_path(row[1]) != path:
            continue
        if new_file or deleting:
            raise PermissionError('Document file is already referenced by another document.')
        require_document_record(conn, row[0])
    if not deleting and not path.is_file():
        raise FileNotFoundError('The stored document file was not found.')
    return path


def guard_document_delete(conn, document_id):
    guard_document_children(conn, document_id)
    guard_operation_delete(conn, 'society_documents', document_id)


def cleanup_document_maps(conn):
    remove_deleted_maps(conn, get_current_society())
