"""Generate one-time Guest Pass QR images for Sentinel AI.

The QR identifies the visitor. Actual authorization is always verified from
the database at scan time: registration, resident approval, blacklist state,
pass status, pass expiry, and duplicate entry checks remain authoritative.
"""

from datetime import datetime
import os
import re
import tempfile

import qrcode
from qrcode.constants import ERROR_CORRECT_H


# ==========================================================
# PROJECT PATHS
# ==========================================================

GATE_PASS_DIR = os.path.dirname(
    os.path.abspath(__file__)
)

PROJECT_ROOT = os.path.dirname(
    GATE_PASS_DIR
)

QR_DIRECTORY = os.path.join(
    GATE_PASS_DIR,
    "qrcodes"
)


# ==========================================================
# VALIDATION HELPERS
# ==========================================================

def normalize_visitor_id(visitor_id):
    """Return a positive integer visitor ID or raise ValueError."""

    try:
        normalized_id = int(visitor_id)
    except (TypeError, ValueError) as error:
        raise ValueError(
            "Visitor ID must be a positive integer."
        ) from error

    if normalized_id <= 0:
        raise ValueError(
            "Visitor ID must be greater than zero."
        )

    return normalized_id


def safe_filename_part(value, fallback="Guest"):
    """Create a Windows-safe, readable filename component."""

    value = str(value or "").strip()

    if not value:
        value = fallback

    value = re.sub(
        r"[<>:\"/\\|?*\x00-\x1F]",
        "_",
        value
    )

    value = re.sub(
        r"\s+",
        "_",
        value
    )

    value = value.strip(" ._")

    if not value:
        value = fallback

    # Keep paths readable and below common Windows path limits.
    return value[:60]


def build_qr_payload(visitor_id):
    """Build the payload currently supported by the QR scanner."""

    visitor_id = normalize_visitor_id(
        visitor_id
    )

    return f"GUEST|{visitor_id}"


def build_qr_filename(
    visitor_name,
    visitor_id
):
    """Build a unique filename without relying on the visitor name alone."""

    safe_name = safe_filename_part(
        visitor_name
    )

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S_%f"
    )

    return (
        f"guest_{visitor_id}_{safe_name}_{timestamp}.png"
    )


# ==========================================================
# GENERATE GUEST PASS
# ==========================================================

def generate_gate_pass(visitor_name, visitor_id):
    """Generate a Guest Pass QR and return its project-relative path.

    This function does not approve a visitor and does not create a database
    record. The resident approval page performs those operations explicitly.
    """

    visitor_name = str(
        visitor_name or ""
    ).strip()

    if not visitor_name:
        raise ValueError(
            "Visitor name is required to generate a Guest Pass."
        )

    visitor_id = normalize_visitor_id(
        visitor_id
    )

    payload = build_qr_payload(
        visitor_id
    )

    os.makedirs(
        QR_DIRECTORY,
        exist_ok=True
    )

    filename = build_qr_filename(
        visitor_name,
        visitor_id
    )

    final_path = os.path.join(
        QR_DIRECTORY,
        filename
    )

    qr_code = qrcode.QRCode(
        version=None,
        error_correction=ERROR_CORRECT_H,
        box_size=10,
        border=4
    )

    qr_code.add_data(
        payload
    )

    qr_code.make(
        fit=True
    )

    image = qr_code.make_image(
        fill_color="black",
        back_color="white"
    )

    temporary_path = None

    try:
        file_descriptor, temporary_path = tempfile.mkstemp(
            prefix="sentinel_qr_",
            suffix=".png",
            dir=QR_DIRECTORY
        )

        os.close(
            file_descriptor
        )

        image.save(
            temporary_path
        )

        if (
            not os.path.isfile(temporary_path)
            or os.path.getsize(temporary_path) == 0
        ):
            raise RuntimeError(
                "The generated QR image is empty."
            )

        os.replace(
            temporary_path,
            final_path
        )

        temporary_path = None

    except Exception:
        if (
            temporary_path
            and os.path.exists(temporary_path)
        ):
            try:
                os.remove(
                    temporary_path
                )
            except OSError:
                pass

        raise

    if not os.path.isfile(final_path):
        raise RuntimeError(
            "Guest Pass QR file was not created."
        )

    relative_path = os.path.relpath(
        final_path,
        PROJECT_ROOT
    )

    # SQLite paths stay portable across machines and project locations.
    return relative_path.replace(
        "\\",
        "/"
    )


# ==========================================================
# MANUAL MODULE CHECK
# ==========================================================

if __name__ == "__main__":
    print(
        "This module is used by the resident approval workflow."
    )
    print(
        "Call generate_gate_pass(visitor_name, visitor_id) "
        "after resident approval."
    )
