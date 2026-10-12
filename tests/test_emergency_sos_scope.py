"""Emergency/SOS isolation tests. Only disposable SQLite databases are used."""
import ast
import importlib.util
import re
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

ROOT = Path(__file__).resolve().parents[1]
stub = types.ModuleType('database.create_database')
stub.get_connection = lambda: (_ for _ in ()).throw(AssertionError('Live database blocked'))
notifications = types.ModuleType('database.resident_notification_db')
notifications.create_resident_notification = Mock()
spec = importlib.util.spec_from_file_location('isolated_emergency_sos', ROOT/'database/emergency_sos_db.py')
sos = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'database.create_database':stub, 'database.resident_notification_db':notifications}):
    spec.loader.exec_module(sos)

SCHEMA = r"""
CREATE TABLE residents(id INTEGER PRIMARY KEY, name TEXT, flat_number TEXT, status TEXT);
INSERT INTO residents VALUES(1,'Resident A','101','ACTIVE');
INSERT INTO residents VALUES(2,'Resident B','101','ACTIVE');
CREATE TABLE society_admins(id INTEGER PRIMARY KEY,role TEXT,account_status TEXT);
INSERT INTO society_admins VALUES(1,'SOCIETY_MANAGER','ACTIVE');
INSERT INTO society_admins VALUES(2,'SOCIETY_MANAGER','ACTIVE');
CREATE TABLE IF NOT EXISTS emergency_sos_requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_number TEXT NOT NULL UNIQUE,
            reporter_type TEXT NOT NULL,
            reporter_id INTEGER NOT NULL,
            reporter_name TEXT NOT NULL,
            reporter_phone TEXT,
            flat_number TEXT,
            emergency_type TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'HIGH',
            description TEXT NOT NULL,
            location TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'RAISED',
            assigned_staff_group TEXT,
            assigned_staff_id INTEGER,
            assigned_staff_name TEXT,
            assigned_by INTEGER,
            assigned_by_name TEXT,
            acknowledged_time TEXT,
            dispatched_time TEXT,
            arrived_time TEXT,
            resolution_notes TEXT,
            resolved_by INTEGER,
            resolved_by_name TEXT,
            resolved_time TEXT,
            cancellation_reason TEXT,
            cancelled_time TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            FOREIGN KEY (assigned_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL,
            FOREIGN KEY (resolved_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL
        );
CREATE TABLE IF NOT EXISTS emergency_sos_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sos_id INTEGER NOT NULL,
            action_type TEXT NOT NULL,
            old_status TEXT,
            new_status TEXT,
            action_details TEXT,
            actor_type TEXT NOT NULL,
            actor_id INTEGER,
            actor_name TEXT,
            attachment_path TEXT,
            event_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (sos_id)
                REFERENCES emergency_sos_requests(id)
                ON DELETE CASCADE
        );
"""


