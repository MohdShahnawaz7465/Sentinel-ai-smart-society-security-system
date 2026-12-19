print("Program Started")

import argparse
import json
print("json loaded")

import os
print("os loaded")

import re
print("re loaded")

import sys
print("sys loaded")

import cv2
print("cv2 loaded")

import numpy as np
print("numpy loaded")

from database.create_database import get_connection
print("database connection helper loaded")

from database.face_recognition_scope import (
    get_society_dataset_dir,
    get_society_trainer_dir,
    get_society_model_path,
    get_society_labels_path,
    get_society_sface_path,
    normalize_face_for_recognition,
    is_person_in_society,
)
from security.sface_engine import sface_available, save_sface_gallery
from database.society_session import get_current_society


# ==========================================================
# PARSE OPTIONAL SOCIETY CONTEXT
# ==========================================================

resolved_society_id = None
parser = argparse.ArgumentParser(add_help=False)
parser.add_argument("--society-id", type=int, default=None)
try:
    known_args, _ = parser.parse_known_args()
    resolved_society_id = known_args.society_id
except Exception:
    pass

if resolved_society_id is None:
    resolved_society_id = get_current_society()


# ==========================================================
# PROJECT PATHS AND SETTINGS (SCOPED BY SOCIETY)
# ==========================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATASET_PATH = str(get_society_dataset_dir(resolved_society_id))
TRAINER_DIR = str(get_society_trainer_dir(resolved_society_id))
MODEL_PATH = str(get_society_model_path(resolved_society_id))
LABELS_PATH = str(get_society_labels_path(resolved_society_id))

TEMP_MODEL_PATH = os.path.join(TRAINER_DIR, "trainer.tmp.yml")
TEMP_LABELS_PATH = os.path.join(TRAINER_DIR, "labels.tmp.json")

REQUIRED_IMAGES = 25
IMAGE_SIZE = (200, 200)
SUPPORTED_IMAGE_TYPES = (".jpg", ".jpeg", ".png")

print("project paths configured")
print("society context:", resolved_society_id or "Default/Legacy")
print("dataset path set:", DATASET_PATH)
print("trainer path set:", TRAINER_DIR)


# ==========================================================
# DATASET HELPERS
# ==========================================================

def natural_sort_key(filename):
    """Sort 1.jpg, 2.jpg ... 10.jpg in numeric order."""

    return [
        int(part) if part.isdigit() else part.lower()
        for part in re.split(r"(\d+)", filename)
    ]


def get_person_from_dataset_key(dataset_key):
    """
    Resolve a dataset folder against the current database and verify society ownership.

    Supported folder names:
        Resident_52
        FamilyMember_17
        Visitor_31
        SecurityStaff_8
        ServiceStaff_14
    """

    if dataset_key.startswith((".capture_", ".backup_")):
        return None

    try:
        prefix, person_id_text = dataset_key.rsplit("_", 1)
        person_id = int(person_id_text)
    except (ValueError, AttributeError):
        return None

    table_map = {
        "Resident": ("residents", "Resident", False),
        "FamilyMember": (
            "family_members",
            "Family Member",
            False,
        ),
        "Visitor": ("visitors", "Visitor", False),
        "SecurityStaff": (
            "security_staff",
            "Security Staff",
            True,
        ),
        "ServiceStaff": (
            "society_service_staff",
            "Service Staff",
            True,
        ),
    }

    table_info = table_map.get(prefix)

    if table_info is None or person_id <= 0:
        return None

    table_name, person_type, requires_active_face = table_info
    conn = get_connection()
    cursor = conn.cursor()

    try:
        # Check society ownership if in scoped context
        if resolved_society_id is not None:
            if not is_person_in_society(conn, person_type, person_id, resolved_society_id):
                return None

        # table_name is selected only from the fixed table_map above.
        if requires_active_face:
            cursor.execute(
                f"""
                SELECT name
                FROM {table_name}
                WHERE id = ?
                  AND UPPER(COALESCE(status, '')) = 'ACTIVE'
                  AND UPPER(COALESCE(face_status, '')) = 'REGISTERED'
                """,
                (person_id,)
            )
        else:
            cursor.execute(
                f"""
                SELECT name
                FROM {table_name}
                WHERE id = ?
                """,
                (person_id,)
            )

        row = cursor.fetchone()

        if row is None:
            return None

        return {
            "person_type": person_type,
            "person_id": person_id,
            "person_name": row[0],
            "dataset_key": dataset_key,
        }

    finally:
        conn.close()


