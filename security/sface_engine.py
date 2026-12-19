"""OpenCV YuNet + SFace deep face detection and 128-D embedding recognizer.

Provides high-accuracy CPU face detection and recognition using OpenCV Zoo
ONNX models when available, while keeping full compatibility with the legacy
LBPH pipeline and mock OpenCV test fixtures.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = PROJECT_ROOT / "models"
YUNET_MODEL_PATH = MODELS_DIR / "face_detection_yunet_2023mar.onnx"
SFACE_MODEL_PATH = MODELS_DIR / "face_recognition_sface_2021dec.onnx"

SFACE_COSINE_THRESHOLD = 0.363
SFACE_INPUT_SIZE = (112, 112)


def sface_available() -> bool:
    """Return True if OpenCV YuNet/SFace APIs and ONNX weights are present."""
    return (
        hasattr(cv2, "FaceDetectorYN")
        and hasattr(cv2, "FaceRecognizerSF")
        and YUNET_MODEL_PATH.is_file()
        and SFACE_MODEL_PATH.is_file()
    )


def create_yunet_detector(
    input_size: Tuple[int, int] = (640, 480),
    score_threshold: float = 0.75,
    nms_threshold: float = 0.3,
    top_k: int = 20,
) -> Any:
    """Create an OpenCV YuNet CNN face detector instance."""
    return cv2.FaceDetectorYN.create(
        str(YUNET_MODEL_PATH),
        "",
        input_size,
        score_threshold,
        nms_threshold,
        top_k,
    )


def create_sface_recognizer() -> Any:
    """Create an OpenCV SFace 128-D deep face embedding recognizer."""
    return cv2.FaceRecognizerSF.create(str(SFACE_MODEL_PATH), "")


def detect_faces_yunet(detector: Any, frame_bgr: np.ndarray) -> List[Tuple[int, int, int, int, np.ndarray]]:
    """Detect faces using YuNet and return (x, y, w, h, raw_row) tuples."""
    if frame_bgr is None or getattr(frame_bgr, "size", 0) == 0:
        return []
    height, width = frame_bgr.shape[:2]
    detector.setInputSize((width, height))
    _, faces = detector.detect(frame_bgr)
    if faces is None:
        return []

    results = []
    for row in faces:
        x, y, w, h = int(row[0]), int(row[1]), int(row[2]), int(row[3])
        x = max(0, x)
        y = max(0, y)
        w = min(width - x, w)
        h = min(height - y, h)
        if w > 20 and h > 20:
            results.append((x, y, w, h, row))
    return results


def extract_sface_feature(
    recognizer_sf: Any,
    detector: Any,
    image_bgr: np.ndarray,
    face_row: Optional[np.ndarray] = None,
) -> Optional[np.ndarray]:
    """Extract an L2-normalized 128-D SFace embedding from a frame or crop."""
    if image_bgr is None or getattr(image_bgr, "size", 0) == 0:
        return None

    if len(image_bgr.shape) == 2:
        image_bgr = cv2.cvtColor(image_bgr, cv2.COLOR_GRAY2BGR)

    if face_row is None and detector is not None:
        detected = detect_faces_yunet(detector, image_bgr)
        if detected:
            # Pick largest face in dataset photo
            detected.sort(key=lambda item: item[2] * item[3], reverse=True)
            face_row = detected[0][4]

    if face_row is not None:
        aligned = recognizer_sf.alignCrop(image_bgr, face_row)
    else:
        aligned = cv2.resize(image_bgr, SFACE_INPUT_SIZE, interpolation=cv2.INTER_AREA)

    feature = recognizer_sf.feature(aligned)
    if feature is None or feature.size == 0:
        return None
    vec = feature.flatten().astype(np.float32)
    norm = float(np.linalg.norm(vec))
    if norm <= 1e-8:
        return None
    return vec / norm


def match_sface_embedding(
    query_vec: np.ndarray,
    gallery_matrix: np.ndarray,
    gallery_label_ids: np.ndarray,
    threshold: float = SFACE_COSINE_THRESHOLD,
) -> Tuple[Optional[int], float]:
    """Match a normalized embedding against stored prototypes via cosine similarity."""
    if query_vec is None or gallery_matrix is None or len(gallery_label_ids) == 0:
        return None, 0.0

    scores = np.dot(gallery_matrix, query_vec)
    best_idx = int(np.argmax(scores))
    best_score = float(scores[best_idx])
    if best_score >= threshold:
        return int(gallery_label_ids[best_idx]), best_score
    return None, best_score


def save_sface_gallery(
    dataset_dir: str,
    label_map: Dict[int, Dict[str, Any]],
    output_npz_path: str,
    max_images_per_person: int = 15,
) -> int:
    """Build and save society-scoped SFace prototype embeddings alongside LBPH."""
    if not sface_available():
        return 0

    detector = create_yunet_detector(score_threshold=0.65)
    recognizer_sf = create_sface_recognizer()

    vectors: List[np.ndarray] = []
    label_ids: List[int] = []
    supported_ext = (".jpg", ".jpeg", ".png")

    for label_id, identity in label_map.items():
        dataset_key = identity.get("dataset_key")
        if not dataset_key:
            continue
        person_dir = os.path.join(dataset_dir, dataset_key)
        if not os.path.isdir(person_dir):
            continue

        img_names = sorted(
            f for f in os.listdir(person_dir) if f.lower().endswith(supported_ext)
        )
        if not img_names:
            continue

        # Sample evenly across captured frames for angle diversity
        step = max(1, len(img_names) // max_images_per_person)
        sampled = img_names[::step][:max_images_per_person]

        person_vecs = []
        for fname in sampled:
            img_bgr = cv2.imread(os.path.join(person_dir, fname))
            if img_bgr is None:
                continue
            vec = extract_sface_feature(recognizer_sf, detector, img_bgr)
            if vec is not None:
                person_vecs.append(vec)

        if person_vecs:
            mean_vec = np.mean(np.stack(person_vecs, axis=0), axis=0).astype(np.float32)
            norm = float(np.linalg.norm(mean_vec))
            if norm > 1e-8:
                vectors.append(mean_vec / norm)
                label_ids.append(int(label_id))

    if not vectors:
        return 0

    os.makedirs(os.path.dirname(output_npz_path), exist_ok=True)
    tmp_path = output_npz_path + ".tmp.npz"
    np.savez_compressed(
        tmp_path,
        embeddings=np.stack(vectors, axis=0).astype(np.float32),
        label_ids=np.array(label_ids, dtype=np.int32),
    )
    os.replace(tmp_path, output_npz_path)
    return len(label_ids)


def load_sface_gallery(npz_path: str) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    """Load saved SFace prototype matrix and label IDs."""
    if not os.path.isfile(npz_path):
        return None, None
    data = np.load(npz_path)
    embeddings = data.get("embeddings")
    label_ids = data.get("label_ids")
    if embeddings is None or label_ids is None or len(label_ids) == 0:
        return None, None
    return embeddings.astype(np.float32), label_ids.astype(np.int32)
