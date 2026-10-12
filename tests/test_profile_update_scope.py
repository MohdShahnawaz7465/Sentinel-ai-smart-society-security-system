"""Real temporary SQLite tests; never open the live database or UI."""
import importlib.util
import sqlite3
import sys
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from database import society_db as registry
from database import society_session as session

ROOT=Path(__file__).resolve().parents[1]
stub=types.ModuleType('database.society_admin_account_db')
stub.get_active_admin_session=lambda: (1,)
spec=importlib.util.spec_from_file_location('isolated_profile_scope',ROOT/'database/profile_update_scope.py')
helper=importlib.util.module_from_spec(spec)
with patch.dict(sys.modules,{'database.society_admin_account_db':stub}):
    spec.loader.exec_module(helper)

class ProfileUpdateScopeTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'society.db'
        self.addCleanup(session.clear_current_society)
        with closing(self.connect()) as conn:
            conn.executescript('''
                CREATE TABLE society_admins(id INTEGER PRIMARY KEY,role TEXT,account_status TEXT);
                INSERT INTO society_admins VALUES(1,'SOCIETY_MANAGER','ACTIVE');
                CREATE TABLE residents(id INTEGER PRIMARY KEY,name TEXT,phone TEXT,email TEXT,
                    vehicle_number TEXT,emergency_contact TEXT);
                INSERT INTO residents VALUES(1,'A','old','old','','');
                CREATE TABLE resident_update_requests(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    resident_id INTEGER REFERENCES residents(id),phone TEXT,email TEXT,
                    vehicle_number TEXT,emergency_contact TEXT,reason TEXT,request_status TEXT,
                    reviewed_time TEXT,reviewed_by TEXT,rejection_reason TEXT);
            ''')
        self.a=registry.initialize_societies(self.path,'A',self.path.parent/'backups')['society']['id']
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-B','B','now')")
        self.b=self.sql("SELECT id FROM sentinel_societies WHERE society_code='SOC-B'")[0][0]
        self.sql("INSERT INTO residents VALUES(2,'B','old','old','','')")
        self.sql("INSERT INTO sentinel_society_records VALUES('residents','2',?)",(self.b,))
        session.set_current_society(self.b);self.foreign=self.submit(2)
        session.set_current_society(self.a);self.own=self.submit(1)

    def connect(self):
        conn=sqlite3.connect(self.path,timeout=30);conn.execute('PRAGMA foreign_keys=ON');return conn
    def sql(self,q,args=()):
        with closing(self.connect()) as conn,conn:return conn.execute(q,args).fetchall()
    def submit(self,resident):
        with closing(self.connect()) as conn,conn:
            return helper.submit_profile_request(conn,resident,'new','new@mail','car','contact','change')
    def review(self,request,resident,approved=True,reason=''):
        with closing(self.connect()) as conn,conn:
            return helper.review_profile_request(conn,request,resident,approved,reason)

    def test_pending_count_is_society_owned(self):
        self.assertEqual(helper.pending_profile_update_count(self.path),1)
        session.set_current_society(self.b)
        self.assertEqual(helper.pending_profile_update_count(self.path),1)
    def test_submission_maps_request(self):
        self.assertEqual(registry.get_record_society('resident_update_requests',self.own,self.path),self.a)
    def test_duplicate_pending_request_not_created(self):
        self.assertIsNone(self.submit(1));self.assertEqual(len(self.sql('SELECT id FROM resident_update_requests')),2)
    def test_foreign_submission_rejected(self):
        with self.assertRaises(PermissionError):self.submit(2)
    def test_foreign_review_rejected(self):
        self.assertFalse(self.review(self.foreign,2))
        self.assertEqual(self.sql('SELECT phone FROM residents WHERE id=2'),[('old',)])
    def test_mismatched_resident_rejected(self):self.assertFalse(self.review(self.own,2))
    def test_approval_applies_database_payload_once(self):
        self.sql('UPDATE resident_update_requests SET phone=? WHERE id=?',('latest',self.own))
        self.assertTrue(self.review(self.own,1));self.assertFalse(self.review(self.own,1))
        self.assertEqual(self.sql('SELECT phone,email,vehicle_number,emergency_contact FROM residents WHERE id=1'),[('latest','new@mail','car','contact')])
        self.assertEqual(self.sql('SELECT request_status,reviewed_by FROM resident_update_requests WHERE id=?',(self.own,)),[('APPROVED','ADMIN')])
    def test_rejection_preserves_profile(self):
        self.assertTrue(self.review(self.own,1,False,' Incorrect '))
        self.assertEqual(self.sql('SELECT phone FROM residents WHERE id=1'),[('old',)])
        self.assertEqual(self.sql('SELECT rejection_reason FROM resident_update_requests WHERE id=?',(self.own,)),[('Incorrect',)])
    def test_empty_rejection_changes_nothing(self):
        with self.assertRaises(ValueError):self.review(self.own,1,False)
        self.assertEqual(self.sql('SELECT request_status FROM resident_update_requests WHERE id=?',(self.own,)),[('PENDING',)])
    def test_missing_context_denies_operations(self):
        session.clear_current_society();self.assertEqual(helper.pending_profile_update_count(self.path),0)
        with self.assertRaises(PermissionError):self.submit(1)
        with self.assertRaises(PermissionError):self.review(self.own,1)
    def test_inactive_society_denies_operations(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        self.assertEqual(helper.pending_profile_update_count(self.path),0)
        with self.assertRaises(PermissionError):self.review(self.own,1)
    def test_missing_manager_login_denied(self):
        with patch.object(helper,'get_active_admin_session',return_value=None):
            with self.assertRaises(PermissionError):self.review(self.own,1)
    def test_foreign_manager_denied(self):
        session.set_current_society(self.b)
        with self.assertRaises(PermissionError):self.review(self.foreign,2)
    def test_inactive_manager_denied(self):
        self.sql("UPDATE society_admins SET account_status='INACTIVE' WHERE id=1")
        with self.assertRaises(PermissionError):self.review(self.own,1)
    def test_missing_request_ownership_denied(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='resident_update_requests' AND record_key=?",(str(self.own),))
        self.assertFalse(self.review(self.own,1));self.assertEqual(helper.pending_profile_update_count(self.path),0)
    def test_missing_resident_ownership_denied(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='residents' AND record_key='1'")
        self.assertFalse(self.review(self.own,1))
    def test_failed_review_rolls_back_profile_change(self):
        self.sql("CREATE TRIGGER fail_review BEFORE UPDATE ON resident_update_requests BEGIN SELECT RAISE(ABORT,'failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.review(self.own,1)
        self.assertEqual(self.sql('SELECT phone FROM residents WHERE id=1'),[('old',)])
    def test_concurrent_review_only_succeeds_once(self):
        def worker(_):
            session.set_current_society(self.a)
            try:return self.review(self.own,1)
            finally:session.clear_current_society()
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(worker,range(4)))
        self.assertEqual(results.count(True),1)

if __name__=='__main__':unittest.main()
