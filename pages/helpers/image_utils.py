"""Image and dataset helpers used by Sentinel AI pages."""

import os
import re
import shutil
from datetime import datetime

import cv2


# ==========================================================
# PATH SETTINGS
# ==========================================================

DATASET_ROOT = "dataset"
UNKNOWN_ROOT = "unknown_faces"
VISITOR_PROFILE_ROOT = os.path.join("visitor_images")
SUPPORTED_IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".bmp")


# ==========================================================
# GENERAL HELPERS
# ==========================================================

def _safe_name(value, default="visitor"):
    """Return a filename-safe version of a person name."""

    text = str(value or "").strip()
    text = re.sub(r"[^A-Za-z0-9_-]+", "_", text)
    text = text.strip("_-")

    return text or default


def _absolute_project_path(path):
    """Normalize a project-relative or absolute path."""

    if not path:
        return None

    return os.path.abspath(os.path.normpath(path))


def _is_supported_image(path):
    return bool(
        path
        and os.path.splitext(path)[1].lower()
        in SUPPORTED_IMAGE_EXTENSIONS
    )


def ensure_directory(directory):
    """Create a directory and return its normalized path."""

    normalized = os.path.normpath(directory)
    os.makedirs(normalized, exist_ok=True)
    return normalized


def unique_image_path(directory, preferred_name):
    """Return a path that will not overwrite an existing image."""

    directory = ensure_directory(directory)
    base_name, extension = os.path.splitext(preferred_name)

    if not extension:
        extension = ".jpg"

    candidate = os.path.join(directory, f"{base_name}{extension}")

    if not os.path.exists(candidate):
        return candidate

    counter = 1

    while True:
        candidate = os.path.join(
            directory,
            f"{base_name}_{counter}{extension}"
        )

        if not os.path.exists(candidate):
            return candidate

        counter += 1


# ==========================================================
# FACE EXTRACTION
# ==========================================================

def extract_largest_face(image_path, output_size=(200, 200)):
    """
    Read an image and return the largest detected grayscale face.

    None is returned when the image is missing, unreadable or contains no
    detectable face. The source file is never modified by this function.
    """

    source_path = _absolute_project_path(image_path)

    if not source_path or not os.path.isfile(source_path):
        return None

    image = cv2.imread(source_path)

    if image is None:
        return None

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    detector = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )

    if detector.empty():
        return None

    faces = detector.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=4,
        minSize=(70, 70)
    )

    if len(faces) == 0:
        return None

    x, y, width, height = max(
        faces,
        key=lambda box: box[2] * box[3]
    )

    face = gray[y:y + height, x:x + width]

    if face.size == 0:
        return None

    return cv2.resize(face, output_size)


def save_face_image(face_image, destination_path):
    """Save a prepared face image and report whether it succeeded."""

    if face_image is None:
        return False

    ensure_directory(os.path.dirname(destination_path))
    return bool(cv2.imwrite(destination_path, face_image))


# ==========================================================
# DATASET PATHS
# ==========================================================

def visitor_dataset_folder(visitor_id):
    """Return the folder format required by the upgraded trainer."""

    if visitor_id is None or str(visitor_id).strip() == "":
        raise ValueError("visitor_id is required for a visitor dataset")

    try:
        normalized_id = int(visitor_id)
    except (TypeError, ValueError) as error:
        raise ValueError("visitor_id must be an integer") from error

    if normalized_id <= 0:
        raise ValueError("visitor_id must be greater than zero")

    return os.path.join(DATASET_ROOT, f"Visitor_{normalized_id}")


def resident_dataset_folder(resident_id):
    if resident_id is None:
        raise ValueError("resident_id is required")

    return os.path.join(DATASET_ROOT, f"Resident_{int(resident_id)}")


def family_member_dataset_folder(member_id):
    if member_id is None:
        raise ValueError("member_id is required")

    return os.path.join(DATASET_ROOT, f"FamilyMember_{int(member_id)}")


