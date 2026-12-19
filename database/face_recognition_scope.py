"""Society-isolated storage, paths and preprocessing for face recognition.

Provides path resolution for face datasets, trained models, and identity labels
per society, with graceful fallback to historical unpartitioned paths for the
legacy society. Also standardizes face illumination (histogram equalization)
to improve OpenCV LBPH recognition reliability.
"""

from __future__ import annotations

import os
from contextlib import closing
from pathlib import Path
from typing import Optional, Tuple, Any

import cv2

from database.society_session import get_current_society


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_IMAGE_SIZE = (200, 200)


def _active_society_info(society_id: Optional[int] = None) -> Tuple[Optional[int], bool]:
    """Return (resolved_society_id, is_legacy) for the current or given context.

    If society_id is not supplied, it is resolved from the active session.
    Returns (None, False) if no society is active or found.
    """
    sid = society_id if society_id is not None else get_current_society()
    if sid is None:
        return None, False

    try:
        from database.create_database import get_connection
        with closing(get_connection()) as conn:
            row = conn.execute(
                "SELECT is_legacy, status FROM sentinel_societies WHERE id = ?",
                (int(sid),),
            ).fetchone()
            if row and row[1] == "ACTIVE":
                return int(sid), bool(row[0])
    except BaseException:
        pass

    return int(sid), False


def get_society_dataset_dir(society_id: Optional[int] = None) -> Path:
    """Return the dataset directory for a society, creating it if needed.

    For the sole active legacy society without a partitioned folder,
    the root 'dataset' directory is preserved for backwards compatibility.
    """
    sid, is_legacy = _active_society_info(society_id)
    root_dataset = PROJECT_ROOT / "dataset"

    if sid is None:
        return root_dataset

    scoped_dir = root_dataset / f"society_{sid}"
    if scoped_dir.is_dir() or not is_legacy:
        scoped_dir.mkdir(parents=True, exist_ok=True)
        return scoped_dir

    # Legacy society fallback to existing root dataset if scoped dir doesn't exist
    return root_dataset


def get_society_trainer_dir(society_id: Optional[int] = None) -> Path:
    """Return the trainer directory for a society."""
    sid, is_legacy = _active_society_info(society_id)
    root_trainer = PROJECT_ROOT / "trainer1"

    if sid is None:
        return root_trainer

    scoped_dir = root_trainer / f"society_{sid}"
    if scoped_dir.is_dir() or not is_legacy:
        scoped_dir.mkdir(parents=True, exist_ok=True)
        return scoped_dir

    # Legacy society fallback to root trainer1
    return root_trainer


def get_society_model_path(society_id: Optional[int] = None) -> Path:
    """Return the path to the trained LBPH model (trainer.yml)."""
    sid, is_legacy = _active_society_info(society_id)
    if sid is None:
        return PROJECT_ROOT / "trainer1" / "trainer.yml"

    scoped_model = get_society_trainer_dir(sid) / "trainer.yml"
    if scoped_model.is_file() or not is_legacy:
        return scoped_model

    root_model = PROJECT_ROOT / "trainer1" / "trainer.yml"
    return root_model if root_model.is_file() else scoped_model


def get_society_labels_path(society_id: Optional[int] = None) -> Path:
    """Return the path to the identity label mapping (labels.json).

    For the partitioned setup, labels are stored inside the society's trainer directory.
    For legacy unpartitioned setups, root labels.json is supported.
    """
    sid, is_legacy = _active_society_info(society_id)
    if sid is None:
        return PROJECT_ROOT / "labels.json"

    scoped_path = get_society_trainer_dir(sid) / "labels.json"
    if scoped_path.is_file() or not is_legacy:
        return scoped_path

    # Fallback to root labels.json for legacy setup
    root_labels = PROJECT_ROOT / "labels.json"
    return root_labels if root_labels.is_file() else scoped_path


def get_society_sface_path(society_id: Optional[int] = None) -> Path:
    """Return the path to the society-scoped SFace deep embedding gallery."""
    sid, is_legacy = _active_society_info(society_id)
    if sid is None:
        return PROJECT_ROOT / "trainer1" / "sface_embeddings.npz"

    scoped_path = get_society_trainer_dir(sid) / "sface_embeddings.npz"
    if scoped_path.is_file() or not is_legacy:
        return scoped_path

    root_sface = PROJECT_ROOT / "trainer1" / "sface_embeddings.npz"
    return root_sface if root_sface.is_file() else scoped_path


def normalize_face_for_recognition(
    face_image: Any,
    target_size: Tuple[int, int] = DEFAULT_IMAGE_SIZE
) -> Any:
    """Preprocess a cropped face image to normalize lighting and contrast.

    Applies histogram equalization on grayscale faces to counter uneven
    lighting, shadows, or camera exposure variations, and resizes to target_size.
    Safe against mock cv2 objects used in test suites.
    """
    if face_image is None or getattr(face_image, "size", 0) == 0:
        return face_image

    # Convert to single-channel grayscale if 3-channel BGR/RGB
    if hasattr(cv2, "cvtColor") and hasattr(face_image, "shape") and len(face_image.shape) == 3:
        try:
            gray = cv2.cvtColor(face_image, cv2.COLOR_BGR2GRAY)
        except Exception:
            gray = face_image
    else:
        gray = face_image

    # Histogram equalization balances contrast across dark and bright regions
    if hasattr(cv2, "equalizeHist"):
        try:
            gray = cv2.equalizeHist(gray)
        except Exception:
            pass

    # Standardize image dimensions
    if hasattr(cv2, "resize"):
        try:
            return cv2.resize(gray, target_size, interpolation=getattr(cv2, "INTER_AREA", 3))
        except Exception:
            try:
                return cv2.resize(gray, target_size)
            except Exception:
                return gray

    return gray


def is_person_in_society(conn, person_type: str, person_id: int, society_id: int) -> bool:
    """Check if a person belongs to the specified society."""
    type_to_table = {
        "Resident": "residents",
        "Family Member": "family_members",
        "Visitor": "visitors",
        "Security Staff": "security_staff",
        "Service Staff": "society_service_staff",
    }
    table = type_to_table.get(person_type)
    if not table:
        return False

    # Check direct ownership in sentinel_society_records
    row = conn.execute(
        "SELECT society_id FROM sentinel_society_records WHERE table_name = ? AND record_key = ?",
        (table, str(person_id)),
    ).fetchone()

    if row:
        return row[0] == society_id

    # If legacy society, check if exactly one legacy society exists and person exists
    legacy_row = conn.execute(
        "SELECT id, is_legacy, status FROM sentinel_societies WHERE id = ?",
        (society_id,),
    ).fetchone()
    if legacy_row and legacy_row[1] == 1 and legacy_row[2] == "ACTIVE":
        total_societies = conn.execute("SELECT COUNT(*) FROM sentinel_societies").fetchone()[0]
        if total_societies == 1:
            person_exists = conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (person_id,)).fetchone()
            return person_exists is not None

    return False
