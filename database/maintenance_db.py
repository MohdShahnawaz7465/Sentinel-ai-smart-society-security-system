"""Maintenance billing and resident payment operations for Sentinel AI.

Workflow:
    Manager creates/issues bill -> Resident submits payment evidence ->
    Manager verifies/rejects payment -> Balance and audit history update.
"""

import sqlite3
import math
from datetime import datetime

from database.create_database import get_connection
from database.resident_notification_db import create_resident_notification
from database.maintenance_scope import (
    maintenance_condition, begin_maintenance_write, require_maintenance_record,
    require_maintenance_resident, map_maintenance_record, guard_bill_children,
    guard_bill_delete, cleanup_maintenance_maps,
)
from database.staff_work_scope import _owner_condition, require_work_manager


DRAFT = "DRAFT"
ISSUED = "ISSUED"
PARTIALLY_PAID = "PARTIALLY_PAID"
PAID = "PAID"
OVERDUE = "OVERDUE"
CANCELLED = "CANCELLED"

SUBMITTED = "SUBMITTED"
VERIFIED = "VERIFIED"
REJECTED = "REJECTED"

BILL_STATUSES = (
    DRAFT,
    ISSUED,
    PARTIALLY_PAID,
    PAID,
    OVERDUE,
    CANCELLED,
)

PAYMENT_STATUSES = (
    SUBMITTED,
    VERIFIED,
    REJECTED,
)

PAYMENT_METHODS = (
    "UPI",
    "BANK_TRANSFER",
    "CARD",
    "CASH",
    "CHEQUE",
    "OTHER",
)


def _connect():
    conn = get_connection()
    conn.row_factory = sqlite3.Row
    return conn


def _clean(value):
    return str(value or "").strip()


def _positive_id(value, field_name):
    try:
        value = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field_name} must be a valid ID.") from error
    if value <= 0:
        raise ValueError(f"{field_name} must be greater than zero.")
    return value


def _money(value, field_name, allow_zero=True):
    try:
        value = round(float(value or 0), 2)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field_name} must be a valid amount.") from error
    if not math.isfinite(value):
        raise ValueError(f"{field_name} must be a finite amount.")
    if value < 0 or (not allow_zero and value <= 0):
        rule = "zero or more" if allow_zero else "greater than zero"
        raise ValueError(f"{field_name} must be {rule}.")
    return value


def _date(value, field_name):
    value = _clean(value)
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as error:
        raise ValueError(f"{field_name} must use YYYY-MM-DD format.") from error
    return value


def _billing_month(value):
    value = _clean(value)
    try:
        datetime.strptime(value, "%Y-%m")
    except ValueError as error:
        raise ValueError("Billing month must use YYYY-MM format.") from error
    return value


def _normalise_status(value, allowed, field_name):
    value = _clean(value).upper().replace(" ", "_")
    if value not in allowed:
        raise ValueError(
            f"Invalid {field_name}: {value or 'EMPTY'}. "
            f"Allowed values: {', '.join(allowed)}."
        )
    return value


def _row_dict(row):
    return dict(row) if row is not None else None


def _get_bill(cursor, bill_id):
    row = cursor.execute(
        f"""SELECT * FROM maintenance_bills WHERE {maintenance_condition('maintenance_bills', 'maintenance_bills')} AND id = ?""",
        (_positive_id(bill_id, "Bill ID"),),
    ).fetchone()
    if row is None:
        raise ValueError("Maintenance bill was not found.")
    return row


def _get_payment(cursor, payment_id):
    row = cursor.execute(
        f"""SELECT * FROM maintenance_payments WHERE {maintenance_condition('maintenance_payments', 'maintenance_payments')} AND id = ?""",
        (_positive_id(payment_id, "Payment ID"),),
    ).fetchone()
    if row is None:
        raise ValueError("Maintenance payment was not found.")
    return row


