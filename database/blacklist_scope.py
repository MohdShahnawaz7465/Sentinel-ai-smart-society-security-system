"""Society ownership checks for blacklist adapters; no import-time writes."""
from database.society_session import begin_account_scope, get_current_society
from database.visit_request_scope import child_condition
from database.visitor_scope import record_condition


def blacklist_condition(alias='b'):
    if alias not in ('b','blacklist'):
        raise ValueError('Unsupported blacklist alias.')
    # Reuse the established child/visitor policy with constant identifiers.
    condition=child_condition('visitor_visit_requests','req')
    condition=condition.replace("'visitor_visit_requests'", "'blacklist'").replace('req.',alias+'.')
    return condition+f' AND EXISTS (SELECT 1 FROM visitors actual WHERE actual.id={alias}.visitor_id)'


def blacklist_available_on(conn, record_id):
    return conn.execute('SELECT b.id,b.visitor_id FROM blacklist b WHERE b.id=? AND '+blacklist_condition(),
        (record_id,get_current_society())).fetchone()


def begin_blacklist_record(conn, record_id):
    sid=begin_account_scope(conn)
    row=blacklist_available_on(conn,record_id) if sid is not None else None
    if row is None:
        return None
    for table,key in [('blacklist',row[0]),('visitors',row[1])]:
        conn.execute('INSERT OR IGNORE INTO sentinel_society_records VALUES(?,?,?)',(table,str(key),sid))
    return sid


def validate_blacklist_children(conn, visitor_id):
    """Never adopt or update another society's related blacklist record."""
    for row in conn.execute('SELECT id FROM blacklist WHERE visitor_id=?',(visitor_id,)):
        if blacklist_available_on(conn,row[0]) is None:
            raise ValueError('Visitor has blacklist history without matching society ownership.')


def map_blacklist(conn, sid, record_id):
    existing=conn.execute("SELECT society_id FROM sentinel_society_records WHERE table_name='blacklist' AND record_key=?",(str(record_id),)).fetchone()
    if existing and existing[0]!=sid:
        raise ValueError('Blacklist record belongs to another society.')
    conn.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('blacklist',?,?)",(str(record_id),sid))


def visitor_selection_on(conn, keyword='', limit=100):
    sid=begin_account_scope(conn)
    if sid is None:
        return []
    columns={r[1] for r in conn.execute('PRAGMA table_info(blacklist)')}
    active="UPPER(COALESCE(b.status,'ACTIVE'))='ACTIVE'" if 'status' in columns else '1=1'
    search='%'+str(keyword or '').strip()+'%'
    query=f'''SELECT visitors.id,visitors.name,visitors.phone,visitors.visitor_type,
        visitors.visiting_flat,visitors.company,visitors.image_path,
        CASE WHEN EXISTS (SELECT 1 FROM blacklist b WHERE b.visitor_id=visitors.id
          AND {active} AND {blacklist_condition()}) THEN 1 ELSE 0 END
        FROM visitors WHERE (visitors.name LIKE ? OR visitors.phone LIKE ?
          OR visitors.visitor_type LIKE ? OR visitors.visiting_flat LIKE ? OR visitors.company LIKE ?)
          AND {record_condition('visitors')}
        ORDER BY visitors.name COLLATE NOCASE ASC,visitors.id ASC LIMIT ?'''
    return conn.execute(query,(sid,)+(search,)*5+(sid,max(1,min(int(limit),500)))).fetchall()
