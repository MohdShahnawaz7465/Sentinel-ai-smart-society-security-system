"""Society-isolated storage and path validation for operational attachments.

New files are written below a category-specific ``society_<id>`` directory.
Historical shared-folder paths are readable only by the sole active legacy
society. Path resolution rejects traversal and symlink escapes before a file is
opened or removed.
"""

from __future__ import annotations

import os
import re
import secrets
import shutil
import subprocess
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path
import customtkinter as ctk

from database.create_database import get_connection
from database.society_session import get_current_society

PROJECT_ROOT = Path(__file__).resolve().parents[1]

CATEGORY_ROOTS = {
    "complaint_attachment": Path("complaint_attachments"),
    "maintenance_payment_proof": Path("maintenance") / "payment_proofs",
    "resident_sos_attachment": Path("emergency_sos") / "resident_attachments",
    "staff_sos_response": Path("emergency_sos") / "staff_responses",
    "staff_registration_upload": Path("staff_registration_uploads"),
    "security_patrol_evidence": Path("patrol_evidence"),
    "security_incident_evidence": Path("incident_evidence"),
    "service_work_evidence": Path("service_work_evidence"),
    "security_staff_photo": Path("uploads") / "security_staff",
    "service_staff_photo": Path("uploads") / "service_staff",
}


def _category_root(category):
    if category not in CATEGORY_ROOTS:
        raise ValueError("Unsupported society attachment category.")
    root = PROJECT_ROOT / CATEGORY_ROOTS[category]
    if root.exists() and root.resolve() != root:
        raise PermissionError("Attachment storage root must not be a symbolic link.")
    return root


def _selected_society_state():
    """Return (society_id, is_legacy, total_societies) for an active context."""
    society_id = get_current_society()
    if type(society_id) is not int or society_id < 1:
        raise PermissionError("Select an active society before accessing attachments.")

    try:
        with closing(get_connection()) as conn:
            row = conn.execute(
                "SELECT is_legacy, status FROM sentinel_societies WHERE id=?",
                (society_id,),
            ).fetchone()
            count = conn.execute(
                "SELECT COUNT(*) FROM sentinel_societies "
                "WHERE UPPER(COALESCE(status, '')) = 'ACTIVE'"
            ).fetchone()[0]
    except Exception as error:
        raise PermissionError("Society access could not be verified for attachments.") from error

    if row is None or str(row[1] or "").upper() != "ACTIVE":
        raise PermissionError("The selected society is unavailable or inactive.")

    return society_id, bool(row[0]), int(count or 0)


def _society_directory(category, society_id, create=True):
    root = _category_root(category)
    if create:
        root.mkdir(parents=True, exist_ok=True)
    if root.exists() and root.resolve() != root:
        raise PermissionError("Attachment storage root redirects outside the project.")

    directory = root / f"society_{int(society_id)}"
    if create:
        directory.mkdir(parents=True, exist_ok=True)
    if directory.exists() and directory.resolve() != directory:
        raise PermissionError("Society attachment storage must not redirect to another folder.")
    if directory.parent != root:
        raise PermissionError("Invalid society attachment storage path.")
    return directory


def store_society_attachment(
    source_path,
    category,
    prefix="attachment",
    allowed_extensions=None,
    max_bytes=15 * 1024 * 1024,
):
    """Copy a selected file into the active society's private attachment folder.

    Returns a project-relative path so the database does not depend on the
    process working directory. Only explicitly allowed extensions are accepted
    when an extension allowlist is provided.
    """
    society_id, _legacy, _count = _selected_society_state()
    root = _category_root(category)

    source_text = str(source_path or "").strip()
    if not source_text:
        return ""

    source = Path(source_text).expanduser()
    if not source.is_file():
        raise ValueError("The selected attachment file was not found.")
    source = source.resolve()
    suffix = source.suffix.lower()

    if allowed_extensions is not None:
        extensions = {str(ext).lower() for ext in allowed_extensions}
        if suffix not in extensions:
            permitted = ", ".join(sorted(extensions))
            raise ValueError(f"This attachment must use one of these file types: {permitted}.")

    try:
        if source.stat().st_size > int(max_bytes):
            raise ValueError("Attachment exceeds the allowed file size.")
    except OSError as error:
        raise ValueError("Unable to read the selected attachment.") from error

    directory = _society_directory(category, society_id, create=True)
    safe_prefix = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(prefix or "attachment"))
    safe_prefix = safe_prefix.strip("._-")[:64] or "attachment"
    filename = (
        f"{safe_prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_"
        f"{secrets.token_hex(4)}{suffix}"
    )
    destination = directory / filename

    # Avoid path swaps if the category directory was replaced between checks.
    if destination.parent.resolve() != directory:
        raise PermissionError("Attachment destination escaped society storage.")

    try:
        shutil.copy2(source, destination)
        if not destination.is_file() or destination.resolve().parent != directory:
            try:
                destination.unlink(missing_ok=True)
            except OSError:
                pass
            raise PermissionError("Saved attachment is outside society storage.")
    except Exception:
        try:
            destination.unlink(missing_ok=True)
        except OSError:
            pass
        raise

    return os.path.relpath(destination, PROJECT_ROOT)


def resolve_society_attachment(stored_path, category, require_exists=True):
    """Resolve a stored attachment only if it belongs to the current society.

    In a database containing multiple societies, legacy files in a shared folder
    are intentionally hidden because their ownership cannot be proven.
    """
    text = str(stored_path or "").strip()
    if not text:
        raise ValueError("No attachment is recorded for this item.")

    society_id, is_legacy, society_count = _selected_society_state()
    root = _category_root(category)
    root = root.resolve()

    raw = Path(text.replace("\\", os.sep))
    candidate = raw if raw.is_absolute() else PROJECT_ROOT / raw
    candidate = candidate.resolve(strict=False)

    if candidate == root or root not in candidate.parents:
        raise PermissionError("Stored attachment is outside its approved storage category.")

    own_directory = root / f"society_{society_id}"
    if own_directory.exists() and own_directory.resolve() != own_directory:
        raise PermissionError("Society attachment storage redirects to another folder.")

    is_own_file = own_directory in candidate.parents
    if not is_own_file:
        relative_parts = candidate.relative_to(root).parts
        looks_like_other_society = bool(relative_parts) and relative_parts[0].lower().startswith("society_")
        legacy_allowed = is_legacy and society_count == 1 and not looks_like_other_society
        if not legacy_allowed:
            raise PermissionError("Attachment belongs to another society or has unverified ownership.")

    if require_exists and not candidate.is_file():
        raise FileNotFoundError("The stored attachment file was not found.")

    return candidate


def remove_society_attachment(stored_path, category):
    """Remove one current-society attachment, refusing foreign/shared paths."""
    path = resolve_society_attachment(stored_path, category, require_exists=False)
    if path.exists() and path.is_file():
        path.unlink()
        return True
    return False


def open_society_attachment(stored_path, category):
    """Open an attachment only after validating selected-society ownership."""
    path = resolve_society_attachment(stored_path, category, require_exists=True)
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])
    return path
