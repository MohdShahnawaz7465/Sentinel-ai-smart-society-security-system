"""In-process society context for authenticated app routes.

Set only after Society PIN validation. Context is not an account login or a
role permission. Worker threads/processes do not inherit authorization.
"""
from contextvars import ContextVar
from database.society_db import _society_id

_current_society = ContextVar('sentinel_current_society', default=None)


def set_current_society(society_id):
    _current_society.set(_society_id(society_id))


def get_current_society():
    return _current_society.get()


def clear_current_society():
    _current_society.set(None)


def begin_account_scope(conn):
    """Take a write transaction before checking account ownership/status."""
    society_id = get_current_society()
    if society_id is None:
        return None
    conn.execute('BEGIN IMMEDIATE')
    row = conn.execute('SELECT status FROM sentinel_societies WHERE id=?', (society_id,)).fetchone()
    return society_id if row and row[0] == 'ACTIVE' else None


def require_profile_owner(conn, society_id, table, record_id):
    """Validate parent ownership. Legacy new profiles are assigned only in one society.

    Old profile registration helpers do not write ownership yet. While exactly
    one migrated society exists, account creation can bind an unowned parent in
    its own transaction. With multiple societies, missing ownership fails closed.
    """
    if society_id is None:
        raise ValueError('Select and unlock a society before creating an account.')
    owner = conn.execute('SELECT society_id FROM sentinel_society_records WHERE table_name=? AND record_key=?',
                         (table, str(record_id))).fetchone()
    if owner:
        if owner[0] != society_id:
            raise ValueError('Profile is unavailable in this society.')
        return
    societies = conn.execute('SELECT id,is_legacy,status FROM sentinel_societies').fetchall()
    if len(societies) != 1 or tuple(societies[0]) != (society_id, 1, 'ACTIVE'):
        raise ValueError('Profile ownership must be assigned during society registration.')
    # Only trusted constant table names from the account adapters are accepted.
    if table not in ('residents', 'security_staff', 'society_service_staff'):
        raise ValueError('Unsupported account profile table.')
    if not conn.execute(f'SELECT 1 FROM "{table}" WHERE id=?', (record_id,)).fetchone():
        raise ValueError('Profile was not found.')
    conn.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)', (table, str(record_id), society_id))


def map_new_account(conn, society_id, table, account_id):
    if table not in ('resident_accounts', 'security_staff_accounts', 'service_staff_accounts'):
        raise ValueError('Unsupported account table.')
    conn.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)', (table, str(account_id), society_id))
