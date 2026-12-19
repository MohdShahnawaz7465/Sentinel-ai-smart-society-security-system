"""Real SQLite request/Guest Pass ownership checks; no live UI, QR, or camera."""
import ast
import importlib.util
import sqlite3
import sys
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch, Mock
from database import society_db as registry
from database import society_session as session
scope = importlib.import_module('database.visit_request_scope')

ROOT=Path(__file__).resolve().parents[1]
stub=types.ModuleType('database.create_database')
stub.get_connection=lambda: (_ for _ in ()).throw(AssertionError('Live DB blocked'))
def load_module(filename):
    spec=importlib.util.spec_from_file_location('isolated_'+filename[:-3],ROOT/'database'/filename)
    module=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{'database.create_database':stub}):spec.loader.exec_module(module)
    return module

visitor_stub=types.ModuleType('database.visitor_db')
for name in ('allow_visitor_entry','get_visitor_by_id','total_residents','total_visitors','visitors_inside','visitors_outside','todays_entries','todays_exits'):
    setattr(visitor_stub,name,lambda *args: (_ for _ in ()).throw(AssertionError('Unpatched legacy route')))
with patch.dict(sys.modules,{'database.visitor_db':visitor_stub}):
    helper=load_module('db_helper.py')


class VisitRequestScopeTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'society.db';self.addCleanup(session.clear_current_society)
        replacement=patch.object(helper,'get_connection',self.connect)
        replacement.start();self.addCleanup(replacement.stop)
        with closing(self.connect()) as conn:
            conn.executescript('''
                CREATE TABLE residents(id INTEGER PRIMARY KEY,name TEXT,flat_number TEXT,
                    phone TEXT,email TEXT,block TEXT,status TEXT);
                INSERT INTO residents VALUES(1,'Owner A','101','123','a@mail','A','Active');
                INSERT INTO residents VALUES(3,'Other A','102','456','other@mail','A','Active');
                CREATE TABLE visitors(id INTEGER PRIMARY KEY,name TEXT,phone TEXT,company TEXT,
                    visitor_type TEXT,image_path TEXT,purpose TEXT,visiting_flat TEXT,vehicle_number TEXT,
                    id_proof TEXT,face_folder TEXT,status TEXT,approval_status TEXT,approved_by TEXT,approval_time TEXT);
                INSERT INTO visitors VALUES(1,'Guest A','123','','Guest','','Visit','101','','','','Registered','PENDING',NULL,NULL);
                CREATE TABLE visitor_visit_requests(id INTEGER PRIMARY KEY,visitor_id INTEGER REFERENCES visitors(id),
                    flat_number TEXT,request_time TEXT DEFAULT CURRENT_TIMESTAMP,approval_status TEXT DEFAULT 'PENDING',
                    purpose TEXT,approved_by TEXT,approval_time TEXT,rejection_reason TEXT);
                INSERT INTO visitor_visit_requests(id,visitor_id,flat_number,purpose) VALUES(1,1,'101','Visit');
                CREATE TABLE guest_pass_history(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    visitor_id INTEGER REFERENCES visitors(id),flat_number TEXT,
                    request_id INTEGER REFERENCES visitor_visit_requests(id),qr_path TEXT,created_time TEXT,
                    expiry_time TEXT,pass_status TEXT);
            ''')
        self.a=registry.initialize_societies(self.path,'A',self.path.parent/'backups')['society']['id']
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-B','B','now')")
        self.b=self.sql("SELECT id FROM sentinel_societies WHERE society_code='SOC-B'")[0][0]
        self.sql("INSERT INTO residents VALUES(2,'Owner B','101','789','b@mail','B','Active')")
        self.sql("INSERT INTO visitors VALUES(2,'Guest B','789','','Guest','','Visit','101','','','','Registered','PENDING',NULL,NULL)")
        self.sql("INSERT INTO visitor_visit_requests(id,visitor_id,flat_number,purpose) VALUES(2,2,'101','Visit')")
        for table,key in [('residents',2),('visitors',2),('visitor_visit_requests',2)]:
            self.sql('INSERT INTO sentinel_society_records VALUES(?,?,?)',(table,str(key),self.b))
        session.set_current_society(self.a)

    def connect(self):
        conn=sqlite3.connect(self.path,timeout=30);conn.execute('PRAGMA foreign_keys=ON');return conn
    def sql(self,q,args=()):
        with closing(self.connect()) as conn,conn:return conn.execute(q,args).fetchall()
    def approve(self,request=1,visitor=1,resident=1):
        with scope.resident_request_reviewer(resident):return helper.approve_visitor(visitor,'Owner',request)
    def reject(self,request=1,visitor=1,resident=1,reason='No'):
        with scope.resident_request_reviewer(resident):return helper.reject_visitor(visitor,'Owner',reason,request)
    def read_owned(self,request=1,visitor=1,resident=1,pending=True):
        with closing(self.connect()) as conn:
            session.begin_account_scope(conn)
            return scope.request_belongs_on(conn,request,visitor,resident,pending)
    def save_pass(self,request=1,visitor=1,resident=1,flat='101',qr='qr.png'):
        with scope.resident_request_reviewer(resident),closing(self.connect()) as conn,conn:
            return scope.save_guest_pass_on(conn,visitor,flat,request,qr)
    def restore(self,request=1,visitor=1,resident=1):
        with scope.resident_request_reviewer(resident),closing(self.connect()) as conn,conn:
            return scope.restore_request_on(conn,request,visitor)

    def test_same_flat_request_only_visible_to_own_society(self):
        self.assertIsNotNone(self.read_owned())
        self.assertIsNone(self.read_owned(2,2,1))
        self.assertIsNone(self.read_owned(1,1,2))
        session.set_current_society(self.b)
        self.assertIsNotNone(self.read_owned(2,2,2));self.assertIsNone(self.read_owned())
    def test_pending_list_preserves_fourteen_column_format(self):
        with closing(self.connect()) as conn:
            session.begin_account_scope(conn);rows=scope.pending_requests_on(conn,1)
        self.assertEqual(len(rows),1);self.assertEqual(len(rows[0]),14);self.assertEqual(rows[0][0],1)
    def test_pending_badge_scoped(self):
        self.assertEqual(scope.pending_visit_request_count(self.path),1)
        self.approve();self.assertEqual(scope.pending_visit_request_count(self.path),0)
        session.set_current_society(self.b);self.assertEqual(scope.pending_visit_request_count(self.path),1)
    def test_wrong_flat_owner_cannot_review(self):
        with self.assertRaises(ValueError):self.approve(resident=3)
        self.assertEqual(self.sql('SELECT approval_status FROM visitor_visit_requests WHERE id=1'),[('PENDING',)])
    def test_foreign_society_cannot_review_same_flat(self):
        with self.assertRaises(ValueError):self.approve(2,2,1)
        with self.assertRaises(ValueError):self.reject(2,2,1)
        self.assertEqual(self.sql('SELECT approval_status FROM visitors WHERE id=2'),[('PENDING',)])
    def test_missing_resident_review_context_denied(self):
        with self.assertRaises(PermissionError):helper.approve_visitor(1,'Owner',1)
    def test_missing_society_denied(self):
        session.clear_current_society();self.assertEqual(scope.pending_visit_request_count(self.path),0)
        with self.assertRaises(PermissionError):self.approve()
    def test_inactive_society_denied(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        with self.assertRaises(PermissionError):self.approve()
    def test_inactive_or_unowned_resident_denied(self):
        self.sql("UPDATE residents SET status='Inactive' WHERE id=1")
        with self.assertRaises(ValueError):self.approve()
        self.sql("UPDATE residents SET status='Active' WHERE id=1")
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='residents' AND record_key='1'")
        with self.assertRaises(ValueError):self.approve()
    def test_flat_change_rechecked_at_review(self):
        self.assertIsNotNone(self.read_owned());self.sql("UPDATE residents SET flat_number='103' WHERE id=1")
        with self.assertRaises(ValueError):self.approve()
    def test_foreign_visitor_with_owned_request_denied(self):
        self.sql("UPDATE sentinel_society_records SET society_id=? WHERE table_name='visitors' AND record_key='1'",(self.b,))
        with self.assertRaises(ValueError):self.approve()
    def test_unowned_request_not_claimed_with_multiple_societies(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visitor_visit_requests' AND record_key='1'")
        with self.assertRaises(ValueError):self.approve()
    def test_mismatched_visitor_cannot_review(self):
        with self.assertRaises(ValueError):self.approve(1,2,1)
    def test_approval_updates_both_records_once(self):
        self.assertTrue(self.approve())
        for table in ('visitors','visitor_visit_requests'):
            self.assertEqual(self.sql(f'SELECT approval_status,approved_by FROM {table} WHERE id=1'),[('APPROVED','Owner')])
        with self.assertRaises(ValueError):self.reject()
    def test_rejection_reason_preserved(self):
        self.assertTrue(self.reject(reason='Busy'))
        self.assertEqual(self.sql('SELECT approval_status,rejection_reason FROM visitor_visit_requests WHERE id=1'),[('REJECTED','Busy')])
    def test_unregistered_approval_still_rejected(self):
        self.sql("UPDATE visitors SET status='Pending' WHERE id=1")
        with self.assertRaises(ValueError):self.approve()
    def test_latest_request_resolves_only_owner_flat(self):
        self.sql("INSERT INTO visitor_visit_requests(id,visitor_id,flat_number) VALUES(3,1,'102')")
        self.sql("INSERT INTO sentinel_society_records VALUES('visitor_visit_requests','3',?)",(self.a,))
        with scope.resident_request_reviewer(1):self.assertTrue(helper.approve_visitor(1,'Owner'))
        self.assertEqual(self.sql('SELECT approval_status FROM visitor_visit_requests WHERE id=3'),[('PENDING',)])
    def test_approval_failure_rolls_back_request(self):
        self.sql("CREATE TRIGGER fail_review BEFORE UPDATE ON visitors BEGIN SELECT RAISE(ABORT,'failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.approve()
        self.assertEqual(self.sql('SELECT approval_status FROM visitor_visit_requests WHERE id=1'),[('PENDING',)])
    def test_parallel_reviews_succeed_once(self):
        def worker(_):
            session.set_current_society(self.a)
            try:
                try:return self.approve()
                except ValueError:return False
            finally:session.clear_current_society()
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(worker,range(4)))
        self.assertEqual(results.count(True),1)
    def test_guest_pass_requires_approved_registered_guest(self):
        with self.assertRaises(ValueError):self.save_pass()
        self.approve();self.sql("UPDATE visitors SET visitor_type='Delivery' WHERE id=1")
        with self.assertRaises(ValueError):self.save_pass()
    def test_guest_pass_matches_request_visitor_flat_and_owner(self):
        self.approve()
        for kwargs in [{'flat':'102'},{'request':2},{'visitor':2},{'resident':3}]:
            with self.assertRaises((ValueError,PermissionError)):self.save_pass(**kwargs)
    def test_guest_pass_saved_with_ownership_and_24_hour_expiry(self):
        self.approve();key=self.save_pass()
        self.assertEqual(registry.get_record_society('guest_pass_history',key,self.path),self.a)
        row=self.sql('SELECT request_id,pass_status,(julianday(expiry_time)-julianday(created_time)) FROM guest_pass_history WHERE id=?',(key,))[0]
        self.assertEqual(row,(1,'ACTIVE',1.0))
        self.assertEqual(self.save_pass(),key)
    def test_guest_pass_map_failure_rolls_back(self):
        self.approve();self.sql("CREATE TRIGGER fail_pass BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='guest_pass_history' BEGIN SELECT RAISE(ABORT,'failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.save_pass()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM guest_pass_history'),[(0,)])
    def test_parallel_guest_pass_creation_only_once(self):
        self.approve()
        def worker(_):
            session.set_current_society(self.a)
            try:return self.save_pass()
            finally:session.clear_current_society()
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(worker,range(4)))
        self.assertEqual(len(set(results)),1);self.assertEqual(self.sql('SELECT COUNT(*) FROM guest_pass_history'),[(1,)])
    def test_expired_guest_pass_replaced(self):
        self.approve();key=self.save_pass();self.sql("UPDATE guest_pass_history SET expiry_time=datetime('now','localtime','-1 day') WHERE id=?",(key,))
        new=self.save_pass();self.assertNotEqual(key,new)
        self.assertEqual(self.sql('SELECT pass_status FROM guest_pass_history WHERE id=?',(key,)),[('EXPIRED',)])
    def test_foreign_pass_not_read_or_expired(self):
        session.set_current_society(self.b);self.approve(2,2,2);key=self.save_pass(2,2,2)
        session.set_current_society(self.a)
        self.assertIsNone(helper._active_guest_pass(2));self.assertEqual(helper._expire_guest_pass(key),0)
        self.assertEqual(self.sql('SELECT pass_status FROM guest_pass_history WHERE id=?',(key,)),[('ACTIVE',)])
    def test_pass_with_foreign_request_link_hidden(self):
        self.approve();key=self.save_pass();self.sql('UPDATE guest_pass_history SET request_id=2 WHERE id=?',(key,))
        self.assertIsNone(helper._active_guest_pass(1))
    def prepare_legacy_gate(self):
        self.sql('DELETE FROM visitor_visit_requests WHERE id=2')
        self.sql('DELETE FROM visitors WHERE id=2')
        self.sql('DELETE FROM residents WHERE id=2')
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        self.sql('CREATE TABLE blacklist(id INTEGER PRIMARY KEY,visitor_id INTEGER,reason TEXT,status TEXT)')
        self.sql('CREATE TABLE visit_logs(id INTEGER PRIMARY KEY,visitor_id INTEGER,flat_number TEXT,entry_time TEXT,exit_time TEXT,status TEXT,entry_gate TEXT)')

    def test_qr_gate_wrapper_accepts_scoped_active_pass(self):
        self.prepare_legacy_gate()
        self.approve();key=self.save_pass()
        visitor=self.sql('SELECT * FROM visitors WHERE id=1')[0]
        with patch.object(helper,'_get_visitor_by_id',return_value=visitor), patch.object(helper,'_allow_visitor_entry') as entry:
            self.assertEqual(helper.allow_visitor_entry(visitor),('ALLOWED',1))
            entry.assert_not_called()
        self.assertEqual(self.sql('SELECT pass_status FROM guest_pass_history WHERE id=?',(key,)),[('USED',)])
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visit_logs'),[(1,)])
        self.assertEqual(registry.get_record_society('visit_logs',1,self.path),self.a)

    def test_qr_gate_wrapper_blocks_used_pass(self):
        self.prepare_legacy_gate()
        self.approve();key=self.save_pass()
        self.sql("UPDATE guest_pass_history SET pass_status='USED' WHERE id=?",(key,))
        visitor=self.sql('SELECT * FROM visitors WHERE id=1')[0]
        with patch.object(helper,'_get_visitor_by_id',return_value=visitor), patch.object(helper,'_allow_visitor_entry') as entry:
            self.assertEqual(helper.allow_visitor_entry(visitor),('GUEST_PASS_USED',key))
            entry.assert_not_called()

    def test_qr_gate_wrapper_expires_and_blocks_stale_pass(self):
        self.prepare_legacy_gate()
        self.approve();key=self.save_pass()
        self.sql("UPDATE guest_pass_history SET expiry_time=datetime('now','localtime','-1 day') WHERE id=?",(key,))
        visitor=self.sql('SELECT * FROM visitors WHERE id=1')[0]
        with patch.object(helper,'_get_visitor_by_id',return_value=visitor), patch.object(helper,'_allow_visitor_entry') as entry:
            self.assertEqual(helper.allow_visitor_entry(visitor),('GUEST_PASS_EXPIRED',key))
            entry.assert_not_called()
        self.assertEqual(self.sql('SELECT pass_status FROM guest_pass_history WHERE id=?',(key,)),[('EXPIRED',)])

    def test_qr_failure_restores_pending(self):
        self.approve();self.assertTrue(self.restore())
        for table in ('visitors','visitor_visit_requests'):
            self.assertEqual(self.sql(f'SELECT approval_status FROM {table} WHERE id=1'),[('PENDING',)])
    def test_qr_failure_does_not_reset_used_request(self):
        self.approve();self.sql("UPDATE visitor_visit_requests SET approval_status='USED' WHERE id=1")
        self.assertFalse(self.restore());self.assertEqual(self.sql('SELECT approval_status FROM visitors WHERE id=1'),[('APPROVED',)])
    def test_qr_failure_does_not_reset_created_active_pass(self):
        self.approve();self.save_pass();self.assertFalse(self.restore())
    def test_foreign_or_other_flat_qr_restore_denied(self):
        self.approve()
        with self.assertRaises(PermissionError):self.restore(resident=3)
        with self.assertRaises(PermissionError):self.restore(2,2,1)
    def test_newer_approval_not_clobbered_by_old_qr_failure(self):
        self.approve();self.sql("INSERT INTO visitor_visit_requests(id,visitor_id,flat_number,approval_status) VALUES(3,1,'101','APPROVED')")
        self.sql("INSERT INTO sentinel_society_records VALUES('visitor_visit_requests','3',?)",(self.a,))
        self.assertTrue(self.restore());self.assertEqual(self.sql('SELECT approval_status FROM visitors WHERE id=1'),[('APPROVED',)])
    def test_review_context_cleared_even_after_exception(self):
        with self.assertRaises(ValueError):self.approve(resident=3)
        with self.assertRaises(PermissionError):helper.approve_visitor(1,'Owner',1)
    def test_legacy_optional_rejection_column_supported(self):
        self.sql('ALTER TABLE visitor_visit_requests DROP COLUMN rejection_reason')
        self.assertTrue(self.reject())
    def ui_callback_globals(self, callback):
        tree=ast.parse((ROOT/'pages/resident_visit_requests.py').read_text(encoding='utf-8-sig'))
        globals_dict={
            'get_connection':self.connect,'begin_account_scope':session.begin_account_scope,
            'verified_resident_on':scope.verified_resident_on,'request_belongs_on':scope.request_belongs_on,
            'active_guest_pass_on':scope.active_guest_pass_on,'save_guest_pass_on':scope.save_guest_pass_on,
            'restore_request_on':scope.restore_request_on,'resident_request_reviewer':scope.resident_request_reviewer,
            'approve_visitor':helper.approve_visitor,'reject_visitor':helper.reject_visitor,
            'resident_id':1,'verified_name':'Owner A','main_frame':Mock(),
            'messagebox':Mock(),'simpledialog':Mock(),'load_requests':Mock(),
            'log_guest_activity':Mock(),'create_resident_notification':Mock(),
            'generate_gate_pass':Mock(return_value='qr.png'),'show_gate_pass':Mock(),
        }
        globals_dict['messagebox'].askyesno.return_value=True
        globals_dict['simpledialog'].askstring.return_value='Busy'
        helper_names=('get_verified_resident','request_belongs_to_resident','get_active_guest_pass',
            'save_guest_pass','restore_request_to_pending','_guest_pass_for_request')
        nodes=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name in helper_names]
        nodes.append(next(node for node in ast.walk(tree) if isinstance(node,ast.FunctionDef) and node.name==callback))
        module=ast.Module(body=nodes,type_ignores=[])
        exec(compile(ast.fix_missing_locations(module),'isolated_resident_request_callbacks','exec'),globals_dict)
        return globals_dict

    def test_actual_ui_approval_callback_preserves_qr_logs_and_notification(self):
        context=self.ui_callback_globals('approve_request')
        context['approve_request'](1,1,'stale-flat','stale-name','Delivery')
        self.assertEqual(self.sql('SELECT approval_status FROM visitor_visit_requests WHERE id=1'),[('APPROVED',)])
        self.assertEqual(self.sql('SELECT flat_number,request_id,pass_status FROM guest_pass_history'),[('101',1,'ACTIVE')])
        context['generate_gate_pass'].assert_called_once_with('Guest A',1)
        context['show_gate_pass'].assert_called_once()
        context['log_guest_activity'].assert_called_once()
        context['create_resident_notification'].assert_called_once()
        context['messagebox'].showerror.assert_not_called()

    def test_actual_ui_qr_failure_compensates_under_owner_context(self):
        context=self.ui_callback_globals('approve_request')
        context['generate_gate_pass'].side_effect=RuntimeError('QR failed')
        context['approve_request'](1,1,'101','Guest A','Guest')
        self.assertEqual(self.sql('SELECT approval_status FROM visitor_visit_requests WHERE id=1'),[('PENDING',)])
        self.assertEqual(self.sql('SELECT approval_status FROM visitors WHERE id=1'),[('PENDING',)])
        context['messagebox'].showerror.assert_called_once()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM guest_pass_history'),[(0,)])

    def test_actual_ui_rejection_callback_preserves_reason_and_notification(self):
        context=self.ui_callback_globals('reject_request')
        context['reject_request'](1,1,'Guest A')
        self.assertEqual(self.sql('SELECT approval_status,rejection_reason FROM visitor_visit_requests WHERE id=1'),[('REJECTED','Busy')])
        context['log_guest_activity'].assert_called_once()
        context['create_resident_notification'].assert_called_once()
        context['messagebox'].showerror.assert_not_called()

    def test_single_legacy_unmapped_request_can_be_reviewed(self):
        self.sql('DELETE FROM visitor_visit_requests WHERE id=2');self.sql('DELETE FROM visitors WHERE id=2');self.sql('DELETE FROM residents WHERE id=2')
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,));self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visitor_visit_requests'")
        self.assertTrue(self.approve())
        self.assertEqual(registry.get_record_society('visitor_visit_requests',1,self.path),self.a)

if __name__=='__main__':unittest.main()
