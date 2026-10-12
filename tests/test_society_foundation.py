"""Temporary-database tests for Sentinel multi-society foundation.

Run: python -m unittest discover -s tests -p test_society_foundation.py -v
No project database, camera, UI or recognition files are accessed.
"""

import hashlib
import importlib.util
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("tested_society_db", PROJECT_ROOT / "database/society_db.py")
registry = importlib.util.module_from_spec(spec)
spec.loader.exec_module(registry)


def manager_hash(password):
    salt = "test-salt"
    rounds = 1000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), rounds).hex()
    return f"pbkdf2_sha256${rounds}${salt}${digest}"


class SocietyFoundationTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "society.db"
        self.backups = self.root / "backups"
        speed = patch.object(registry, "PIN_ITERATIONS", 1000)
        speed.start()
        self.addCleanup(speed.stop)
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.executescript("""
                CREATE TABLE residents(id INTEGER PRIMARY KEY, name TEXT, flat_number TEXT);
                CREATE TABLE visitors(id INTEGER PRIMARY KEY, name TEXT);
                CREATE TABLE visit_logs(id INTEGER PRIMARY KEY, visitor_id INTEGER REFERENCES visitors(id));
                CREATE TABLE society_admins(
                    id INTEGER PRIMARY KEY, full_name TEXT, password_hash TEXT,
                    role TEXT, account_status TEXT
                );
                CREATE TABLE settings(setting_key TEXT PRIMARY KEY, setting_value TEXT);
                INSERT INTO residents VALUES(1,'Existing Resident','101');
                INSERT INTO visitors VALUES(44,'Existing Visitor');
                INSERT INTO visit_logs VALUES(21,44);
                INSERT INTO settings VALUES('name','Existing Society');
            """)
            conn.execute("INSERT INTO society_admins VALUES(1,'Manager',?,'SOCIETY_MANAGER','ACTIVE')", (manager_hash("Manager1!"),))
        self.before_rows = self.sql("SELECT * FROM residents")
        self.before_schema = self.sql("PRAGMA table_info(residents)")
        self.result = registry.initialize_societies(self.path, "Society A", self.backups)
        self.society_id = self.result["society"]["id"]

    def sql(self, statement, parameters=()):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            return conn.execute(statement, parameters).fetchall()

    def configure(self):
        return registry.set_society_pins(self.society_id, 1, "Manager1!", "123456", "654321", self.path)

    def verify(self, pin, kind="SOCIETY"):
        return registry.verify_society_pin(self.society_id, pin, kind, self.path)

    def second_society(self):
        # Fixture only. Public onboarding is intentionally deferred until scoped
        # account setup is integrated into existing manager authentication.
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-SECOND','Society B','2026-01-01')")
        other_id = self.sql("SELECT id FROM sentinel_societies WHERE society_code='SOC-SECOND'")[0][0]
        self.sql("INSERT INTO society_admins VALUES(2,'Other Manager',?,'SOCIETY_MANAGER','ACTIVE')", (manager_hash("Other1!"),))
        self.sql("INSERT INTO sentinel_society_managers VALUES(?,2,'ACTIVE')", (other_id,))
        registry.set_society_pins(other_id, 2, "Other1!", "222222", "333333", self.path)
        return other_id

    def test_legacy_records_and_column_order_unchanged(self):
        self.assertEqual(self.sql("SELECT * FROM residents"), self.before_rows)
        self.assertEqual(self.sql("PRAGMA table_info(residents)"), self.before_schema)
        self.assertEqual(self.sql("SELECT * FROM visit_logs"), [(21, 44)])

    def test_default_society_has_unique_public_id(self):
        self.assertRegex(self.result["society"]["society_code"], r"^SOC-[A-F0-9]{12}$")
        self.assertEqual(self.result["society"]["name"], "Society A")

    def test_existing_primary_keys_associated_with_default_society(self):
        self.assertEqual(registry.get_record_society("residents", 1, self.path), self.society_id)
        self.assertEqual(registry.get_record_society("visit_logs", 21, self.path), self.society_id)
        self.assertEqual(registry.get_record_society("settings", "name", self.path), self.society_id)

    def test_missing_record_is_not_silently_assigned(self):
        self.assertIsNone(registry.get_record_society("residents", 99, self.path))

    def test_database_backup_contains_original_records(self):
        backup = Path(self.result["backup_path"])
        self.assertTrue(backup.is_file())
        with closing(sqlite3.connect(backup)) as conn:
            self.assertEqual(conn.execute("SELECT * FROM residents").fetchall(), self.before_rows)
            self.assertEqual(conn.execute("SELECT name FROM sqlite_master WHERE name='sentinel_societies'").fetchall(), [])

    def test_migration_is_idempotent(self):
        before = len(list(self.backups.glob('*.db')))
        result = registry.initialize_societies(self.path, "Not a rename", self.backups)
        self.assertEqual(result["status"], "ALREADY_READY")
        self.assertEqual(result["society"]["name"], "Society A")
        self.assertEqual(len(list(self.backups.glob('*.db'))), before)

    def test_existing_manager_is_linked_to_default_society(self):
        self.assertEqual(self.sql("SELECT society_id,manager_id FROM sentinel_society_managers"), [(self.society_id, 1)])

    def test_unconfigured_pins_fail_closed(self):
        self.assertEqual(self.verify("123456")["status"], "SETUP_REQUIRED")
        self.assertEqual(self.verify("654321", "CAMERA")["status"], "SETUP_REQUIRED")

    def test_linked_manager_can_configure_two_separate_pins(self):
        self.assertEqual(self.configure()["status"], "UPDATED")
        self.assertEqual(self.verify("123456")["status"], "VERIFIED")
        self.assertEqual(self.verify("654321", "CAMERA")["status"], "VERIFIED")

    def test_society_pin_cannot_unlock_camera(self):
        self.configure()
        self.assertEqual(self.verify("123456", "CAMERA")["status"], "INVALID")

    def test_camera_pin_cannot_unlock_society(self):
        self.configure()
        self.assertEqual(self.verify("654321")["status"], "INVALID")

    def test_raw_pins_never_stored(self):
        self.configure()
        hashes = self.sql("SELECT society_pin_hash,camera_pin_hash FROM sentinel_societies")[0]
        self.assertNotIn("123456", hashes)
        self.assertNotIn("654321", hashes)
        self.assertTrue(all(value.startswith('pbkdf2_sha256$') for value in hashes))
        self.assertNotEqual(hashes[0], hashes[1])

    def test_search_and_profile_never_expose_hashes(self):
        self.configure()
        rows = registry.find_societies("Society A", self.path)
        self.assertEqual(len(rows), 1)
        self.assertNotIn("society_pin_hash", rows[0])
        self.assertNotIn("camera_pin_hash", registry.get_society(self.society_id, self.path))
        self.assertEqual(len(registry.find_societies(self.result['society']['society_code'], self.path)), 1)

    def test_wrong_manager_password_cannot_change_pins(self):
        self.assertEqual(registry.set_society_pins(self.society_id, 1, "Wrong", "123456", "654321", self.path)["status"], "DENIED")
        self.assertEqual(self.verify("123456")["status"], "SETUP_REQUIRED")

    def test_unlinked_manager_cannot_change_other_society_pins(self):
        other_id = self.second_society()
        self.assertEqual(registry.set_society_pins(other_id, 1, "Manager1!", "123456", "654321", self.path)["status"], "DENIED")

    def test_inactive_manager_cannot_change_pins(self):
        self.sql("UPDATE society_admins SET account_status='INACTIVE' WHERE id=1")
        self.assertEqual(self.configure()["status"], "DENIED")

    def test_reusing_same_pin_for_both_purposes_rejected(self):
        with self.assertRaises(ValueError):
            registry.set_society_pins(self.society_id, 1, "Manager1!", "123456", "123456", self.path)

    def test_invalid_pin_formats_rejected(self):
        for pin in ("12345", "1234567", "ABCDEF", 123456, "١٢٣٤٥٦"):
            with self.assertRaises(ValueError):
                registry.set_society_pins(self.society_id, 1, "Manager1!", pin, "654321", self.path)

    def test_leading_zero_pin_preserved(self):
        registry.set_society_pins(self.society_id, 1, "Manager1!", "012345", "098765", self.path)
        self.assertEqual(self.verify("012345")["status"], "VERIFIED")

    def test_wrong_pin_locks_after_five_attempts(self):
        self.configure()
        for index in range(4):
            self.assertEqual(self.verify("999999")["status"], "INVALID")
        self.assertEqual(self.verify("999999")["status"], "LOCKED")
        self.assertEqual(self.verify("123456")["status"], "LOCKED")

    def test_camera_lock_does_not_lock_society_pin(self):
        self.configure()
        for index in range(5):
            self.verify("999999", "CAMERA")
        self.assertEqual(self.verify("123456")["status"], "VERIFIED")

    def test_lock_expires_and_correct_pin_resets_failures(self):
        self.configure()
        with patch.object(registry.time, "time", return_value=1000):
            for index in range(5):
                self.verify("999999")
        with patch.object(registry.time, "time", return_value=1301):
            self.assertEqual(self.verify("123456")["status"], "VERIFIED")
        self.assertEqual(self.sql("SELECT * FROM sentinel_pin_attempts"), [])

    def test_parallel_wrong_attempts_cannot_bypass_lockout(self):
        self.configure()
        with ThreadPoolExecutor(max_workers=5) as executor:
            results = list(executor.map(lambda _: self.verify("999999"), range(5)))
        self.assertEqual(sum(row['status']=='LOCKED' for row in results), 1)
        self.assertEqual(self.verify("123456")["status"], "LOCKED")

    def test_society_a_pin_does_not_unlock_society_b(self):
        self.configure()
        other_id = self.second_society()
        self.assertEqual(registry.verify_society_pin(other_id,"123456","SOCIETY",self.path)["status"], "INVALID")
        self.assertEqual(registry.verify_society_pin(other_id,"222222","SOCIETY",self.path)["status"], "VERIFIED")

    def test_disabled_society_cannot_be_unlocked(self):
        self.configure()
        self.sql("UPDATE sentinel_societies SET status='INACTIVE'")
        self.assertEqual(self.verify("123456")["status"], "UNAVAILABLE")
        self.assertEqual(registry.find_societies("", self.path), [])

    def test_pin_rotation_invalidates_previous_pins(self):
        self.configure()
        registry.set_society_pins(self.society_id, 1, "Manager1!", "111111", "222222", self.path)
        self.assertEqual(self.verify("123456")["status"], "INVALID")
        self.assertEqual(self.verify("111111")["status"], "VERIFIED")

    def test_unknown_society_and_invalid_ids_rejected(self):
        self.assertEqual(registry.verify_society_pin(999,"123456",database_path=self.path)["status"], "UNAVAILABLE")
        for value in (0, -1, True, 1.5, "not-an-id"):
            with self.assertRaises(ValueError):
                registry.verify_society_pin(value,"123456",database_path=self.path)

    def test_missing_database_not_created(self):
        missing = self.root/'wrong.db'
        with self.assertRaises(FileNotFoundError):
            registry.initialize_societies(missing, backup_directory=self.backups)
        self.assertFalse(missing.exists())

    def test_foreign_keys_remain_valid(self):
        self.assertEqual(self.sql("PRAGMA foreign_key_check"), [])
        self.assertEqual(self.sql("PRAGMA integrity_check"), [('ok',)])


if __name__ == "__main__":
    unittest.main(verbosity=2)
