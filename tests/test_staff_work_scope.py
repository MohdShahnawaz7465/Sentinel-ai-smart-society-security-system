"""Flat-work regression tests; reuse the existing disposable staff fixture."""
import importlib.util
import sqlite3
import sys
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch
import test_staff_profile_attendance_scope as fixture
from database import society_session as session
from database import society_db as registry

ROOT = Path(__file__).resolve().parents[1]
stub = types.ModuleType('database.create_database')
stub.get_connection = lambda: (_ for _ in ()).throw(AssertionError('Live database blocked'))
notifications = types.ModuleType('database.resident_notification_db')
notifications.create_resident_notification = Mock()
spec = importlib.util.spec_from_file_location('isolated_staff_work_db', ROOT/'database/staff_work_visit_db.py')
work = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'database.create_database':stub, 'database.resident_notification_db':notifications}):
    spec.loader.exec_module(work)


class StaffWorkScopeTests(unittest.TestCase):
    connect = fixture.StaffProfileAttendanceScopeTests.connect
    sql = fixture.StaffProfileAttendanceScopeTests.sql
    map = fixture.StaffProfileAttendanceScopeTests.map
    reject_mapping = fixture.StaffProfileAttendanceScopeTests.reject_mapping

    def setUp(self):
        fixture.StaffProfileAttendanceScopeTests.setUp(self)
        with closing(self.connect()) as conn:
            conn.executescript('''
                CREATE TABLE residents(id INTEGER PRIMARY KEY,name TEXT,flat_number TEXT,status TEXT);
                INSERT INTO residents VALUES(1,'Resident A','101','ACTIVE');
                INSERT INTO residents VALUES(2,'Resident B','101','ACTIVE');
                CREATE TABLE society_admins(id INTEGER PRIMARY KEY,role TEXT,account_status TEXT);
                INSERT INTO society_admins VALUES(1,'SOCIETY_MANAGER','ACTIVE');
                INSERT INTO society_admins VALUES(2,'SOCIETY_MANAGER','ACTIVE');
                CREATE TABLE society_complaints(id INTEGER PRIMARY KEY,resident_id INTEGER,flat_number TEXT,
                    subject TEXT,status TEXT,assigned_to_type TEXT,assigned_to_id INTEGER,
                    assigned_to_name TEXT,assigned_by INTEGER,manager_approval_status TEXT,
                    manager_review_notes TEXT,manager_reviewed_time TEXT,resolved_time TEXT,updated_time TEXT);
                INSERT INTO society_complaints(id,resident_id,flat_number,subject,status,manager_approval_status)
                    VALUES(1,1,'101','Water A','OPEN','NOT_SUBMITTED');
                INSERT INTO society_complaints(id,resident_id,flat_number,subject,status,manager_approval_status)
                    VALUES(2,2,'101','Water B','OPEN','NOT_SUBMITTED');
                CREATE TABLE complaint_updates(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    complaint_id INTEGER,update_type TEXT,old_status TEXT,new_status TEXT,message TEXT,
                    actor_type TEXT,actor_id INTEGER,actor_name TEXT,created_time TEXT,
                    FOREIGN KEY(complaint_id) REFERENCES society_complaints(id) ON DELETE CASCADE);
                DROP TABLE service_work_orders;
                CREATE TABLE service_work_orders(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    complaint_id INTEGER,society_visit_id INTEGER,staff_group TEXT,staff_id INTEGER,
                    staff_name TEXT,resident_id INTEGER,resident_name TEXT,flat_number TEXT,work_type TEXT,
                    description TEXT,priority TEXT,scheduled_date TEXT,scheduled_start_time TEXT,
                    scheduled_end_time TEXT,assignment_accepted_time TEXT,flat_entry_time TEXT,
                    flat_exit_time TEXT,actual_start_time TEXT,actual_end_time TEXT,status TEXT,
                    assigned_by INTEGER,assigned_by_name TEXT,resident_access_confirmation TEXT,
                    resident_confirmation TEXT,resident_feedback TEXT,resident_rating INTEGER,
                    resident_confirmed_time TEXT,manager_approval TEXT,manager_notes TEXT,
                    manager_reviewed_time TEXT,worker_notes TEXT,completion_submitted_time TEXT,
                    cancelled_time TEXT,before_photo_path TEXT,after_photo_path TEXT,
                    created_time TEXT,updated_time TEXT,
                    FOREIGN KEY(resident_id) REFERENCES residents(id) ON DELETE SET NULL,
                    FOREIGN KEY(complaint_id) REFERENCES society_complaints(id) ON DELETE SET NULL,
                    FOREIGN KEY(society_visit_id) REFERENCES service_staff_visit_sessions(id) ON DELETE SET NULL);
                CREATE TABLE service_work_history(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    work_order_id INTEGER,society_visit_id INTEGER,staff_group TEXT,staff_id INTEGER,
                    staff_name TEXT,resident_id INTEGER,flat_number TEXT,action_type TEXT,
                    old_status TEXT,new_status TEXT,action_details TEXT,attachment_path TEXT,
                    performed_by_type TEXT,performed_by_id INTEGER,performed_by_name TEXT,event_time TEXT,
                    FOREIGN KEY(work_order_id) REFERENCES service_work_orders(id) ON DELETE CASCADE,
                    FOREIGN KEY(resident_id) REFERENCES residents(id) ON DELETE SET NULL,
                    FOREIGN KEY(society_visit_id) REFERENCES service_staff_visit_sessions(id) ON DELETE SET NULL);
            ''')
        for table in ('residents','society_complaints'):
            self.map(table,1,self.a)
            self.map(table,2,self.b)
        self.sql('INSERT INTO sentinel_society_managers VALUES(?,1,\'ACTIVE\')',(self.a,))
        self.sql('INSERT INTO sentinel_society_managers VALUES(?,2,\'ACTIVE\')',(self.b,))
        patcher = patch.object(work,'get_connection',self.connect)
        patcher.start(); self.addCleanup(patcher.stop)
        patcher = patch.object(work,'create_resident_notification',Mock())
        self.notify = patcher.start(); self.addCleanup(patcher.stop)
        self.own = self.create()
        session.set_current_society(self.b)
        self.foreign = self.create(staff_id=self.wb,resident_id=2,assigned_by=2,complaint_id=2)
        session.set_current_society(self.a)
        self.notify.reset_mock()

    def create(self, **kwargs):
        values = dict(staff_group='SERVICE_STAFF',staff_id=self.wa,staff_name='',resident_id=1,
            resident_name='',flat_number='101',work_type='Plumbing',description='Fix tap',
            assigned_by=1,assigned_by_name='Manager A',complaint_id=1)
        values.update(kwargs)
        return work.create_work_order(**values)

    def submitted(self, key=None):
        key = self.own if key is None else key
        work.accept_work_order(key,'SERVICE',self.wa)
        work.mark_flat_arrival(key,'SERVICE',self.wa)
        work.confirm_flat_access(key,1)
        work.start_work(key,'SERVICE',self.wa,notes='Started',before_photo_path='before.jpg')
        work.submit_work_completion(key,'SERVICE',self.wa,notes='Done',after_photo_path='after.jpg')
        return key

    def test_reads_filters_counts_and_dict_contracts(self):
        row = work.get_work_order_by_id(self.own)
        self.assertEqual(row['staff_name'],'Worker A')
        self.assertEqual(row['resident_name'],'Resident A')
        self.assertEqual([r['id'] for r in work.get_all_work_orders()],[self.own])
        self.assertEqual(work.get_all_work_orders()[0]['complaint_subject'],'Water A')
        self.assertEqual([r['id'] for r in work.get_staff_work_orders('SERVICE',self.wa)],[self.own])
        self.assertEqual([r['id'] for r in work.get_resident_work_orders(1)],[self.own])
        self.assertEqual([r['id'] for r in work.get_flat_work_orders('101')],[self.own])
        self.assertEqual(work.get_complaint_work_order(1)['id'],self.own)
        self.assertEqual(work.work_order_counts(),{'ALL':1,'ACTIVE':1,'SUBMITTED':0,'AWAITING_RESIDENT':0,
            'AWAITING_MANAGER':0,'COMPLETED':0,'REWORK_REQUIRED':0,'CANCELLED':0})
        self.assertEqual(work.get_active_society_visit('SERVICE',self.wa)['id'],self.va)

    def test_foreign_reads_and_history_hidden(self):
        self.assertIsNone(work.get_work_order_by_id(self.foreign))
        self.assertIsNone(work.get_complaint_work_order(2))
        self.assertEqual(work.get_staff_work_orders('SERVICE',self.wb),[])
        self.assertEqual(work.get_resident_work_orders(2),[])
        self.assertEqual(work.get_work_order_history(self.foreign),[])
        self.assertEqual(work.get_staff_work_history('SERVICE',self.wb),[])
        self.assertEqual(work.get_resident_work_history(2),[])
        self.assertIsNone(work.get_active_society_visit('SERVICE',self.wb))

    def test_same_flat_two_societies_select_correct_work(self):
        session.set_current_society(self.b)
        self.assertEqual([r['id'] for r in work.get_flat_work_orders('101')],[self.foreign])
        self.assertEqual(work.work_order_counts(resident_id=2)['ALL'],1)
        self.assertEqual(work.work_order_counts(resident_id=1)['ALL'],0)

    def test_foreign_mutations_never_change_row_or_notify(self):
        operations = [
            lambda:work.accept_work_order(self.foreign,'SERVICE',self.wb),
            lambda:work.mark_flat_arrival(self.foreign,'SERVICE',self.wb),
            lambda:work.confirm_flat_access(self.foreign,2),
            lambda:work.start_work(self.foreign,'SERVICE',self.wb),
            lambda:work.submit_work_completion(self.foreign,'SERVICE',self.wb),
            lambda:work.mark_flat_departure(self.foreign,'SERVICE',self.wb),
            lambda:work.resident_confirm_work(self.foreign,2,True),
            lambda:work.manager_review_work(self.foreign,1,'Manager A',True),
            lambda:work.cancel_work_order(self.foreign,1,'Manager A','Cancel')]
        for operation in operations:
            with self.assertRaises(PermissionError): operation()
        self.assertEqual(self.sql('SELECT status FROM service_work_orders WHERE id=?',(self.foreign,)),[('ASSIGNED',)])
        self.notify.assert_not_called()

    def test_foreign_identities_rejected_during_creation(self):
        for changes in (dict(staff_id=self.wb),dict(resident_id=2),dict(complaint_id=2),dict(assigned_by=2)):
            with self.assertRaises(PermissionError): self.create(**changes)
        self.assertEqual(work.work_order_counts()['ALL'],1)

    def test_missing_context_fails_closed(self):
        session.clear_current_society()
        self.assertEqual(work.get_all_work_orders(),[])
        self.assertEqual(work.get_work_order_history(self.own),[])
        self.assertEqual(work.work_order_counts()['ALL'],0)
        with self.assertRaises(PermissionError): self.create()
        with self.assertRaises(PermissionError): work.accept_work_order(self.own,'SERVICE',self.wa)

    def test_inactive_society_fails_closed(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        self.assertEqual(work.get_all_work_orders(),[])
        self.assertEqual(work.get_staff_work_history('SERVICE',self.wa),[])
        with self.assertRaises(PermissionError): work.cancel_work_order(self.own,1,'Manager A','Cancel')

    def test_manager_link_role_and_status_are_checked(self):
        for query in ("UPDATE sentinel_society_managers SET status='INACTIVE' WHERE manager_id=1",
                      "UPDATE society_admins SET role='RESIDENT' WHERE id=1",
                      "UPDATE society_admins SET account_status='INACTIVE' WHERE id=1"):
            self.sql(query)
            with self.assertRaises(PermissionError): self.create()
            with self.assertRaises(PermissionError): work.cancel_work_order(self.own,1,'A','Cancel')
            self.sql("UPDATE sentinel_society_managers SET status='ACTIVE' WHERE manager_id=1")
            self.sql("UPDATE society_admins SET role='SOCIETY_MANAGER',account_status='ACTIVE' WHERE id=1")

    def test_existing_optional_assigner_contract_preserved(self):
        key = self.create(assigned_by=None,complaint_id=None)
        self.assertIsNone(work.get_work_order_by_id(key)['assigned_by'])

    def test_worker_group_and_resident_actor_checks_preserved(self):
        with self.assertRaises(PermissionError): work.accept_work_order(self.own,'SECURITY',self.wa)
        with self.assertRaises(PermissionError): work.accept_work_order(self.own,'SERVICE',self.wb)
        work.accept_work_order(self.own,'SERVICE',self.wa)
        work.mark_flat_arrival(self.own,'SERVICE',self.wa)
        with self.assertRaises(PermissionError): work.confirm_flat_access(self.own,2)

    def test_whole_workflow_photos_audit_and_complaint_updates_preserved(self):
        self.submitted()
        self.assertEqual(work.work_order_counts()['AWAITING_RESIDENT'],1)
        work.mark_flat_departure(self.own,'SERVICE',self.wa)
        work.resident_confirm_work(self.own,1,True,'Good',5)
        self.assertEqual(work.work_order_counts()['AWAITING_MANAGER'],1)
        work.manager_review_work(self.own,1,'Manager A',True,'Approved')
        row = work.get_work_order_by_id(self.own)
        self.assertEqual(row['status'],'COMPLETED')
        self.assertEqual((row['before_photo_path'],row['after_photo_path']),('before.jpg','after.jpg'))
        self.assertEqual(row['resident_rating'],5)
        self.assertEqual(self.sql('SELECT status,manager_approval_status FROM society_complaints WHERE id=1'),[('RESOLVED','APPROVED')])
        self.assertEqual([r['action_type'] for r in work.get_work_order_history(self.own)],
            ['WORK_ASSIGNED','WORK_ACCEPTED','FLAT_ARRIVAL','FLAT_ACCESS_CONFIRMED',
             'WORK_STARTED','WORK_SUBMITTED','FLAT_DEPARTURE','RESIDENT_CONFIRMED','MANAGER_APPROVED'])
        update_id = self.sql('SELECT id FROM complaint_updates WHERE complaint_id=1')[0][0]
        self.assertEqual(registry.get_record_society('complaint_updates',update_id,self.path),self.a)
        self.assertEqual(work.work_order_counts()['COMPLETED'],1)

    def test_denied_flat_access_cannot_start_work(self):
        work.accept_work_order(self.own,'SERVICE',self.wa)
        work.mark_flat_arrival(self.own,'SERVICE',self.wa)
        work.confirm_flat_access(self.own,1,False)
        with self.assertRaises(ValueError): work.start_work(self.own,'SERVICE',self.wa)
        self.assertEqual(work.get_work_order_by_id(self.own)['status'],'AT_FLAT')

    def test_flat_arrival_requires_owned_current_society_visit(self):
        work.accept_work_order(self.own,'SERVICE',self.wa)
        self.map('service_staff_visit_sessions',self.va,self.b)
        with self.assertRaises(ValueError): work.mark_flat_arrival(self.own,'SERVICE',self.wa)
        self.assertEqual(work.get_work_order_by_id(self.own)['status'],'ACCEPTED')

    def test_flat_departure_required_before_gate_exit(self):
        work.accept_work_order(self.own,'SERVICE',self.wa)
        work.mark_flat_arrival(self.own,'SERVICE',self.wa)
        self.assertEqual(fixture.attendance.record_staff_exit('SERVICE',self.wa)['action'],'EXIT_DENIED_ACTIVE_FLAT')
        work.confirm_flat_access(self.own,1)
        work.start_work(self.own,'SERVICE',self.wa)
        work.submit_work_completion(self.own,'SERVICE',self.wa)
        work.mark_flat_departure(self.own,'SERVICE',self.wa)
        self.assertEqual(fixture.attendance.record_staff_exit('SERVICE',self.wa)['action'],'EXIT_RECORDED')

    def test_manager_cannot_approve_without_resident_confirmation(self):
        self.submitted()
        with self.assertRaises(ValueError): work.manager_review_work(self.own,1,'A',True)
        self.assertEqual(work.get_work_order_by_id(self.own)['manager_approval'],'PENDING')

    def test_resident_rejection_rework_workflow_preserved(self):
        self.submitted()
        work.resident_confirm_work(self.own,1,False,'Fix again',2)
        self.assertEqual(work.get_work_order_by_id(self.own)['status'],'REWORK_REQUIRED')
        work.accept_work_order(self.own,'SERVICE',self.wa)
        self.assertEqual(work.get_work_order_by_id(self.own)['status'],'ACCEPTED')
        self.assertEqual(self.sql('SELECT status FROM society_complaints WHERE id=1'),[('IN_PROGRESS',)])

    def test_manager_rejection_workflow_preserved(self):
        self.submitted()
        work.resident_confirm_work(self.own,1,True)
        work.manager_review_work(self.own,1,'A',False,'Needs correction')
        self.assertEqual(work.get_work_order_by_id(self.own)['status'],'REWORK_REQUIRED')

    def test_cancellation_and_terminal_status_checks_preserved(self):
        self.assertTrue(work.cancel_work_order(self.own,1,'A','No longer needed'))
        row = work.get_work_order_by_id(self.own)
        self.assertEqual((row['status'],row['manager_approval']),('CANCELLED','REJECTED'))
        with self.assertRaises(ValueError): work.cancel_work_order(self.own,1,'A','Again')
        with self.assertRaises(ValueError): work.accept_work_order(self.own,'SERVICE',self.wa)

    def test_new_work_and_history_ownership_commit_together(self):
        self.assertEqual(registry.get_record_society('service_work_orders',self.own,self.path),self.a)
        for row in work.get_work_order_history(self.own):
            self.assertEqual(registry.get_record_society('service_work_history',row['id'],self.path),self.a)

    def test_work_mapping_failure_rolls_back_assignment_and_complaint(self):
        before = self.sql('SELECT status FROM society_complaints WHERE id=1')
        self.reject_mapping('service_work_orders')
        with self.assertRaises(sqlite3.IntegrityError): self.create()
        self.assertEqual(work.work_order_counts()['ALL'],1)
        self.assertEqual(self.sql('SELECT status FROM society_complaints WHERE id=1'),before)

    def test_history_mapping_failure_rolls_back_transition_and_notification(self):
        self.reject_mapping('service_work_history')
        with self.assertRaises(sqlite3.IntegrityError): work.accept_work_order(self.own,'SERVICE',self.wa)
        self.assertEqual(work.get_work_order_by_id(self.own)['status'],'ASSIGNED')
        self.assertEqual(len(work.get_work_order_history(self.own)),1)
        self.notify.assert_not_called()

    def test_complaint_update_mapping_failure_rolls_back_confirmation(self):
        self.submitted()
        self.reject_mapping('complaint_updates')
        with self.assertRaises(sqlite3.IntegrityError): work.resident_confirm_work(self.own,1,True)
        self.assertEqual(work.get_work_order_by_id(self.own)['resident_confirmation'],'PENDING')
        self.assertEqual(self.sql('SELECT * FROM complaint_updates'),[])

    def test_unmapped_order_or_history_hidden_with_multiple_societies(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='service_work_history' AND society_id=?",(self.a,))
        self.assertEqual(work.get_work_order_history(self.own),[])
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='service_work_orders' AND record_key=?",(str(self.own),))
        self.assertIsNone(work.get_work_order_by_id(self.own))
        with self.assertRaises(PermissionError): work.accept_work_order(self.own,'SERVICE',self.wa)

    def test_mixed_parent_ownership_hides_order_and_history(self):
        for table, key in [('residents',1),('society_service_staff',self.wa),('society_complaints',1)]:
            self.map(table,key,self.b)
            self.assertIsNone(work.get_work_order_by_id(self.own))
            self.assertEqual(work.get_work_order_history(self.own),[])
            with self.assertRaises(PermissionError): work.accept_work_order(self.own,'SERVICE',self.wa)
            self.map(table,key,self.a)

    def test_foreign_history_child_hidden_even_with_owned_order(self):
        history = work.get_work_order_history(self.own)[0]['id']
        self.map('service_work_history',history,self.b)
        self.assertEqual(work.get_work_order_history(self.own),[])
        self.assertEqual(work.get_staff_work_history('SERVICE',self.wa),[])

    def test_history_identity_mismatch_never_leaks(self):
        history = work.get_work_order_history(self.own)[0]['id']
        self.sql('UPDATE service_work_history SET staff_id=? WHERE id=?',(self.wb,history))
        self.assertEqual(work.get_work_order_history(self.own),[])

    def test_visit_identity_mismatch_hides_linked_order(self):
        self.sql('UPDATE service_work_orders SET society_visit_id=? WHERE id=?',(self.vb,self.own))
        self.assertIsNone(work.get_work_order_by_id(self.own))
        with self.assertRaises(PermissionError): work.cancel_work_order(self.own,1,'A','Cancel')

    def test_parallel_accept_records_one_transition_and_notification(self):
        def accept(_):
            session.set_current_society(self.a)
            try:
                try: return work.accept_work_order(self.own,'SERVICE',self.wa)
                except ValueError: return False
            finally: session.clear_current_society()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(accept,range(4)))
        self.assertEqual(results.count(True),1)
        self.assertEqual(len(work.get_work_order_history(self.own)),2)
        self.assertEqual(self.notify.call_count,1)

    def test_parallel_manager_approval_records_once(self):
        self.submitted()
        work.resident_confirm_work(self.own,1,True)
        def approve(_):
            session.set_current_society(self.a)
            try:
                try: return work.manager_review_work(self.own,1,'A',True)
                except ValueError: return False
            finally: session.clear_current_society()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(approve,range(4)))
        self.assertEqual(results.count(True),1)
        self.assertEqual(sum(r['action_type']=='MANAGER_APPROVED' for r in work.get_work_order_history(self.own)),1)

    def test_notifications_only_target_current_owner(self):
        work.accept_work_order(self.own,'SERVICE',self.wa)
        self.assertEqual(self.notify.call_args.kwargs['resident_id'],1)
        self.assertEqual(self.notify.call_args.kwargs['reference_id'],self.own)
        stale = work.get_work_order_by_id(self.own)
        self.notify.reset_mock()
        session.set_current_society(self.b)
        self.assertIsNone(work._notify_work_resident(stale,'Title','Message'))
        self.notify.assert_not_called()

    def test_notification_failure_does_not_undo_committed_work(self):
        self.notify.side_effect = RuntimeError('Notification offline')
        self.assertTrue(work.accept_work_order(self.own,'SERVICE',self.wa))
        self.assertEqual(work.get_work_order_by_id(self.own)['status'],'ACCEPTED')

    def test_single_legacy_bridge_preserves_old_unmapped_assignment(self):
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_society_managers WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        self.sql("DELETE FROM sentinel_society_records WHERE table_name IN ('service_work_orders','service_work_history')")
        self.assertIsNotNone(work.get_work_order_by_id(self.own))
        self.assertEqual(len(work.get_work_order_history(self.own)),1)
        work.accept_work_order(self.own,'SERVICE',self.wa)
        self.assertEqual(registry.get_record_society('service_work_orders',self.own,self.path),self.a)

    def test_validation_and_all_aliases_preserved(self):
        with self.assertRaises(ValueError): self.create(flat_number='999')
        with self.assertRaises(ValueError): self.create(priority='INVALID')
        with self.assertRaises(ValueError): work.resident_confirm_work(self.own,1,True,rating=6)
        with self.assertRaises(ValueError): work.work_order_counts(staff_id=self.wa)
        self.assertIs(work.assign_staff_work,work.create_work_order)
        self.assertIs(work.staff_accept_work,work.accept_work_order)
        self.assertIs(work.staff_arrive_at_flat,work.mark_flat_arrival)
        self.assertIs(work.staff_start_work,work.start_work)
        self.assertIs(work.staff_submit_completion,work.submit_work_completion)
        self.assertIs(work.staff_leave_flat,work.mark_flat_departure)
        self.assertIs(work.resident_review_work,work.resident_confirm_work)
        self.assertIs(work.manager_approve_work,work.manager_review_work)


if __name__ == '__main__':
    unittest.main(verbosity=2)
