"""Real account-helper tests against isolated SQLite; no live DB or UI."""
import hashlib
import importlib.util
import sqlite3
import sys
import tempfile
import types
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from database import society_db as registry
from database import society_session as session

ROOT = Path(__file__).resolve().parents[1]


def load_helper(filename):
    stub = types.ModuleType('database.create_database')
    stub.get_connection = lambda: (_ for _ in ()).throw(AssertionError('Live DB access blocked'))
    spec = importlib.util.spec_from_file_location('isolated_'+filename[:-3], ROOT/'database'/filename)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {'database.create_database': stub}):
        spec.loader.exec_module(module)
    return module


resident = load_helper('resident_account_db.py')
security = load_helper('security_staff_account_db.py')
service = load_helper('service_staff_account_db.py')


class SocietyAccountLoginTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        session.clear_current_society()
        self.addCleanup(session.clear_current_society)
        self.path = Path(temporary.name)/'society.db'
        for module, constant in ((resident, 'PASSWORD_ITERATIONS'), (security, 'PASSWORD_ITERATIONS'), (service, 'PBKDF2_ITERATIONS')):
            p = patch.object(module, 'get_connection', self.connect)
            p.start(); self.addCleanup(p.stop)
            p = patch.object(module, constant, 1000)
            p.start(); self.addCleanup(p.stop)
        hashed = hashlib.sha256(b'Manager1!').hexdigest()
        with closing(self.connect()) as conn, conn:
            conn.executescript('''
                CREATE TABLE society_admins(id INTEGER PRIMARY KEY,role TEXT);
                CREATE TABLE residents(id INTEGER PRIMARY KEY,name TEXT,flat_number TEXT,phone TEXT,email TEXT,block TEXT,status TEXT);
                CREATE TABLE resident_accounts(id INTEGER PRIMARY KEY,resident_id INTEGER UNIQUE REFERENCES residents(id),password_hash TEXT,role TEXT DEFAULT 'RESIDENT',account_status TEXT DEFAULT 'ACTIVE',last_login TEXT);
                CREATE TABLE security_staff(id INTEGER PRIMARY KEY,name TEXT,phone TEXT,shift TEXT,photo TEXT,status TEXT);
                CREATE TABLE society_service_staff(id INTEGER PRIMARY KEY,name TEXT,staff_type TEXT,phone TEXT,email TEXT,skills TEXT,photo TEXT,status TEXT);
                CREATE TABLE service_staff_accounts(id INTEGER PRIMARY KEY,staff_id INTEGER UNIQUE REFERENCES society_service_staff(id),username TEXT UNIQUE,password_hash TEXT,role TEXT,account_status TEXT,failed_attempts INTEGER,created_time TEXT,updated_time TEXT,last_login TEXT);
                INSERT INTO residents VALUES(1,'Resident A','101','123','same@email.com','A','ACTIVE');
                INSERT INTO security_staff VALUES(1,'Security A','123','Day','','ACTIVE');
                INSERT INTO society_service_staff VALUES(1,'Service A','Plumber','123','','Plumbing','','ACTIVE');
            ''')
            conn.execute("INSERT INTO resident_accounts VALUES(1,1,?,'RESIDENT','ACTIVE',NULL)", (hashed,))
            conn.execute("INSERT INTO service_staff_accounts VALUES(1,1,'service_a',?,'SERVICE_STAFF','ACTIVE',0,'now',NULL,NULL)", (hashed,))
        security.create_security_staff_account_table()
        self.sql("INSERT INTO security_staff_accounts(id,staff_id,username,password_hash) VALUES(1,1,'security_a',?)", (security.hash_staff_password('Manager1!'),))
        self.a = registry.initialize_societies(self.path, 'Society A', self.path.parent/'backups')['society']['id']
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-B','Society B','now')")
        self.b = self.sql("SELECT id FROM sentinel_societies WHERE society_code='SOC-B'")[0][0]
        self.sql("INSERT INTO residents VALUES(2,'Resident B','101','123','same@email.com','B','ACTIVE')")
        self.sql("INSERT INTO security_staff VALUES(2,'Security B','123','Night','','ACTIVE')")
        self.sql("INSERT INTO society_service_staff VALUES(2,'Service B','Plumber','123','','Plumbing','','ACTIVE')")
        self.sql("INSERT INTO resident_accounts VALUES(2,2,?,'RESIDENT','ACTIVE',NULL)", (hashed,))
        self.sql("INSERT INTO security_staff_accounts(id,staff_id,username,password_hash) VALUES(2,2,'security_b',?)", (security.hash_staff_password('Manager1!'),))
        self.sql("INSERT INTO service_staff_accounts VALUES(2,2,'service_b',?,'SERVICE_STAFF','ACTIVE',0,'now',NULL,NULL)", (hashed,))
        for table in ('residents', 'resident_accounts', 'security_staff', 'security_staff_accounts', 'society_service_staff', 'service_staff_accounts'):
            self.sql('INSERT INTO sentinel_society_records VALUES(?,?,?)', (table, '2', self.b))
        session.set_current_society(self.a)

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.execute('PRAGMA foreign_keys=ON')
        return conn

    def sql(self, query, parameters=()):
        with closing(self.connect()) as conn, conn:
            return conn.execute(query, parameters).fetchall()

    def test_resident_same_phone_and_flat_select_correct_society(self):
        for sid, name in ((self.a, 'Resident A'), (self.b, 'Resident B')):
            session.set_current_society(sid)
            row = resident.verify_resident_login('123', 'Manager1!')
            self.assertEqual(row[1], name)
            self.assertEqual(len(row), 7)

    def test_resident_same_email_select_correct_society(self):
        session.set_current_society(self.b)
        self.assertEqual(resident.verify_resident_login('same@email.com','Manager1!')[0], 2)

    def test_security_same_phone_select_correct_society(self):
        session.set_current_society(self.b)
        row = security.verify_security_staff_login('123', 'Manager1!')
        self.assertEqual(row[1], 'Security B')
        self.assertEqual(len(row), 8)

    def test_staff_foreign_usernames_rejected_without_failure_updates(self):
        self.assertIsNone(security.verify_security_staff_login('security_b', 'wrong'))
        self.assertIsNone(service.verify_service_staff_login('service_b', 'wrong'))
        self.assertEqual(self.sql('SELECT failed_attempts FROM security_staff_accounts WHERE id=2')[0][0], 0)
        self.assertEqual(self.sql('SELECT failed_attempts FROM service_staff_accounts WHERE id=2')[0][0], 0)

    def test_service_session_format_preserved(self):
        session.set_current_society(self.b)
        row = service.verify_service_staff_login('service_b', 'Manager1!')
        self.assertEqual(row['id'], 2)
        self.assertEqual(row['role'], 'SERVICE_STAFF')
        self.assertNotIn('password_hash', row)

    def test_missing_context_rejects_all_three_logins(self):
        session.clear_current_society()
        self.assertIsNone(resident.verify_resident_login('123', 'Manager1!'))
        self.assertIsNone(security.verify_security_staff_login('123', 'Manager1!'))
        self.assertIsNone(service.verify_service_staff_login('service_a', 'Manager1!'))

    def test_inactive_society_rejects_login(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?", (self.a,))
        self.assertIsNone(resident.verify_resident_login('123', 'Manager1!'))
        self.assertIsNone(security.verify_security_staff_login('123', 'Manager1!'))
        self.assertIsNone(service.verify_service_staff_login('service_a', 'Manager1!'))

    def test_missing_account_or_profile_ownership_rejected(self):
        for table in ('resident_accounts', 'security_staff_accounts', 'society_service_staff'):
            self.sql('DELETE FROM sentinel_society_records WHERE table_name=? AND record_key=?', (table, '1'))
        self.assertIsNone(resident.verify_resident_login('123', 'Manager1!'))
        self.assertIsNone(security.verify_security_staff_login('security_a', 'Manager1!'))
        self.assertIsNone(service.verify_service_staff_login('service_a', 'Manager1!'))

    def test_original_inactive_profile_checks_preserved(self):
        for table in ('residents', 'security_staff', 'society_service_staff'):
            self.sql(f"UPDATE {table} SET status='INACTIVE' WHERE id=1")
        self.assertIsNone(resident.verify_resident_login('123', 'Manager1!'))
        self.assertIsNone(security.verify_security_staff_login('123', 'Manager1!'))
        self.assertIsNone(service.verify_service_staff_login('service_a', 'Manager1!'))

    def test_wrong_password_never_authenticates(self):
        self.assertIsNone(resident.verify_resident_login('123', 'wrong'))
        self.assertIsNone(security.verify_security_staff_login('123', 'wrong'))
        self.assertIsNone(service.verify_service_staff_login('service_a', 'wrong'))

    def test_original_service_lockout_preserved(self):
        for _ in range(5): service.verify_service_staff_login('service_a', 'wrong')
        self.assertIsNone(service.verify_service_staff_login('service_a', 'Manager1!'))
        self.assertEqual(self.sql('SELECT account_status FROM service_staff_accounts WHERE id=1')[0][0], 'INACTIVE')

    def test_resident_legacy_password_upgraded(self):
        resident.verify_resident_login('123','Manager1!')
        self.assertTrue(self.sql('SELECT password_hash FROM resident_accounts WHERE id=1')[0][0].startswith('pbkdf2_sha256$'))
        self.assertEqual(len(self.sql('SELECT password_hash FROM resident_accounts WHERE id=2')[0][0]), 64)

    def test_creating_accounts_for_foreign_profiles_rejected(self):
        for table in ('resident_accounts','security_staff_accounts','service_staff_accounts'):
            self.sql(f'DELETE FROM {table} WHERE id=2')
            self.sql('DELETE FROM sentinel_society_records WHERE table_name=? AND record_key=?', (table,'2'))
        for function, args in ((resident.create_resident_account, (2,'Manager1!')),
                               (security.create_security_staff_account, (2,'Manager1!','new_security')),
                               (service.create_service_staff_account, (2,'new_service','Manager1!'))):
            with self.assertRaises(ValueError): function(*args)

    def test_new_account_and_owner_saved_together(self):
        self.sql("INSERT INTO residents VALUES(3,'New','102','456','','A','ACTIVE')")
        self.sql('INSERT INTO sentinel_society_records VALUES(?,?,?)', ('residents','3',self.a))
        self.assertTrue(resident.create_resident_account(3, 'Manager1!'))
        account_id = self.sql('SELECT id FROM resident_accounts WHERE resident_id=3')[0][0]
        self.assertEqual(registry.get_record_society('resident_accounts', account_id, self.path), self.a)

    def test_mapping_failure_rolls_back_account_creation(self):
        self.sql("INSERT INTO residents VALUES(3,'New','102','456','','A','ACTIVE')")
        self.sql('INSERT INTO sentinel_society_records VALUES(?,?,?)', ('residents','3',self.a))
        self.sql("""CREATE TRIGGER reject_owner BEFORE INSERT ON sentinel_society_records
                    BEGIN SELECT RAISE(ABORT,'ownership failure'); END""")
        self.assertFalse(resident.create_resident_account(3,'Manager1!'))
        self.assertEqual(self.sql('SELECT * FROM resident_accounts WHERE resident_id=3'), [])

    def test_unowned_profile_not_claimed_with_multiple_societies(self):
        self.sql("INSERT INTO residents VALUES(3,'Unowned','102','456','','A','ACTIVE')")
        with self.assertRaises(ValueError): resident.create_resident_account(3,'Manager1!')
        self.assertIsNone(registry.get_record_society('residents',3,self.path))

    def test_new_staff_accounts_map_same_society(self):
        self.sql("INSERT INTO security_staff VALUES(3,'New guard','789','Day','','ACTIVE')")
        self.sql("INSERT INTO society_service_staff VALUES(3,'New worker','Plumber','789','','Plumbing','','ACTIVE')")
        for table in ('security_staff','society_service_staff'):
            self.sql('INSERT INTO sentinel_society_records VALUES(?,?,?)', (table,'3',self.a))
        guard = security.create_security_staff_account(3,'Manager1!','new_guard')
        worker = service.create_service_staff_account(3,'new_worker','Manager1!')
        self.assertEqual(registry.get_record_society('security_staff_accounts',guard,self.path),self.a)
        self.assertEqual(registry.get_record_society('service_staff_accounts',worker,self.path),self.a)
        self.assertEqual(security.verify_security_staff_login('new_guard','Manager1!')[0],3)
        self.assertEqual(service.verify_service_staff_login('new_worker','Manager1!')['id'],3)

    def test_legacy_new_profile_account_creation_keeps_existing_workflow(self):
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        self.sql("INSERT INTO residents VALUES(3,'New legacy resident','102','456','','A','ACTIVE')")
        self.assertTrue(resident.create_resident_account(3,'Manager1!'))
        self.assertEqual(registry.get_record_society('residents',3,self.path),self.a)
        self.assertEqual(resident.verify_resident_login('456','Manager1!')[0],3)


if __name__ == '__main__':
    unittest.main()
