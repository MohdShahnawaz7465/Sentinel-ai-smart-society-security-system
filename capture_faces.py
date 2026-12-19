import os
import shutil
import sys
import time

import cv2

from database.face_registry_db import save_face_registry
from database.face_recognition_scope import (
    get_society_dataset_dir,
    normalize_face_for_recognition,
)
from database.society_session import get_current_society


# ==========================================================
# ARGUMENTS AND SOCIETY CONTEXT
# ==========================================================
#
# Usage:
# python capture_faces.py "Resident" 52 "Rahul" [society_id]
# python capture_faces.py "Family Member" 17 "ABC" [society_id]
# python capture_faces.py "Visitor" 31 "Rahul" [society_id]
# ==========================================================

if len(sys.argv) < 4:
    print(
        "Usage: python capture_faces.py "
        "<person_type> <person_id> <person_name> [society_id]"
    )
    sys.exit(1)


person_type_input = sys.argv[1].strip()
person_id_input = sys.argv[2].strip()
person_name = sys.argv[3].strip()

resolved_society_id = None
if len(sys.argv) >= 5 and sys.argv[4].strip().isdigit():
    resolved_society_id = int(sys.argv[4].strip())
else:
    resolved_society_id = get_current_society()


PERSON_TYPES = {
    "resident": "Resident",
    "familymember": "Family Member",
    "visitor": "Visitor",
}

normalized_type = (
    person_type_input
    .replace(" ", "")
    .replace("_", "")
    .lower()
)

person_type = PERSON_TYPES.get(normalized_type)

if person_type is None:
    print(
        "Invalid person type. Use Resident, Family Member, or Visitor."
    )
    sys.exit(1)

try:
    person_id = int(person_id_input)
except ValueError:
    print("Person ID must be a number.")
    sys.exit(1)

if person_id <= 0:
    print("Person ID must be greater than zero.")
    sys.exit(1)

if not person_name:
    print("Person name cannot be empty!")
    sys.exit(1)


# ==========================================================
# DATASET PATHS (SCOPED BY SOCIETY)
# ==========================================================

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATASET_DIR = str(get_society_dataset_dir(resolved_society_id))

safe_type = person_type.replace(" ", "")
dataset_key = f"{safe_type}_{person_id}"
final_path = os.path.join(DATASET_DIR, dataset_key)
dataset_relative_path = os.path.relpath(final_path, BASE_DIR)

capture_token = str(int(time.time() * 1000))
temporary_path = os.path.join(
    DATASET_DIR,
    f".capture_{dataset_key}_{capture_token}"
)
backup_path = os.path.join(
    DATASET_DIR,
    f".backup_{dataset_key}_{capture_token}"
)

os.makedirs(DATASET_DIR, exist_ok=True)
os.makedirs(temporary_path, exist_ok=False)


def remove_directory(directory):
    """Remove one temporary directory if it exists."""

    if os.path.isdir(directory):
        shutil.rmtree(directory)


def promote_completed_dataset():
    """Replace the old dataset only after 100 images are complete."""

    old_dataset_moved = False

    try:
        if os.path.isdir(final_path):
            os.replace(final_path, backup_path)
            old_dataset_moved = True

        os.replace(temporary_path, final_path)

        try:
            save_face_registry(
                person_name=person_name,
                person_type=person_type,
                person_id=person_id,
                dataset_path=dataset_relative_path,
                society_id=resolved_society_id,
            )
        except Exception:
            # Registry update failed. Restore the previous valid dataset.
            remove_directory(final_path)

            if old_dataset_moved and os.path.isdir(backup_path):
                os.replace(backup_path, final_path)

            raise

        remove_directory(backup_path)

    except Exception:
        remove_directory(temporary_path)
        raise


# ==========================================================
# FACE DETECTOR (YuNet CNN with Haar Fallback)
# ==========================================================

yunet_detector = None
try:
    from security.sface_engine import create_yunet_detector, detect_faces_yunet, sface_available
    if sface_available():
        yunet_detector = create_yunet_detector(score_threshold=0.75)
except Exception:
    yunet_detector = None

face_cascade = cv2.CascadeClassifier(
    cv2.data.haarcascades
    + "haarcascade_frontalface_default.xml"
)

if yunet_detector is None and face_cascade.empty():
    print("Error: Face detector could not be loaded.")
    remove_directory(temporary_path)
    sys.exit(1)


# ==========================================================
# CAMERA
# ==========================================================

cap = cv2.VideoCapture(0)

if not cap.isOpened():
    print("Error: Could not open camera.")
    remove_directory(temporary_path)
    sys.exit(1)


# ==========================================================
# CAPTURE SETTINGS
# ==========================================================

