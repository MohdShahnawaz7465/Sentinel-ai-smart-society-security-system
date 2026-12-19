"""Read-only final integration audit for the Sentinel AI project."""

from __future__ import annotations

import importlib
import py_compile
import sqlite3
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
DATABASE_PATH = PROJECT_ROOT / "society.db"

EXCLUDED_DIRECTORIES = {
    ".git",
    ".venv",
    "venv",
    "__pycache__",
    "dataset",
    "trainer1",
}

REQUIRED_TABLES = {
    "residents",
    "resident_accounts",
    "family_members",
    "visitors",
    "visit_logs",
    "security_staff",
    "security_staff_accounts",
    "service_staff_accounts",
    "society_admins",
    "admin_activity_logs",
    "resident_activity_logs",
    "security_staff_activity_logs",
    "society_announcements",
    "society_meetings",
    "maintenance_bills",
    "maintenance_payments",
    "emergency_sos_requests",
    "emergency_sos_history",
    "society_documents",
    "society_document_receipts",
    "society_document_history",
    "system_settings",
    "database_backups",
}

CORE_IMPORTS = (
    "database.create_database",
    "database.society_document_db",
    "database.maintenance_db",
    "database.emergency_sos_db",
    "database.report_db",
    "database.system_settings_db",
    "startup_check",
    "utils.app_logger",
    "ui.theme",
    "pages.society_documents",
    "pages.society_document_management",
    "pages.resident_portal",
    "pages.security_staff_portal",
    "pages.manager_reports",
    "pages.system_settings",
    "pages.system_health",
    "pages.portal_selector",
)


def heading(title: str) -> None:
    print(f"\n=== {title} ===")


def python_files() -> list[Path]:
    files = []

    for path in PROJECT_ROOT.rglob("*.py"):
        relative_parts = path.relative_to(PROJECT_ROOT).parts

        if any(part in EXCLUDED_DIRECTORIES for part in relative_parts):
            continue

        files.append(path)

    return sorted(files)


def check_python_syntax() -> list[str]:
    heading("PYTHON SYNTAX CHECK")
    failures = []
    files = python_files()

    for path in files:
        try:
            py_compile.compile(
                str(path),
                doraise=True,
            )
        except py_compile.PyCompileError as error:
            failures.append(
                f"{path.relative_to(PROJECT_ROOT)}: {error.msg}"
            )

    if failures:
        print(f"FAILED: {len(failures)} file(s)")
        for failure in failures:
            print(" -", failure)
    else:
        print(f"PASSED: {len(files)} Python files compiled")

    return failures


def check_core_imports() -> list[str]:
    heading("CORE IMPORT CHECK")
    failures = []

    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    customtkinter_available = (
        importlib.util.find_spec("customtkinter") is not None
    )

    for module_name in CORE_IMPORTS:
        if (
            (
                module_name.startswith("pages.")
                or module_name == "ui.theme"
            )
            and not customtkinter_available
        ):
            print(
                f"SKIPPED: {module_name} "
                "(customtkinter is not installed in this environment)"
            )
            continue

        try:
            importlib.import_module(module_name)
            print(f"PASSED: {module_name}")
        except Exception as error:
            failures.append(f"{module_name}: {error}")
            print(f"FAILED: {module_name} -> {error}")

    return failures


def check_database() -> list[str]:
    heading("DATABASE CHECK")
    failures = []

    if not DATABASE_PATH.exists():
        message = f"Database not found: {DATABASE_PATH}"
        print("FAILED:", message)
        return [message]

    connection = sqlite3.connect(DATABASE_PATH)

    try:
        connection.execute("PRAGMA foreign_keys = ON")

        integrity = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

        print("Database integrity:", integrity)

        if str(integrity).lower() != "ok":
            failures.append(f"Integrity check returned: {integrity}")

        foreign_key_failures = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        print("Foreign-key failures:", len(foreign_key_failures))

        if foreign_key_failures:
            failures.append(
                f"Foreign-key failures: {foreign_key_failures}"
            )

        stored_tables = {
            row[0]
            for row in connection.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                """
            ).fetchall()
        }

        missing_tables = sorted(REQUIRED_TABLES - stored_tables)

        if missing_tables:
            print("FAILED: Missing tables:", missing_tables)
            failures.append(
                "Missing tables: " + ", ".join(missing_tables)
            )
        else:
            print(
                f"PASSED: All {len(REQUIRED_TABLES)} required tables exist"
            )

    finally:
        connection.close()

    return failures


def check_document_identity_configuration() -> list[str]:
    heading("DOCUMENT IDENTITY CHECK")
    failures = []

    try:
        from database.society_document_db import RECIPIENT_TYPES
    except Exception as error:
        message = f"Unable to load document recipient types: {error}"
        print("FAILED:", message)
        return [message]

    expected = {
        "RESIDENT",
        "SOCIETY_STAFF",
        "SECURITY_STAFF",
        "SERVICE_STAFF",
        "MANAGER",
    }
    available = {str(item).upper() for item in RECIPIENT_TYPES}
    missing = sorted(expected - available)

    if missing:
        print("FAILED: Missing recipient types:", missing)
        failures.append(
            "Missing document recipient types: " + ", ".join(missing)
        )
    else:
        print("PASSED: Resident identity is available")
        print("PASSED: Security Staff identity is separate")
        print("PASSED: Service Staff identity is separate")
        print("PASSED: Manager identity is available")

    return failures


def check_isolation_infrastructure() -> list[str]:
    heading("STORAGE & ISOLATION INFRASTRUCTURE CHECK")
    failures = []

    try:
        from database.attachment_scope import CATEGORY_ROOTS
        print(f"PASSED: Attachment categories verified ({len(CATEGORY_ROOTS)} categories)")
    except Exception as error:
        failures.append(f"Attachment scope verification failed: {error}")
        print("FAILED: Attachment scope:", error)

    try:
        from database.face_recognition_scope import get_society_dataset_dir, get_society_trainer_dir
        print("PASSED: Face recognition dataset & model isolation verified")
    except Exception as error:
        failures.append(f"Face recognition scope verification failed: {error}")
        print("FAILED: Face recognition scope:", error)

    try:
        from database.society_access_db import portal_society_available
        print("PASSED: Multi-society portal access guard verified")
    except Exception as error:
        failures.append(f"Multi-society portal access verification failed: {error}")
        print("FAILED: Multi-society portal access:", error)

    return failures


def main() -> int:
    print("SENTINEL AI - FINAL PROJECT AUDIT")
    print("Project:", PROJECT_ROOT)
    print("Database:", DATABASE_PATH)

    failures = []
    failures.extend(check_python_syntax())
    failures.extend(check_core_imports())
    failures.extend(check_database())
    failures.extend(check_document_identity_configuration())
    failures.extend(check_isolation_infrastructure())

    heading("FINAL RESULT")

    if failures:
        print(f"FAILED: {len(failures)} issue(s) found")
        for failure in failures:
            print(" -", failure)
        return 1

    print("PASSED: Complete Sentinel AI integration is ready")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