def _add_history(
    cursor,
    bill_id,
    action_type,
    actor_type,
    actor_id=None,
    actor_name="",
    old_status=None,
    new_status=None,
    details="",
    payment_id=None,
):
    conn = cursor.connection
    require_maintenance_record(conn, 'maintenance_bills', bill_id)
    if payment_id is not None:
        require_maintenance_record(conn, 'maintenance_payments', payment_id)
        payment = conn.execute('SELECT bill_id FROM maintenance_payments WHERE id=?', (payment_id,)).fetchone()
        if payment['bill_id'] != int(bill_id):
            raise PermissionError('Payment history must refer to its own bill.')
    if _clean(actor_type).upper() == 'MANAGER' and actor_id is not None:
        require_work_manager(conn, actor_id)
    if _clean(actor_type).upper() == 'RESIDENT':
        require_maintenance_resident(conn, actor_id)
        bill = _get_bill(cursor, bill_id)
        if bill['resident_id'] != int(actor_id):
            raise PermissionError('Resident history must refer to their own bill.')
    cursor.execute(
        """
        INSERT INTO maintenance_bill_history(
            bill_id, payment_id, action_type, old_status, new_status,
            action_details, actor_type, actor_id, actor_name, event_time
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now', 'localtime'))
        """,
        (
            _positive_id(bill_id, "Bill ID"),
            payment_id,
            _clean(action_type).upper(),
            old_status,
            new_status,
            _clean(details),
            _clean(actor_type).upper(),
            actor_id,
            _clean(actor_name),
        ),
    )
    history_id = cursor.lastrowid
    map_maintenance_record(conn, "maintenance_bill_history", history_id)
    return history_id


def _notify_resident(bill, title, message):
    if bill is None or bill["resident_id"] is None:
        return None
    try:
        # Re-read after commit, so a stale bill cannot notify another society.
        conn = _connect()
        try:
            bill = _get_bill(conn.cursor(), bill['id'])
        finally:
            conn.close()
        return create_resident_notification(
            resident_id=bill["resident_id"],
            notification_type="MAINTENANCE",
            title=title,
            message=message,
            reference_type="MAINTENANCE_BILL",
            reference_id=bill["id"],
        )
    except Exception as error:
        print("Maintenance notification error:", error)
        return None


def _bill_number(resident_id, billing_month):
    compact_month = billing_month.replace("-", "")
    return f"MB-{compact_month}-{int(resident_id):05d}"