TARGET_IMAGES = 25
CAPTURE_INTERVAL = 0.15
MIN_FACE_DIFFERENCE = 1.5

count = 0
last_capture_time = 0
previous_face = None


print("=" * 50)
print("Person Name :", person_name)
print("Person Type :", person_type)
print("Person ID   :", person_id)
print("Society ID  :", resolved_society_id or "Default/Legacy")
print("Dataset Key :", dataset_key)
print("Dataset Path:", dataset_relative_path)
print("=" * 50)
print(f"Capturing {TARGET_IMAGES} images...")
print("Press 'q' to stop.")


# ==========================================================
# CAPTURE LOOP
# ==========================================================

try:
    while count < TARGET_IMAGES:
        ret, frame = cap.read()

        if not ret:
            print("Camera not working.")
            break

        gray = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2GRAY
        )

        if yunet_detector is not None:
            faces = [
                (fx, fy, fw, fh)
                for fx, fy, fw, fh, _row in detect_faces_yunet(yunet_detector, frame)
                if fw >= 60 and fh >= 60
            ]
        else:
            faces = face_cascade.detectMultiScale(
                gray,
                scaleFactor=1.1,
                minNeighbors=4,
                minSize=(80, 80)
            )

        cv2.putText(
            frame,
            f"Images: {count}/{TARGET_IMAGES} ({'YuNet AI' if yunet_detector else 'Haar'})",
            (10, 30),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.75,
            (0, 255, 0),
            2
        )

        if count < 8:
            instruction = "Look STRAIGHT"
        elif count < 14:
            instruction = "Turn slightly LEFT"
        elif count < 20:
            instruction = "Turn slightly RIGHT"
        else:
            instruction = "Tilt slightly UP / DOWN"

        cv2.putText(
            frame,
            instruction,
            (10, 100),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.7,
            (255, 255, 0),
            2
        )

        if len(faces) == 0:
            detection_text = "Face not detected - look at camera"
            detection_color = (0, 0, 255)
        elif len(faces) > 1:
            detection_text = "Multiple faces detected - show one face"
            detection_color = (0, 165, 255)
        else:
            detection_text = "Face detected - capturing..."
            detection_color = (0, 255, 0)

        cv2.putText(
            frame,
            detection_text,
            (10, 65),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.6,
            detection_color,
            2
        )

        # Save only when exactly one face is visible.
        if len(faces) == 1:
            x, y, w, h = faces[0]
            face = gray[y:y + h, x:x + w]
            # Standardize face contrast and size
            face = normalize_face_for_recognition(face, (200, 200))
            current_time = time.time()

            if (
                current_time - last_capture_time
                >= CAPTURE_INTERVAL
            ):
                if previous_face is None:
                    should_save = True
                else:
                    difference = cv2.absdiff(
                        face,
                        previous_face
                    )
                    should_save = (
                        difference.mean()
                        >= MIN_FACE_DIFFERENCE
                    )

                if should_save:
                    next_count = count + 1
                    image_path = os.path.join(
                        temporary_path,
                        f"{next_count}.jpg"
                    )

                    image_saved = cv2.imwrite(
                        image_path,
                        face
                    )

                    if image_saved:
                        count = next_count
                        previous_face = face.copy()
                        last_capture_time = current_time
                    else:
                        print(
                            "Unable to save image:",
                            image_path
                        )

            cv2.rectangle(
                frame,
                (x, y),
                (x + w, y + h),
                (0, 255, 0),
                2
            )

            cv2.putText(
                frame,
                person_name,
                (x, max(y - 10, 20)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 255, 0),
                2
            )

        cv2.imshow("Face Capture", frame)

        key = cv2.waitKey(1) & 0xFF

        if key == ord("q"):
            print("Capture stopped by user.")
            break

finally:
    cap.release()
    cv2.destroyAllWindows()


# ==========================================================
# RESULT
# ==========================================================

print("=" * 50)
print("Total Images Captured:", count)
print("Dataset Path:", dataset_relative_path)
print("=" * 50)


# ==========================================================
# SAVE COMPLETED DATASET AND FACE REGISTRY
# ==========================================================

if count >= TARGET_IMAGES:
    try:
        promote_completed_dataset()
    except Exception as error:
        print("Unable to save completed face enrollment:", error)
        print("FACE_CAPTURE_SAVE_FAILED")
        sys.exit(3)

    print(f"{TARGET_IMAGES} Images Captured Successfully!")
    print("Face registry updated successfully!")
    print("FACE_CAPTURE_SUCCESS")
    sys.exit(0)


# Incomplete capture never replaces an existing valid dataset.
remove_directory(temporary_path)
print("Previous face dataset was not changed.")
print("FACE_CAPTURE_INCOMPLETE")
sys.exit(2)
