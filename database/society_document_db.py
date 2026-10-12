"""Secure Society Documents lifecycle and audience-access operations."""

import sqlite3
import uuid
from datetime import datetime

from database.create_database import get_connection
from database.resident_notification_db import create_resident_notification
from database.document_scope import (
    document_condition, receipt_condition, document_history_condition,
    require_document_record, require_document_recipient, begin_document_write,
    map_document_record, guard_document_children, guard_document_delete,
    cleanup_document_maps, document_storage_directory, validate_document_file,
)
from database.staff_work_scope import _owner_condition, require_work_manager
from database.society_session import get_current_society


DOCUMENT_STATUSES = (
    "DRAFT",
    "PUBLISHED",
    "ARCHIVED",
)

DOCUMENT_AUDIENCES = (
    "ALL",
    "RESIDENT",
    "SOCIETY_STAFF",
    "MANAGER",
)

RECIPIENT_TYPES = (
    "RESIDENT",
    "SOCIETY_STAFF",
    "SECURITY_STAFF",
    "SERVICE_STAFF",
    "MANAGER",
)

DOCUMENT_CATEGORIES = (
    "CIRCULAR",
    "SOCIETY_RULES",
    "POLICY",
    "FORM",
    "MEETING_MINUTES",
    "MAINTENANCE_NOTICE",
    "EMERGENCY_GUIDE",
    "FINANCIAL_REPORT",
    "LEGAL",
    "OTHER",
)

ALLOWED_EXTENSIONS = (
    ".pdf",
    ".doc",
    ".docx",
    ".xls",
    ".xlsx",
    ".csv",
    ".txt",
    ".jpg",
    ".jpeg",
    ".png",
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


def _nonnegative_integer(value, field_name):
    try:
        value = int(value or 0)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field_name} must be a valid number.") from error
    if value < 0:
        raise ValueError(f"{field_name} cannot be negative.")
    return value


def _normalise(value, allowed, field_name):
    value = _clean(value).upper().replace(" ", "_")
    if value not in allowed:
        raise ValueError(
            f"Invalid {field_name}: {value or 'EMPTY'}. "
            f"Allowed values: {', '.join(allowed)}."
        )
    return value


def _optional_date(value, field_name):
    value = _clean(value)
    if not value:
        return None
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as error:
        raise ValueError(f"{field_name} must use YYYY-MM-DD format.") from error
    return value


def _extension(value):
    value = _clean(value).lower()
    if value and not value.startswith("."):
        value = f".{value}"
    if value not in ALLOWED_EXTENSIONS:
        raise ValueError(
            "Unsupported document type. Allowed: "
            + ", ".join(ALLOWED_EXTENSIONS)
        )
    return value


def _row(value):
    return dict(value) if value is not None else None


def _get_document(cursor, document_id):
    document_id = _positive_id(document_id, "Document ID")
    document = cursor.execute(
        f"""SELECT * FROM society_documents WHERE {document_condition('society_documents')} AND id = ?""",
        (document_id,),
    ).fetchone()
    if document is None:
        raise ValueError("Society document was not found.")
    return document


def _document_number(cursor):
    year = datetime.now().strftime("%Y")
    return f"DOC-{year}-{uuid.uuid4().hex.upper()}"