def create_maintenance_bill(
    resident_id,
    billing_month,
    due_date,
    maintenance_amount,
    water_amount=0,
    parking_amount=0,
    late_fee=0,
    other_amount=0,
    notes="",
    manager_id=None,
    manager_name="",
    issue_immediately=True,
):
    """Create one resident bill and optionally issue it immediately."""
    resident_id = _positive_id(resident_id, "Resident ID")
    billing_month = _billing_month(billing_month)
    due_date = _date(due_date, "Due date")
    amounts = {
        "maintenance": _money(maintenance_amount, "Maintenance amount"),
        "water": _money(water_amount, "Water amount"),
        "parking": _money(parking_amount, "Parking amount"),
        "late": _money(late_fee, "Late fee"),
        "other": _money(other_amount, "Other amount"),
    }
    total = round(sum(amounts.values()), 2)
    if total <= 0:
        raise ValueError("The total bill amount must be greater than zero.")

    status = ISSUED if issue_immediately else DRAFT
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_maintenance_write(conn, manager_id=manager_id)
        require_maintenance_resident(conn, resident_id)
        resident = cursor.execute(
            f"""
            SELECT id, name, flat_number
            FROM residents
            WHERE {_owner_condition('residents', 'residents')} AND id = ? AND LOWER(COALESCE(status, 'active')) = 'active'
            """,
            (resident_id,),
        ).fetchone()
        if resident is None:
            raise ValueError("Active resident was not found.")

        # Check raw duplicates as well: an unowned/foreign financial row must
        # never be hidden and then replaced or silently adopted.
        for existing in cursor.execute(
            "SELECT id FROM maintenance_bills WHERE resident_id=? AND billing_month=?",
            (resident_id, billing_month),
        ).fetchall():
            require_maintenance_record(conn, 'maintenance_bills', existing['id'])
        duplicate = cursor.execute(
            f"""
            SELECT id FROM maintenance_bills
            WHERE {maintenance_condition('maintenance_bills', 'maintenance_bills')} AND resident_id = ? AND billing_month = ?
            """,
            (resident_id, billing_month),
        ).fetchone()
        if duplicate is not None:
            raise ValueError(
                f"A maintenance bill already exists for {billing_month}."
            )

        bill_number = _bill_number(resident_id, billing_month)
        cursor.execute(
            """
            INSERT INTO maintenance_bills(
                resident_id, resident_name, flat_number, billing_month,
                bill_number, maintenance_amount, water_amount,
                parking_amount, late_fee, other_amount, total_amount,
                paid_amount, balance_amount, due_date, status, notes,
                issued_by, issued_by_name, issued_time, updated_time
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?,
                    ?, ?, CASE WHEN ? = 'ISSUED'
                        THEN datetime('now', 'localtime') ELSE NULL END,
                    datetime('now', 'localtime'))
            """,
            (
                resident["id"], resident["name"], resident["flat_number"],
                billing_month, bill_number, amounts["maintenance"],
                amounts["water"], amounts["parking"], amounts["late"],
                amounts["other"], total, total, due_date, status,
                _clean(notes), manager_id, _clean(manager_name), status,
            ),
        )
        bill_id = cursor.lastrowid
        map_maintenance_record(conn, "maintenance_bills", bill_id)
        _add_history(
            cursor,
            bill_id,
            "BILL_ISSUED" if issue_immediately else "BILL_CREATED",
            "MANAGER",
            manager_id,
            manager_name,
            new_status=status,
            details=f"Bill {bill_number} created for {billing_month}.",
        )
        bill = _get_bill(cursor, bill_id)
        conn.commit()

        if issue_immediately:
            _notify_resident(
                bill,
                "Maintenance Bill Issued",
                f"Bill {bill_number} for ₹{total:.2f} is due on {due_date}.",
            )
        return bill_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def create_monthly_bills(
    billing_month,
    due_date,
    maintenance_amount,
    water_amount=0,
    parking_amount=0,
    other_amount=0,
    notes="",
    manager_id=None,
    manager_name="",
):
    """Issue the same monthly charge to every active resident without duplicates."""
    conn = _connect()
    try:
        begin_maintenance_write(conn, manager_id=manager_id)
        residents = conn.execute(
            f"""
            SELECT id FROM residents
            WHERE {_owner_condition('residents', 'residents')} AND LOWER(COALESCE(status, 'active')) = 'active'
            ORDER BY id
            """
        ).fetchall()
    finally:
        conn.close()

    created = []
    skipped = []
    failed = []
    for resident in residents:
        try:
            bill_id = create_maintenance_bill(
                resident["id"], billing_month, due_date, maintenance_amount,
                water_amount, parking_amount, 0, other_amount, notes,
                manager_id, manager_name, True,
            )
            created.append(bill_id)
        except ValueError as error:
            if "already exists" in str(error):
                skipped.append(resident["id"])
            else:
                failed.append((resident["id"], str(error)))
        except Exception as error:
            failed.append((resident["id"], str(error)))
    return {"CREATED": created, "SKIPPED": skipped, "FAILED": failed}


