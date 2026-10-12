"""Staff ownership regression tests. Only disposable SQLite databases are used."""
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

ROOT = Path(__file__).resolve().parents[1]


def load(name):
    stub = types.ModuleType('database.create_database')
    stub.get_connection = lambda: (_ for _ in ()).throw(AssertionError('Live database blocked'))
    spec = importlib.util.spec_from_file_location('isolated_' + name, ROOT / 'database' / (name + '.py'))
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {'database.create_database': stub}):
        spec.loader.exec_module(module)
    return module


security = load('security_staff_db')
service = load('service_staff_db')
attendance = load('society_staff_entry_db')
activity = load('security_staff_activity_db')


class StaffProfileAttendanceScopeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(session.clear_current_society)
        self.path = Path(temp.name) / 'society.db'
        with closing(self.connect()) as conn:
            conn.executescript('''
                CREATE TABLE security_staff(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT,
                    phone TEXT,shift TEXT,photo TEXT,status TEXT,created_time TEXT,face_status TEXT DEFAULT 'REGISTERED');
                CREATE TABLE society_service_staff(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT,
                    phone TEXT,email TEXT,staff_type TEXT,skills TEXT,photo TEXT,status TEXT,
                    created_time TEXT,updated_time TEXT,face_status TEXT DEFAULT 'REGISTERED');
                CREATE TABLE service_staff_accounts(id INTEGER PRIMARY KEY,staff_id INTEGER,
                    account_status TEXT,updated_time TEXT,
                    FOREIGN KEY(staff_id) REFERENCES society_service_staff(id) ON DELETE CASCADE);
                CREATE TABLE service_staff_visit_sessions(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    staff_group TEXT,staff_id INTEGER,staff_name TEXT,entry_time TEXT,exit_time TEXT,
                    entry_gate TEXT,exit_gate TEXT,entry_confidence REAL,exit_confidence REAL,
                    entry_snapshot_path TEXT,exit_snapshot_path TEXT,status TEXT,notes TEXT,
                    created_time TEXT DEFAULT (datetime('now','localtime')));
                CREATE UNIQUE INDEX one_inside ON service_staff_visit_sessions(staff_group,staff_id)
                    WHERE status='INSIDE' AND exit_time IS NULL;
                CREATE TABLE service_work_orders(id INTEGER PRIMARY KEY,society_visit_id INTEGER,
                    staff_group TEXT,staff_id INTEGER,flat_number TEXT,work_type TEXT,status TEXT,
                    flat_entry_time TEXT,flat_exit_time TEXT);
            ''')
        self.a = registry.initialize_societies(self.path, 'A', self.path.parent / 'backups')['society']['id']
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-B','B','now')")
        self.b = self.sql("SELECT id FROM sentinel_societies WHERE society_code='SOC-B'")[0][0]
        for module in (security,service,attendance,activity):
            patcher = patch.object(module, 'get_connection', self.connect)
            patcher.start()
            self.addCleanup(patcher.stop)
        session.set_current_society(self.a)
        self.sa = security.add_security_staff('Security A', '123', 'DAY')
        self.wa = service.add_service_staff('Worker A', '123', 'same@example.com', 'PLUMBER', 'Plumbing')
        self.va = attendance.record_staff_entry('SERVICE_STAFF', self.wa)['visit']['id']
        self.la = activity.log_staff_login(self.sa)
        session.set_current_society(self.b)
        self.sb = security.add_security_staff('Security B', '123', 'DAY')
        self.wb = service.add_service_staff('Worker B', '123', 'same@example.com', 'PLUMBER', 'Plumbing')
        self.vb = attendance.record_staff_entry('SERVICE_STAFF', self.wb)['visit']['id']
        self.lb = activity.log_staff_login(self.sb)
        session.set_current_society(self.a)

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.execute('PRAGMA foreign_keys=ON')
        return conn

    def sql(self, query, args=()):
        with closing(self.connect()) as conn, conn:
            return conn.execute(query, args).fetchall()

    def map(self, table, key, society=None):
        self.sql('INSERT OR REPLACE INTO sentinel_society_records VALUES(?,?,?)', (table,str(key),society or self.a))

    def reject_mapping(self, table):
        self.sql("CREATE TRIGGER reject_mapping BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='"+table+"' BEGIN SELECT RAISE(ABORT,'mapping failure'); END")

    def test_profile_lists_and_stable_formats(self):
        self.assertEqual([r[0] for r in security.get_all_security_staff()], [self.sa])
        self.assertEqual(len(security.get_security_staff_by_id(self.sa)), 7)
        self.assertEqual([r[0] for r in service.get_all_service_staff()], [self.wa])
        self.assertEqual(len(service.get_service_staff_by_id(self.wa)), 10)
        self.assertEqual(security.security_staff_counts(), {'ALL':1,'ACTIVE':1,'INACTIVE':0})
        self.assertEqual(service.service_staff_counts()['BY_TYPE'], {'PLUMBER':1})

    def test_foreign_profile_reads_updates_and_deletes_denied(self):
        self.assertIsNone(security.get_security_staff_by_id(self.sb))
        self.assertIsNone(service.get_service_staff_by_id(self.wb))
        self.assertFalse(security.update_security_staff(self.sb,'Changed','new'))
        self.assertFalse(service.update_service_staff(self.wb,'Changed','new'))
        self.assertFalse(security.update_security_staff_photo(self.sb,'bad.jpg'))
        self.assertFalse(security.deactivate_security_staff(self.sb))
        self.assertFalse(service.deactivate_service_staff(self.wb))
        self.assertFalse(security.delete_security_staff(self.sb))
        self.assertFalse(service.delete_service_staff(self.wb))
        self.assertEqual(self.sql('SELECT name,status FROM security_staff WHERE id=?',(self.sb,)), [('Security B','ACTIVE')])

    def test_all_profile_search_branches_scoped(self):
        for table, fields, search, key in (
            ('security_staff',('name','phone','shift'),security.search_security_staff,self.sb),
            ('society_service_staff',('name','phone','email','staff_type','skills'),service.search_service_staff,self.wb)):
            for field in fields:
                old = self.sql(f'SELECT {field} FROM {table} WHERE id=?',(key,))[0][0]
                self.sql(f'UPDATE {table} SET {field}=? WHERE id=?',('FOREIGN_MARKER',key))
                self.assertEqual(search('FOREIGN_MARKER'), [])
                self.sql(f'UPDATE {table} SET {field}=? WHERE id=?',(old,key))

    def test_duplicates_are_local_and_self_exclusion_preserved(self):
        self.assertTrue(security.security_staff_phone_exists('123'))
        self.assertFalse(security.security_staff_phone_exists('123',self.sa))
        self.assertTrue(service.service_staff_email_exists(' SAME@example.com '))
        self.assertFalse(service.service_staff_email_exists('same@example.com',self.wa))
        with self.assertRaises(ValueError): security.add_security_staff('Duplicate','123')
        with self.assertRaises(ValueError): service.add_service_staff('Duplicate','new','same@example.com')
        self.assertTrue(security.update_security_staff(self.sa,'Updated','123'))

    def test_missing_context_fails_closed(self):
        session.clear_current_society()
        self.assertEqual(security.get_all_security_staff(), [])
        self.assertEqual(service.get_all_service_staff(), [])
        self.assertEqual(attendance.get_all_society_staff_visits(), [])
        self.assertEqual(activity.get_all_security_staff_activities(), [])
        self.assertEqual(activity.total_security_staff_activities(), 0)
        self.assertFalse(security.update_security_staff_photo(self.sa,'bad'))
        self.assertFalse(activity.delete_security_staff_activity(self.la))
        self.assertEqual(attendance.record_staff_entry('Security',self.sa)['action'],'ENTRY_DENIED')
        with self.assertRaises(ValueError): service.add_service_staff('Denied')
        with self.assertRaises(ValueError): activity.log_staff_login(self.sa)

    def test_inactive_society_fails_closed(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        self.assertEqual(security.get_all_security_staff(), [])
        self.assertEqual(service.service_staff_counts()['ALL'],0)
        self.assertEqual(attendance.society_staff_visit_counts()['ALL_VISITS'],0)
        self.assertEqual(activity.get_all_security_staff_activities(), [])
        self.assertFalse(service.deactivate_service_staff(self.wa))

    def test_unmapped_profiles_hidden_with_multiple_societies(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name IN ('security_staff','society_service_staff') AND society_id=?",(self.a,))
        self.assertEqual(security.get_all_security_staff(), [])
        self.assertEqual(service.get_all_service_staff(), [])
        self.assertEqual(attendance.get_all_society_staff_visits(), [])
        self.assertEqual(activity.get_all_security_staff_activities(), [])

    def test_profile_mapping_failure_rolls_back_insert(self):
        for table, add in [('security_staff',lambda:security.add_security_staff('New','999')),('society_service_staff',lambda:service.add_service_staff('New','999'))]:
            self.reject_mapping(table)
            with self.assertRaises(sqlite3.IntegrityError): add()
            self.assertEqual(self.sql(f'SELECT COUNT(*) FROM {table} WHERE name=\'New\''),[(0,)])
            self.sql('DROP TRIGGER reject_mapping')

    def test_parallel_profile_duplicate_check_is_atomic(self):
        def add(_):
            session.set_current_society(self.a)
            try: return security.add_security_staff('Parallel','parallel')
            except ValueError: return None
            finally: session.clear_current_society()
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(add,range(4)))
        self.assertEqual(sum(key is not None for key in ids),1)

    def test_service_deactivation_preserves_account_workflow(self):
        self.sql("INSERT INTO service_staff_accounts VALUES(1,?,'ACTIVE','now')",(self.wa,))
        self.map('service_staff_accounts',1)
        self.assertTrue(service.deactivate_service_staff(self.wa))
        self.assertEqual(self.sql('SELECT account_status FROM service_staff_accounts'),[('INACTIVE',)])
        self.assertTrue(service.activate_service_staff(self.wa))
        self.assertEqual(self.sql('SELECT account_status FROM service_staff_accounts'),[('INACTIVE',)])

    def test_foreign_linked_account_blocks_deactivation_and_delete(self):
        self.sql("INSERT INTO service_staff_accounts VALUES(1,?,'ACTIVE','now')",(self.wa,))
        self.map('service_staff_accounts',1,self.b)
        with self.assertRaises(PermissionError): service.deactivate_service_staff(self.wa)
        with self.assertRaises(PermissionError): service.delete_service_staff(self.wa)
        self.assertEqual(service.get_service_staff_by_id(self.wa)[7],'ACTIVE')

    def test_owned_profile_delete_cascade_and_mapping_cleanup(self):
        self.sql("INSERT INTO service_staff_accounts VALUES(1,?,'ACTIVE','now')",(self.wa,))
        self.map('service_staff_accounts',1)
        self.assertTrue(service.delete_service_staff(self.wa))
        self.assertEqual(self.sql('SELECT * FROM service_staff_accounts'),[])
        self.assertEqual(self.sql("SELECT * FROM sentinel_society_records WHERE table_name='service_staff_accounts'"),[])
        self.assertIsNotNone(attendance.get_staff_visit_by_id(self.va))

    def test_attendance_read_formats_counts_and_search(self):
        self.assertEqual(len(attendance.get_staff_visit_by_id(self.va)),15)
        self.assertIsNone(attendance.get_staff_visit_by_id(self.vb))
        self.assertEqual([r['id'] for r in attendance.get_staff_visit_history('SERVICE',self.wa)],[self.va])
        self.assertEqual(attendance.get_staff_visit_history('SERVICE',self.wb),[])
        self.assertEqual([r['id'] for r in attendance.get_staff_currently_inside()],[self.va])
        self.assertEqual([r['id'] for r in attendance.get_todays_society_staff_visits()],[self.va])
        self.assertEqual(attendance.society_staff_visit_counts()['ALL_VISITS'],1)
        self.assertEqual(attendance.get_all_society_staff_visits(keyword='Worker B'),[])

    def test_foreign_staff_entry_exit_and_eligibility_denied(self):
        self.assertFalse(attendance.get_staff_profile_for_entry('SERVICE',self.wb)['eligible'])
        self.assertEqual(attendance.record_staff_entry('SERVICE',self.wb)['action'],'ENTRY_DENIED')
        with self.assertRaises(PermissionError): attendance.record_staff_exit('SERVICE',self.wb)
        self.assertEqual(self.sql('SELECT status FROM service_staff_visit_sessions WHERE id=?',(self.vb,)),[('INSIDE',)])

    def test_live_status_and_face_registration_checks_preserved(self):
        self.sql("UPDATE security_staff SET status='INACTIVE' WHERE id=?",(self.sa,))
        self.assertEqual(attendance.record_staff_entry('Security',self.sa)['reason'],'INACTIVE')
        self.sql("UPDATE security_staff SET status='ACTIVE',face_status='PENDING' WHERE id=?",(self.sa,))
        self.assertEqual(attendance.record_staff_entry('Security',self.sa)['reason'],'FACE_NOT_REGISTERED')

    def test_duplicate_entry_and_exit_once(self):
        self.assertEqual(attendance.record_staff_entry('SERVICE',self.wa)['action'],'ALREADY_INSIDE')
        result = attendance.record_staff_exit('SERVICE',self.wa,notes='Done')
        self.assertEqual(result['action'],'EXIT_RECORDED')
        self.assertEqual(result['visit']['notes'],'Exit: Done')
        self.assertEqual(attendance.record_staff_exit('SERVICE',self.wa)['action'],'NOT_INSIDE')

    def test_parallel_entries_and_exits_once(self):
        def scan(mode):
            session.set_current_society(self.a)
            try: return mode('Security',self.sa)['action']
            finally: session.clear_current_society()
        for mode, action in ((attendance.record_staff_entry,'ENTRY_RECORDED'),(attendance.record_staff_exit,'EXIT_RECORDED')):
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _:scan(mode),range(4)))
            self.assertEqual(results.count(action),1)

    def test_visit_mapping_failure_rolls_back_entry(self):
        self.reject_mapping('service_staff_visit_sessions')
        with self.assertRaises(sqlite3.IntegrityError): attendance.record_staff_entry('Security',self.sa)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM service_staff_visit_sessions WHERE staff_group='SECURITY'"),[(0,)])

    def test_pending_flat_work_blocks_exit(self):
        self.sql("INSERT INTO service_work_orders VALUES(1,?,'SERVICE_STAFF',?,'101','Plumbing','IN_PROGRESS','now',NULL)",(self.va,self.wa))
        self.map('service_work_orders',1)
        result = attendance.record_staff_exit('SERVICE',self.wa)
        self.assertEqual(result['action'],'EXIT_DENIED_ACTIVE_FLAT')
        self.assertEqual(result['work_order']['flat_number'],'101')
        self.sql("UPDATE service_work_orders SET flat_exit_time='now' WHERE id=1")
        self.assertEqual(attendance.record_staff_exit('SERVICE',self.wa)['action'],'EXIT_RECORDED')

    def test_unowned_or_foreign_work_never_bypasses_exit_block(self):
        self.sql("INSERT INTO service_work_orders VALUES(1,?,'SERVICE_STAFF',?,'FOREIGN FLAT','Plumbing','IN_PROGRESS','now',NULL)",(self.va,self.wa))
        for sid in (None,self.b):
            if sid: self.map('service_work_orders',1,sid)
            with self.assertRaises(PermissionError): attendance.record_staff_exit('SERVICE',self.wa)
        self.assertEqual(attendance.get_staff_visit_by_id(self.va)['status'],'INSIDE')

    def test_foreign_active_visit_never_causes_second_entry(self):
        self.map('service_staff_visit_sessions',self.va,self.b)
        self.assertIsNone(attendance.get_active_staff_visit('SERVICE',self.wa))
        with self.assertRaises(PermissionError): attendance.record_staff_entry('SERVICE',self.wa)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM service_staff_visit_sessions WHERE staff_id=? AND staff_group=\'SERVICE_STAFF\'',(self.wa,)),[(1,)])

    def test_activity_aliases_and_categories_preserved(self):
        self.assertIs(activity.add_staff_activity,activity.log_security_staff_activity)
        self.assertIs(activity.log_staff_activity,activity.log_security_staff_activity)
        self.assertEqual(len(activity.get_security_staff_activity_by_id(self.la)),10)
        key = activity.log_face_recognition_start(self.sa)
        self.assertEqual(activity.get_security_staff_activity_by_id(key)[8],'INFO')
        self.assertIn('COMMUNICATION',activity.get_security_staff_activity_categories())
        self.assertEqual(activity.security_staff_activity_counts()['ALL'],2)

    def test_foreign_activity_reads_writes_deletes_denied(self):
        self.assertIsNone(activity.get_security_staff_activity_by_id(self.lb))
        self.assertFalse(activity.delete_security_staff_activity(self.lb))
        self.assertEqual(activity.delete_staff_activity_history(self.sb),0)
        with self.assertRaises(PermissionError): activity.log_staff_login(self.sb,staff_name='Forged')
        self.assertEqual([r[0] for r in activity.get_all_security_staff_activities()],[self.la])

    def test_activity_search_and_distinct_actions_scoped(self):
        self.sql("UPDATE security_staff_activity_logs SET action_type='FOREIGN_CUSTOM',action_details='FOREIGN_MARKER' WHERE id=?",(self.lb,))
        self.assertEqual(activity.search_security_staff_activities('FOREIGN_MARKER'),[])
        self.assertNotIn('FOREIGN_CUSTOM',activity.get_security_staff_action_types())
        self.assertEqual([r[0] for r in activity.get_todays_security_staff_activities()],[self.la])

    def test_activity_mapping_failure_rolls_back(self):
        self.reject_mapping('security_staff_activity_logs')
        with self.assertRaises(sqlite3.IntegrityError): activity.log_staff_login(self.sa)
        self.assertEqual(activity.total_security_staff_activities(),1)

    def test_system_activity_and_historical_deleted_staff(self):
        key = activity.log_security_staff_activity(None,'SYSTEM_CHECK')
        self.assertEqual(activity.get_security_staff_activity_by_id(key)[2],'System')
        self.assertTrue(security.delete_security_staff(self.sa))
        self.assertEqual(activity.get_security_staff_activity_by_id(self.la)[2],'Security A')
        self.assertIsNone(activity.get_security_staff_activity_by_id(self.la)[1])

    def test_retention_deletes_only_own_rows_and_cleans_maps(self):
        self.assertEqual(activity.delete_activities_before('2999-01-01'),1)
        self.assertEqual(self.sql('SELECT id FROM security_staff_activity_logs'),[(self.lb,)])
        self.assertEqual(self.sql("SELECT record_key FROM sentinel_society_records WHERE table_name='security_staff_activity_logs'"),[(str(self.lb),)])

    def test_deletion_mapping_failure_rolls_back(self):
        self.sql("CREATE TRIGGER reject_cleanup BEFORE DELETE ON sentinel_society_records WHEN OLD.table_name='security_staff_activity_logs' BEGIN SELECT RAISE(ABORT,'cleanup failure'); END")
        with self.assertRaises(sqlite3.IntegrityError): activity.delete_security_staff_activity(self.la)
        self.assertIsNotNone(activity.get_security_staff_activity_by_id(self.la))

    def test_single_legacy_bridge_is_bound_on_write(self):
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='security_staff' AND record_key=?",(str(self.sa),))
        self.assertIsNotNone(security.get_security_staff_by_id(self.sa))
        self.assertTrue(security.update_security_staff_photo(self.sa,'photo.jpg'))
        self.assertEqual(registry.get_record_society('security_staff',self.sa,self.path),self.a)

    def test_input_validation_and_compatibility_aliases(self):
        with self.assertRaises(ValueError): security.add_security_staff('')
        with self.assertRaises(ValueError): service.add_service_staff('A',email='bad')
        with self.assertRaises(ValueError): service.get_all_service_staff(staff_type='INVALID')
        with self.assertRaises(ValueError): attendance.record_staff_entry('unknown',1)
        self.assertIs(security.create_security_staff,security.add_security_staff)
        self.assertIs(service.remove_service_staff,service.delete_service_staff)
        self.assertIs(attendance.process_society_staff_face,attendance.toggle_staff_entry_exit)


if __name__ == '__main__':
    unittest.main(verbosity=2)
