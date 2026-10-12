"""Society-scoped data access using the existing ownership map.

This is an internal repository layer, not user authentication or role access.
Callers must obtain society_id from an authenticated session, never a form.
No old table, tuple column order, or existing workflow is changed on import.
Old helpers do not become isolated automatically: integration is still required.
"""
from contextlib import closing
from collections.abc import Mapping
from database import society_db as registry


class SocietyScopeError(PermissionError):
    """Inactive society, missing ownership, or cross-society relationship."""


def _active(conn, society_id):
    society_id = registry._society_id(society_id)
    row = conn.execute('SELECT status FROM sentinel_societies WHERE id=?', (society_id,)).fetchone()
    if not row or row[0] != 'ACTIVE':
        raise SocietyScopeError('An active society is required.')
    return society_id


def _schema(conn, table):
    if not isinstance(table, str) or table in registry.REGISTRY_TABLES or table.startswith('sqlite_'):
        raise ValueError('A business table is required.')
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
        raise ValueError('Unknown business table.')
    columns = conn.execute(f'PRAGMA table_info({registry._quote_identifier(table)})').fetchall()
    keys = [row[1] for row in columns if row[5]]
    if len(keys) != 1:
        raise ValueError('A single primary key is required for society ownership.')
    return {row[1] for row in columns}, keys[0]


def _values(columns, values):
    if not isinstance(values, Mapping) or not values:
        raise ValueError('A non-empty column/value mapping is required.')
    if any(not isinstance(key, str) or key not in columns for key in values):
        raise ValueError('Unknown column.')
    return dict(values)


def _owner(conn, society_id, table, key):
    return conn.execute('''SELECT 1 FROM sentinel_society_records
        WHERE table_name=? AND record_key=? AND society_id=?''',
        (table, str(key), society_id)).fetchone() is not None


def _relationships(conn, society_id, table, row):
    """Reject even valid SQLite FKs when the target belongs to another society."""
    foreign_keys = conn.execute(f'PRAGMA foreign_key_list({registry._quote_identifier(table)})').fetchall()
    grouped = {}
    for foreign_key in foreign_keys:
        grouped.setdefault(foreign_key[0], []).append(foreign_key)
    for group in grouped.values():
        if len(group) != 1:
            raise SocietyScopeError('Composite foreign keys require an explicit scoped adapter.')
        relation = group[0]
        target, source_column, target_column = relation[2], relation[3], relation[4]
        value = row[source_column]
        if value is None:
            continue
        if target in registry.REGISTRY_TABLES:
            raise SocietyScopeError('Registry relationships require an explicit scoped adapter.')
        _, target_key = _schema(conn, target)
        target_column = target_column or target_key
        quoted_table = registry._quote_identifier(target)
        quoted_column = registry._quote_identifier(target_column)
        quoted_key = registry._quote_identifier(target_key)
        record = conn.execute(f'SELECT {quoted_key} FROM {quoted_table} WHERE {quoted_column}=?',
                              (value,)).fetchone()
        if not record or not _owner(conn, society_id, target, record[0]):
            raise SocietyScopeError('Related record does not belong to this society.')


def get_owned_record(society_id, table, record_key, database_path=None):
    """Return a dict for an owned row, or None for foreign/unowned/missing rows."""
    with closing(registry._connect(database_path)) as conn, conn:
        conn.execute('BEGIN')
        society_id = _active(conn, society_id)
        _, key = _schema(conn, table)
        row = conn.execute(f'''SELECT b.* FROM {registry._quote_identifier(table)} b
            JOIN sentinel_society_records o ON o.table_name=?
              AND o.record_key=CAST(b.{registry._quote_identifier(key)} AS TEXT)
            WHERE o.society_id=? AND b.{registry._quote_identifier(key)}=?''',
            (table, society_id, record_key)).fetchone()
        return dict(row) if row else None


def list_owned_records(society_id, table, filters=None, limit=100, offset=0, database_path=None):
    """Paginated owned rows; exact column equality filters, no raw SQL accepted."""
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
        raise ValueError('Limit must be an integer between 1 and 500.')
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise ValueError('Offset must be a non-negative integer.')
    with closing(registry._connect(database_path)) as conn, conn:
        conn.execute('BEGIN')
        society_id = _active(conn, society_id)
        columns, key = _schema(conn, table)
        selected = {} if filters is None else _values(columns, filters)
        where = ['o.society_id=?']
        parameters = [table, society_id]
        for column, value in selected.items():
            field = 'b.' + registry._quote_identifier(column)
            where.append(field + (' IS NULL' if value is None else '=?'))
            if value is not None:
                parameters.append(value)
        parameters.extend((limit, offset))
        rows = conn.execute(f'''SELECT b.* FROM {registry._quote_identifier(table)} b
            JOIN sentinel_society_records o ON o.table_name=?
              AND o.record_key=CAST(b.{registry._quote_identifier(key)} AS TEXT)
            WHERE {' AND '.join(where)} ORDER BY b.{registry._quote_identifier(key)} LIMIT ? OFFSET ?''',
            parameters).fetchall()
        return [dict(row) for row in rows]


def insert_owned_record(society_id, table, values, database_path=None):
    """Insert a business row and its ownership atomically; validate related owners.

    This does not replace domain checks such as approval, blacklist, password
    validation or entry deduplication. Domain adapters must retain those checks.
    """
    with closing(registry._connect(database_path)) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        society_id = _active(conn, society_id)
        columns, key = _schema(conn, table)
        values = _values(columns, values)
        quoted_table = registry._quote_identifier(table)
        fields = ','.join(registry._quote_identifier(column) for column in values)
        placeholders = ','.join('?' for _ in values)
        cursor = conn.execute(f'INSERT INTO {quoted_table}({fields}) VALUES({placeholders})', tuple(values.values()))
        row = conn.execute(f'SELECT * FROM {quoted_table} WHERE rowid=?', (cursor.lastrowid,)).fetchone()
        if row is None or row[key] is None:
            raise SocietyScopeError('Insert requires a non-null primary key and a rowid table.')
        _relationships(conn, society_id, table, row)
        conn.execute('INSERT INTO sentinel_society_records(table_name,record_key,society_id) VALUES(?,?,?)',
                     (table, str(row[key]), society_id))
        return dict(row)


def update_owned_record(society_id, table, record_key, values, database_path=None):
    """Update an owned row atomically; primary keys and ownership cannot change."""
    with closing(registry._connect(database_path)) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        society_id = _active(conn, society_id)
        columns, key = _schema(conn, table)
        values = _values(columns, values)
        if key in values:
            raise ValueError('Primary key changes are not allowed.')
        if not _owner(conn, society_id, table, record_key):
            raise SocietyScopeError('Record is unavailable in this society.')
        quoted_table = registry._quote_identifier(table)
        quoted_key = registry._quote_identifier(key)
        if not conn.execute(f'SELECT 1 FROM {quoted_table} WHERE {quoted_key}=?', (record_key,)).fetchone():
            raise SocietyScopeError('Record is unavailable in this society.')
        changes = ','.join(registry._quote_identifier(column)+'=?' for column in values)
        conn.execute(f'UPDATE {quoted_table} SET {changes} WHERE {quoted_key}=?',
                     (*values.values(), record_key))
        row = conn.execute(f'SELECT * FROM {quoted_table} WHERE {quoted_key}=?', (record_key,)).fetchone()
        _relationships(conn, society_id, table, row)
        return dict(row)
