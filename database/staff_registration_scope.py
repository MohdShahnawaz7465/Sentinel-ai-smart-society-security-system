"""Society ownership guards for Society Staff registration requests.

Requests are mapped through ``sentinel_society_records`` like other operational
records. Historical unmapped requests are visible only to the sole active legacy
society; a second society causes those rows to fail closed until they are
explicitly assigned.
"""

from database.society_session import begin_account_scope, get_current_society
from database.staff_work_scope import require_work_manager

TABLE = "staff_registration_requests"
ALLOWED_ALIASES = (TABLE, "r")


def registration_request_condition(alias=TABLE):
    """SQL predicate for requests owned by the currently selected society."""
    if alias not in ALLOWED_ALIASES:
        raise ValueError("Unsupported staff registration request alias.")

    sid = get_current_society()
    if type(sid) is not int or sid < 1:
        return "0=1"

    return f"""EXISTS (SELECT 1 FROM sentinel_societies selected
        WHERE selected.id={sid} AND selected.status='ACTIVE'
          AND (EXISTS (SELECT 1 FROM sentinel_society_records owned
              WHERE owned.table_name='{TABLE}'
                AND owned.record_key=CAST({alias}.id AS TEXT)
                AND owned.society_id=selected.id)
            OR (selected.is_legacy=1
                AND (SELECT COUNT(*) FROM sentinel_societies)=1
                AND NOT EXISTS (SELECT 1 FROM sentinel_society_records any_owner
                    WHERE any_owner.table_name='{TABLE}'
                      AND any_owner.record_key=CAST({alias}.id AS TEXT)))))"""


def map_new_registration_request(conn, society_id, request_id):
    """Map a newly inserted request inside its creating transaction."""
    selected = get_current_society()
    if (
        not conn.in_transaction
        or type(selected) is not int
        or selected < 1
        or int(society_id) != selected
    ):
        raise PermissionError("A selected-society registration transaction is required.")

    conn.execute(
        "INSERT INTO sentinel_society_records(table_name,record_key,society_id) VALUES(?,?,?)",
        (TABLE, str(int(request_id)), selected),
    )


def bind_existing_registration_request(conn, society_id, request_id):
    """Bind a visible legacy request before mutating it; never steal ownership."""
    selected = get_current_society()
    if (
        not conn.in_transaction
        or type(selected) is not int
        or selected != int(society_id)
        or selected < 1
    ):
        raise PermissionError("A selected-society registration transaction is required.")

    row = conn.execute(
        "SELECT society_id FROM sentinel_society_records WHERE table_name=? AND record_key=?",
        (TABLE, str(int(request_id))),
    ).fetchone()
    if row:
        if int(row[0]) != selected:
            raise PermissionError("Staff registration request belongs to another society.")
        return

    # The scoped predicate must prove that an unowned row is safely legacy.
    if not conn.execute(
        f"SELECT 1 FROM staff_registration_requests WHERE id=? AND {registration_request_condition()}",
        (request_id,),
    ).fetchone():
        raise PermissionError("Staff registration request is unavailable in this society.")

    conn.execute(
        "INSERT INTO sentinel_society_records(table_name,record_key,society_id) VALUES(?,?,?)",
        (TABLE, str(int(request_id)), selected),
    )


def begin_registration_write(conn, request_id=None, manager_id=None):
    """Begin an atomic scoped write and validate request/Manager ownership."""
    society_id = begin_account_scope(conn)
    if society_id is None:
        raise PermissionError("Select and unlock an active society first.")

    if manager_id is not None:
        require_work_manager(conn, manager_id)

    if request_id is not None:
        if not conn.execute(
            f"SELECT 1 FROM staff_registration_requests WHERE id=? AND {registration_request_condition()}",
            (request_id,),
        ).fetchone():
            raise ValueError("Staff registration request was not found in this society.")
        bind_existing_registration_request(conn, society_id, request_id)

    return society_id