def _history(
    cursor,
    document_id,
    action_type,
    actor_type,
    actor_id=None,
    actor_name="",
    old_status=None,
    new_status=None,
    details="",
):
    require_document_record(cursor.connection, document_id)
    if _clean(actor_type).upper() != 'MANAGER':
        raise PermissionError('Document lifecycle history requires a Manager.')
    require_work_manager(cursor.connection, actor_id)
    cursor.execute(
        """
        INSERT INTO society_document_history(
            document_id, action_type, old_status, new_status,
            action_details, actor_type, actor_id, actor_name, event_time
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, datetime('now', 'localtime'))
        """,
        (
            _positive_id(document_id, "Document ID"),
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
    map_document_record(cursor.connection, "society_document_history", history_id)
    return history_id


def _manager_id(value):
    return _positive_id(value, "Manager ID")


def _can_access(document, recipient_type):
    recipient_type = _normalise(
        recipient_type, RECIPIENT_TYPES, "recipient type"
    )
    if recipient_type == "MANAGER":
        return True
    audience_type = (
        "SOCIETY_STAFF"
        if recipient_type in (
            "SOCIETY_STAFF",
            "SECURITY_STAFF",
            "SERVICE_STAFF",
        )
        else recipient_type
    )
    return document["audience"] in ("ALL", audience_type)


def _assert_published_access(document, recipient_type):
    if document["status"] != "PUBLISHED":
        raise PermissionError("This document is not currently published.")
    if not _can_access(document, recipient_type):
        raise PermissionError("This document is not available to your portal.")
    today = datetime.now().strftime("%Y-%m-%d")
    if document["effective_date"] and document["effective_date"] > today:
        raise PermissionError("This document is not effective yet.")
    if document["expiry_date"] and document["expiry_date"] < today:
        raise PermissionError("This document has expired.")


def _upsert_receipt(
    cursor,
    document_id,
    recipient_type,
    recipient_id,
    recipient_name="",
):
    recipient_type = _normalise(recipient_type, RECIPIENT_TYPES, "recipient type")
    recipient_id = _positive_id(recipient_id, "Recipient ID")
    document_id = _positive_id(document_id, "Document ID")
    conn = cursor.connection
    require_document_record(conn, document_id)
    require_document_recipient(conn, recipient_type, recipient_id)
    existing = cursor.execute("""SELECT id FROM society_document_receipts
        WHERE document_id=? AND recipient_type=? AND recipient_id=?""",
        (document_id, recipient_type, recipient_id)).fetchone()
    if existing is not None:
        receipt_id = existing['id']
        if not cursor.execute(f"""SELECT 1 FROM society_document_receipts
            WHERE id=? AND {receipt_condition()}""", (receipt_id,)).fetchone():
            raise PermissionError('Existing document receipt belongs to another society or identity.')
        cursor.execute("INSERT OR IGNORE INTO sentinel_society_records VALUES('society_document_receipts',?,?)",
                       (str(receipt_id), get_current_society()))
        cursor.execute("""UPDATE society_document_receipts SET recipient_name=?,
            updated_time=datetime('now','localtime') WHERE id=?""", (_clean(recipient_name), receipt_id))
    else:
        cursor.execute("""INSERT INTO society_document_receipts(
            document_id,recipient_type,recipient_id,recipient_name,created_time,updated_time)
            VALUES(?,?,?,?,datetime('now','localtime'),datetime('now','localtime'))""",
            (document_id, recipient_type, recipient_id, _clean(recipient_name)))
        receipt_id = cursor.lastrowid
        map_document_record(conn, 'society_document_receipts', receipt_id)
    return cursor.execute(f"""SELECT * FROM society_document_receipts
        WHERE id=? AND {receipt_condition()}""", (receipt_id,)).fetchone()


def _notify_residents(document):
    if document["audience"] not in ("ALL", "RESIDENT"):
        return 0
    conn = _connect()
    try:
        try:
            document = _get_document(conn.cursor(), document['id'])
        except ValueError:
            return 0
        if document['status'] != 'PUBLISHED' or document['audience'] not in ('ALL', 'RESIDENT'):
            return 0
        residents = conn.execute(
            f"""
            SELECT id FROM residents
            WHERE {_owner_condition('residents', 'residents')} AND LOWER(COALESCE(status, 'active')) = 'active'
            """
        ).fetchall()
    finally:
        conn.close()
    sent = 0
    for resident in residents:
        try:
            create_resident_notification(
                resident_id=resident["id"],
                notification_type="DOCUMENT",
                title="New Society Document",
                message=(
                    f"{document['title']} ({document['document_number']}) "
                    "is now available in Society Documents."
                ),
                reference_type="SOCIETY_DOCUMENT",
                reference_id=document["id"],
            )
            sent += 1
        except Exception as error:
            print("Document resident notification error:", error)
    return sent


# ==========================================================
# MANAGER DOCUMENT LIFECYCLE
# ==========================================================

def create_society_document(
    title,
    description,
    category,
    audience,
    file_path,
    original_filename,
    file_extension,
    file_size,
    manager_id,
    manager_name="",
    requires_acknowledgement=False,
    effective_date=None,
    expiry_date=None,
    publish_immediately=False,
):
    title = _clean(title)
    if len(title) < 3:
        raise ValueError("Document title must contain at least 3 characters.")
    category = _normalise(category, DOCUMENT_CATEGORIES, "category")
    audience = _normalise(audience, DOCUMENT_AUDIENCES, "audience")
    file_path = _clean(file_path)
    original_filename = _clean(original_filename)
    if not file_path or not original_filename:
        raise ValueError("A document file is required.")
    extension = _extension(file_extension)
    file_size = _nonnegative_integer(file_size, "File size")
    manager_id = _manager_id(manager_id)
    effective_date = _optional_date(effective_date, "Effective date")
    expiry_date = _optional_date(expiry_date, "Expiry date")
    if effective_date and expiry_date and expiry_date < effective_date:
        raise ValueError("Expiry date cannot be before the effective date.")
    status = "PUBLISHED" if publish_immediately else "DRAFT"

    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_document_write(conn, manager_id=manager_id)
        validate_document_file(conn, file_path, new_file=True)
        number = _document_number(cursor)
        cursor.execute(
            """
            INSERT INTO society_documents(
                document_number, title, description, category, audience,
                file_path, original_filename, file_extension, file_size,
                version_number, requires_acknowledgement, status,
                effective_date, expiry_date, uploaded_by, uploaded_by_name,
                published_time, created_time, updated_time
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?,
                    CASE WHEN ? = 'PUBLISHED' THEN datetime('now', 'localtime') END,
                    datetime('now', 'localtime'), datetime('now', 'localtime'))
            """,
            (
                number, title, _clean(description), category, audience,
                file_path, original_filename, extension, file_size,
                1 if requires_acknowledgement else 0, status,
                effective_date, expiry_date, manager_id, _clean(manager_name), status,
            ),
        )
        document_id = cursor.lastrowid
        map_document_record(conn, "society_documents", document_id)
        _history(
            cursor, document_id,
            "DOCUMENT_PUBLISHED" if publish_immediately else "DOCUMENT_CREATED",
            "MANAGER", manager_id, manager_name, None, status,
            f"Created {number}, version 1, for audience {audience}.",
        )
        document = _get_document(cursor, document_id)
        conn.commit()
        if publish_immediately:
            _notify_residents(document)
        return document_id
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def update_document_metadata(
    document_id,
    title,
    description,
    category,
    audience,
    requires_acknowledgement,
    effective_date,
    expiry_date,
    manager_id,
    manager_name="",
):
    title = _clean(title)
    if len(title) < 3:
        raise ValueError("Document title must contain at least 3 characters.")
    category = _normalise(category, DOCUMENT_CATEGORIES, "category")
    audience = _normalise(audience, DOCUMENT_AUDIENCES, "audience")
    effective_date = _optional_date(effective_date, "Effective date")
    expiry_date = _optional_date(expiry_date, "Expiry date")
    if effective_date and expiry_date and expiry_date < effective_date:
        raise ValueError("Expiry date cannot be before the effective date.")
    manager_id = _manager_id(manager_id)

    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_document_write(conn, document_id, manager_id=manager_id)
        guard_document_children(conn, document_id)
        document = _get_document(cursor, document_id)
        if document["status"] == "ARCHIVED":
            raise ValueError("An archived document cannot be edited.")
        cursor.execute(
            """
            UPDATE society_documents
            SET title = ?, description = ?, category = ?, audience = ?,
                requires_acknowledgement = ?, effective_date = ?, expiry_date = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (
                title, _clean(description), category, audience,
                1 if requires_acknowledgement else 0,
                effective_date, expiry_date, document["id"],
            ),
        )
        _history(
            cursor, document["id"], "DOCUMENT_UPDATED", "MANAGER",
            manager_id, manager_name, document["status"], document["status"],
            f"Updated metadata and audience to {audience}.",
        )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def replace_document_version(
    document_id,
    file_path,
    original_filename,
    file_extension,
    file_size,
    manager_id,
    manager_name="",
):
    file_path = _clean(file_path)
    original_filename = _clean(original_filename)
    if not file_path or not original_filename:
        raise ValueError("A replacement document file is required.")
    extension = _extension(file_extension)
    file_size = _nonnegative_integer(file_size, "File size")
    manager_id = _manager_id(manager_id)

    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_document_write(conn, document_id, manager_id=manager_id)
        guard_document_children(conn, document_id)
        document = _get_document(cursor, document_id)
        if document["status"] == "ARCHIVED":
            raise ValueError("An archived document cannot receive a new version.")
        validate_document_file(conn, file_path, new_file=True)
        new_version = int(document["version_number"] or 1) + 1
        cursor.execute(
            """
            UPDATE society_documents
            SET file_path = ?, original_filename = ?, file_extension = ?,
                file_size = ?, version_number = ?,
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (
                file_path, original_filename, extension, file_size,
                new_version, document["id"],
            ),
        )
        _history(
            cursor, document["id"], "DOCUMENT_VERSION_UPDATED", "MANAGER",
            manager_id, manager_name, document["status"], document["status"],
            f"Uploaded version {new_version}: {original_filename}.",
        )
        conn.commit()
        return new_version
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def publish_document(document_id, manager_id, manager_name=""):
    manager_id = _manager_id(manager_id)
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_document_write(conn, document_id, manager_id=manager_id)
        guard_document_children(conn, document_id)
        document = _get_document(cursor, document_id)
        if document["status"] != "DRAFT":
            raise ValueError("Only a draft document can be published.")
        cursor.execute(
            """
            UPDATE society_documents
            SET status = 'PUBLISHED', published_time = datetime('now', 'localtime'),
                archived_time = NULL, updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (document["id"],),
        )
        _history(
            cursor, document["id"], "DOCUMENT_PUBLISHED", "MANAGER",
            manager_id, manager_name, "DRAFT", "PUBLISHED",
            f"Published for audience {document['audience']}.",
        )
        updated = _get_document(cursor, document["id"])
        conn.commit()
        _notify_residents(updated)
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def archive_document(document_id, manager_id, manager_name="", reason=""):
    manager_id = _manager_id(manager_id)
    reason = _clean(reason)
    if not reason:
        raise ValueError("Archive reason is required.")
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_document_write(conn, document_id, manager_id=manager_id)
        guard_document_children(conn, document_id)
        document = _get_document(cursor, document_id)
        if document["status"] != "PUBLISHED":
            raise ValueError("Only a published document can be archived.")
        cursor.execute(
            """
            UPDATE society_documents
            SET status = 'ARCHIVED', archived_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (document["id"],),
        )
        _history(
            cursor, document["id"], "DOCUMENT_ARCHIVED", "MANAGER",
            manager_id, manager_name, "PUBLISHED", "ARCHIVED", reason,
        )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def delete_draft_document(document_id, manager_id, manager_name=""):
    manager_id = _manager_id(manager_id)
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_document_write(conn, document_id, manager_id=manager_id)
        guard_document_children(conn, document_id)
        document = _get_document(cursor, document_id)
        if document["status"] != "DRAFT":
            raise ValueError("Only a draft document can be permanently deleted.")
        file_path = document["file_path"]
        validate_document_file(conn, file_path, document["id"], deleting=True)
        guard_document_delete(conn, document["id"])
        _history(
            cursor, document["id"], "DOCUMENT_DELETED", "MANAGER",
            manager_id, manager_name, "DRAFT", None,
            f"Deleted draft {document['document_number']}.",
        )
        cursor.execute(
            "DELETE FROM society_documents WHERE id = ?",
            (document["id"],),
        )
        cleanup_document_maps(conn)
        conn.commit()
        return file_path
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# SECURE RECIPIENT ACTIONS
# ==========================================================

def get_accessible_documents(
    recipient_type,
    recipient_id,
    category=None,
    keyword="",
    limit=500,
):
    recipient_type = _normalise(
        recipient_type, RECIPIENT_TYPES, "recipient type"
    )
    recipient_id = _positive_id(recipient_id, "Recipient ID")
    clauses = [
        "d.status = 'PUBLISHED'",
        "(d.effective_date IS NULL OR DATE(d.effective_date) <= DATE('now','localtime'))",
        "(d.expiry_date IS NULL OR DATE(d.expiry_date) >= DATE('now','localtime'))",
    ]
    params = []
    if recipient_type != "MANAGER":
        audience_type = (
            "SOCIETY_STAFF"
            if recipient_type in (
                "SOCIETY_STAFF",
                "SECURITY_STAFF",
                "SERVICE_STAFF",
            )
            else recipient_type
        )
        clauses.append("d.audience IN ('ALL', ?)")
        params.append(audience_type)
    if category and _clean(category).upper() != "ALL":
        clauses.append("d.category = ?")
        params.append(_normalise(category, DOCUMENT_CATEGORIES, "category"))
    if _clean(keyword):
        value = f"%{_clean(keyword)}%"
        clauses.append(
            "(d.title LIKE ? OR d.description LIKE ? OR "
            "d.document_number LIKE ? OR d.original_filename LIKE ?)"
        )
        params.extend((value, value, value, value))
    query_params = [recipient_type, recipient_id]
    query_params.extend(params)
    query_params.append(max(1, min(int(limit), 2000)))
    conn = _connect()
    try:
        try:
            require_document_recipient(conn, recipient_type, recipient_id)
        except PermissionError:
            return []
        rows = conn.execute(
            f"""
            SELECT d.*,
                   COALESCE(r.acknowledged, 0) AS recipient_acknowledged,
                   r.first_viewed_time, r.last_viewed_time,
                   COALESCE(r.download_count, 0) AS recipient_download_count
            FROM society_documents d
            LEFT JOIN society_document_receipts r
              ON r.document_id = d.id
             AND r.recipient_type = ?
             AND r.recipient_id = ?
             AND {receipt_condition('r')}
            WHERE {document_condition('d')} AND {' AND '.join(clauses)}
            ORDER BY
                CASE d.category WHEN 'EMERGENCY_GUIDE' THEN 1
                    WHEN 'SOCIETY_RULES' THEN 2 ELSE 3 END,
                d.published_time DESC, d.id DESC
            LIMIT ?
            """,
            tuple(query_params),
        ).fetchall()
        return [dict(item) for item in rows]
    finally:
        conn.close()


def record_document_view(
    document_id,
    recipient_type,
    recipient_id,
    recipient_name="",
):
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_document_write(conn, document_id)
        require_document_recipient(conn, recipient_type, recipient_id)
        document = _get_document(cursor, document_id)
        _assert_published_access(document, recipient_type)
        validate_document_file(conn, document["file_path"], document["id"])
        receipt = _upsert_receipt(
            cursor, document["id"], recipient_type,
            recipient_id, recipient_name,
        )
        cursor.execute(
            """
            UPDATE society_document_receipts
            SET first_viewed_time = COALESCE(
                    first_viewed_time, datetime('now', 'localtime')
                ),
                last_viewed_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (receipt["id"],),
        )
        conn.commit()
        return document["file_path"]
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def acknowledge_document(
    document_id,
    recipient_type,
    recipient_id,
    recipient_name="",
):
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_document_write(conn, document_id)
        require_document_recipient(conn, recipient_type, recipient_id)
        document = _get_document(cursor, document_id)
        _assert_published_access(document, recipient_type)
        receipt = _upsert_receipt(
            cursor, document["id"], recipient_type,
            recipient_id, recipient_name,
        )
        cursor.execute(
            """
            UPDATE society_document_receipts
            SET acknowledged = 1,
                acknowledged_time = COALESCE(
                    acknowledged_time, datetime('now', 'localtime')
                ),
                first_viewed_time = COALESCE(
                    first_viewed_time, datetime('now', 'localtime')
                ),
                last_viewed_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (receipt["id"],),
        )
        conn.commit()
        return True
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def record_document_download(
    document_id,
    recipient_type,
    recipient_id,
    recipient_name="",
):
    conn = _connect()
    cursor = conn.cursor()
    try:
        begin_document_write(conn, document_id)
        require_document_recipient(conn, recipient_type, recipient_id)
        document = _get_document(cursor, document_id)
        _assert_published_access(document, recipient_type)
        validate_document_file(conn, document["file_path"], document["id"])
        receipt = _upsert_receipt(
            cursor, document["id"], recipient_type,
            recipient_id, recipient_name,
        )
        cursor.execute(
            """
            UPDATE society_document_receipts
            SET download_count = download_count + 1,
                last_download_time = datetime('now', 'localtime'),
                first_viewed_time = COALESCE(
                    first_viewed_time, datetime('now', 'localtime')
                ),
                last_viewed_time = datetime('now', 'localtime'),
                updated_time = datetime('now', 'localtime')
            WHERE id = ?
            """,
            (receipt["id"],),
        )
        conn.commit()
        return document["file_path"]
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# MANAGER QUERIES AND STATISTICS
# ==========================================================

def get_society_document_by_id(document_id):
    conn = _connect()
    try:
        return _row(_get_document(conn.cursor(), document_id))
    finally:
        conn.close()


def get_all_society_documents(status=None, audience=None, category=None, keyword="", limit=1000):
    clauses = ["1 = 1"]
    params = []
    if status and _clean(status).upper() != "ALL":
        clauses.append("status = ?")
        params.append(_normalise(status, DOCUMENT_STATUSES, "document status"))
    if audience and _clean(audience).upper() != "ALL_FILTER":
        value = _clean(audience).upper()
        if value != "ALL":
            clauses.append("audience = ?")
            params.append(_normalise(value, DOCUMENT_AUDIENCES, "audience"))
    if category and _clean(category).upper() != "ALL":
        clauses.append("category = ?")
        params.append(_normalise(category, DOCUMENT_CATEGORIES, "category"))
    if _clean(keyword):
        value = f"%{_clean(keyword)}%"
        clauses.append(
            "(title LIKE ? OR description LIKE ? OR document_number LIKE ? "
            "OR original_filename LIKE ?)"
        )
        params.extend((value, value, value, value))
    params.append(max(1, min(int(limit), 3000)))
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM society_documents
            WHERE {document_condition('society_documents')} AND {' AND '.join(clauses)}
            ORDER BY created_time DESC, id DESC LIMIT ?
            """,
            tuple(params),
        ).fetchall()
        return [dict(item) for item in rows]
    finally:
        conn.close()


def get_document_history(document_id):
    document_id = _positive_id(document_id, "Document ID")
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM society_document_history
            WHERE {document_history_condition()} AND document_id = ? ORDER BY event_time ASC, id ASC
            """,
            (document_id,),
        ).fetchall()
        return [dict(item) for item in rows]
    finally:
        conn.close()


def get_document_receipts(document_id):
    document_id = _positive_id(document_id, "Document ID")
    conn = _connect()
    try:
        rows = conn.execute(
            f"""
            SELECT * FROM society_document_receipts
            WHERE {receipt_condition()} AND document_id = ?
            ORDER BY acknowledged DESC, last_viewed_time DESC, id DESC
            """,
            (document_id,),
        ).fetchall()
        return [dict(item) for item in rows]
    finally:
        conn.close()


def society_document_counts(recipient_type=None, recipient_id=None):
    if recipient_type is not None:
        documents = get_accessible_documents(recipient_type, recipient_id, limit=3000)
        return {
            "ALL": len(documents),
            "UNREAD": sum(1 for item in documents if not item["first_viewed_time"]),
            "ACK_REQUIRED": sum(
                1
                for item in documents
                if item["requires_acknowledgement"]
                and not item["recipient_acknowledged"]
            ),
            "ACKNOWLEDGED": sum(
                1 for item in documents if item["recipient_acknowledged"]
            ),
        }

    conn = _connect()
    try:
        row = conn.execute(
            f"""
            SELECT COUNT(*) AS all_count,
                SUM(CASE WHEN status = 'DRAFT' THEN 1 ELSE 0 END) AS draft_count,
                SUM(CASE WHEN status = 'PUBLISHED' THEN 1 ELSE 0 END) AS published_count,
                SUM(CASE WHEN status = 'ARCHIVED' THEN 1 ELSE 0 END) AS archived_count,
                SUM(CASE WHEN status = 'PUBLISHED' AND expiry_date IS NOT NULL
                    AND DATE(expiry_date) < DATE('now','localtime')
                    THEN 1 ELSE 0 END) AS expired_count,
                SUM(CASE WHEN status = 'PUBLISHED' AND requires_acknowledgement = 1
                    THEN 1 ELSE 0 END) AS ack_required_count
            FROM society_documents WHERE {document_condition('society_documents')}
            """
        ).fetchone()
        return {
            "ALL": int(row["all_count"] or 0),
            "DRAFT": int(row["draft_count"] or 0),
            "PUBLISHED": int(row["published_count"] or 0),
            "ARCHIVED": int(row["archived_count"] or 0),
            "EXPIRED": int(row["expired_count"] or 0),
            "ACK_REQUIRED": int(row["ack_required_count"] or 0),
        }
    finally:
        conn.close()


def get_manager_document_file(document_id, manager_id):
    conn = _connect()
    try:
        require_work_manager(conn, manager_id)
        document = _get_document(conn.cursor(), document_id)
        validate_document_file(conn, document['file_path'], document['id'])
        return document['file_path']
    finally:
        conn.close()


def get_recipient_document_file(document_id, recipient_type, recipient_id):
    conn = _connect()
    try:
        require_document_recipient(conn, recipient_type, recipient_id)
        document = _get_document(conn.cursor(), document_id)
        _assert_published_access(document, recipient_type)
        validate_document_file(conn, document['file_path'], document['id'])
        return document['file_path']
    finally:
        conn.close()


def validate_document_upload_source(file_path, manager_id):
    conn = _connect()
    try:
        require_work_manager(conn, manager_id)
        from database.document_scope import DOCUMENT_STORAGE
        from pathlib import Path
        source = Path(file_path).resolve()
        if DOCUMENT_STORAGE.resolve() in source.parents:
            validate_document_file(conn, str(source))
        return source
    finally:
        conn.close()


def get_document_upload_directory(manager_id):
    conn = _connect()
    try:
        return document_storage_directory(conn, manager_id)
    finally:
        conn.close()


def remove_unused_document_file(file_path):
    conn = _connect()
    try:
        begin_document_write(conn)
        path = validate_document_file(conn, file_path, deleting=True)
        # Never unlink a referenced file, including another society's document.
        if path.is_file():
            path.unlink()
        return True
    finally:
        conn.close()


# Compatibility aliases.
create_document = create_society_document
get_documents = get_all_society_documents
get_my_documents = get_accessible_documents
mark_document_read = record_document_view