def update_draft_bill(
    bill_id,
    due_date,
    maintenance_amount,
    water_amount=0,
    parking_amount=0,
    late_fee=0,
    other_amount=0,
    notes="",
    manager_id=None,
    manager_name="",
):
    """Update amounts only while a bill remains a draft."""
    due_date = _date(due_date, "Due date")
    values = (
        _money(maintenance_amount, "Maintenance amount"),
        _money(water_amount, "Water amount"),
        _money(parking_amount, "Parking amount"),
        _money(late_fee, "Late fee"),
        _money(other_amount, "Other amount"),
    )
    total = round(sum(values), 2)
    if total <= 0:
        raise ValueError("The total bill amount must be greater than zero.")

    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_maintenance_write(conn, 'maintenance_bills', bill_id, manager_id=manager_id)
        bill = _get_bill(cursor, bill_id)
        guard_bill_children(conn, bill["id"])
        if bill["status"] != DRAFT:
            raise ValueError("Only draft bills can be edited.")
        cursor.execute(
            """
            UPDATE maintenance_bills
            SET due_date = ?, maintenance_amount = ?, water_amount = ?,
                parking_amount = ?, late_fee = ?, other_amount = ?,
                total_amount = ?, balance_amount = ?, notes = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (
                due_date, *values, total, total, _clean(notes), bill["id"],
            ),
        )
        _add_history(
            cursor, bill["id"], "BILL_UPDATED", "MANAGER",
            manager_id, manager_name, DRAFT, DRAFT,
            f"Draft total updated to ₹{total:.2f}.",
        )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def issue_bill(bill_id, manager_id=None, manager_name=""):
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_maintenance_write(conn, 'maintenance_bills', bill_id, manager_id=manager_id)
        bill = _get_bill(cursor, bill_id)
        guard_bill_children(conn, bill["id"])
        if bill["status"] != DRAFT:
            raise ValueError("Only a draft bill can be issued.")
        cursor.execute(
            """
            UPDATE maintenance_bills
            SET status = 'ISSUED', issued_by = ?, issued_by_name = ?,
                issued_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (manager_id, _clean(manager_name), bill["id"]),
        )
        updated = _get_bill(cursor, bill["id"])
        _add_history(
            cursor, bill["id"], "BILL_ISSUED", "MANAGER",
            manager_id, manager_name, DRAFT, ISSUED,
            f"Bill {bill['bill_number']} issued.",
        )
        conn.commit()
        _notify_resident(
            updated,
            "Maintenance Bill Issued",
            f"Bill {updated['bill_number']} for ₹{updated['total_amount']:.2f} "
            f"is due on {updated['due_date']}.",
        )
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def submit_maintenance_payment(
    bill_id,
    resident_id,
    amount,
    payment_method,
    transaction_reference="",
    proof_path="",
    resident_notes="",
    resident_name="",
):
    """Submit payment evidence; this does not mark the bill paid."""
    resident_id = _positive_id(resident_id, "Resident ID")
    amount = _money(amount, "Payment amount", allow_zero=False)
    method = _normalise_status(
        payment_method,
        PAYMENT_METHODS,
        "payment method",
    )

    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_maintenance_write(conn, 'maintenance_bills', bill_id)
        require_maintenance_resident(conn, resident_id)
        bill = _get_bill(cursor, bill_id)
        guard_bill_children(conn, bill["id"])
        if bill["resident_id"] != resident_id:
            raise PermissionError("This maintenance bill belongs to another resident.")
        if bill["status"] not in (ISSUED, PARTIALLY_PAID, OVERDUE):
            raise ValueError(f"Payment cannot be submitted for a {bill['status']} bill.")
        if amount > round(float(bill["balance_amount"]), 2):
            raise ValueError("Payment amount cannot exceed the outstanding balance.")

        pending = cursor.execute(
            f"""
            SELECT id FROM maintenance_payments
            WHERE {maintenance_condition('maintenance_payments', 'maintenance_payments')} AND bill_id = ? AND payment_status = 'SUBMITTED'
            LIMIT 1
            """,
            (bill["id"],),
        ).fetchone()
        if pending is not None:
            raise ValueError("A payment for this bill is already awaiting verification.")

        cursor.execute(
            """
            INSERT INTO maintenance_payments(
                bill_id, resident_id, amount, payment_method,
                transaction_reference, proof_path, resident_notes,
                payment_status, submitted_time, updated_time
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'SUBMITTED',
                    datetime('now', 'localtime'), datetime('now', 'localtime'))
            """,
            (
                bill["id"], resident_id, amount, method,
                _clean(transaction_reference), _clean(proof_path),
                _clean(resident_notes),
            ),
        )
        payment_id = cursor.lastrowid
        map_maintenance_record(conn, "maintenance_payments", payment_id)
        _add_history(
            cursor, bill["id"], "PAYMENT_SUBMITTED", "RESIDENT",
            resident_id, resident_name or bill["resident_name"],
            bill["status"], bill["status"],
            f"Payment of ₹{amount:.2f} submitted through {method}.",
            payment_id,
        )
        conn.commit()
        return payment_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def review_maintenance_payment(
    payment_id,
    approved,
    manager_id,
    manager_name="",
    rejection_reason="",
):
    """Verify or reject one submitted payment and update the bill atomically."""
    if not isinstance(approved, bool):
        raise ValueError("Approved must be True or False.")
    manager_id = _positive_id(manager_id, "Manager ID")
    if not approved and not _clean(rejection_reason):
        raise ValueError("A rejection reason is required.")

    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_maintenance_write(conn, 'maintenance_payments', payment_id, manager_id=manager_id)
        payment = _get_payment(cursor, payment_id)
        if payment["payment_status"] != SUBMITTED:
            raise ValueError("This payment has already been reviewed.")
        bill = _get_bill(cursor, payment["bill_id"])
        guard_bill_children(conn, bill['id'])
        old_status = bill["status"]
        if approved:
            if old_status not in (ISSUED, PARTIALLY_PAID, OVERDUE):
                raise ValueError(f"Payment cannot be verified for a {old_status} bill.")
            amount = _money(payment['amount'], 'Payment amount', allow_zero=False)
            if amount > round(float(bill['balance_amount']), 2):
                raise ValueError('Payment amount cannot exceed the outstanding balance.')

        if approved:
            new_paid = round(
                float(bill["paid_amount"] or 0) + float(payment["amount"]),
                2,
            )
            new_balance = round(max(float(bill["total_amount"]) - new_paid, 0), 2)
            new_status = PAID if new_balance <= 0 else PARTIALLY_PAID
            cursor.execute(
                """
                UPDATE maintenance_payments
                SET payment_status = 'VERIFIED', verified_by = ?,
                    verified_by_name = ?, verified_time = datetime('now', 'localtime'),
                    rejection_reason = NULL,
                    updated_time = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (manager_id, _clean(manager_name), payment["id"]),
            )
            cursor.execute(
                """
                UPDATE maintenance_bills
                SET paid_amount = ?, balance_amount = ?, status = ?,
                    paid_time = CASE WHEN ? = 'PAID'
                        THEN datetime('now', 'localtime') ELSE NULL END,
                    updated_time = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (new_paid, new_balance, new_status, new_status, bill["id"]),
            )
            action = "PAYMENT_VERIFIED"
            details = f"Payment of ₹{payment['amount']:.2f} verified."
        else:
            new_status = old_status
            cursor.execute(
                """
                UPDATE maintenance_payments
                SET payment_status = 'REJECTED', verified_by = ?,
                    verified_by_name = ?, verified_time = datetime('now', 'localtime'),
                    rejection_reason = ?,
                    updated_time = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (
                    manager_id, _clean(manager_name),
                    _clean(rejection_reason), payment["id"],
                ),
            )
            action = "PAYMENT_REJECTED"
            details = f"Payment rejected: {_clean(rejection_reason)}"

        _add_history(
            cursor, bill["id"], action, "MANAGER", manager_id,
            manager_name, old_status, new_status, details, payment["id"],
        )
        updated_bill = _get_bill(cursor, bill["id"])
        conn.commit()

        _notify_resident(
            updated_bill,
            "Maintenance Payment Verified" if approved else "Maintenance Payment Rejected",
            (
                f"Your payment of ₹{payment['amount']:.2f} was verified. "
                f"Outstanding balance: ₹{updated_bill['balance_amount']:.2f}."
                if approved
                else f"Your payment was rejected: {_clean(rejection_reason)}"
            ),
        )
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def cancel_maintenance_bill(bill_id, manager_id, manager_name="", reason=""):
    if not _clean(reason):
        raise ValueError("Cancellation reason is required.")
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_maintenance_write(conn, 'maintenance_bills', bill_id, manager_id=manager_id)
        bill = _get_bill(cursor, bill_id)
        guard_bill_children(conn, bill["id"])
        if bill["status"] in (PAID, CANCELLED):
            raise ValueError(f"A {bill['status']} bill cannot be cancelled.")
        if float(bill["paid_amount"] or 0) > 0:
            raise ValueError("A bill with verified payments cannot be cancelled.")
        cursor.execute(
            """
            UPDATE maintenance_bills
            SET status = 'CANCELLED', notes = CASE
                    WHEN TRIM(COALESCE(notes, '')) = '' THEN ?
                    ELSE notes || char(10) || ? END,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (_clean(reason), _clean(reason), bill["id"]),
        )
        updated = _get_bill(cursor, bill["id"])
        _add_history(
            cursor, bill["id"], "BILL_CANCELLED", "MANAGER",
            manager_id, manager_name, bill["status"], CANCELLED,
            _clean(reason),
        )
        conn.commit()
        _notify_resident(
            updated,
            "Maintenance Bill Cancelled",
            f"Bill {bill['bill_number']} was cancelled: {_clean(reason)}",
        )
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def mark_overdue_bills():
    """Move unpaid issued bills past their due date to OVERDUE."""
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_maintenance_write(conn)
        rows = cursor.execute(
            f"""
            SELECT * FROM maintenance_bills
            WHERE {maintenance_condition('maintenance_bills', 'maintenance_bills')} AND status IN ('ISSUED', 'PARTIALLY_PAID')
              AND balance_amount > 0
              AND DATE(due_date) < DATE('now', 'localtime')
            """
        ).fetchall()
        for bill in rows:
            guard_bill_children(conn, bill["id"])
            cursor.execute(
                """
                UPDATE maintenance_bills
                SET status = 'OVERDUE', updated_time = datetime('now', 'localtime')
                WHERE id = ?
                """,
                (bill["id"],),
            )
            _add_history(
                cursor, bill["id"], "BILL_OVERDUE", "SYSTEM",
                old_status=bill["status"], new_status=OVERDUE,
                details="Bill passed its due date with an outstanding balance.",
            )
        conn.commit()
        return len(rows)
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_maintenance_bill_by_id(bill_id):
    conn = _connect()
    try:
        return _row_dict(_get_bill(conn.cursor(), bill_id))
    finally:
        conn.close()