def load_person_faces(person_path):
    """Load and normalize valid grayscale face images from one dataset."""

    image_names = sorted(
        (
            name
            for name in os.listdir(person_path)
            if name.lower().endswith(SUPPORTED_IMAGE_TYPES)
        ),
        key=natural_sort_key
    )

    person_faces = []

    for image_name in image_names:
        image_path = os.path.join(
            person_path,
            image_name
        )

        image = cv2.imread(
            image_path,
            cv2.IMREAD_GRAYSCALE
        )

        if image is None:
            print("Skipping invalid image:", image_path)
            continue

        # Standardize face contrast and size
        image = normalize_face_for_recognition(
            image,
            IMAGE_SIZE
        )

        person_faces.append(image)

    return person_faces


# ==========================================================
# COUNT DATASET IMAGE FILES
# ==========================================================

def count_dataset_image_files(person_path):
    """
    Count image files before OpenCV validation.

    This count is diagnostic only. A file is accepted for training
    only when cv2.imread can load it successfully.
    """

    return sum(
        1
        for filename in os.listdir(person_path)
        if filename.lower().endswith(SUPPORTED_IMAGE_TYPES)
    )


def remove_file_if_exists(file_path):
    if os.path.isfile(file_path):
        os.remove(file_path)


def save_empty_training_state():
    """Remove a stale model when no registered datasets remain."""

    os.makedirs(TRAINER_DIR, exist_ok=True)

    with open(
        TEMP_LABELS_PATH,
        "w",
        encoding="utf-8"
    ) as labels_file:
        json.dump({}, labels_file, indent=4)

    os.replace(TEMP_LABELS_PATH, LABELS_PATH)
    remove_file_if_exists(MODEL_PATH)
    remove_file_if_exists(TEMP_MODEL_PATH)


# ==========================================================
# VERIFY TEMPORARY TRAINING OUTPUT
# ==========================================================

def verify_temporary_training_output(expected_people):
    """
    Verify the newly generated model and labels before they replace
    the application's currently working training files.
    """

    if not os.path.isfile(TEMP_MODEL_PATH):
        raise RuntimeError(
            "Temporary LBPH model was not created."
        )

    if os.path.getsize(TEMP_MODEL_PATH) == 0:
        raise RuntimeError(
            "Temporary LBPH model is empty."
        )

    if not os.path.isfile(TEMP_LABELS_PATH):
        raise RuntimeError(
            "Temporary labels file was not created."
        )

    with open(
        TEMP_LABELS_PATH,
        "r",
        encoding="utf-8"
    ) as labels_file:
        saved_labels = json.load(labels_file)

    if len(saved_labels) != expected_people:
        raise RuntimeError(
            "Temporary labels count does not match trained people."
        )

    # Confirm that OpenCV can read the model it just saved.
    verification_recognizer = (
        cv2.face.LBPHFaceRecognizer_create()
    )

    verification_recognizer.read(TEMP_MODEL_PATH)

    return True


# ==========================================================
# VALIDATE OPENCV LBPH SUPPORT
# ==========================================================

if not hasattr(cv2, "face"):
    print(
        "Error: cv2.face is unavailable. "
        "Install opencv-contrib-python."
    )
    sys.exit(1)

if not hasattr(cv2.face, "LBPHFaceRecognizer_create"):
    print("Error: LBPHFaceRecognizer is unavailable.")
    sys.exit(1)


# ==========================================================
# CHECK DATASET DIRECTORY
# ==========================================================

print("Dataset path:", DATASET_PATH)

if not os.path.isdir(DATASET_PATH):
    print("Dataset folder not found!")
    sys.exit(1)


# ==========================================================
# READ COMPLETE DATASETS
# ==========================================================