# ==========================================================
# MOVE UNKNOWN IMAGE TO VISITOR
# ==========================================================

def move_unknown_to_visitor(
    image_path,
    visitor_name,
    visitor_id=None,
    keep_source=False
):
    """
    Move an unknown snapshot into a visitor location.

    Compatibility:
        move_unknown_to_visitor(image_path, visitor_name)
        keeps the old dataset/visitors/<name> destination.

    Upgraded flow:
        move_unknown_to_visitor(image_path, visitor_name, visitor_id)
        creates dataset/Visitor_<id>, which train_model.py understands.

    The upgraded flow extracts the largest face and stores a normalized
    200x200 grayscale training image. The original snapshot can either be
    moved or retained based on keep_source.
    """

    source_path = _absolute_project_path(image_path)

    if not source_path or not os.path.isfile(source_path):
        return None

    if not _is_supported_image(source_path):
        return None

    safe_visitor_name = _safe_name(visitor_name)

    # ------------------------------------------------------
    # LEGACY TWO-ARGUMENT DESTINATION
    # ------------------------------------------------------

    if visitor_id is None:
        destination_folder = ensure_directory(
            os.path.join(
                DATASET_ROOT,
                "visitors",
                safe_visitor_name
            )
        )

        destination = unique_image_path(
            destination_folder,
            os.path.basename(source_path)
        )

        if keep_source:
            shutil.copy2(source_path, destination)
        else:
            shutil.move(source_path, destination)

        return os.path.normpath(destination)

    # ------------------------------------------------------
    # UPGRADED TRAINER-COMPATIBLE DESTINATION
    # ------------------------------------------------------

    destination_folder = ensure_directory(
        visitor_dataset_folder(visitor_id)
    )

    face = extract_largest_face(source_path)

    if face is None:
        return None

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    destination = unique_image_path(
        destination_folder,
        f"unknown_{timestamp}.jpg"
    )

    if not save_face_image(face, destination):
        return None

    if not keep_source:
        try:
            os.remove(source_path)
        except OSError as error:
            print("Unable to remove unknown source image:", error)

    return os.path.normpath(destination)


# ==========================================================
# COPY UNKNOWN SNAPSHOT AS VISITOR PROFILE IMAGE
# ==========================================================

def copy_unknown_to_visitor_profile(
    image_path,
    visitor_name,
    visitor_id
):
    """Copy the full unknown snapshot into the visitor profile folder."""

    source_path = _absolute_project_path(image_path)

    if not source_path or not os.path.isfile(source_path):
        return None

    safe_visitor_name = _safe_name(visitor_name)
    extension = os.path.splitext(source_path)[1].lower() or ".jpg"

    destination_folder = ensure_directory(VISITOR_PROFILE_ROOT)
    destination = unique_image_path(
        destination_folder,
        f"visitor_{int(visitor_id)}_{safe_visitor_name}{extension}"
    )

    shutil.copy2(source_path, destination)
    return os.path.normpath(destination)


# ==========================================================
# REMOVE DATASET SAFELY
# ==========================================================

def remove_visitor_dataset(visitor_id):
    """Remove only one explicitly resolved visitor dataset folder."""

    folder = os.path.abspath(visitor_dataset_folder(visitor_id))
    dataset_root = os.path.abspath(DATASET_ROOT)

    if os.path.commonpath((folder, dataset_root)) != dataset_root:
        raise ValueError("Invalid visitor dataset path")

    if not os.path.isdir(folder):
        return False

    shutil.rmtree(folder)
    return True


# ==========================================================
# COUNT TRAINING IMAGES
# ==========================================================

def count_dataset_images(dataset_folder):
    """Return the number of supported image files in one dataset folder."""

    if not dataset_folder or not os.path.isdir(dataset_folder):
        return 0

    return sum(
        1
        for filename in os.listdir(dataset_folder)
        if os.path.isfile(os.path.join(dataset_folder, filename))
        and _is_supported_image(filename)
    )

