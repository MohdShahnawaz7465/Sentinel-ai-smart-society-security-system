"""Real SQLite scope/transaction checks; no live database, camera or UI."""
import ast
import sqlite3
import unittest
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch
import test_visit_request_scope as fixture
from database import society_session as session
from database import society_db as registry
from database import visit_request_scope as requests
from database import blacklist_scope as scope
from database import guest_pass_scope as passes

ROOT=Path(__file__).resolve().parents[1]
blacklist=fixture.load_module('blacklist_db.py')


class VisitorRequestBlacklistScopeTests(unittest.TestCase):
    connect=fixture.VisitRequestScopeTests.connect
    sql=fixture.VisitRequestScopeTests.sql
    approve=fixture.VisitRequestScopeTests.approve
    save_pass=fixture.VisitRequestScopeTests.save_pass
    prepare_legacy_gate=fixture.VisitRequestScopeTests.prepare_legacy_gate

    def setUp(self):
        fixture.VisitRequestScopeTests.setUp(self)
        self.sql("ALTER TABLE visitors ADD COLUMN email TEXT DEFAULT ''")
        self.sql('CREATE TABLE blacklist(id INTEGER PRIMARY KEY AUTOINCREMENT,visitor_id INTEGER REFERENCES visitors(id),reason TEXT,blocked_date TEXT,blocked_by TEXT,status TEXT)')
        conn_patch=patch.object(blacklist,'get_connection',self.connect)
        conn_patch.start();self.addCleanup(conn_patch.stop)
        notify_patch=patch.object(blacklist,'_notify_blacklist_change',Mock())
        self.notify=notify_patch.start();self.addCleanup(notify_patch.stop)

    def create(self, visitor=1, flat='101', purpose='Visit'):
        with closing(self.connect()) as conn,conn:
            return requests.create_visit_request_on(conn,visitor,flat,purpose)

    def block(self, visitor=1, reason='Blocked', notify=True):
        return blacklist.add_to_blacklist(visitor,reason,notify_resident=notify)

    def selection(self, keyword=''):
        with closing(self.connect()) as conn:
            return scope.visitor_selection_on(conn,keyword)

    def fetch_monitor(self):
        tree=ast.parse((ROOT/'pages/visitor_approvals.py').read_text(encoding='utf-8-sig'))
        node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='fetch_visit_requests')
        context={'get_connection':self.connect,'begin_account_scope':session.begin_account_scope,
            'child_condition':requests.child_condition,'pass_condition':passes.pass_condition}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'monitor','exec'),context)
        return context['fetch_visit_requests'](Mock())

    def test_pending_request_reused_and_owner_preserved(self):
        self.assertEqual(self.create(),(1,1,False))
        self.assertEqual(self.create(flat=' 101 '),(1,1,False))
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visitor_visit_requests'),[(2,)])

    def test_new_request_and_mapping_commit_together(self):
        self.sql("UPDATE visitor_visit_requests SET approval_status='USED' WHERE id=1")
        key,owner,created=self.create(purpose='Delivery')
        self.assertTrue(created);self.assertEqual(owner,1)
        self.assertEqual(registry.get_record_society('visitor_visit_requests',key,self.path),self.a)
        self.assertEqual(self.sql('SELECT purpose,flat_number,approval_status FROM visitor_visit_requests WHERE id=?',(key,)),[('Delivery','101','PENDING')])

    def test_same_flat_two_societies_resolve_correct_owner(self):
        self.assertEqual(self.create()[1],1)
        session.set_current_society(self.b)
        self.assertEqual(self.create(2)[1],2)
        with self.assertRaises(PermissionError):self.create(1)

    def test_flat_validation_and_inactive_owner_preserved(self):
        for flat in ('','999'):
            with self.assertRaises(ValueError):self.create(flat=flat)
        self.sql("UPDATE residents SET status='Inactive' WHERE id=1")
        with self.assertRaises(ValueError):self.create()

    def test_foreign_or_unmapped_owner_cannot_receive_request(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='residents' AND record_key='1'")
        with self.assertRaises(ValueError):self.create()

    def test_pending_foreign_child_is_not_claimed(self):
        self.sql("UPDATE sentinel_society_records SET society_id=? WHERE table_name='visitor_visit_requests' AND record_key='1'",(self.b,))
        with self.assertRaises(ValueError):self.create()
        self.assertEqual(registry.get_record_society('visitor_visit_requests',1,self.path),self.b)

    def test_missing_context_inactive_society_and_registration_denied(self):
        session.clear_current_society()
        with self.assertRaises(PermissionError):self.create()
        session.set_current_society(self.a);self.sql("UPDATE visitors SET status='Pending' WHERE id=1")
        with self.assertRaises(ValueError):self.create()
        self.sql("UPDATE visitors SET status='Registered' WHERE id=1")
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        with self.assertRaises(PermissionError):self.create()

    def test_blacklist_denies_request_and_inactive_history_allows_it(self):
        key=self.block()
        with self.assertRaises(ValueError):self.create()
        blacklist.deactivate_blacklist(key,notify_resident=False)
        self.assertEqual(self.create(),(1,1,False))

    def test_request_mapping_failure_rolls_back_insert(self):
        self.sql("UPDATE visitor_visit_requests SET approval_status='USED' WHERE id=1")
        self.sql("CREATE TRIGGER deny_request_map BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='visitor_visit_requests' BEGIN SELECT RAISE(ABORT,'mapping failed'); END")
        with self.assertRaises(Exception):self.create()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visitor_visit_requests'),[(2,)])

    def test_parallel_request_creation_reuses_one_pending(self):
        self.sql("UPDATE visitor_visit_requests SET approval_status='USED' WHERE id=1")
        def work(_):
            session.set_current_society(self.a)
            try:return self.create()[0]
            finally:session.clear_current_society()
        with ThreadPoolExecutor(max_workers=5) as pool:ids=list(pool.map(work,range(5)))
        self.assertEqual(len(set(ids)),1)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM visitor_visit_requests WHERE visitor_id=1 AND approval_status='PENDING'"),[(1,)])

    def test_pending_dedup_is_per_flat(self):
        key,owner,created=self.create(flat='102')
        self.assertTrue(created);self.assertEqual(owner,3)
        self.assertNotEqual(key,1);self.assertEqual(self.create(flat='102'),(key,3,False))

    def test_optional_request_purpose_supported(self):
        self.sql('ALTER TABLE visitor_visit_requests DROP COLUMN purpose')
        self.assertEqual(self.create(),(1,1,False))
        self.sql("UPDATE visitor_visit_requests SET approval_status='USED' WHERE id=1")
        self.assertTrue(self.create()[2])

    def test_blacklist_new_record_and_ownership_atomic(self):
        key=self.block();self.assertEqual(registry.get_record_society('blacklist',key,self.path),self.a)
        self.assertEqual(blacklist.is_blacklisted(1),(True,'Blocked'))
        self.assertEqual(len(blacklist.get_blacklist_record(key)),14)
        self.notify.assert_called_once()

    def test_blacklist_duplicate_add_and_reason_validation(self):
        self.block()
        with self.assertRaises(ValueError):self.block()
        for value in ('','  ',None):
            with self.assertRaises(ValueError):blacklist.update_blacklist_reason(1,value)
        with self.assertRaises(ValueError):blacklist.add_to_blacklist(0,'Bad')

    def test_blacklist_reuses_inactive_history_and_keeps_status_aliases(self):
        key=self.block();self.assertTrue(blacklist.deactivate_blacklist(key,notify_resident=False))
        self.assertEqual(blacklist.is_blacklisted(1),(False,None))
        self.assertEqual(self.block(reason='New reason'),key)
        self.assertTrue(blacklist.update_blacklist_reason(key,'Updated',blocked_by='Manager'))
        self.assertEqual(blacklist.get_blacklist_record(key)[6],'Updated')
        self.assertTrue(blacklist.deactivate_blacklist(key,notify_resident=False))
        self.assertTrue(blacklist.reactivate_blacklist(key,notify_resident=False))

    def test_foreign_blacklist_reads_counts_and_mutations_denied(self):
        session.set_current_society(self.b);key=self.block(2)
        session.set_current_society(self.a)
        self.assertIsNone(blacklist.get_blacklist_record(key))
        self.assertIsNone(blacklist.get_blacklist_by_visitor(2))
        self.assertEqual(blacklist.is_blacklisted(2),(False,None))
        self.assertEqual(blacklist.blacklist_counts(),{'ALL':0,'ACTIVE':0,'INACTIVE':0})
        self.assertEqual(blacklist.get_all_blacklisted_visitors(),[])
        self.assertFalse(blacklist.deactivate_blacklist(key))
        self.assertFalse(blacklist.update_blacklist_reason(key,'Changed'))
        with self.assertRaises(ValueError):self.block(2)
        self.assertEqual(self.sql('SELECT reason,status FROM blacklist WHERE id=?',(key,)),[('Blocked','ACTIVE')])

    def test_blacklist_counts_status_search_and_total_contract(self):
        key=self.block()
        self.assertEqual(blacklist.blacklist_counts(),{'ALL':1,'ACTIVE':1,'INACTIVE':0})
        self.assertEqual(blacklist.total_blacklisted(),1)
        self.assertEqual(blacklist.search_blacklist('Blocked')[0][0],key)
        blacklist.deactivate_blacklist(key,notify_resident=False)
        self.assertEqual(blacklist.total_blacklisted(),0);self.assertEqual(blacklist.total_blacklisted(False),1)
        self.assertEqual(len(blacklist.get_all_blacklisted_visitors('INACTIVE')),1)

    def test_search_every_or_branch_is_scoped(self):
        self.block();session.set_current_society(self.b);self.block(2,reason='Foreign reason')
        self.sql("UPDATE visitors SET phone='Foreign phone',visitor_type='Foreign type',visiting_flat='Foreign flat',vehicle_number='Foreign car' WHERE id=2")
        self.sql("UPDATE blacklist SET blocked_by='Foreign manager' WHERE visitor_id=2")
        session.set_current_society(self.a)
        for keyword in ['Guest B','Foreign phone','Foreign type','Foreign flat','Foreign car','Foreign reason','Foreign manager']:
            self.assertEqual(blacklist.search_blacklist(keyword),[])

    def test_missing_blacklist_or_parent_mapping_hidden(self):
        key=self.block()
        for table,record in [('blacklist',key),('visitors',1)]:
            self.sql('DELETE FROM sentinel_society_records WHERE table_name=? AND record_key=?',(table,str(record)))
            self.assertIsNone(blacklist.get_blacklist_record(key))
            self.assertFalse(blacklist.update_blacklist_reason(key,'No'))
            self.sql('INSERT INTO sentinel_society_records VALUES(?,?,?)',(table,str(record),self.a))

    def test_missing_context_and_inactive_society_blacklist_fails_closed(self):
        key=self.block();session.clear_current_society()
        self.assertEqual(blacklist.get_all_blacklisted_visitors(),[])
        self.assertEqual(blacklist.total_blacklisted(),0)
        self.assertFalse(blacklist.update_blacklist_status(key,'INACTIVE'))
        with self.assertRaises(ValueError):self.block()
        session.set_current_society(self.a);self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        self.assertIsNone(blacklist.get_blacklist_record(key))

    def test_blacklist_mapping_failure_rolls_back_and_does_not_notify(self):
        self.sql("CREATE TRIGGER deny_blacklist_map BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='blacklist' BEGIN SELECT RAISE(ABORT,'mapping failed'); END")
        with self.assertRaises(Exception):self.block()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM blacklist'),[(0,)])
        self.notify.assert_not_called()

    def test_parallel_blacklist_add_creates_one_active_record(self):
        def work(_):
            session.set_current_society(self.a)
            try:return self.block(notify=False)
            except ValueError:return None
            finally:session.clear_current_society()
        with ThreadPoolExecutor(max_workers=5) as pool:keys=list(pool.map(work,range(5)))
        self.assertEqual(sum(k is not None for k in keys),1)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM blacklist'),[(1,)])

    def test_selection_preserves_eight_columns_and_owned_blacklist_flag(self):
        self.block();rows=self.selection()
        self.assertEqual(len(rows),1);self.assertEqual(len(rows[0]),8)
        self.assertEqual(rows[0][0],1);self.assertEqual(rows[0][7],1)
        self.assertEqual(self.selection('Guest B'),[])
        session.set_current_society(self.b)
        self.assertEqual(self.selection()[0][0],2);self.assertEqual(self.selection()[0][7],0)

    def test_monitor_preserves_24_columns_and_correct_society_owner(self):
        rows=self.fetch_monitor();self.assertEqual(len(rows),1);self.assertEqual(len(rows[0]),24)
        self.assertEqual(rows[0][0],1);self.assertEqual(rows[0][9],'Owner A')
        session.set_current_society(self.b);rows=self.fetch_monitor()
        self.assertEqual(rows[0][0],2);self.assertEqual(rows[0][9],'Owner B')

    def test_monitor_guest_pass_is_request_specific_and_scoped(self):
        self.approve();key=self.save_pass()
        self.assertEqual(self.fetch_monitor()[0][20],key)
        self.sql("UPDATE guest_pass_history SET request_id=2 WHERE id=?",(key,))
        self.assertIsNone(self.fetch_monitor()[0][20])

    def test_monitor_missing_context_or_request_owner_hidden(self):
        session.clear_current_society();self.assertEqual(self.fetch_monitor(),[])
        session.set_current_society(self.a)
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visitor_visit_requests' AND record_key='1'")
        self.assertEqual(self.fetch_monitor(),[])

    def test_actual_manager_request_helper_uses_atomic_backend(self):
        tree=ast.parse((ROOT/'pages/visitors.py').read_text(encoding='utf-8-sig'))
        node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_create_visit_request')
        context={'get_connection':self.connect,'create_visit_request_on':requests.create_visit_request_on}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'manager','exec'),context)
        self.assertEqual(context['_create_visit_request'](1,'101','Visit'),1)
        with self.assertRaises(PermissionError):context['_create_visit_request'](2,'101','Visit')

    def test_actual_camera_request_helper_notifies_only_correct_owner_once(self):
        tree=ast.parse((ROOT/'recognize_face.py').read_text(encoding='utf-8-sig'))
        node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='create_visitor_visit_request')
        context={'sqlite3':sqlite3,'DB_PATH':str(self.path),'create_visit_request_on':requests.create_visit_request_on,
            'get_person_details':Mock(return_value=('Guest A',)),'create_notification':Mock()}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'recognition_request','exec'),context)
        self.sql("UPDATE visitor_visit_requests SET approval_status='USED' WHERE id=1")
        key=context['create_visitor_visit_request'](1,'101')
        self.assertIsNotNone(key);context['create_notification'].assert_called_once()
        self.assertEqual(context['create_notification'].call_args.kwargs['resident_id'],1)
        self.assertEqual(context['create_visitor_visit_request'](1,'101'),key)
        context['create_notification'].assert_called_once()
        self.assertIsNone(context['create_visitor_visit_request'](2,'101'))

    def single_legacy(self):
        self.sql('DELETE FROM visitor_visit_requests WHERE id=2')
        self.sql('DELETE FROM visitors WHERE id=2')
        self.sql('DELETE FROM residents WHERE id=2')
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))

    def test_single_legacy_unmapped_request_is_deduplicated_and_mapped(self):
        self.single_legacy()
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visitor_visit_requests'")
        self.assertEqual(self.create(),(1,1,False))
        self.assertEqual(registry.get_record_society('visitor_visit_requests',1,self.path),self.a)

    def test_single_legacy_blacklist_history_bridge_preserved(self):
        self.single_legacy();key=self.block()
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='blacklist'")
        self.assertIsNotNone(blacklist.get_blacklist_record(key))
        self.assertTrue(blacklist.deactivate_blacklist(key,notify_resident=False))
        self.assertEqual(registry.get_record_society('blacklist',key,self.path),self.a)

    def test_optional_blacklist_columns_keep_read_and_count_formats(self):
        self.sql('ALTER TABLE blacklist DROP COLUMN blocked_by')
        self.sql('ALTER TABLE blacklist DROP COLUMN status')
        key=self.block(notify=False)
        self.assertEqual(len(blacklist.get_blacklist_record(key)),14)
        self.assertEqual(blacklist.is_blacklisted(1),(True,'Blocked'))
        self.assertEqual(blacklist.total_blacklisted(),1)
        self.assertEqual(blacklist.search_blacklist('Security Admin')[0][0],key)
        self.assertEqual(blacklist.get_all_blacklisted_visitors('INACTIVE'),[])
        self.assertEqual(self.selection()[0][7],1)
        with self.assertRaises(ValueError):self.create()

    def test_reactivation_cannot_create_second_active_block(self):
        key=self.block();blacklist.deactivate_blacklist(key,notify_resident=False)
        self.sql("INSERT INTO blacklist VALUES(10,1,'Other block','now','Manager','ACTIVE')")
        self.sql("INSERT INTO sentinel_society_records VALUES('blacklist','10',?)",(self.a,))
        with self.assertRaises(ValueError):blacklist.reactivate_blacklist(key,notify_resident=False)
        self.assertEqual(self.sql('SELECT status FROM blacklist WHERE id=?',(key,)),[('INACTIVE',)])

    def test_mixed_blacklist_parent_owner_is_never_exposed_or_adopted(self):
        key=self.block()
        self.sql("UPDATE sentinel_society_records SET society_id=? WHERE table_name='blacklist' AND record_key=?",(self.b,str(key)))
        self.assertIsNone(blacklist.get_blacklist_record(key))
        self.assertFalse(blacklist.update_blacklist_reason(key,'No'))
        with self.assertRaises(ValueError):self.block()
        with self.assertRaises(ValueError):self.create()

    def test_actual_blacklist_page_selector_uses_scoped_lookup(self):
        tree=ast.parse((ROOT/'pages/blacklist.py').read_text(encoding='utf-8-sig'))
        node=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_get_visitors_for_selection')
        context={'get_connection':self.connect,'visitor_selection_on':scope.visitor_selection_on}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'selector','exec'),context)
        self.assertEqual([row[0] for row in context['_get_visitors_for_selection']()], [1])
        self.assertEqual(context['_get_visitors_for_selection']('Guest B'),[])


if __name__=='__main__':unittest.main()