faces = []
labels = []
label_map = {}
current_label = 0

for dataset_key in sorted(os.listdir(DATASET_PATH)):
    person_path = os.path.join(
        DATASET_PATH,
        dataset_key
    )

    if not os.path.isdir(person_path):
        continue

    if dataset_key.startswith((".capture_", ".backup_")):
        print("Skipping temporary folder:", dataset_key)
        continue

    print("Dataset Folder:", dataset_key)

    person_info = get_person_from_dataset_key(
        dataset_key
    )

    if person_info is None:
        print(
            "Skipping unsupported or deleted person folder:",
            dataset_key
        )
        continue

    image_file_count = count_dataset_image_files(
        person_path
    )

    print(
        "Image files found:",
        image_file_count
    )

    person_faces = load_person_faces(person_path)

    print(
        "Valid images loaded:",
        len(person_faces)
    )

    if len(person_faces) < REQUIRED_IMAGES:
        print(
            f"Skipping incomplete dataset {dataset_key}: "
            f"{len(person_faces)}/{REQUIRED_IMAGES} valid images"
        )
        continue

    # Keep every person equally represented in the LBPH model.
    person_faces = person_faces[:REQUIRED_IMAGES]

    label_map[current_label] = person_info
    faces.extend(person_faces)
    labels.extend(
        [current_label] * len(person_faces)
    )

    print(
        f"Added {len(person_faces)} images "
        f"for label {current_label}"
    )

    current_label += 1


# ==========================================================
# HANDLE AN EMPTY REGISTRY SAFELY
# ==========================================================

print("All valid images loaded")
print("Total images:", len(faces))

if not faces:
    save_empty_training_state()
    print("No complete training datasets remain.")
    print("Old LBPH model removed to prevent stale recognition.")
    sys.exit(0)


# ==========================================================
# TRAIN MODEL IN MEMORY
# ==========================================================

labels_array = np.asarray(
    labels,
    dtype=np.int32
)

print("Creating recognizer")
recognizer = cv2.face.LBPHFaceRecognizer_create()

print("Starting training")
recognizer.train(faces, labels_array)
print("Training completed")


# ==========================================================
# SAVE MODEL AND LABELS ONLY AFTER TRAINING SUCCEEDS
# ==========================================================

os.makedirs(TRAINER_DIR, exist_ok=True)

try:
    recognizer.save(TEMP_MODEL_PATH)

    with open(
        TEMP_LABELS_PATH,
        "w",
        encoding="utf-8"
    ) as labels_file:
        json.dump(
            label_map,
            labels_file,
            indent=4,
            ensure_ascii=False
        )

    print("Verifying temporary trainer.yml")
    print("Verifying temporary labels.json")

    verify_temporary_training_output(
        expected_people=len(label_map)
    )

    print("Temporary training output verified")

    os.replace(TEMP_MODEL_PATH, MODEL_PATH)
    os.replace(TEMP_LABELS_PATH, LABELS_PATH)

    print("New trainer.yml activated")
    print("New labels.json activated")

    if sface_available():
        try:
            sface_path = str(get_society_sface_path(resolved_society_id))
            sface_count = save_sface_gallery(DATASET_PATH, label_map, sface_path)
            print(f"New SFace deep embedding gallery activated ({sface_count} identities)")
        except Exception as sface_err:
            print("SFace embedding notice (LBPH remains active):", sface_err)

except Exception as error:
    remove_file_if_exists(TEMP_MODEL_PATH)
    remove_file_if_exists(TEMP_LABELS_PATH)
    print("Training output could not be saved:", error)
    sys.exit(1)


# ==========================================================
# COMPLETE
# ==========================================================

print("\nTraining Completed Successfully!")
print("Model:", MODEL_PATH)
print("Labels:", LABELS_PATH)
print("Total Faces:", len(faces))
print("Total People:", len(label_map))
print("People:")

for label_id, info in label_map.items():
    print(
        f"  Label {label_id}: "
        f"{info['person_name']} | "
        f"{info['person_type']} | "
        f"ID {info['person_id']} | "
        f"{info['dataset_key']}"
    )
