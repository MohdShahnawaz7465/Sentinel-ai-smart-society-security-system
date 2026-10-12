"""Read-only reporting queries for the Society Manager dashboard."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from database.create_database import get_connection
from database.report_scope import report_condition, require_report_manager


REPORT_PERIODS = ("TODAY", "7_DAYS", "30_DAYS", "THIS_MONTH", "CUSTOM")


def _date_text(value):
    if isinstance(value, (date, datetime)):
        return value.strftime("%Y-%m-%d")
    return str(value or "").strip()


def normalize_date_range(start_date=None, end_date=None, period="30_DAYS"):
    today = date.today()
    period = str(period or "30_DAYS").strip().upper()

    if period == "TODAY":
        start = end = today
    elif period == "7_DAYS":
        start, end = today - timedelta(days=6), today
    elif period == "THIS_MONTH":
        start, end = today.replace(day=1), today
    elif period == "CUSTOM":
        try:
            start = datetime.strptime(_date_text(start_date), "%Y-%m-%d").date()
            end = datetime.strptime(_date_text(end_date), "%Y-%m-%d").date()
        except ValueError as error:
            raise ValueError("Dates must use YYYY-MM-DD format.") from error
    else:
        start, end = today - timedelta(days=29), today

    if start > end:
        raise ValueError("Start date cannot be after end date.")
    return start.isoformat(), end.isoformat()


def _table_exists(conn, table_name):
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone() is not None


def _columns(conn, table_name):
    if not _table_exists(conn, table_name):
        return set()
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table_name})")}


def _count(conn, sql, parameters=()):
    row = conn.execute(sql, parameters).fetchone()
    return int((row[0] if row else 0) or 0)


def _sum(conn, sql, parameters=()):
    row = conn.execute(sql, parameters).fetchone()
    return float((row[0] if row else 0) or 0)


def _range_clause(column):
    return f"DATE({column}) BETWEEN DATE(?) AND DATE(?)"


def get_manager_report_summary(start_date=None, end_date=None, period="30_DAYS"):
    start, end = normalize_date_range(start_date, end_date, period)
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        return _summary_on(conn, start, end)
    finally:
        conn.close()


def _summary_on(conn, start, end):
    summary = {
        "START_DATE": start,
        "END_DATE": end,
        "ACTIVE_RESIDENTS": 0,
        "VISITOR_ENTRIES": 0,
        "RESIDENT_ENTRIES": 0,
        "TOTAL_ENTRIES": 0,
        "SECURITY_ALERTS": 0,
        "UNKNOWN_DETECTIONS": 0,
        "COMPLAINTS_RAISED": 0,
        "COMPLAINTS_RESOLVED": 0,
        "MAINTENANCE_BILLED": 0.0,
        "MAINTENANCE_COLLECTED": 0.0,
        "PENDING_PAYMENTS": 0,
        "SOS_RAISED": 0,
        "SOS_RESOLVED": 0,
        "STAFF_ACTIONS": 0,
    }

    if _table_exists(conn, "residents"):
        summary["ACTIVE_RESIDENTS"] = _count(
            conn,
            f"SELECT COUNT(*) FROM residents WHERE {report_condition(conn, 'residents')} AND LOWER(COALESCE(status,'active'))='active'",
        )

    if "entry_time" in _columns(conn, "visit_logs"):
        summary["VISITOR_ENTRIES"] = _count(
            conn,
            f"SELECT COUNT(*) FROM visit_logs WHERE {report_condition(conn, 'visit_logs')} AND {_range_clause('entry_time')}",
            (start, end),
        )

    if "entry_time" in _columns(conn, "face_logs"):
        summary["RESIDENT_ENTRIES"] = _count(
            conn,
            f"SELECT COUNT(*) FROM face_logs WHERE {report_condition(conn, 'face_logs')} AND {_range_clause('entry_time')}",
            (start, end),
        )

    summary["TOTAL_ENTRIES"] = (
        summary["VISITOR_ENTRIES"] + summary["RESIDENT_ENTRIES"]
    )

    security_columns = _columns(conn, "security_events")
    if "event_time" in security_columns:
        summary["SECURITY_ALERTS"] = _count(
            conn,
            f"SELECT COUNT(*) FROM security_events WHERE {report_condition(conn, 'security_events')} AND {_range_clause('event_time')}",
            (start, end),
        )
        if "person_type" in security_columns:
            summary["UNKNOWN_DETECTIONS"] = _count(
                conn,
                f"""SELECT COUNT(*) FROM security_events
                    WHERE {report_condition(conn, 'security_events')} AND {_range_clause('event_time')}
                      AND LOWER(COALESCE(person_type,'')) IN ('unknown','blacklisted')""",
                (start, end),
            )

    complaint_table = (
        "society_complaints"
        if _table_exists(conn, "society_complaints")
        else "complaints" if _table_exists(conn, "complaints") else None
    )
    if complaint_table:
        complaint_columns = _columns(conn, complaint_table)
        if "created_time" in complaint_columns:
            summary["COMPLAINTS_RAISED"] = _count(
                conn,
                f"SELECT COUNT(*) FROM {complaint_table} WHERE {report_condition(conn, complaint_table)} AND {_range_clause('created_time')}",
                (start, end),
            )
        if "resolved_time" in complaint_columns:
            summary["COMPLAINTS_RESOLVED"] = _count(
                conn,
                f"SELECT COUNT(*) FROM {complaint_table} WHERE {report_condition(conn, complaint_table)} AND {_range_clause('resolved_time')}",
                (start, end),
            )

    bill_columns = _columns(conn, "maintenance_bills")
    if "created_time" in bill_columns and "total_amount" in bill_columns:
        summary["MAINTENANCE_BILLED"] = _sum(
            conn,
            f"SELECT COALESCE(SUM(total_amount),0) FROM maintenance_bills WHERE {report_condition(conn, 'maintenance_bills')} AND {_range_clause('created_time')}",
            (start, end),
        )

    payment_columns = _columns(conn, "maintenance_payments")
    if "submitted_time" in payment_columns:
        if "amount" in payment_columns:
            status_filter = (
                " AND UPPER(COALESCE(payment_status,'')) IN ('VERIFIED','APPROVED','PAID')"
                if "payment_status" in payment_columns else ""
            )
            summary["MAINTENANCE_COLLECTED"] = _sum(
                conn,
                f"SELECT COALESCE(SUM(amount),0) FROM maintenance_payments WHERE {report_condition(conn, 'maintenance_payments')} AND {_range_clause('submitted_time')}{status_filter}",
                (start, end),
            )
        if "payment_status" in payment_columns:
            summary["PENDING_PAYMENTS"] = _count(
                conn,
                f"SELECT COUNT(*) FROM maintenance_payments WHERE {report_condition(conn, 'maintenance_payments')} AND UPPER(COALESCE(payment_status,''))='PENDING'",
            )

    sos_columns = _columns(conn, "emergency_sos_requests")
    if "created_time" in sos_columns:
        summary["SOS_RAISED"] = _count(
            conn,
            f"SELECT COUNT(*) FROM emergency_sos_requests WHERE {report_condition(conn, 'emergency_sos_requests')} AND {_range_clause('created_time')}",
            (start, end),
        )
    if "resolved_time" in sos_columns:
        summary["SOS_RESOLVED"] = _count(
            conn,
            f"SELECT COUNT(*) FROM emergency_sos_requests WHERE {report_condition(conn, 'emergency_sos_requests')} AND {_range_clause('resolved_time')}",
            (start, end),
        )

    staff_columns = _columns(conn, "security_staff_activity_logs")
    if "event_time" in staff_columns:
        summary["STAFF_ACTIONS"] = _count(
            conn,
            f"SELECT COUNT(*) FROM security_staff_activity_logs WHERE {report_condition(conn, 'security_staff_activity_logs')} AND {_range_clause('event_time')}",
            (start, end),
        )
    return summary


def get_daily_entry_report(start_date, end_date):
    start, end = normalize_date_range(start_date, end_date, "CUSTOM")
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        return _daily_on(conn, start, end)
    finally:
        conn.close()


def _daily_on(conn, start, end):
    results = {}
    for current in (
        date.fromisoformat(start) + timedelta(days=offset)
        for offset in range((date.fromisoformat(end) - date.fromisoformat(start)).days + 1)
    ):
        results[current.isoformat()] = {"resident": 0, "visitor": 0}

    if "entry_time" in _columns(conn, "face_logs"):
        for day, total in conn.execute(
            f"""SELECT DATE(entry_time), COUNT(*) FROM face_logs
                WHERE {report_condition(conn, 'face_logs')} AND {_range_clause('entry_time')} GROUP BY DATE(entry_time)""",
            (start, end),
        ):
            if day in results:
                results[day]["resident"] = int(total or 0)

    if "entry_time" in _columns(conn, "visit_logs"):
        for day, total in conn.execute(
            f"""SELECT DATE(entry_time), COUNT(*) FROM visit_logs
                WHERE {report_condition(conn, 'visit_logs')} AND {_range_clause('entry_time')} GROUP BY DATE(entry_time)""",
            (start, end),
        ):
            if day in results:
                results[day]["visitor"] = int(total or 0)

    return [
        {
            "date": day,
            "resident_entries": values["resident"],
            "visitor_entries": values["visitor"],
            "total_entries": values["resident"] + values["visitor"],
        }
        for day, values in sorted(results.items())
    ]


def get_recent_report_activity(start_date, end_date, limit=100):
    start, end = normalize_date_range(start_date, end_date, "CUSTOM")
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        return _activity_on(conn, start, end, limit)
    finally:
        conn.close()


def _activity_on(conn, start, end, limit=100):
    rows = []
    sources = (
        ("security_events", "event_time", "SECURITY", "person_name", "status"),
        ("emergency_sos_requests", "created_time", "SOS", "reporter_name", "status"),
        ("maintenance_payments", "submitted_time", "PAYMENT", "transaction_reference", "payment_status"),
        ("security_staff_activity_logs", "event_time", "STAFF", "staff_name", "action_type"),
        ("admin_activity_logs", "event_time", "MANAGER", "admin_name", "action_type"),
    )
    for table, time_col, activity_type, name_col, status_col in sources:
        columns = _columns(conn, table)
        if not {time_col, name_col, status_col}.issubset(columns):
            continue
        query = f"""SELECT {time_col}, COALESCE({name_col},'-'), COALESCE({status_col},'-')
                    FROM {table} WHERE {report_condition(conn, table)} AND {_range_clause(time_col)}"""
        for event_time, name, status in conn.execute(query, (start, end)):
            rows.append({
                "event_time": event_time or "-",
                "activity_type": activity_type,
                "name": name or "-",
                "status": status or "-",
            })
    rows.sort(key=lambda item: str(item["event_time"]), reverse=True)
    return rows[:max(1, int(limit))]


def get_complete_manager_report(start_date=None, end_date=None, period="30_DAYS"):
    start, end = normalize_date_range(start_date, end_date, period)
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        return _complete_on(conn, start, end)
    finally:
        conn.close()


def _complete_on(conn, start, end):
    return {
        "summary": _summary_on(conn, start, end),
        "daily_entries": _daily_on(conn, start, end),
        "recent_activity": _activity_on(conn, start, end),
    }


def get_authorized_manager_report(manager_id, start_date=None, end_date=None, period="30_DAYS"):
    """Verify the selected society's Manager and read all sections atomically."""
    start, end = normalize_date_range(start_date, end_date, period)
    conn = get_connection()
    try:
        conn.execute("BEGIN")
        require_report_manager(conn, manager_id)
        return _complete_on(conn, start, end)
    finally:
        conn.close()
