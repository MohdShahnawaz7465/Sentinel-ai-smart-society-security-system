"""Isolated tests: no project database, UI or camera access.
Run: python -m unittest discover -s tests -p test_society_configuration.py -v
"""
import hashlib
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from database import society_db as registry
from database.society_configuration_db import configure_society


class SocietyConfigurationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path = self.root / 'society.db'
        speed = patch.object(registry, 'PIN_ITERATIONS', 1000)
        speed.start()
        self.addCleanup(speed.stop)
        salt = 'test-salt'
        digest = hashlib.pbkdf2_hmac('sha256', b'Manager1!', salt.encode(), 1000).hex()
        hashed = f'pbkdf2_sha256$1000${salt}${digest}'
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.executescript('''CREATE TABLE society_admins(
                id INTEGER PRIMARY KEY,username TEXT,email TEXT,password_hash TEXT,
                role TEXT,account_status TEXT);
                CREATE TABLE residents(id INTEGER PRIMARY KEY,name TEXT);
                INSERT INTO residents VALUES(1,'Existing resident');''')
            conn.execute("INSERT INTO society_admins VALUES(1,'manager','manager@example.com',?,'SOCIETY_MANAGER','ACTIVE')", (hashed,))
        result = registry.initialize_societies(self.path, 'Society A', self.root / 'backups')
        self.sid = result['society']['id']

    def sql(self, query, args=()):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            return conn.execute(query, args).fetchall()

    def save(self, **changes):
        values = dict(society_id=self.sid, manager_login='manager', manager_password='Manager1!',
                      name='New Name', address='New Address', society_pin='012345',
                      camera_pin='654321', database_path=self.path)
        values.update(changes)
        return configure_society(**values)

    def test_profile_and_distinct_pins_saved(self):
        self.assertEqual(self.save()['status'], 'UPDATED')
        self.assertEqual(registry.get_society(self.sid, self.path)['name'], 'New Name')
        self.assertEqual(registry.get_society(self.sid, self.path)['address'], 'New Address')
        self.assertEqual(registry.verify_society_pin(self.sid, '012345', database_path=self.path)['status'], 'VERIFIED')
        self.assertEqual(registry.verify_society_pin(self.sid, '654321', 'CAMERA', self.path)['status'], 'VERIFIED')
        self.assertEqual(registry.verify_society_pin(self.sid, '012345', 'CAMERA', self.path)['status'], 'INVALID')

    def test_email_and_case_insensitive_username(self):
        self.assertEqual(self.save(manager_login='MANAGER')['status'], 'UPDATED')
        self.assertEqual(self.save(manager_login='manager@example.com')['status'], 'UPDATED')

    def test_wrong_password_cannot_change_profile_or_pins(self):
        self.assertEqual(self.save(manager_password='wrong')['status'], 'DENIED')
        self.assertEqual(registry.get_society(self.sid, self.path)['name'], 'Society A')
        self.assertEqual(registry.verify_society_pin(self.sid, '012345', database_path=self.path)['status'], 'SETUP_REQUIRED')

    def test_repeated_wrong_credentials_lock_correct_credentials(self):
        for _ in range(5):
            self.save(manager_password='wrong')
        self.assertEqual(self.save()['status'], 'LOCKED')

    def test_inactive_manager_rejected(self):
        self.sql("UPDATE society_admins SET account_status='INACTIVE'")
        self.assertEqual(self.save()['status'], 'DENIED')

    def test_unlinked_manager_rejected(self):
        self.sql('DELETE FROM sentinel_society_managers')
        self.assertEqual(self.save()['status'], 'DENIED')

    def test_invalid_inputs_change_nothing(self):
        for changes in ({'name': ''}, {'name': 'x'*151}, {'address': 'x'*1001},
                        {'society_pin': '123'}, {'camera_pin': '012345'}):
            with self.assertRaises(ValueError):
                self.save(**changes)
        self.assertEqual(registry.get_society(self.sid, self.path)['name'], 'Society A')

    def test_database_failure_rolls_back_whole_save(self):
        self.sql("""CREATE TRIGGER refuse_profile BEFORE UPDATE ON sentinel_societies
                 BEGIN SELECT RAISE(ABORT,'simulated failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.save()
        self.assertEqual(registry.get_society(self.sid, self.path)['name'], 'Society A')
        self.assertEqual(self.sql('SELECT society_pin_hash,camera_pin_hash FROM sentinel_societies'), [(None, None)])

    def test_existing_business_records_and_account_password_preserved(self):
        before = self.sql('SELECT * FROM society_admins')
        self.save()
        self.assertEqual(self.sql('SELECT * FROM society_admins'), before)
        self.assertEqual(self.sql('SELECT * FROM residents'), [(1, 'Existing resident')])
        self.assertEqual(self.sql('PRAGMA foreign_key_check'), [])

    def test_inactive_society_rejected(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE'")
        self.assertEqual(self.save()['status'], 'UNAVAILABLE')


if __name__ == '__main__':
    unittest.main()
