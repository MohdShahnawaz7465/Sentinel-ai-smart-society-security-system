import cv2
import os
import json
import numpy as np

# -----------------------------
# Paths
# -----------------------------
DATASET_PATH = "dataset/visitors"
TRAINER_PATH = "trainer"
LABEL_PATH = "visitor/visitor_labels.json"

os.makedirs(TRAINER_PATH, exist_ok=True)

recognizer = cv2.face.LBPHFaceRecognizer_create()

faces = []
labels = []

label_map = {}

current_label = 0

# -----------------------------
# Read Dataset
# -----------------------------
for visitor_folder in sorted(os.listdir(DATASET_PATH)):

    folder_path = os.path.join(DATASET_PATH, visitor_folder)

    if not os.path.isdir(folder_path):
        continue

    label_map[current_label] = int(visitor_folder)

    for image_name in os.listdir(folder_path):

        image_path = os.path.join(folder_path, image_name)

        image = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)

        if image is None:
            continue

        faces.append(image)
        labels.append(current_label)

    current_label += 1


# -----------------------------
# Train
# -----------------------------
recognizer.train(
    faces,
    np.array(labels)
)

recognizer.save(
    os.path.join(
        TRAINER_PATH,
        "visitor_trainer.yml"
    )
)

# -----------------------------
# Save Labels
# -----------------------------
with open(LABEL_PATH, "w") as f:
    json.dump(label_map, f, indent=4)

print("\n===========================")
print("Visitor Training Completed")
print("===========================")
print("Visitors :", len(label_map))
print("Faces :", len(faces))