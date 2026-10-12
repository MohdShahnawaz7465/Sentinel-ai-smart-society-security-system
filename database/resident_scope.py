"""Internal resident/family ownership checks; callers retain role permissions."""
from database.society_session import begin_account_scope


def owned_condition(table):
    if table not in ('residents', 'family_members'):
        raise ValueError('Unsupported resident scope table.')
    condition = f"""EXISTS (SELECT 1 FROM sentinel_society_records own_record
        WHERE own_record.table_name='{table}'
          AND own_record.record_key=CAST({table}.id AS TEXT)
          AND own_record.society_id=?)"""
    if table == 'family_members':
        condition += """ AND EXISTS (SELECT 1 FROM residents parent
            JOIN sentinel_society_records own_parent ON own_parent.table_name='residents'
             AND own_parent.record_key=CAST(parent.id AS TEXT)
            WHERE parent.id=family_members.resident_id AND own_parent.society_id=?)"""
    return condition


def scope_parameters(table, society_id):
    return (society_id, society_id) if table == 'family_members' else (society_id,)


def owns_record(conn, society_id, table, record_id):
    if society_id is None:
        return False
    predicate = owned_condition(table)
    return conn.execute(f'SELECT 1 FROM {table} WHERE id=? AND {predicate}',
                        (record_id, *scope_parameters(table, society_id))).fetchone() is not None


def map_record(conn, society_id, table, record_id):
    if table not in ('residents','family_members') or society_id is None:
        raise ValueError('Select an active society before registration.')
    conn.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)',
                 (table,str(record_id),society_id))


def guard_household(conn, society_id, resident_id):
    """Refuse mixed/unowned family rows before counters, updates or deletion."""
    for row in conn.execute('SELECT id FROM family_members WHERE resident_id=?',(resident_id,)):
        if not owns_record(conn,society_id,'family_members',row[0]):
            raise ValueError('Household contains a family record without matching society ownership.')
    # Protect cascades and linked rows even if old data has an inconsistent FK.
    from database.society_db import _quote_identifier
    tables=conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
    member_ids=[row[0] for row in conn.execute('SELECT id FROM family_members WHERE resident_id=?',(resident_id,))]
    for table_row in tables:
        table=table_row[0]
        if table.startswith('sentinel_'):
            continue
        columns=conn.execute(f'PRAGMA table_info({_quote_identifier(table)})').fetchall()
        keys=[column[1] for column in columns if column[5]]
        if len(keys)!=1:
            continue
        for relation in conn.execute(f'PRAGMA foreign_key_list({_quote_identifier(table)})').fetchall():
            targets=[resident_id] if relation[2]=='residents' else member_ids if relation[2]=='family_members' else []
            if relation[4] not in (None,'','id'):
                continue
            for target in targets:
                child_rows=conn.execute(f'SELECT {_quote_identifier(keys[0])} FROM {_quote_identifier(table)} WHERE {_quote_identifier(relation[3])}=?',(target,)).fetchall()
                for child in child_rows:
                    owner=conn.execute('SELECT society_id FROM sentinel_society_records WHERE table_name=? AND record_key=?',(table,str(child[0]))).fetchone()
                    if owner and owner[0]!=society_id:
                        raise ValueError('Household has a related record owned by another society.')


def remove_deleted_maps(conn, society_id):
    """Remove only stale ownership rows after successful SQLite cascades.

    Real historical rows remain mapped. Run inside the same deletion transaction.
    """
    from database.society_db import _quote_identifier
    rows=conn.execute('SELECT table_name,record_key FROM sentinel_society_records WHERE society_id=?',
                      (society_id,)).fetchall()
    schemas={}
    for table,key in rows:
        if table not in schemas:
            columns=conn.execute(f'PRAGMA table_info({_quote_identifier(table)})').fetchall()
            keys=[column[1] for column in columns if column[5]]
            schemas[table]=keys[0] if len(keys)==1 else None
        column=schemas[table]
        if column and not conn.execute(f'SELECT 1 FROM {_quote_identifier(table)} WHERE {_quote_identifier(column)}=?',
                                       (key,)).fetchone():
            conn.execute('DELETE FROM sentinel_society_records WHERE table_name=? AND record_key=? AND society_id=?',
                         (table,key,society_id))
