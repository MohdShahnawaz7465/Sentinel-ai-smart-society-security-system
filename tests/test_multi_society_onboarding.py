"""End-to-end regression tests for new-society registration and multi-society portal unlocking."""

import gc
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from database import society_db as registry
from database import society_access_db as access
from database import society_session as session
from database import society_admin_account_db as manager_db


class MultiSocietyOnboardingTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._safe_cleanup)
        self.path = Path(self.temp_dir.name) / "multi_test.db"

        # Speed up PIN and password hashing for unit tests
        p1 = patch.object(registry, "PIN_ITERATIONS", 1000)
        p1.start()
        self.addCleanup(p1.stop)

        p2 = patch.object(manager_db, "PBKDF2_ITERATIONS", 1000)
        p2.start()
        self.addCleanup(p2.stop)

        # Setup schema matching Sentinel society database
        conn = sqlite3.connect(self.path)
        conn.executescript("""
            CREATE TABLE sentinel_societies(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                society_code TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                address TEXT,
                society_pin_hash TEXT,
                camera_pin_hash TEXT,
                status TEXT NOT NULL DEFAULT 'ACTIVE',
                is_legacy INTEGER NOT NULL DEFAULT 0,
                created_time TEXT NOT NULL,
                updated_time TEXT
            );
            CREATE TABLE sentinel_society_records(
                table_name TEXT,
                record_key TEXT,
                society_id INTEGER,
                PRIMARY KEY (table_name, record_key)
            );
            CREATE TABLE sentinel_pin_attempts(
                society_id INTEGER NOT NULL,
                pin_kind TEXT NOT NULL,
                failed_attempts INTEGER NOT NULL DEFAULT 0,
                locked_until REAL NOT NULL DEFAULT 0,
                PRIMARY KEY (society_id, pin_kind)
            );
            CREATE TABLE society_admins(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                singleton_key INTEGER NOT NULL DEFAULT 1,
                full_name TEXT NOT NULL,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                email TEXT UNIQUE COLLATE NOCASE,
                phone TEXT,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'SOCIETY_MANAGER',
                account_status TEXT NOT NULL DEFAULT 'ACTIVE',
                failed_attempts INTEGER NOT NULL DEFAULT 0,
                created_time TEXT DEFAULT (datetime('now', 'localtime')),
                updated_time TEXT,
                last_login TEXT
            );
            CREATE TABLE admin_activity_logs(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_id INTEGER,
                admin_name TEXT,
                action_type TEXT NOT NULL,
                action_details TEXT,
                ip_address TEXT,
                event_time TEXT DEFAULT (datetime('now', 'localtime')),
                result TEXT DEFAULT 'SUCCESS'
            );
        """)
        conn.commit()
        conn.close()

        # Seed foundation society
        registry.initialize_societies(self.path, "Legacy Foundation", self.path.parent / "backups")

        session.clear_current_society()
        self.addCleanup(session.clear_current_society)

    def _safe_cleanup(self):
        gc.collect()
        try:
            self.temp_dir.cleanup()
        except Exception:
            pass

    def test_two_societies_registration_and_portal_unlock(self):
        # 1. Register Society A with Manager A
        hash_a = manager_db.hash_admin_password("Manager1!A")
        soc_a = registry.register_society_with_manager(
            name="Green Valley Society",
            address="123 Valley Road",
            manager_name="Manager Alice",
            username="alice_mgr",
            password_hash=hash_a,
            society_pin="111111",
            camera_pin="222222",
            email="alice@greenvalley.com",
            phone="9876543210",
            database_path=self.path,
        )
        sid_a = soc_a["society"]["id"]

        # 2. Register Society B with Manager B
        hash_b = manager_db.hash_admin_password("Manager1!B")
        soc_b = registry.register_society_with_manager(
            name="Sunset Heights Society",
            address="456 Hilltop Ave",
            manager_name="Manager Bob",
            username="bob_mgr",
            password_hash=hash_b,
            society_pin="333333",
            camera_pin="444444",
            email="bob@sunsetheights.com",
            phone="9876543211",
            database_path=self.path,
        )
        sid_b = soc_b["society"]["id"]

        # 3. Both societies are available for portal access
        self.assertTrue(access.portal_society_available(sid_a, self.path))
        self.assertTrue(access.portal_society_available(sid_b, self.path))

        # 4. Correct Society PIN unlocks Society A
        res_a = access.unlock_portals(sid_a, "111111", self.path)
        self.assertEqual(res_a["status"], "VERIFIED")

        # Wrong PIN for Society A rejected
        res_a_wrong = access.unlock_portals(sid_a, "333333", self.path)
        self.assertEqual(res_a_wrong["status"], "INVALID")

        # 5. Correct Society PIN unlocks Society B
        res_b = access.unlock_portals(sid_b, "333333", self.path)
        self.assertEqual(res_b["status"], "VERIFIED")

        # Wrong PIN for Society B rejected
        res_b_wrong = access.unlock_portals(sid_b, "111111", self.path)
        self.assertEqual(res_b_wrong["status"], "INVALID")

        # Camera PIN never unlocks portals
        self.assertEqual(access.unlock_portals(sid_a, "222222", self.path)["status"], "INVALID")
        self.assertEqual(access.unlock_portals(sid_b, "444444", self.path)["status"], "INVALID")


if __name__ == "__main__":
    unittest.main()
