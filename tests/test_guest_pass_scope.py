"""Disposable SQLite checks for Guest Pass history and atomic gate admission."""
import ast
import os
from types import SimpleNamespace
import unittest
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch
import test_visit_request_scope as fixture
from database import guest_pass_scope as passes
from database import society_session as session
from database import society_db as registry

ROOT = Path(__file__).resolve().parents[1]


class GuestPassScopeTests(unittest.TestCase):
    def setUp(self):
        fixture.VisitRequestScopeTests.setUp(self)
        self.sql("ALTER TABLE visitors ADD COLUMN email TEXT DEFAULT ''")
    connect = fixture.VisitRequestScopeTests.connect
    sql = fixture.VisitRequestScopeTests.sql
    approve = fixture.VisitRequestScopeTests.approve
    save_pass = fixture.VisitRequestScopeTests.save_pass
    prepare_legacy_gate = fixture.VisitRequestScopeTests.prepare_legacy_gate

    def history(self, resident=1, flat='101', key=None):
        with closing(self.connect()) as conn:
            session.begin_account_scope(conn)
            return passes.resident_passes_on(conn,resident,flat,key)

    def revoke(self, resident, key, flat='101'):
        with closing(self.connect()) as conn, conn:
            return passes.revoke_pass_on(conn,resident,key,flat)

    def preview(self, visitor=1, path=None):
        with closing(self.connect()) as conn:
            session.begin_account_scope(conn)
            return passes.latest_pass_on(conn,visitor,path)

    def admit(self, visitor=1):
        with closing(self.connect()) as conn, conn:
            return passes.admit_guest_on(conn,visitor)

    def gate_ready(self):
        self.prepare_legacy_gate();self.approve()
        return self.save_pass()

    def test_history_preserves_nine_columns_and_own_flat(self):
        self.approve();key=self.save_pass()
        rows=self.history();self.assertEqual(len(rows),1)
        self.assertEqual(len(rows[0]),9);self.assertEqual(rows[0][0],key)
        self.assertEqual(self.history(3,'102'),[])
        self.assertEqual(self.history(1,'102'),[])

    def test_other_society_same_flat_never_reads_or_revokes(self):
        self.approve();key=self.save_pass()
        session.set_current_society(self.b)
        self.assertEqual(self.history(2),[]);self.assertEqual(self.revoke(2,key),0)
        self.assertIsNone(self.preview())
        self.assertEqual(self.sql('SELECT pass_status FROM guest_pass_history'),[('ACTIVE',)])

    def test_same_society_wrong_owner_cannot_revoke(self):
        self.approve();key=self.save_pass()
        self.assertEqual(self.revoke(3,key,'102'),0)
        self.assertEqual(self.revoke(1,key),1);self.assertEqual(self.revoke(1,key),0)

    def test_owner_flat_change_is_rechecked(self):
        self.approve();key=self.save_pass()
        self.sql("UPDATE residents SET flat_number='103' WHERE id=1")
        self.assertEqual(self.history(),[]);self.assertEqual(self.revoke(1,key),0)

    def test_missing_context_and_inactive_society_fail_closed(self):
        self.approve();key=self.save_pass();session.clear_current_society()
        self.assertEqual(self.history(),[]);self.assertEqual(self.revoke(1,key),0)
        self.assertIsNone(self.preview());self.assertEqual(self.admit()[0],'INVALID')
        session.set_current_society(self.a);self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        self.assertEqual(self.history(),[]);self.assertEqual(self.revoke(1,key),0)

    def test_inactive_or_unmapped_resident_has_no_history(self):
        self.approve();self.save_pass();self.sql("UPDATE residents SET status='Inactive' WHERE id=1")
        self.assertEqual(self.history(),[])
        self.sql("UPDATE residents SET status='Active' WHERE id=1")
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='residents' AND record_key='1'")
        self.assertEqual(self.history(),[])

    def test_child_visitor_request_ownership_all_checked(self):
        self.approve();key=self.save_pass()
        for table,record in [('guest_pass_history',key),('visitors',1),('visitor_visit_requests',1)]:
            self.sql('UPDATE sentinel_society_records SET society_id=? WHERE table_name=? AND record_key=?',(self.b,table,str(record)))
            self.assertEqual(self.history(),[]);self.assertIsNone(self.preview())
            self.sql('UPDATE sentinel_society_records SET society_id=? WHERE table_name=? AND record_key=?',(self.a,table,str(record)))

    def test_missing_pass_mapping_hidden_with_multiple_societies(self):
        self.approve();key=self.save_pass()
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='guest_pass_history'")
        self.assertEqual(self.history(),[]);self.assertEqual(self.revoke(1,key),0)

    def test_mismatched_request_flat_and_visitor_hidden(self):
        self.approve();key=self.save_pass()
        self.sql('UPDATE guest_pass_history SET request_id=2 WHERE id=?',(key,))
        self.assertEqual(self.history(),[])
        self.sql("UPDATE guest_pass_history SET request_id=1,flat_number='102' WHERE id=?",(key,))
        self.assertIsNone(self.preview())

    def test_preview_seven_columns_exact_path_no_fallback(self):
        self.approve();self.save_pass(qr='gate_pass/qrcodes/a.png')
        self.assertEqual(len(self.preview()),7)
        self.assertIsNotNone(self.preview(path='gate_pass\\qrcodes\\a.png'))
        self.assertIsNone(self.preview(path='wrong.png'))

    def test_expiry_only_updates_own_expired_active_pass(self):
        self.approve();key=self.save_pass()
        def expire():
            with closing(self.connect()) as conn,conn:return passes.expire_pass_on(conn,key)
        self.assertEqual(expire(),0)
        self.sql("UPDATE guest_pass_history SET expiry_time=datetime('now','localtime','-1 day') WHERE id=?",(key,))
        session.set_current_society(self.b);self.assertEqual(expire(),0)
        session.set_current_society(self.a);self.assertEqual(expire(),1);self.assertEqual(expire(),0)

    def test_revocation_database_failure_rolls_back(self):
        self.approve();key=self.save_pass()
        self.sql("CREATE TRIGGER deny_revoke BEFORE UPDATE ON guest_pass_history BEGIN SELECT RAISE(ABORT,'blocked'); END")
        with self.assertRaises(Exception):self.revoke(1,key)
        self.assertEqual(self.sql('SELECT pass_status FROM guest_pass_history'),[('ACTIVE',)])

    def test_gate_is_disabled_with_multiple_societies(self):
        self.approve();self.save_pass()
        self.assertEqual(self.admit()[0],'GATE_UNAVAILABLE')
        self.assertEqual(self.sql('SELECT pass_status FROM guest_pass_history'),[('ACTIVE',)])

    def test_gate_atomically_consumes_pass_request_and_inserts_owned_log(self):
        key=self.gate_ready();self.assertEqual(self.admit(),('ALLOWED',1))
        self.assertEqual(self.sql('SELECT pass_status FROM guest_pass_history WHERE id=?',(key,)),[('USED',)])
        self.assertEqual(self.sql('SELECT approval_status FROM visitor_visit_requests WHERE id=1'),[('USED',)])
        self.assertEqual(self.sql('SELECT approval_status FROM visitors WHERE id=1'),[('PENDING',)])
        self.assertEqual(registry.get_record_society('visit_logs',1,self.path),self.a)
        self.assertEqual(self.admit()[0],'GUEST_PASS_USED')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visit_logs'),[(1,)])

    def test_parallel_gate_entry_succeeds_once(self):
        self.gate_ready()
        def work(_):
            session.set_current_society(self.a)
            try:return self.admit()[0]
            finally:session.clear_current_society()
        with ThreadPoolExecutor(max_workers=5) as pool:results=list(pool.map(work,range(5)))
        self.assertEqual(results.count('ALLOWED'),1)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visit_logs'),[(1,)])

    def test_mapping_failure_rolls_back_entry_and_pass(self):
        self.gate_ready()
        self.sql("CREATE TRIGGER deny_log_map BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='visit_logs' BEGIN SELECT RAISE(ABORT,'map failed'); END")
        with self.assertRaises(Exception):self.admit()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visit_logs'),[(0,)])
        self.assertEqual(self.sql('SELECT pass_status FROM guest_pass_history'),[('ACTIVE',)])
        self.assertEqual(self.sql('SELECT approval_status FROM visitor_visit_requests WHERE id=1'),[('APPROVED',)])

    def test_consumption_failure_rolls_back_entry(self):
        self.gate_ready()
        self.sql("CREATE TRIGGER deny_use BEFORE UPDATE ON guest_pass_history WHEN NEW.pass_status='USED' BEGIN SELECT RAISE(ABORT,'use failed'); END")
        with self.assertRaises(Exception):self.admit()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visit_logs'),[(0,)])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM sentinel_society_records WHERE table_name='visit_logs'"),[(0,)])

    def test_blacklist_and_registration_rechecked_before_gate(self):
        self.gate_ready();self.sql("INSERT INTO blacklist VALUES(1,1,'Blocked','ACTIVE')")
        self.assertEqual(self.admit(),('BLACKLISTED','Blocked'))
        self.sql("UPDATE blacklist SET status='INACTIVE'");self.sql("UPDATE visitors SET status='Inactive' WHERE id=1")
        self.assertEqual(self.admit()[0],'REGISTRATION_INCOMPLETE')
        self.assertEqual(self.sql('SELECT pass_status FROM guest_pass_history'),[('ACTIVE',)])

    def test_live_request_rejection_and_flat_change_deny_entry(self):
        self.gate_ready();self.sql("UPDATE visitor_visit_requests SET approval_status='REJECTED' WHERE id=1")
        self.assertEqual(self.admit()[0],'NOT_APPROVED')
        self.sql("UPDATE visitor_visit_requests SET approval_status='APPROVED' WHERE id=1")
        self.sql("UPDATE visitors SET visiting_flat='102' WHERE id=1")
        self.assertEqual(self.admit()[0],'NOT_APPROVED')

    def test_inactive_owner_and_inside_visitor_deny_entry(self):
        self.gate_ready();self.sql("UPDATE residents SET status='Inactive' WHERE id=1")
        self.assertEqual(self.admit()[0],'NOT_APPROVED')
        self.sql("UPDATE residents SET status='Active' WHERE id=1")
        self.sql("INSERT INTO visit_logs VALUES(1,1,'101','now',NULL,'Inside','Main Gate')")
        self.assertEqual(self.admit()[0],'ALREADY_INSIDE')
        self.assertEqual(self.sql('SELECT pass_status FROM guest_pass_history'),[('ACTIVE',)])

    def test_used_pass_stays_used_even_after_expiry(self):
        self.gate_ready();self.admit()
        self.sql("UPDATE guest_pass_history SET expiry_time=datetime('now','localtime','-1 day')")
        self.assertEqual(self.admit()[0],'GUEST_PASS_USED')

    def test_legacy_null_request_pass_only_allowed_in_single_society(self):
        key=self.gate_ready();self.sql('UPDATE guest_pass_history SET request_id=NULL WHERE id=?',(key,))
        self.assertIsNotNone(self.preview());self.assertEqual(self.admit()[0],'ALLOWED')

    def test_gate_notification_callback_never_writes_second_log(self):
        self.gate_ready();self.admit()
        tree=ast.parse((ROOT/'pages/visitors.py').read_text(encoding='utf-8-sig'))
        node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='guest_qr_verified')
        context={'get_connection':self.connect,'begin_account_scope':session.begin_account_scope,
            'consumed_pass_on':passes.consumed_pass_on,'_get_active_resident':Mock(return_value=(1,'Owner A','101')),
            'log_guest_activity':Mock(),'create_resident_notification':Mock(),'status_label':Mock(),
            'COLORS':{'danger':'red','success':'green'},'refresh_dashboard':Mock()}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'callback','exec'),context)
        context['guest_qr_verified'](self.sql('SELECT * FROM visitors WHERE id=1')[0])
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visit_logs'),[(1,)])
        context['log_guest_activity'].assert_called_once();context['create_resident_notification'].assert_called_once()

    def test_stale_history_callbacks_do_not_open_share_or_send(self):
        self.approve();key=self.save_pass()
        tree=ast.parse((ROOT/'pages/guest_pass_history.py').read_text(encoding='utf-8-sig'))
        names=('current_pass','view_qr','share_whatsapp','send_email','revoke_pass')
        nodes=[next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name) for name in names]
        context={'get_connection':self.connect,'begin_account_scope':session.begin_account_scope,
            'get_current_society':session.get_current_society,'resident_passes_on':passes.resident_passes_on,
            'revoke_pass_on':passes.revoke_pass_on,'resident_id':1,'opened_society':self.a,
            'flat_number':'101','flat':'101','pass_id':key,'guest_name':'Guest A','phone':'123',
            'guest_email':'a@mail','qr_path':'qr.png','created_time':'now','messagebox':Mock(),
            'ctk':Mock(),'webbrowser':Mock(),'smtplib':Mock(),'os':os,'resolve_qr_path':lambda x:x,
            'main_frame':Mock(),'resident':(1,),'show_guest_pass_history':Mock()}
        exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])),'callbacks','exec'),context)
        session.set_current_society(self.b)
        for name in names[1:]:context[name]()
        context['ctk'].CTkToplevel.assert_not_called()
        context['webbrowser'].open.assert_not_called();context['smtplib'].SMTP_SSL.assert_not_called()
        self.assertEqual(self.sql('SELECT pass_status FROM guest_pass_history'),[('ACTIVE',)])

    def test_stale_guest_popup_cannot_bypass_pass_with_changed_type(self):
        self.gate_ready()
        old=self.sql('SELECT * FROM visitors WHERE id=1')[0]
        self.sql("UPDATE visitors SET visitor_type='Delivery' WHERE id=1")
        current=self.sql('SELECT * FROM visitors WHERE id=1')[0]
        with patch.object(fixture.helper,'_get_visitor_by_id',return_value=current),patch.object(fixture.helper,'_allow_visitor_entry') as entry:
            self.assertEqual(fixture.helper.allow_visitor_entry(old)[0],'INVALID')
            entry.assert_not_called()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visit_logs'),[(0,)])

    def test_actual_preview_helpers_and_stale_window_context(self):
        self.approve();key=self.save_pass(qr='a.png')
        tree=ast.parse((ROOT/'gate_pass/gate_pass_window.py').read_text(encoding='utf-8-sig'))
        names=('get_latest_guest_pass','mark_pass_expired','_authorized_pass')
        nodes=[next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name==name) for name in names]
        context={'get_connection':self.connect,'begin_account_scope':session.begin_account_scope,
            'get_current_society':session.get_current_society,'latest_pass_on':passes.latest_pass_on,
            'expire_pass_on':passes.expire_pass_on}
        exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])),'preview','exec'),context)
        window=SimpleNamespace(opened_society=self.a,pass_id=key,visitor_id=1,stored_qr_path='a.png')
        self.assertTrue(context['_authorized_pass'](window))
        self.assertIsNone(context['get_latest_guest_pass'](1,'wrong.png'))
        self.assertEqual(context['mark_pass_expired'](key),0)
        session.set_current_society(self.b)
        self.assertFalse(context['_authorized_pass'](window))
        self.assertIsNone(context['get_latest_guest_pass'](1,'a.png'))


if __name__=='__main__':unittest.main()
