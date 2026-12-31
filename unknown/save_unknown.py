"""Society-scoped unknown-person snapshot and audit-log persistence."""

from datetime import datetime

from database.db import get_connection
from database.security_event_db import add_security_event
from database.unknown_log_scope import (
    begin_unknown_capture,
    map_unknown,
    unknown_condition,
)
from security.snapshot_manager import save_snapshot

DEFAULT_GATE = "Main Gate"


def _insert_unknown_log(
    image_path,
    gate=DEFAULT_GATE,
    status="Pending",
    notes=None,
):
    """Insert a society-mapped row into unknown_logs inside one transaction."""
    if not image_path:
        return None

    conn = get_connection()
    try:
        society_id = begin_unknown_capture(conn)
        now = datetime.now()
        columns = {
            row[1]
            for row in conn.execute("PRAGMA table_info(unknown_logs)").fetchall()
        }
        values = {
            "image_path": image_path,
            "date": now.strftime("%Y-%m-%d"),
            "time": now.strftime("%H-%M-%S"),
            "gate": (gate or DEFAULT_GATE).strip() or DEFAULT_GATE,
            "status": status,
        }
        if "notes" in columns and notes is not None:
            values["notes"] = notes

        col_names = list(values.keys())
        placeholders = ", ".join("?" for _ in col_names)
        cursor = conn.execute(
            f"INSERT INTO unknown_logs ({', '.join(col_names)}) VALUES ({placeholders})",
            tuple(values[col] for col in col_names),
        )
        log_id = cursor.lastrowid
        map_unknown(conn, society_id, log_id)
        conn.commit()
        return log_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_unknown_log_by_image(image_path):
    """Return the latest society-scoped 6-column unknown_logs row for image_path."""
    if not image_path:
        return None

    conn = get_connection()
    try:
        return conn.execute(
            "SELECT id, image_path, date, time, gate, status "
            f"FROM unknown_logs WHERE image_path = ? AND {unknown_condition()} "
            "ORDER BY id DESC LIMIT 1",
            (image_path,),
        ).fetchone()
    finally:
        conn.close()


def save_unknown_face(
    frame,
    gate=DEFAULT_GATE,
    confidence=None,
    flat_number=None,
    notes="Unknown person detected",
    notify_resident=False,
    create_security_event=True,
):
    """Validate active society scope, save snapshot, record DB row, and optionally mirror event."""
    # Pre-check society scope before writing any camera evidence to disk.
    check_conn = get_connection()
    try:
        begin_unknown_capture(check_conn)
    finally:
        check_conn.close()

    image_path = save_snapshot(frame, "unknown", "Unknown")
    if not image_path:
        return None

    try:
        _insert_unknown_log(
            image_path=image_path,
            gate=gate,
            status="Pending",
            notes=notes,
        )
    except PermissionError:
        raise
    except Exception as error:
        print("Unknown log insert failed:", error)
        return None

    if create_security_event:
        try:
            add_security_event(
                name="Unknown",
                person_type="Unknown",
                confidence=confidence,
                status="Detected",
                snapshot=image_path,
                flat_number=flat_number,
                event_type="UNKNOWN_DETECTED",
                gate=gate or DEFAULT_GATE,
                notes=notes,
                notify_resident=notify_resident,
            )
        except Exception as error:
            print("Unknown security event error:", error)

    return image_path


def save_unknown_log_only(
    frame,
    gate=DEFAULT_GATE,
    notes="Unknown person detected",
):
    """Save snapshot and unknown_logs row without creating a duplicate security event."""
    return save_unknown_face(
        frame=frame,
        gate=gate,
        notes=notes,
        notify_resident=False,
        create_security_event=False,
    )
