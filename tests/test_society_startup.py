"""Society startup tests with temporary SQLite and no desktop/camera access."""
import ast
import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from database import society_db as registry
from database.society_access_db import portal_society_available, unlock_portals


class SocietyStartupTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / 'society.db'
        speed = patch.object(registry, 'PIN_ITERATIONS', 1000)
        speed.start()
        self.addCleanup(speed.stop)
        salt = 'salt'
        digest = hashlib.pbkdf2_hmac('sha256', b'Manager1!', salt.encode(), 1000).hex()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute('''CREATE TABLE society_admins(id INTEGER PRIMARY KEY,
                password_hash TEXT,role TEXT,account_status TEXT)''')
            conn.execute("INSERT INTO society_admins VALUES(1,?,'SOCIETY_MANAGER','ACTIVE')",
                         (f'pbkdf2_sha256$1000${salt}${digest}',))
        self.sid = registry.initialize_societies(self.path, backup_directory=self.root / 'backups')['society']['id']
        registry.set_society_pins(self.sid, 1, 'Manager1!', '123456', '654321', self.path)

    def sql(self, query):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute(query)

    def test_society_pin_unlocks_legacy_portals(self):
        self.assertTrue(portal_society_available(self.sid, self.path))
        self.assertEqual(unlock_portals(self.sid, '123456', self.path)['status'], 'VERIFIED')

    def test_camera_pin_does_not_unlock_portals(self):
        self.assertEqual(unlock_portals(self.sid, '654321', self.path)['status'], 'INVALID')

    def test_wrong_pin_and_lockout(self):
        for _ in range(5):
            unlock_portals(self.sid, '000000', self.path)
        self.assertEqual(unlock_portals(self.sid, '123456', self.path)['status'], 'LOCKED')

    def test_unconfigured_pin_rejected(self):
        self.sql('UPDATE sentinel_societies SET society_pin_hash=NULL')
        self.assertEqual(unlock_portals(self.sid, '123456', self.path)['status'], 'SETUP_REQUIRED')

    def test_second_society_blocks_unscoped_portals(self):
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-B','B','now')")
        self.assertFalse(portal_society_available(self.sid, self.path))
        self.assertEqual(unlock_portals(self.sid, '123456', self.path)['status'], 'ISOLATION_REQUIRED')

    def test_inactive_second_society_also_blocks_unscoped_portals(self):
        self.sql("INSERT INTO sentinel_societies(society_code,name,status,created_time) VALUES('SOC-B','B','INACTIVE','now')")
        self.assertEqual(unlock_portals(self.sid, '123456', self.path)['status'], 'ISOLATION_REQUIRED')

    def test_disabled_society_and_unknown_id_rejected(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE'")
        self.assertFalse(portal_society_available(self.sid, self.path))
        self.assertFalse(portal_society_available(999, self.path))

    def test_main_rechecks_access_at_each_portal_entry(self):
        # Execute actual entry function bodies with denied access and spies.
        # Early denial must route back without reaching any original portal UI.
        path = Path(__file__).resolve().parents[1] / 'main.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for name in ('show_portal_selection', 'show_manager_entry', 'show_resident_entry',
                     'show_security_staff_entry', 'show_manager_login', 'open_manager_dashboard'):
            node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
            calls = []
            namespace = {'society_access_ready': lambda: False,
                         'show_society_selection': lambda: calls.append('locked')}
            exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
            if name == 'open_manager_dashboard':
                namespace[name](('fake-session',))
            else:
                namespace[name]()
            self.assertEqual(calls, ['locked'], name)


if __name__ == '__main__':
    unittest.main()
