"""Complaint isolation using the existing disposable work fixture."""
import ast
import importlib.util
import sqlite3
import sys
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch
import test_staff_work_scope as fixture
from database import society_session as session
from database import society_db as registry
from database.staff_scope import staff_condition

ROOT=Path(__file__).resolve().parents[1]
stub=types.ModuleType('database.create_database')
stub.get_connection=lambda:(_ for _ in ()).throw(AssertionError('Live DB blocked'))
notifications=types.ModuleType('database.resident_notification_db')
notifications.create_resident_notification=Mock()
spec=importlib.util.spec_from_file_location('isolated_complaints',ROOT/'database/complaint_db.py')
complaints=importlib.util.module_from_spec(spec)
with patch.dict(sys.modules,{'database.create_database':stub,'database.resident_notification_db':notifications}):
    spec.loader.exec_module(complaints)


class ComplaintScopeTests(unittest.TestCase):
    connect=fixture.StaffWorkScopeTests.connect
    sql=fixture.StaffWorkScopeTests.sql
    map=fixture.StaffWorkScopeTests.map
    reject_mapping=fixture.StaffWorkScopeTests.reject_mapping
    create=fixture.StaffWorkScopeTests.create
    submitted=fixture.StaffWorkScopeTests.submitted

    def setUp(self):
        fixture.StaffWorkScopeTests.setUp(self)
        self.sql('ALTER TABLE complaint_updates ADD COLUMN attachment_path TEXT')
        for name, kind in (
            ('resident_name','TEXT'),('category','TEXT'),('description','TEXT'),
            ('priority','TEXT'),('location','TEXT'),('attachment_path','TEXT'),
            ('assigned_staff_id','INTEGER'),('assigned_staff_name','TEXT'),
            ('resolution_notes','TEXT'),('created_time','TEXT'),('closed_time','TEXT')):
            self.sql(f'ALTER TABLE society_complaints ADD COLUMN {name} {kind}')
        self.sql("UPDATE society_complaints SET resident_name='Resident',category='WATER',description='Repair',priority='NORMAL'")
        patcher=patch.object(complaints,'get_connection',self.connect)
        patcher.start();self.addCleanup(patcher.stop)
        patcher=patch.object(complaints,'create_resident_notification',Mock())
        self.notify=patcher.start();self.addCleanup(patcher.stop)
        self.ca=complaints.create_complaint(1,'WATER','Tap A','Leaking','HIGH')
        session.set_current_society(self.b)
        self.cb=complaints.create_complaint(2,'WATER','Tap B','Leaking','HIGH')
        session.set_current_society(self.a)

    def assign(self):
        return complaints.assign_complaint_to_worker(self.ca,'SERVICE_STAFF',self.wa,1,'Manager A')

    def test_lists_counts_search_and_25_column_contract(self):
        self.assertEqual(len(complaints.get_complaint_by_id(self.ca)),25)
        self.assertEqual([r[0] for r in complaints.get_resident_complaints(1)],[self.ca,1])
        self.assertEqual(complaints.get_resident_complaints(2),[])
        self.assertEqual(complaints.complaint_counts()['ALL'],2)
        self.assertEqual(complaints.get_complaints(keyword='Tap B'),[])
        self.assertEqual(len(complaints.get_complaint_updates(self.ca)[0]),11)

    def test_all_search_or_branches_scoped(self):
        for field in ('subject','description','resident_name','flat_number','location','assigned_staff_name'):
            self.sql(f'UPDATE society_complaints SET {field}=? WHERE id=?',('FOREIGN_MARKER',self.cb))
            self.assertEqual(complaints.get_complaints(keyword='FOREIGN_MARKER'),[])

    def test_foreign_reads_and_all_mutations_denied(self):
        self.assertIsNone(complaints.get_complaint_by_id(self.cb))
        self.assertEqual(complaints.get_complaint_updates(self.cb),[])
        actions=[
            lambda:complaints.add_complaint_comment(self.cb,'Comment','RESIDENT',2),
            lambda:complaints.assign_complaint_to_worker(self.cb,'SERVICE_STAFF',self.wa,1),
            lambda:complaints.unassign_complaint(self.cb,1),
            lambda:complaints.update_complaint_status(self.cb,'REJECTED','MANAGER',1),
            lambda:complaints.submit_complaint_resolution(self.cb,'SERVICE_STAFF',self.wb,resolution='Done'),
            lambda:complaints.review_complaint_resolution(self.cb,True,1),
            lambda:complaints.update_complaint_priority(self.cb,'URGENT',1)]
        for action in actions:
            with self.assertRaises(PermissionError):action()
        self.assertEqual(self.sql('SELECT status FROM society_complaints WHERE id=?',(self.cb,)),[('OPEN',)])
        self.notify.assert_not_called()

    def test_foreign_resident_creation_and_worker_assignment_denied(self):
        with self.assertRaises(ValueError):complaints.create_complaint(2,'WATER','Foreign','No')
        with self.assertRaises(ValueError):complaints.assign_complaint_to_worker(self.ca,'SERVICE_STAFF',self.wb,1)
        with self.assertRaises(PermissionError):complaints.assign_complaint_to_worker(self.ca,'SERVICE_STAFF',self.wa,2)

    def test_actor_checks_preserved(self):
        with self.assertRaises(PermissionError):complaints.add_complaint_comment(self.ca,'Comment','RESIDENT',2)
        with self.assertRaises(PermissionError):complaints.add_complaint_comment(self.ca,'Comment','SERVICE_STAFF',self.wa)
        with self.assertRaises(PermissionError):complaints.update_complaint_priority(self.ca,'HIGH',2)
        self.assertIsInstance(complaints.add_complaint_comment(self.ca,'Comment','RESIDENT',1),int)

    def test_assignment_maps_work_and_history_atomically(self):
        self.assign()
        self.assertEqual(complaints.get_complaint_by_id(self.ca)[19:22],('SERVICE_STAFF',self.wa,'Worker A'))
        key=fixture.work.get_complaint_work_order(self.ca)['id']
        self.assertEqual(registry.get_record_society('service_work_orders',key,self.path),self.a)
        history=fixture.work.get_work_order_history(key)[0]
        self.assertEqual(registry.get_record_society('service_work_history',history['id'],self.path),self.a)
        self.assertEqual(complaints.get_worker_assigned_complaints('SERVICE_STAFF',self.wa)[0][0],self.ca)
        self.assertEqual(complaints.worker_complaint_counts('SERVICE_STAFF',self.wa)['ASSIGNED'],2)

    def test_security_assignment_legacy_fields_preserved(self):
        complaints.assign_complaint(self.ca,self.sa,1,'A')
        row=complaints.get_complaint_by_id(self.ca)
        self.assertEqual(row[11],self.sa)
        self.assertEqual(row[19],'SECURITY')
        self.assertEqual(complaints.get_staff_assigned_complaints(self.sa)[0][0],self.ca)

    def test_reassignment_and_unassignment_cancel_previous_work(self):
        self.assign()
        first=fixture.work.get_complaint_work_order(self.ca)['id']
        complaints.assign_complaint(self.ca,self.sa,1)
        self.assertEqual(fixture.work.get_work_order_by_id(first)['status'],'CANCELLED')
        second=fixture.work.get_complaint_work_order(self.ca)['id']
        complaints.unassign_complaint(self.ca,1)
        self.assertEqual(fixture.work.get_work_order_by_id(second)['status'],'CANCELLED')
        self.assertEqual(complaints.get_complaint_by_id(self.ca)[10],'OPEN')

    def test_foreign_linked_work_blocks_reassignment_without_partial_changes(self):
        self.assign()
        key=fixture.work.get_complaint_work_order(self.ca)['id']
        self.map('service_work_orders',key,self.b)
        before=complaints.get_complaint_by_id(self.ca)
        with self.assertRaises(PermissionError):complaints.assign_complaint(self.ca,self.sa,1)
        with self.assertRaises(PermissionError):complaints.unassign_complaint(self.ca,1)
        self.assertEqual(complaints.get_complaint_by_id(self.ca),before)
        self.assertEqual(self.sql('SELECT status FROM service_work_orders WHERE id=?',(key,)),[('ASSIGNED',)])

    def test_linked_flat_work_resident_confirmation_and_manager_review(self):
        self.assign()
        key=fixture.work.get_complaint_work_order(self.ca)['id']
        fixture.work.accept_work_order(key,'SERVICE',self.wa)
        fixture.work.mark_flat_arrival(key,'SERVICE',self.wa)
        fixture.work.confirm_flat_access(key,1)
        fixture.work.start_work(key,'SERVICE',self.wa)
        fixture.work.submit_work_completion(key,'SERVICE',self.wa)
        complaints.start_worker_complaint(self.ca,'SERVICE_STAFF',self.wa)
        complaints.submit_complaint_resolution(self.ca,'SERVICE_STAFF',self.wa,resolution='Fixed')
        with self.assertRaises(ValueError):complaints.review_complaint_resolution(self.ca,True,1)
        fixture.work.resident_confirm_work(key,1,True)
        self.assertTrue(complaints.review_complaint_resolution(self.ca,True,1,'Manager A'))
        self.assertEqual(complaints.get_complaint_by_id(self.ca)[10],'RESOLVED')
        self.assertEqual(fixture.work.get_work_order_by_id(key)['status'],'COMPLETED')
        self.assertTrue(complaints.close_complaint(self.ca,1))
        self.assertTrue(complaints.reopen_complaint(self.ca,1,reason='Leaking again'))
        self.assertEqual(complaints.get_complaint_by_id(self.ca)[10],'REOPENED')

    def test_resolution_return_flow_without_linked_work_preserved(self):
        self.sql("UPDATE society_complaints SET status='AWAITING_MANAGER_APPROVAL' WHERE id=?",(self.ca,))
        self.assertTrue(complaints.review_complaint_resolution(self.ca,False,1,review_notes='Fix again'))
        self.assertEqual(complaints.get_complaint_by_id(self.ca)[10],'IN_PROGRESS')

    def test_foreign_work_cannot_be_hidden_to_bypass_resident_confirmation(self):
        self.assign()
        key=fixture.work.get_complaint_work_order(self.ca)['id']
        self.sql("UPDATE society_complaints SET status='AWAITING_MANAGER_APPROVAL' WHERE id=?",(self.ca,))
        self.map('service_work_orders',key,self.b)
        with self.assertRaises(PermissionError):complaints.review_complaint_resolution(self.ca,True,1)
        self.assertEqual(complaints.get_complaint_by_id(self.ca)[10],'AWAITING_MANAGER_APPROVAL')

    def test_missing_context_and_inactive_society_fail_closed(self):
        for inactive in (False,True):
            if inactive:
                session.set_current_society(self.a)
                self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
            else:session.clear_current_society()
            self.assertEqual(complaints.get_all_complaints(),[])
            self.assertEqual(complaints.complaint_counts()['ALL'],0)
            with self.assertRaises(PermissionError):complaints.create_complaint(1,'WATER','Title','Text')
            with self.assertRaises(PermissionError):complaints.add_complaint_comment(self.ca,'Comment','RESIDENT',1)

    def test_missing_parent_or_child_mapping_hidden(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='complaint_updates' AND society_id=?",(self.a,))
        self.assertEqual(complaints.get_complaint_updates(self.ca),[])
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='society_complaints' AND record_key=?",(str(self.ca),))
        self.assertIsNone(complaints.get_complaint_by_id(self.ca))
        with self.assertRaises(PermissionError):complaints.update_complaint_priority(self.ca,'HIGH',1)

    def test_mixed_resident_owner_hides_parent_and_history(self):
        self.map('residents',1,self.b)
        self.assertIsNone(complaints.get_complaint_by_id(self.ca))
        self.assertEqual(complaints.get_complaint_updates(self.ca),[])

    def test_foreign_update_mapping_hides_only_foreign_child(self):
        key=complaints.get_complaint_updates(self.ca)[0][0]
        self.map('complaint_updates',key,self.b)
        self.assertEqual(complaints.get_complaint_updates(self.ca),[])
        self.assertIsNotNone(complaints.get_complaint_by_id(self.ca))

    def test_creation_mapping_failure_rolls_back(self):
        self.reject_mapping('society_complaints')
        with self.assertRaises(sqlite3.IntegrityError):complaints.create_complaint(1,'WATER','New','Text')
        self.assertEqual(complaints.complaint_counts()['ALL'],2)

    def test_update_mapping_failure_rolls_back_comment_and_status(self):
        before=complaints.get_complaint_by_id(self.ca)
        self.reject_mapping('complaint_updates')
        with self.assertRaises(sqlite3.IntegrityError):complaints.update_complaint_priority(self.ca,'URGENT',1)
        self.assertEqual(complaints.get_complaint_by_id(self.ca),before)

    def test_work_mapping_failure_rolls_back_entire_assignment(self):
        self.reject_mapping('service_work_orders')
        with self.assertRaises(sqlite3.IntegrityError):self.assign()
        self.assertEqual(complaints.get_complaint_by_id(self.ca)[10],'OPEN')
        self.assertIsNone(fixture.work.get_complaint_work_order(self.ca))

    def test_history_mapping_failure_rolls_back_assignment(self):
        self.reject_mapping('service_work_history')
        with self.assertRaises(sqlite3.IntegrityError):self.assign()
        self.assertEqual(complaints.get_complaint_by_id(self.ca)[10],'OPEN')

    def test_manager_status_link_checks(self):
        self.sql("UPDATE sentinel_society_managers SET status='INACTIVE' WHERE manager_id=1")
        with self.assertRaises(PermissionError):self.assign()
        with self.assertRaises(PermissionError):complaints.update_complaint_priority(self.ca,'HIGH',1)

    def test_notification_scoped_and_failure_preserves_commit(self):
        self.notify.side_effect=RuntimeError('Offline')
        self.assign()
        self.assertEqual(complaints.get_complaint_by_id(self.ca)[10],'ASSIGNED')
        self.assertEqual(self.notify.call_args.kwargs['resident_id'],1)
        stale=complaints.get_complaint_by_id(self.ca)
        self.notify.reset_mock()
        session.set_current_society(self.b)
        self.assertIsNone(complaints._notify_complaint_resident(stale,'Title','Text'))
        self.notify.assert_not_called()

    def test_actual_manager_page_selectors_scoped(self):
        tree=ast.parse((ROOT/'pages/complaint_management.py').read_text(encoding='utf-8-sig'))
        names={'_active_security_staff','_active_service_staff'}
        context={'get_connection':self.connect,'staff_condition':staff_condition}
        exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[]),'selectors','exec'),context)
        self.assertEqual([r[0] for r in context['_active_security_staff']()],[self.sa])
        self.assertEqual([r[0] for r in context['_active_service_staff']()],[self.wa])
        session.clear_current_society()
        self.assertEqual(context['_active_security_staff'](),[])

    def test_parallel_priority_changes_commit_complete_audit(self):
        def change(value):
            session.set_current_society(self.a)
            try:return complaints.update_complaint_priority(self.ca,value,1)
            finally:session.clear_current_society()
        with ThreadPoolExecutor(max_workers=3) as pool:
            self.assertEqual(list(pool.map(change,['LOW','HIGH','URGENT'])),[True,True,True])
        self.assertEqual(len(complaints.get_complaint_updates(self.ca)),4)

    def test_single_legacy_bridge_preserved(self):
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_society_managers WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        self.sql("DELETE FROM sentinel_society_records WHERE table_name IN ('society_complaints','complaint_updates') AND society_id=?",(self.a,))
        self.assertIsNotNone(complaints.get_complaint_by_id(self.ca))
        complaints.add_complaint_comment(self.ca,'Comment','RESIDENT',1)
        self.assertEqual(registry.get_record_society('society_complaints',self.ca,self.path),self.a)

    def test_input_and_status_permission_validation_preserved(self):
        with self.assertRaises(ValueError):complaints.create_complaint(1,'WATER','','Text')
        with self.assertRaises(ValueError):complaints.add_complaint_comment(self.ca,'','RESIDENT',1)
        with self.assertRaises(PermissionError):complaints.close_complaint(self.ca,1)
        with self.assertRaises(ValueError):complaints.review_complaint_resolution(self.ca,False,1,review_notes='')


if __name__=='__main__':
    unittest.main(verbosity=2)
