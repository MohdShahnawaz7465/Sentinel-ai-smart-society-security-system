"""Non-destructive startup and system-health checks for Sentinel AI."""

from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import json
import platform
import sqlite3
import sys
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
DATABASE_PATH = PROJECT_ROOT / "society.db"
MODEL_PATH = PROJECT_ROOT / "trainer1" / "trainer.yml"
LABELS_PATH = PROJECT_ROOT / "labels.json"

PACKAGE_IMPORTS = {
    "customtkinter": "customtkinter",
    "Pillow": "PIL",
    "numpy": "numpy",
    "opencv-contrib-python": "cv2",
    "matplotlib": "matplotlib",
    "qrcode": "qrcode",
    "python-dotenv": "dotenv",
    "pyttsx3": "pyttsx3",
    "reportlab": "reportlab",
}

REQUIRED_DIRECTORIES = (
    "database",
    "pages",
    "ui",
    "security",
)

RUNTIME_DIRECTORIES = (
    "logs",
    "backups",
    "exports",
    "snapshots",
    "unknown_faces",
)


def _result(name, status, detail, category):
    return {
        "name": name,
        "status": status,
        "detail": str(detail),
        "category": category,
    }


def check_python():
    version = platform.python_version()
    status = "PASS" if sys.version_info >= (3, 10) else "FAIL"
    return _result("Python", status, f"Python {version}", "Runtime")


def check_dependencies():
    results = []
    for distribution, module in PACKAGE_IMPORTS.items():
        try:
            importlib.import_module(module)
            try:
                version = importlib.metadata.version(distribution)
            except importlib.metadata.PackageNotFoundError:
                version = "installed"
            results.append(_result(distribution, "PASS", version, "Dependencies"))
        except Exception as error:
            results.append(_result(distribution, "FAIL", error, "Dependencies"))
    return results


def check_project_structure(create_runtime_directories=True):
    results = []
    for name in REQUIRED_DIRECTORIES:
        path = PROJECT_ROOT / name
        results.append(_result(name, "PASS" if path.is_dir() else "FAIL", path, "Project Structure"))
    for name in RUNTIME_DIRECTORIES:
        path = PROJECT_ROOT / name
        try:
            if create_runtime_directories:
                path.mkdir(parents=True, exist_ok=True)
            status = "PASS" if path.is_dir() else "WARN"
            detail = path
        except OSError as error:
            status, detail = "WARN", error
        results.append(_result(name, status, detail, "Runtime Folders"))
    return results


def check_database():
    if not DATABASE_PATH.is_file():
        return [_result("Database", "FAIL", f"Not found: {DATABASE_PATH}", "Database")]
    results = []
    try:
        conn = sqlite3.connect(str(DATABASE_PATH), timeout=10)
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        foreign_keys = conn.execute("PRAGMA foreign_key_check").fetchall()
        table_count = conn.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchone()[0]
        conn.close()
        results.append(_result("Database integrity", "PASS" if str(integrity).lower() == "ok" else "FAIL", integrity, "Database"))
        results.append(_result("Foreign keys", "PASS" if not foreign_keys else "FAIL", f"{len(foreign_keys)} violation(s)", "Database"))
        results.append(_result("Database tables", "PASS", f"{table_count} tables", "Database"))
    except Exception as error:
        results.append(_result("Database connection", "FAIL", error, "Database"))
    return results


def check_recognition_assets():
    results = [
        _result("Recognition model", "PASS" if MODEL_PATH.is_file() else "WARN", MODEL_PATH if MODEL_PATH.is_file() else "trainer1/trainer.yml is missing; train the model before recognition", "AI Model"),
        _result("Recognition labels", "PASS" if LABELS_PATH.is_file() else "WARN", LABELS_PATH if LABELS_PATH.is_file() else "labels.json is missing; train the model before recognition", "AI Model"),
    ]
    try:
        import cv2
        has_face = hasattr(cv2, "face") and hasattr(cv2.face, "LBPHFaceRecognizer_create")
        results.append(_result("OpenCV LBPH", "PASS" if has_face else "FAIL", "cv2.face available" if has_face else "Install opencv-contrib-python", "AI Model"))
        cascade = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        results.append(_result("Face detector", "PASS" if cascade.is_file() else "FAIL", cascade, "AI Model"))
    except Exception as error:
        results.append(_result("OpenCV", "FAIL", error, "AI Model"))
    return results


def check_camera():
    try:
        import cv2
        backend = cv2.CAP_DSHOW if sys.platform.startswith("win") else 0
        camera = cv2.VideoCapture(0, backend) if backend else cv2.VideoCapture(0)
        opened = camera.isOpened()
        if opened:
            ok, _ = camera.read()
            opened = bool(ok)
        camera.release()
        return _result("Camera 0", "PASS" if opened else "WARN", "Camera frame available" if opened else "Camera unavailable or currently in use", "Camera")
    except Exception as error:
        return _result("Camera 0", "WARN", error, "Camera")


def check_latest_backup():
    backup_dir = PROJECT_ROOT / "backups"
    files = sorted(backup_dir.glob("society_backup_*.db"), key=lambda item: item.stat().st_mtime, reverse=True) if backup_dir.is_dir() else []
    if not files:
        return _result("Latest backup", "WARN", "No database backup found", "Backup")
    latest = files[0]
    timestamp = datetime.fromtimestamp(latest.stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    return _result("Latest backup", "PASS", f"{latest.name} ({timestamp})", "Backup")


def run_startup_checks(check_camera_device=False, create_runtime_directories=True):
    results = [check_python()]
    results.extend(check_dependencies())
    results.extend(check_project_structure(create_runtime_directories))
    results.extend(check_database())
    results.extend(check_recognition_assets())
    results.append(check_latest_backup())
    if check_camera_device:
        results.append(check_camera())
    counts = {
        "PASS": sum(1 for item in results if item["status"] == "PASS"),
        "WARN": sum(1 for item in results if item["status"] == "WARN"),
        "FAIL": sum(1 for item in results if item["status"] == "FAIL"),
    }
    return {"project_root": str(PROJECT_ROOT), "results": results, "counts": counts}


def main():
    parser = argparse.ArgumentParser(description="Sentinel AI startup check")
    parser.add_argument("--camera", action="store_true", help="also open camera 0 briefly")
    parser.add_argument("--json", action="store_true", help="print JSON output")
    args = parser.parse_args()
    report = run_startup_checks(check_camera_device=args.camera)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("\n=== SENTINEL AI STARTUP CHECK ===")
        for item in report["results"]:
            icon = {"PASS": "[PASS]", "WARN": "[WARN]", "FAIL": "[FAIL]"}[item["status"]]
            print(f"{icon} {item['name']}: {item['detail']}")
        counts = report["counts"]
        print(f"\nSummary: {counts['PASS']} passed, {counts['WARN']} warnings, {counts['FAIL']} failed")
        print("READY" if counts["FAIL"] == 0 else "NOT READY")
    return 0 if report["counts"]["FAIL"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
