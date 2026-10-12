"""Society checks for the legacy visit-log adapter.

Missing ownership is accepted only while exactly one active legacy society
exists, so entries written by older gate adapters remain visible. Once another
society exists, missing ownership fails closed. Existing foreign ownership is
never reassigned. This bridge does not enable multi-society gate recognition.
"""
from database.society_session import begin_account_scope, get_current_society


def legacy_available(conn, society_id):
    rows = conn.execute('SELECT id,is_legacy,status FROM sentinel_societies').fetchall()
    return len(rows) == 1 and tuple(rows[0]) == (society_id, 1, 'ACTIVE')


def visitor_available(conn, visitor_id):
    society_id = get_current_society()
    if society_id is None:
        return False
    row = conn.execute('SELECT status FROM sentinel_societies WHERE id=?', (society_id,)).fetchone()
    if not row or row[0] != 'ACTIVE':
        return False
    if not conn.execute('SELECT 1 FROM visitors WHERE id=?', (visitor_id,)).fetchone():
        return False
    owner = conn.execute("SELECT society_id FROM sentinel_society_records WHERE table_name='visitors' AND record_key=?", (str(visitor_id),)).fetchone()
    return owner[0] == society_id if owner else legacy_available(conn, society_id)


def visit_condition(alias='visit_logs'):
    if alias not in ('visit_logs', 'log'):
        raise ValueError('Unsupported visit alias.')
    # A single society placeholder scopes both the log and its visitor mapping.
    return f"""EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id=? AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records log_owner
                WHERE log_owner.table_name='visit_logs' AND log_owner.record_key=CAST({alias}.id AS TEXT)
                  AND log_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_log_owner
                  WHERE any_log_owner.table_name='visit_logs' AND any_log_owner.record_key=CAST({alias}.id AS TEXT))))
          AND (EXISTS (SELECT 1 FROM sentinel_society_records visitor_owner
                WHERE visitor_owner.table_name='visitors' AND visitor_owner.record_key=CAST({alias}.visitor_id AS TEXT)
                  AND visitor_owner.society_id=selected.id)
            OR (selected.is_legacy=1 AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_visitor_owner
                  WHERE any_visitor_owner.table_name='visitors' AND any_visitor_owner.record_key=CAST({alias}.visitor_id AS TEXT)))
            OR (NOT EXISTS (SELECT 1 FROM visitors surviving_visitor WHERE surviving_visitor.id={alias}.visitor_id)
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records stale_visitor_owner
                  WHERE stale_visitor_owner.table_name='visitors' AND stale_visitor_owner.record_key=CAST({alias}.visitor_id AS TEXT)))))"""


def map_visit(conn, society_id, visitor_id, log_id):
    if not visitor_available(conn, visitor_id):
        raise ValueError('Visitor is unavailable in the selected society.')
    conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('visitors',?,?)", (str(visitor_id), society_id))
    conn.execute("INSERT INTO sentinel_society_records VALUES('visit_logs',?,?)", (str(log_id), society_id))
