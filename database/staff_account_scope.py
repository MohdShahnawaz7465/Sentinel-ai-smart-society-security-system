"""Internal ownership predicates for staff account management.

Society context is separate from role permissions. Existing Manager/staff
screens must continue enforcing who may reset passwords or edit accounts.
"""
PAIRS = {
    'security_staff_accounts': 'security_staff',
    'service_staff_accounts': 'society_service_staff',
}


def account_scope_condition(table, alias='a'):
    if table not in PAIRS or alias not in ('a', table):
        raise ValueError('Unsupported staff account scope.')
    profile = PAIRS[table]
    return f"""EXISTS (SELECT 1 FROM sentinel_society_records owned_account
        WHERE owned_account.table_name='{table}'
          AND owned_account.record_key=CAST({alias}.id AS TEXT)
          AND owned_account.society_id=?)
        AND EXISTS (SELECT 1 FROM {profile} owned_profile
            JOIN sentinel_society_records profile_owner
              ON profile_owner.table_name='{profile}'
             AND profile_owner.record_key=CAST(owned_profile.id AS TEXT)
            WHERE owned_profile.id={alias}.staff_id AND profile_owner.society_id=?)"""


def owned_account_id(conn, society_id, table, staff_id):
    if society_id is None:
        return None
    condition = account_scope_condition(table)
    row = conn.execute(f'SELECT a.id FROM {table} a WHERE a.staff_id=? AND {condition}',
                       (staff_id, society_id, society_id)).fetchone()
    return row[0] if row else None


def remove_account_ownership(conn, society_id, table, account_id):
    if table not in PAIRS:
        raise ValueError('Unsupported staff account scope.')
    conn.execute('''DELETE FROM sentinel_society_records
        WHERE table_name=? AND record_key=? AND society_id=?''',
        (table, str(account_id), society_id))
