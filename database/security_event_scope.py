"""Ownership checks for security-event history; role checks remain in portals."""
from database.society_session import get_current_society, begin_account_scope


def identity_table(person_type):
    value = str(person_type or '').strip().lower()
    return {
        'resident': 'residents',
        'family member': 'family_members', 'familymember': 'family_members',
        'family': 'family_members',
        'visitor': 'visitors', 'blacklisted': 'visitors', 'guest': 'visitors',
        'staff': 'society_service_staff', 'service staff': 'society_service_staff',
        'society staff': 'society_service_staff', 'security staff': 'security_staff',
    }.get(value)


def event_condition(cursor):
    """SQL predicate for the fixed security_events table, including active society.

    Only the validated integer context is interpolated; user input is never SQL.
    Historical events remain readable after their identity has been deleted.
    A surviving identity with foreign/missing ownership hides inconsistent rows.
    """
    sid = get_current_society()
    if type(sid) is not int or sid < 1:
        return '0'
    condition = f"""EXISTS (SELECT 1 FROM sentinel_societies selected_society
        WHERE selected_society.id={sid} AND selected_society.status='ACTIVE')
        AND EXISTS (SELECT 1 FROM sentinel_society_records event_owner
        WHERE event_owner.table_name='security_events'
          AND event_owner.record_key=CAST(security_events.id AS TEXT)
          AND event_owner.society_id={sid})"""
    columns = {row[1] for row in cursor.execute('PRAGMA table_info(security_events)')}
    if 'person_id' not in columns:
        return condition
    tables = {row[0] for row in cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table, types in (
        ('residents', ('resident',)),
        ('family_members', ('family member', 'familymember', 'family')),
        ('visitors', ('visitor', 'blacklisted', 'guest')),
        ('society_service_staff', ('staff', 'service staff', 'society staff')),
        ('security_staff', ('security staff',)),
    ):
        if table not in tables:
            continue
        type_sql = ','.join("'" + value + "'" for value in types)
        condition += f""" AND (security_events.person_id IS NULL
            OR LOWER(TRIM(security_events.person_type)) NOT IN ({type_sql})
            OR NOT EXISTS (SELECT 1 FROM {table} identity_record
                WHERE identity_record.id=security_events.person_id)
            OR EXISTS (SELECT 1 FROM sentinel_society_records identity_owner
                WHERE identity_owner.table_name='{table}'
                  AND identity_owner.record_key=CAST(security_events.person_id AS TEXT)
                  AND identity_owner.society_id={sid}))"""
        if table == 'family_members':
            condition += f""" AND (LOWER(TRIM(security_events.person_type)) NOT IN ({type_sql})
                OR NOT EXISTS (SELECT 1 FROM family_members member
                    WHERE member.id=security_events.person_id)
                OR EXISTS (SELECT 1 FROM family_members member
                    JOIN sentinel_society_records parent_owner
                    ON parent_owner.table_name='residents'
                     AND parent_owner.record_key=CAST(member.resident_id AS TEXT)
                    WHERE member.id=security_events.person_id AND parent_owner.society_id={sid}))"""
    return condition


def begin_event_write(conn, person_type=None, person_id=None):
    sid = begin_account_scope(conn)
    if sid is None:
        raise PermissionError('Select an active society before writing security events.')
    table = identity_table(person_type)
    if person_id is not None:
        if table is None:
            raise ValueError('A person ID requires a supported identity type.')
        found = conn.execute(f'''SELECT 1 FROM {table} person
            JOIN sentinel_society_records owner ON owner.table_name=?
             AND owner.record_key=CAST(person.id AS TEXT)
            WHERE person.id=? AND owner.society_id=?''', (table, person_id, sid)).fetchone()
        if not found:
            raise PermissionError('Person is unavailable in the selected society.')
        if table == 'family_members':
            parent = conn.execute('''SELECT 1 FROM family_members member
                JOIN residents resident ON resident.id=member.resident_id
                JOIN sentinel_society_records owner ON owner.table_name='residents'
                 AND owner.record_key=CAST(resident.id AS TEXT)
                WHERE member.id=? AND owner.society_id=?''', (person_id, sid)).fetchone()
            if not parent:
                raise PermissionError('Family household is unavailable in the selected society.')
    return sid


def map_event(conn, society_id, event_id):
    conn.execute('INSERT INTO sentinel_society_records VALUES(?,?,?)',
                 ('security_events', str(event_id), society_id))