class EmergencySOSScopeTests(unittest.TestCase):
    connect = fixture.StaffProfileAttendanceScopeTests.connect
    sql = fixture.StaffProfileAttendanceScopeTests.sql
    map = fixture.StaffProfileAttendanceScopeTests.map
    reject_mapping = fixture.StaffProfileAttendanceScopeTests.reject_mapping

    def setUp(self):
        fixture.StaffProfileAttendanceScopeTests.setUp(self)
        with closing(self.connect()) as conn:
            conn.executescript(SCHEMA)
        self.map('residents',1,self.a)
        self.map('residents',2,self.b)
        self.sql("INSERT INTO sentinel_society_managers VALUES(?,1,'ACTIVE')",(self.a,))
        self.sql("INSERT INTO sentinel_society_managers VALUES(?,2,'ACTIVE')",(self.b,))
        p=patch.object(sos,'get_connection',self.connect)
        p.start();self.addCleanup(p.stop)
        p=patch.object(sos,'create_resident_notification',Mock())
        self.notify=p.start();self.addCleanup(p.stop)
        self.qa=self.create()
        session.set_current_society(self.b)
        self.qb=self.create(resident=2)
        session.set_current_society(self.a)
        self.notify.reset_mock()

    def create(self,resident=1):
        return sos.create_emergency_sos('RESIDENT',resident,'Resident '+str(resident),'MEDICAL','Urgent assistance','Flat 101',reporter_phone='123',flat_number='101',attachment_path='report.pdf')

    def assign(self,group='SECURITY',staff=None):
        return sos.assign_sos_staff(self.qa,group,staff or self.sa,1,'Manager A','Respond promptly')

    def dispatch(self):
        self.assign()
        return sos.update_staff_sos_status(self.qa,'SECURITY',self.sa,'DISPATCHED')

    def parallel(self,fn):
        def call(_):
            session.set_current_society(self.a)
            try:return fn()
            except ValueError:return 'DENIED'
            finally:session.clear_current_society()
        with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(call,range(2)))

    def test_lists_counts_and_dictionary_contracts(self):
        self.assertEqual([r['id'] for r in sos.get_all_emergency_sos()],[self.qa])
        self.assertEqual(len(sos.get_emergency_sos_by_id(self.qa)),28)
        self.assertEqual(len(sos.get_emergency_sos_history(self.qa)[0]),11)
        self.assertEqual(sos.get_emergency_sos_history(self.qa)[0]['attachment_path'],'report.pdf')
        self.assertEqual(sos.emergency_sos_counts(),{'ALL':1,'UNASSIGNED':1,'ACTIVE':0,'AWAITING_MANAGER':0,'RESOLVED':0,'CANCELLED':0,'CRITICAL':0,'TODAY':1})
        self.assertEqual([r['id'] for r in sos.get_reporter_emergency_sos('RESIDENT',1)],[self.qa])
        self.assertEqual(sos.get_assigned_staff_sos('SECURITY',self.sa),[])

    def test_foreign_reads_history_and_counts_hidden(self):
        with self.assertRaises(ValueError):sos.get_emergency_sos_by_id(self.qb)
        self.assertEqual(sos.get_emergency_sos_history(self.qb),[])
        self.assertEqual(sos.get_reporter_emergency_sos('RESIDENT',2),[])
        self.assertEqual(sos.emergency_sos_counts(reporter_type='RESIDENT',reporter_id=2)['ALL'],0)
        self.assertEqual(sos.emergency_sos_counts(staff_group='SECURITY',staff_id=self.sb)['ALL'],0)

    def test_all_search_or_branches_scoped(self):
        for field in ('request_number','reporter_name','flat_number','location','emergency_type','assigned_staff_name'):
            before=self.sql(f'SELECT {field} FROM emergency_sos_requests WHERE id=?',(self.qb,))[0][0]
            self.sql(f'UPDATE emergency_sos_requests SET {field}=? WHERE id=?',('FOREIGN_MARKER',self.qb))
            self.assertEqual(sos.get_all_emergency_sos(keyword='FOREIGN_MARKER'),[])
            self.sql(f'UPDATE emergency_sos_requests SET {field}=? WHERE id=?',(before,self.qb))

    def test_foreign_mutations_denied(self):
        calls=[lambda:sos.acknowledge_sos(self.qb,1),lambda:sos.assign_sos_staff(self.qb,'SECURITY',self.sa,1),
            lambda:sos.resolve_sos(self.qb,1,resolution_notes='Done'),lambda:sos.manager_cancel_sos(self.qb,1,reason='Cancel'),
            lambda:sos.cancel_reporter_sos(self.qb,'RESIDENT',2,'Cancel'),lambda:sos.update_staff_sos_status(self.qb,'SECURITY',self.sb,'DISPATCHED')]
        for call in calls:
            with self.assertRaises(PermissionError):call()
        self.notify.assert_not_called()
        self.assertEqual(self.sql('SELECT status FROM emergency_sos_requests WHERE id=?',(self.qb,)),[('RAISED',)])

    def test_foreign_reporter_and_foreign_manager_denied(self):
        with self.assertRaises(PermissionError):self.create(resident=2)
        with self.assertRaises(PermissionError):sos.acknowledge_sos(self.qa,2)
        with self.assertRaises(PermissionError):sos.assign_sos_staff(self.qa,'SECURITY',self.sa,2)
        with self.assertRaises(PermissionError):sos.manager_cancel_sos(self.qa,2,reason='Cancel')
        with self.assertRaises(PermissionError):sos.cancel_reporter_sos(self.qa,'RESIDENT',2,'Cancel')

    def test_foreign_worker_or_unmapped_worker_assignment_denied(self):
        for group,key,table in [('SECURITY',self.sb,'security_staff'),('SERVICE_STAFF',self.wb,'society_service_staff')]:
            with self.assertRaises(PermissionError):sos.assign_sos_staff(self.qa,group,key,1)
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='security_staff' AND record_key=?",(str(self.sa),))
        with self.assertRaises(PermissionError):self.assign()
        self.assertEqual(sos.get_emergency_sos_by_id(self.qa)['status'],'RAISED')

    def test_missing_context_fails_closed(self):
        session.clear_current_society()
        self.assertEqual(sos.get_all_emergency_sos(),[])
        self.assertEqual(sos.get_emergency_sos_history(self.qa),[])
        self.assertEqual(sos.get_active_sos_staff(),[])
        self.assertEqual(sos.emergency_sos_counts()['ALL'],0)
        with self.assertRaises(PermissionError):self.create()
        with self.assertRaises(PermissionError):sos.acknowledge_sos(self.qa,1)

    def test_inactive_society_fails_closed(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        self.assertEqual(sos.get_all_emergency_sos(),[])
        self.assertEqual(sos.get_active_sos_staff(),[])
        with self.assertRaises(PermissionError):self.create()
        with self.assertRaises(PermissionError):sos.manager_cancel_sos(self.qa,1,reason='Cancel')

    def test_manager_role_link_and_active_status_preserved(self):
        self.sql("UPDATE society_admins SET account_status='INACTIVE' WHERE id=1")
        with self.assertRaises(PermissionError):sos.acknowledge_sos(self.qa,1)
        self.sql("UPDATE society_admins SET account_status='ACTIVE',role='RESIDENT' WHERE id=1")
        with self.assertRaises(PermissionError):sos.acknowledge_sos(self.qa,1)
        self.sql("UPDATE society_admins SET role='SOCIETY_MANAGER' WHERE id=1")
        self.sql("UPDATE sentinel_society_managers SET status='INACTIVE' WHERE manager_id=1")
        with self.assertRaises(PermissionError):sos.acknowledge_sos(self.qa,1)

    def test_inactive_reporter_and_staff_cannot_act(self):
        self.sql("UPDATE residents SET status='INACTIVE' WHERE id=1")
        with self.assertRaises(PermissionError):self.create()
        with self.assertRaises(PermissionError):sos.cancel_reporter_sos(self.qa,'RESIDENT',1,'Cancel')
        self.sql("UPDATE residents SET status='ACTIVE' WHERE id=1")
        self.assign()
        self.sql("UPDATE security_staff SET status='INACTIVE' WHERE id=?",(self.sa,))
        with self.assertRaises(PermissionError):sos.update_staff_sos_status(self.qa,'SECURITY',self.sa,'DISPATCHED')
        self.assertEqual(sos.get_emergency_sos_by_id(self.qa)['status'],'ASSIGNED')

    def test_request_and_history_mapping_atomic(self):
        self.assertEqual(self.sql("SELECT society_id FROM sentinel_society_records WHERE table_name='emergency_sos_requests' AND record_key=?",(str(self.qa),))[0][0],self.a)
        history=sos.get_emergency_sos_history(self.qa)[0]['id']
        self.assertEqual(self.sql("SELECT society_id FROM sentinel_society_records WHERE table_name='emergency_sos_history' AND record_key=?",(str(history),))[0][0],self.a)

    def test_request_mapping_failure_rolls_back_and_does_not_notify(self):
        count=len(self.sql('SELECT id FROM emergency_sos_requests'))
        self.reject_mapping('emergency_sos_requests')
        with self.assertRaises(sqlite3.IntegrityError):self.create()
        self.assertEqual(len(self.sql('SELECT id FROM emergency_sos_requests')),count)
        self.notify.assert_not_called()

    def test_history_mapping_failure_rolls_back_request(self):
        count=len(self.sql('SELECT id FROM emergency_sos_requests'))
        self.reject_mapping('emergency_sos_history')
        with self.assertRaises(sqlite3.IntegrityError):self.create()
        self.assertEqual(len(self.sql('SELECT id FROM emergency_sos_requests')),count)
        self.notify.assert_not_called()

    def test_history_failure_rolls_back_status_assignment_and_cancellation(self):
        self.reject_mapping('emergency_sos_history')
        for call in [lambda:sos.acknowledge_sos(self.qa,1),lambda:self.assign(),lambda:sos.cancel_reporter_sos(self.qa,'RESIDENT',1,'Cancel')]:
            with self.assertRaises(sqlite3.IntegrityError):call()
            request=sos.get_emergency_sos_by_id(self.qa)
            self.assertEqual(request['status'],'RAISED')
            self.assertIsNone(request['assigned_staff_id'])
        self.notify.assert_not_called()

    def test_security_response_and_manager_closure_workflow(self):
        self.assertTrue(sos.acknowledge_sos(self.qa,1,'Manager A'))
        self.assertTrue(self.assign())
        self.assertTrue(sos.update_staff_sos_status(self.qa,'SECURITY',self.sa,'DISPATCHED'))
        self.assertTrue(sos.update_staff_sos_status(self.qa,'SECURITY',self.sa,'ARRIVED'))
        self.assertTrue(sos.update_staff_sos_status(self.qa,'SECURITY',self.sa,'RESOLUTION_SUBMITTED',notes='Help provided',attachment_path='response.jpg'))
        self.assertEqual(sos.emergency_sos_counts()['AWAITING_MANAGER'],1)
        self.assertTrue(sos.resolve_sos(self.qa,1,'Manager A','Closed after verification'))
        request=sos.get_emergency_sos_by_id(self.qa)
        self.assertEqual(request['status'],'RESOLVED')
        self.assertTrue(request['acknowledged_time']);self.assertTrue(request['dispatched_time']);self.assertTrue(request['arrived_time']);self.assertTrue(request['resolved_time'])
        self.assertEqual([r['action_type'] for r in sos.get_emergency_sos_history(self.qa)],['SOS_RAISED','SOS_ACKNOWLEDGED','STAFF_ASSIGNED','SOS_DISPATCHED','SOS_ARRIVED','SOS_RESOLUTION_SUBMITTED','SOS_RESOLVED'])

    def test_service_response_and_direct_active_closure_preserved(self):
        self.assign('SERVICE_STAFF',self.wa)
        sos.update_staff_sos_status(self.qa,'SERVICE_STAFF',self.wa,'DISPATCHED')
        self.assertTrue(sos.resolve_sos(self.qa,1,resolution_notes='Direct active closure'))
        self.assertEqual(sos.get_assigned_staff_sos('SERVICE_STAFF',self.wa,active_only=True),[])
        self.assertEqual([r['id'] for r in sos.get_assigned_staff_sos('SERVICE_STAFF',self.wa)],[self.qa])

    def test_original_reporter_cancellation_boundaries(self):
        self.assertTrue(sos.cancel_reporter_sos(self.qa,'RESIDENT',1,'False alarm'))
        self.assertEqual(sos.get_emergency_sos_by_id(self.qa)['cancellation_reason'],'False alarm')
        other=self.create()
        sos.acknowledge_sos(other,1)
        self.assertTrue(sos.cancel_reporter_sos(other,'RESIDENT',1,'False alarm'))
        assigned=self.create()
        sos.assign_sos_staff(assigned,'SECURITY',self.sa,1)
        with self.assertRaises(ValueError):sos.cancel_reporter_sos(assigned,'RESIDENT',1,'False alarm')

    def test_manager_cancellation_and_terminal_restrictions(self):
        self.dispatch()
        self.assertTrue(sos.manager_cancel_sos(self.qa,1,reason='Duplicate report'))
        request=sos.get_emergency_sos_by_id(self.qa)
        self.assertEqual(request['status'],'CANCELLED');self.assertTrue(request['cancelled_time'])
        with self.assertRaises(ValueError):sos.manager_cancel_sos(self.qa,1,reason='Again')
        with self.assertRaises(ValueError):sos.update_staff_sos_status(self.qa,'SECURITY',self.sa,'ARRIVED')
        with self.assertRaises(ValueError):sos.resolve_sos(self.qa,1,resolution_notes='Done')

    def test_wrong_staff_group_and_wrong_worker_denied(self):
        self.assign()
        with self.assertRaises(PermissionError):sos.update_staff_sos_status(self.qa,'SERVICE_STAFF',self.wa,'DISPATCHED')
        with self.assertRaises(PermissionError):sos.update_staff_sos_status(self.qa,'SECURITY',self.sb,'DISPATCHED')
        self.assertEqual(sos.get_emergency_sos_by_id(self.qa)['status'],'ASSIGNED')

    def test_transition_validation_and_resolution_notes_preserved(self):
        self.assign()
        with self.assertRaises(ValueError):sos.update_staff_sos_status(self.qa,'SECURITY',self.sa,'ARRIVED')
        with self.assertRaises(ValueError):sos.resolve_sos(self.qa,1,resolution_notes='Not yet active')
        sos.update_staff_sos_status(self.qa,'SECURITY',self.sa,'DISPATCHED')
        sos.update_staff_sos_status(self.qa,'SECURITY',self.sa,'ARRIVED')
        with self.assertRaises(ValueError):sos.update_staff_sos_status(self.qa,'SECURITY',self.sa,'RESOLUTION_SUBMITTED')

    def test_reassignment_retains_old_owned_staff_history(self):
        self.assign()
        self.assign('SERVICE_STAFF',self.wa)
        self.assertEqual(sos.get_assigned_staff_sos('SECURITY',self.sa),[])
        self.assertEqual([r['id'] for r in sos.get_assigned_staff_sos('SERVICE_STAFF',self.wa)],[self.qa])
        self.assertEqual(sum(r['action_type']=='STAFF_ASSIGNED' for r in sos.get_emergency_sos_history(self.qa)),2)
        with self.assertRaises(PermissionError):sos.update_staff_sos_status(self.qa,'SECURITY',self.sa,'DISPATCHED')

    def test_parallel_acknowledgement_only_once(self):
        results=self.parallel(lambda:sos.acknowledge_sos(self.qa,1))
        self.assertEqual(results.count(True),1);self.assertEqual(results.count('DENIED'),1)
        self.assertEqual(sum(r['action_type']=='SOS_ACKNOWLEDGED' for r in sos.get_emergency_sos_history(self.qa)),1)

    def test_parallel_dispatch_only_once(self):
        self.assign()
        results=self.parallel(lambda:sos.update_staff_sos_status(self.qa,'SECURITY',self.sa,'DISPATCHED'))
        self.assertEqual(results.count(True),1);self.assertEqual(results.count('DENIED'),1)
        self.assertEqual(sum(r['action_type']=='SOS_DISPATCHED' for r in sos.get_emergency_sos_history(self.qa)),1)

    def test_parallel_closure_only_once(self):
        self.dispatch()
        results=self.parallel(lambda:sos.resolve_sos(self.qa,1,resolution_notes='Done'))
        self.assertEqual(results.count(True),1);self.assertEqual(results.count('DENIED'),1)
        self.assertEqual(sum(r['action_type']=='SOS_RESOLVED' for r in sos.get_emergency_sos_history(self.qa)),1)

    def test_request_numbers_unique_between_societies_parallel_and_deletions(self):
        keys=self.parallel(self.create)
        self.assertEqual(len(set(keys)),2)
        numbers=[r[0] for r in self.sql('SELECT request_number FROM emergency_sos_requests')]
        self.assertEqual(len(numbers),len(set(numbers)))
        for number in numbers:self.assertRegex(number,r'^SOS-\d{8}-[A-F0-9]{32}$')
        self.sql('DELETE FROM emergency_sos_requests WHERE id=?',(keys[0],))
        key=self.create()
        self.assertNotIn(sos.get_emergency_sos_by_id(key)['request_number'],numbers)

    def test_foreign_or_unmapped_history_blocks_mutation(self):
        history=sos.get_emergency_sos_history(self.qa)[0]['id']
        self.map('emergency_sos_history',history,self.b)
        self.assertEqual(sos.get_emergency_sos_history(self.qa),[])
        with self.assertRaises(PermissionError):sos.acknowledge_sos(self.qa,1)
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='emergency_sos_history' AND record_key=?",(str(history),))
        with self.assertRaises(PermissionError):sos.manager_cancel_sos(self.qa,1,reason='Cancel')
        self.assertEqual(sos.get_emergency_sos_by_id(self.qa)['status'],'RAISED')

    def test_missing_request_or_reporter_ownership_hidden(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='emergency_sos_requests' AND record_key=?",(str(self.qa),))
        self.assertEqual(sos.get_all_emergency_sos(),[])
        self.assertEqual(sos.get_emergency_sos_history(self.qa),[])
        with self.assertRaises(PermissionError):sos.acknowledge_sos(self.qa,1)
        self.map('emergency_sos_requests',self.qa)
        self.map('residents',1,self.b)
        self.assertEqual(sos.get_all_emergency_sos(),[])
        with self.assertRaises(PermissionError):sos.manager_cancel_sos(self.qa,1,reason='Cancel')

    def test_foreign_assigned_parent_hides_request_and_denies_reassignment(self):
        self.sql("UPDATE emergency_sos_requests SET assigned_staff_group='SECURITY',assigned_staff_id=? WHERE id=?",(self.sb,self.qa))
        self.assertEqual(sos.get_all_emergency_sos(),[])
        self.assertEqual(sos.get_emergency_sos_history(self.qa),[])
        with self.assertRaises(PermissionError):self.assign()

    def test_foreign_historical_actor_hidden_and_not_ignored(self):
        self.assign('SERVICE_STAFF',self.wa)
        sos.update_staff_sos_status(self.qa,'SERVICE_STAFF',self.wa,'DISPATCHED')
        self.sql("UPDATE emergency_sos_history SET actor_id=? WHERE sos_id=? AND actor_type='SERVICE_STAFF'",(self.wb,self.qa))
        self.assertEqual(len(sos.get_emergency_sos_history(self.qa)),2)
        with self.assertRaises(PermissionError):sos.resolve_sos(self.qa,1,resolution_notes='Done')

    def test_active_worker_union_both_branches_scoped(self):
        workers=sos.get_active_sos_staff()
        self.assertEqual({(r['staff_group'],r['id']) for r in workers},{('SECURITY',self.sa),('SERVICE_STAFF',self.wa)})
        self.assertTrue(all(len(r)==5 for r in workers))
        self.sql("UPDATE society_service_staff SET status='INACTIVE' WHERE id=?",(self.wa,))
        self.assertEqual({(r['staff_group'],r['id']) for r in sos.get_active_sos_staff()},{('SECURITY',self.sa)})

    def test_unique_generic_staff_reporter_preserved_ambiguous_ids_denied(self):
        with self.assertRaises(PermissionError):sos.create_emergency_sos('SOCIETY_STAFF',self.sa,'Staff','FIRE','Fire detected','Gate')
        self.sql("INSERT INTO security_staff(id,name,phone,shift,status) VALUES(100,'Unique staff','123','DAY','ACTIVE')")
        self.map('security_staff',100)
        key=sos.create_emergency_sos('SOCIETY_STAFF',100,'Unique staff','FIRE','Fire detected','Gate')
        self.assertEqual([r['id'] for r in sos.get_reporter_emergency_sos('SOCIETY_STAFF',100)],[key])
        self.assertTrue(sos.cancel_reporter_sos(key,'SOCIETY_STAFF',100,'False alarm'))
        self.notify.assert_not_called()

    def test_generic_staff_id_cannot_claim_foreign_profile(self):
        self.sql("INSERT INTO security_staff(id,name,phone,shift,status) VALUES(100,'Foreign staff','123','DAY','ACTIVE')")
        self.map('security_staff',100,self.b)
        with self.assertRaises(PermissionError):sos.create_emergency_sos('SOCIETY_STAFF',100,'Supplied name','FIRE','Fire detected','Gate')

    def test_deleted_reporter_history_and_manager_cancellation_preserved(self):
        self.sql('DELETE FROM residents WHERE id=1')
        self.assertIsNotNone(sos.get_emergency_sos_by_id(self.qa))
        self.assertEqual(len(sos.get_emergency_sos_history(self.qa)),1)
        with self.assertRaises(PermissionError):sos.cancel_reporter_sos(self.qa,'RESIDENT',1,'Cancel')
        self.assertTrue(sos.manager_cancel_sos(self.qa,1,reason='Profile deleted'))

    def test_notification_failure_preserves_commit_and_correct_owner(self):
        self.notify.side_effect=RuntimeError('Offline')
        self.assertTrue(sos.acknowledge_sos(self.qa,1))
        self.assertEqual(sos.get_emergency_sos_by_id(self.qa)['status'],'ACKNOWLEDGED')
        self.assertEqual(self.notify.call_args.kwargs['resident_id'],1)

    def test_stale_notification_cannot_cross_societies(self):
        request=sos.get_emergency_sos_by_id(self.qa)
        session.set_current_society(self.b)
        self.assertIsNone(sos._resident_notification(request,'Title','Message'))
        self.notify.assert_not_called()

    def test_single_legacy_society_bridge_preserved(self):
        self.sql('DELETE FROM emergency_sos_requests WHERE id=?',(self.qb,))
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_society_managers WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        self.sql("DELETE FROM sentinel_society_records WHERE table_name IN ('emergency_sos_requests','emergency_sos_history')")
        self.assertEqual([r['id'] for r in sos.get_all_emergency_sos()],[self.qa])
        self.assertTrue(sos.acknowledge_sos(self.qa,1))
        self.assertEqual(len(sos.get_emergency_sos_history(self.qa)),2)

    def test_validation_status_filters_and_compatibility_aliases_preserved(self):
        self.assertIs(sos.raise_sos,sos.create_emergency_sos)
        self.assertIs(sos.assign_emergency_staff,sos.assign_sos_staff)
        self.assertIs(sos.get_sos_requests,sos.get_all_emergency_sos)
        self.assertIs(sos.get_my_sos_requests,sos.get_reporter_emergency_sos)
        with self.assertRaises(ValueError):sos.create_emergency_sos('RESIDENT',1,'A','FIRE','x','Gate')
        with self.assertRaises(ValueError):sos.create_emergency_sos('RESIDENT',1,'A','FIRE','Help now','')
        with self.assertRaises(ValueError):sos.resolve_sos(self.qa,1)
        with self.assertRaises(ValueError):sos.cancel_reporter_sos(self.qa,'RESIDENT',1)
        with self.assertRaises(ValueError):sos.get_all_emergency_sos(status='INVALID')
        self.assertEqual(sos.get_all_emergency_sos(status='RESOLVED'),[])
        self.assertEqual(sos.get_all_emergency_sos(priority='LOW'),[])


if __name__ == '__main__':
    unittest.main()