def get_all_maintenance_bills(status=None, keyword="", limit=500):
    clauses = ["1 = 1"]
    params = []
    if status and _clean(status).upper() != "ALL":
        clauses.append("UPPER(status) = ?")
        params.append(_normalise_status(status, BILL_STATUSES, "bill status"))
    if _clean(keyword):
        value = f"%{_clean(keyword)}%"
        clauses.append(
            "(resident_name LIKE ? OR flat_number LIKE ? OR "
            "bill_number LIKE ? OR billing_month LIKE ?)"
        )
        params.extend((value, value, value, value))
    params.append(max(1, min(int(limit), 2000)))
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM maintenance_bills
            WHERE {maintenance_condition('maintenance_bills', 'maintenance_bills')} AND {' AND '.join(clauses)}
            ORDER BY
                CASE status WHEN 'OVERDUE' THEN 1 WHEN 'ISSUED' THEN 2
                    WHEN 'PARTIALLY_PAID' THEN 3 WHEN 'DRAFT' THEN 4
                    WHEN 'PAID' THEN 5 ELSE 6 END,
                due_date ASC, id DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_resident_maintenance_bills(resident_id, status=None, limit=500):
    resident_id = _positive_id(resident_id, "Resident ID")
    clauses = ["resident_id = ?", "status != 'DRAFT'"]
    params = [resident_id]
    if status and _clean(status).upper() != "ALL":
        clauses.append("UPPER(status) = ?")
        params.append(_normalise_status(status, BILL_STATUSES, "bill status"))
    params.append(max(1, min(int(limit), 1000)))
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM maintenance_bills
            WHERE {maintenance_condition('maintenance_bills', 'maintenance_bills')} AND {' AND '.join(clauses)}
            ORDER BY billing_month DESC, id DESC
            LIMIT ?
            """,
            tuple(params),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_bill_payments(bill_id):
    bill_id = _positive_id(bill_id, "Bill ID")
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM maintenance_payments
            WHERE {maintenance_condition('maintenance_payments', 'maintenance_payments')} AND bill_id = ?
            ORDER BY submitted_time DESC, id DESC
            """,
            (bill_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_pending_maintenance_payments(limit=500):
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT p.*, b.bill_number, b.billing_month, b.flat_number,
                   b.resident_name, b.total_amount, b.balance_amount
            FROM maintenance_payments p
            JOIN maintenance_bills b ON b.id = p.bill_id
            WHERE {maintenance_condition('maintenance_payments', 'p')} AND p.payment_status = 'SUBMITTED'
            ORDER BY p.submitted_time ASC, p.id ASC
            LIMIT ?
            """,
            (max(1, min(int(limit), 2000)),),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_maintenance_bill_history(bill_id):
    bill_id = _positive_id(bill_id, "Bill ID")
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM maintenance_bill_history
            WHERE {maintenance_condition('maintenance_bill_history', 'maintenance_bill_history')} AND bill_id = ?
            ORDER BY event_time ASC, id ASC
            """,
            (bill_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def maintenance_counts(resident_id=None):
    where = ""
    params = []
    if resident_id is not None:
        where = "WHERE resident_id = ? AND status != 'DRAFT'"
        params.append(_positive_id(resident_id, "Resident ID"))
    conn = _connect()
    try:
        row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS all_count,
                SUM(CASE WHEN status = 'DRAFT' THEN 1 ELSE 0 END) AS draft_count,
                SUM(CASE WHEN status = 'ISSUED' THEN 1 ELSE 0 END) AS issued_count,
                SUM(CASE WHEN status = 'PARTIALLY_PAID' THEN 1 ELSE 0 END) AS partial_count,
                SUM(CASE WHEN status = 'PAID' THEN 1 ELSE 0 END) AS paid_count,
                SUM(CASE WHEN status = 'OVERDUE' THEN 1 ELSE 0 END) AS overdue_count,
                SUM(CASE WHEN status = 'CANCELLED' THEN 1 ELSE 0 END) AS cancelled_count,
                COALESCE(SUM(total_amount), 0) AS total_billed,
                COALESCE(SUM(paid_amount), 0) AS total_paid,
                COALESCE(SUM(balance_amount), 0) AS total_balance
            FROM maintenance_bills WHERE {maintenance_condition('maintenance_bills', 'maintenance_bills')} {where.replace('WHERE', 'AND', 1)}
            """,
            tuple(params),
        ).fetchone()
        pending_query = f"""
            SELECT COUNT(*) FROM maintenance_payments p
            JOIN maintenance_bills b ON b.id = p.bill_id
            WHERE {maintenance_condition('maintenance_payments', 'p')} AND p.payment_status = 'SUBMITTED'
        """
        pending_params = []
        if resident_id is not None:
            pending_query += " AND b.resident_id = ?"
            pending_params.append(resident_id)
        pending = conn.execute(pending_query, tuple(pending_params)).fetchone()[0]
        return {
            "ALL": int(row["all_count"] or 0),
            "DRAFT": int(row["draft_count"] or 0),
            "ISSUED": int(row["issued_count"] or 0),
            "PARTIALLY_PAID": int(row["partial_count"] or 0),
            "PAID": int(row["paid_count"] or 0),
            "OVERDUE": int(row["overdue_count"] or 0),
            "CANCELLED": int(row["cancelled_count"] or 0),
            "PENDING_PAYMENTS": int(pending or 0),
            "TOTAL_BILLED": round(float(row["total_billed"] or 0), 2),
            "TOTAL_PAID": round(float(row["total_paid"] or 0), 2),
            "TOTAL_BALANCE": round(float(row["total_balance"] or 0), 2),
        }
    finally:
        conn.close()


def delete_draft_bill(bill_id):
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_maintenance_write(conn, 'maintenance_bills', bill_id)
        bill = _get_bill(cursor, bill_id)
        guard_bill_children(conn, bill["id"])
        if bill["status"] != DRAFT:
            raise ValueError("Only a draft bill can be deleted.")
        guard_bill_delete(conn, bill["id"])
        cursor.execute("DELETE FROM maintenance_bills WHERE id = ?", (bill["id"],))
        changed = cursor.rowcount
        cleanup_maintenance_maps(conn)
        conn.commit()
        return changed > 0
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
