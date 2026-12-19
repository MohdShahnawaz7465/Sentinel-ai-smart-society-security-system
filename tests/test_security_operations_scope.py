"""Gate, shift, incident and patrol isolation using disposable SQLite databases."""
import ast
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from database import society_session as session
import test_staff_profile_attendance_scope as fixture

gates = fixture.load('gate_shift_db')
patrol = fixture.load('incident_patrol_db')
ROOT = Path(__file__).resolve().parents[1]


class SecurityOperationsScopeTests(unittest.TestCase):
    connect = fixture.StaffProfileAttendanceScopeTests.connect
    sql = fixture.StaffProfileAttendanceScopeTests.sql
    map = fixture.StaffProfileAttendanceScopeTests.map
    reject_mapping = fixture.StaffProfileAttendanceScopeTests.reject_mapping

    def setUp(self):
        fixture.StaffProfileAttendanceScopeTests.setUp(self)
        for module in (gates, patrol):
            p = patch.object(module, 'get_connection', self.connect)
            p.start()
            self.addCleanup(p.stop)
        gates.create_gate_shift_tables()
        patrol.create_incident_patrol_tables()
        self.day = gates.datetime.now().strftime('%Y-%m-%d')
        self.ga = gates.add_security_gate('Gate A', 'Entrance A', 'Description A')
        self.sha = gates.assign_security_staff_shift(self.sa, self.ga, 'DAY', self.day, '08:00', '20:00')
        self.ia = patrol.report_security_incident(self.sa, 'Intrusion', 'Incident A', 'Description A', gate_id=self.ga)
        self.ra = patrol.add_patrol_route('Route A')
        self.ca = patrol.add_patrol_checkpoint(self.ra, 'Checkpoint A')
        self.pa = patrol.assign_staff_patrol(self.ra, self.sa, self.day, '08:00', '09:00')
        session.set_current_society(self.b)
        self.gb = gates.add_security_gate('Gate B', 'Entrance B', 'Description B')
        self.shb = gates.assign_security_staff_shift(self.sb, self.gb, 'DAY', self.day, '08:00', '20:00')
        self.ib = patrol.report_security_incident(self.sb, 'Intrusion', 'Incident B', 'Description B', gate_id=self.gb)
        self.rb = patrol.add_patrol_route('Route B')
        self.cb = patrol.add_patrol_checkpoint(self.rb, 'Checkpoint B')
        self.pb = patrol.assign_staff_patrol(self.rb, self.sb, self.day, '08:00', '09:00')
        session.set_current_society(self.a)

    def start(self):
        self.assertEqual(patrol.start_patrol(self.pa, self.sa)[0], 'STARTED')

    def test_lists_counts_and_tuple_contracts(self):
        self.assertEqual([r[0] for r in gates.get_security_gates()], [self.ga])
        self.assertEqual(len(gates.get_security_gate_by_id(self.ga)), 6)
        self.assertEqual([r[0] for r in gates.get_security_staff_shifts()], [self.sha])
        self.assertEqual(len(gates.get_shift_assignment_by_id(self.sha)), 16)
        self.assertEqual([r[0] for r in patrol.get_security_incidents()], [self.ia])
        self.assertEqual(len(patrol.get_security_incident_by_id(self.ia)), 17)
        self.assertEqual([r[0] for r in patrol.get_patrol_routes()], [self.ra])
        self.assertEqual(len(patrol.get_patrol_route_by_id(self.ra)), 7)
        self.assertEqual(len(patrol.get_patrol_checkpoints(self.ra)[0]), 8)
        self.assertEqual(len(patrol.get_patrol_assignment_by_id(self.pa)), 15)
        self.assertEqual(gates.gate_shift_counts(), {'GATES':1,'ACTIVE_GATES':1,'SHIFTS':1,'TODAY':1,'ON_DUTY':0,'COMPLETED':0,'ABSENT':0})
        self.assertEqual(patrol.incident_patrol_counts(), {'INCIDENTS':1,'ACTIVE_INCIDENTS':1,'CRITICAL_INCIDENTS':0,'TODAY_INCIDENTS':1,'PATROLS':1,'TODAY_PATROLS':1,'IN_PROGRESS':0,'COMPLETED':0,'MISSED':0})

    def test_search_every_or_branch_is_scoped(self):
        self.assertEqual(gates.get_security_gates(keyword='B'), [])
        self.assertEqual(gates.get_security_staff_shifts(keyword='B'), [])
        self.assertEqual(patrol.get_security_incidents(keyword='B'), [])
        self.assertEqual(patrol.get_patrol_routes(keyword='B'), [])
        self.assertEqual(patrol.get_patrol_assignments(keyword='B'), [])

    def test_foreign_reads_and_progress_hidden(self):
        for fn, key in ((gates.get_security_gate_by_id,self.gb),(gates.get_shift_assignment_by_id,self.shb),(patrol.get_security_incident_by_id,self.ib),(patrol.get_patrol_route_by_id,self.rb),(patrol.get_patrol_assignment_by_id,self.pb)):
            self.assertIsNone(fn(key))
        self.assertEqual(patrol.get_patrol_checkpoints(self.rb), [])
        self.assertEqual(patrol.get_patrol_checkpoint_logs(self.pb), [])
        self.assertEqual(patrol.patrol_progress(self.pb), {'TOTAL':0,'CHECKED':0,'PERCENT':0})

    def test_foreign_mutations_denied(self):
        calls = [(gates.update_security_gate,(self.gb,'Changed')), (gates.update_security_gate_status,(self.gb,'INACTIVE')),
            (gates.delete_security_gate,(self.gb,)), (gates.update_shift_status,(self.shb,'CANCELLED')), (gates.delete_shift_assignment,(self.shb,)),
            (gates.update_shift_assignment,(self.shb,self.ga,'DAY',self.day,'08:00','20:00')),
            (patrol.update_incident_status,(self.ib,'CLOSED')), (patrol.delete_security_incident,(self.ib,)),
            (patrol.update_patrol_route,(self.rb,'Changed')), (patrol.delete_patrol_route,(self.rb,)),
            (patrol.update_patrol_checkpoint,(self.cb,'Changed','',1)), (patrol.delete_patrol_checkpoint,(self.cb,)),
            (patrol.update_patrol_status,(self.pb,'CANCELLED')), (patrol.delete_patrol_assignment,(self.pb,))]
        for fn,args in calls:
            with self.subTest(fn=fn.__name__):self.assertFalse(fn(*args))
        self.assertEqual(gates.check_in_security_staff(self.shb), ('NOT_FOUND',None))
        self.assertEqual(gates.check_out_security_staff(self.shb), ('NOT_FOUND',None))
        self.assertEqual(patrol.start_patrol(self.pb,self.sb), ('NOT_AUTHORIZED',None))
        self.assertEqual(patrol.complete_patrol(self.pb,self.sb), ('NOT_AUTHORIZED',None))
        self.assertEqual(patrol.log_patrol_checkpoint(self.pb,self.cb,self.sb), ('NOT_AUTHORIZED',None))

    def test_foreign_parents_and_supplied_incident_names_denied(self):
        for fn,args in [(gates.assign_security_staff_shift,(self.sb,self.ga,'NIGHT',self.day,'20:00','08:00')),
            (gates.assign_security_staff_shift,(self.sa,self.gb,'NIGHT',self.day,'20:00','08:00')),
            (patrol.add_patrol_checkpoint,(self.rb,'Foreign')), (patrol.assign_staff_patrol,(self.rb,self.sa,self.day,'10:00','11:00')),
            (patrol.assign_staff_patrol,(self.ra,self.sb,self.day,'10:00','11:00'))]:
            with self.subTest(fn=fn.__name__), self.assertRaises(PermissionError):fn(*args)
        with self.assertRaises(PermissionError):patrol.report_security_incident(self.sb,'X','X','X',staff_name='Supplied')
        with self.assertRaises(PermissionError):patrol.report_security_incident(self.sa,'X','X','X',gate_id=self.gb,gate_name='Supplied')
        with self.assertRaises(PermissionError):gates.update_shift_assignment(self.sha,self.gb,'DAY',self.day,'08:00','20:00')
        self.assertEqual(gates.get_shift_assignment_by_id(self.sha)[3], self.ga)

    def test_missing_context_denies_reads_and_writes(self):
        session.clear_current_society()
        self.assertEqual(gates.get_security_gates(), [])
        self.assertEqual(gates.get_security_staff_shifts(), [])
        self.assertEqual(patrol.get_security_incidents(), [])
        self.assertEqual(patrol.get_patrol_routes(), [])
        self.assertEqual(patrol.get_patrol_assignments(), [])
        self.assertEqual(gates.get_security_staff_gate_access(self.sa), ('NO_SHIFT',None))
        self.assertFalse(gates.update_shift_status(self.sha,'CANCELLED'))
        with self.assertRaises(PermissionError):gates.add_security_gate('No context')
        with self.assertRaises(PermissionError):patrol.report_security_incident(None,'X','X','X')
        with self.assertRaises(PermissionError):patrol.add_patrol_route('No context')

    def test_inactive_society_fails_closed(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?", (self.a,))
        self.assertEqual(gates.get_security_gates(), [])
        self.assertEqual(patrol.get_patrol_assignments(), [])
        self.assertEqual(gates.check_in_security_staff(self.sha), ('NOT_FOUND',None))
        self.assertEqual(patrol.start_patrol(self.pa,self.sa), ('NOT_AUTHORIZED',None))
        with self.assertRaises(PermissionError):patrol.add_patrol_checkpoint(self.ra,'X')

    def test_new_records_mapped_atomically(self):
        for table,key in [('security_gates',self.ga),('security_staff_shifts',self.sha),('security_incidents',self.ia),('patrol_routes',self.ra),('patrol_checkpoints',self.ca),('patrol_assignments',self.pa)]:
            self.assertEqual(self.sql('SELECT society_id FROM sentinel_society_records WHERE table_name=? AND record_key=?',(table,str(key)))[0][0], self.a)
        self.start()
        status,key=patrol.log_patrol_checkpoint(self.pa,self.ca,self.sa)
        self.assertEqual(status,'LOGGED')
        self.assertEqual(self.sql("SELECT society_id FROM sentinel_society_records WHERE table_name='patrol_checkpoint_logs' AND record_key=?",(str(key),))[0][0],self.a)

    def test_gate_mapping_failure_rolls_back(self):
        self.reject_mapping('security_gates')
        with self.assertRaises(sqlite3.IntegrityError):gates.add_security_gate('Rollback')
        self.assertEqual(self.sql("SELECT id FROM security_gates WHERE gate_name='Rollback'"), [])

    def test_shift_mapping_failure_rolls_back(self):
        self.reject_mapping('security_staff_shifts')
        with self.assertRaises(sqlite3.IntegrityError):gates.assign_security_staff_shift(self.sa,self.ga,'NIGHT',self.day,'20:00','08:00')
        self.assertEqual(self.sql("SELECT id FROM security_staff_shifts WHERE shift_name='NIGHT'"), [])

    def test_incident_mapping_failure_rolls_back(self):
        self.reject_mapping('security_incidents')
        with self.assertRaises(sqlite3.IntegrityError):patrol.report_security_incident(self.sa,'X','Rollback','X')
        self.assertEqual(self.sql("SELECT id FROM security_incidents WHERE title='Rollback'"), [])

    def test_route_and_checkpoint_mapping_failure_roll_back(self):
        self.reject_mapping('patrol_routes')
        with self.assertRaises(sqlite3.IntegrityError):patrol.add_patrol_route('Rollback')
        self.assertEqual(self.sql("SELECT id FROM patrol_routes WHERE route_name='Rollback'"), [])
        self.sql('DROP TRIGGER reject_mapping')
        self.reject_mapping('patrol_checkpoints')
        with self.assertRaises(sqlite3.IntegrityError):patrol.add_patrol_checkpoint(self.ra,'Rollback')
        self.assertEqual(self.sql("SELECT id FROM patrol_checkpoints WHERE checkpoint_name='Rollback'"), [])

    def test_assignment_and_log_mapping_failure_roll_back(self):
        self.reject_mapping('patrol_assignments')
        with self.assertRaises(sqlite3.IntegrityError):patrol.assign_staff_patrol(self.ra,self.sa,self.day,'10:00','11:00')
        self.assertEqual(self.sql("SELECT id FROM patrol_assignments WHERE start_time='10:00'"), [])
        self.sql('DROP TRIGGER reject_mapping')
        self.start()
        self.reject_mapping('patrol_checkpoint_logs')
        with self.assertRaises(sqlite3.IntegrityError):patrol.log_patrol_checkpoint(self.pa,self.ca,self.sa)
        self.assertEqual(self.sql('SELECT id FROM patrol_checkpoint_logs WHERE assignment_id=?',(self.pa,)), [])

    def test_check_in_out_and_gate_authorization_contract(self):
        self.assertEqual(gates.check_out_security_staff(self.sha), ('NOT_CHECKED_IN',None))
        self.assertEqual(gates.get_security_staff_gate_access(self.sa)[0], 'CHECK_IN_REQUIRED')
        status,time=gates.check_in_security_staff(self.sha)
        self.assertEqual(status,'CHECKED_IN');self.assertTrue(time)
        self.assertEqual(gates.check_in_security_staff(self.sha), ('ALREADY_CHECKED_IN',time))
        self.assertTrue(gates.security_staff_can_operate_gate(self.sa))
        status,out=gates.check_out_security_staff(self.sha)
        self.assertEqual(status,'CHECKED_OUT')
        self.assertEqual(gates.check_out_security_staff(self.sha), ('ALREADY_CHECKED_OUT',out))
        self.assertEqual(gates.get_security_staff_gate_access(self.sa)[0], 'SHIFT_COMPLETED')

    def parallel(self, fn):
        def call(_):
            session.set_current_society(self.a)
            try:return fn()
            finally:session.clear_current_society()
        with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(call,range(2)))

    def test_parallel_check_in_and_out_only_once(self):
        results=self.parallel(lambda:gates.check_in_security_staff(self.sha))
        self.assertEqual(sorted(x[0] for x in results), ['ALREADY_CHECKED_IN','CHECKED_IN'])
        results=self.parallel(lambda:gates.check_out_security_staff(self.sha))
        self.assertEqual(sorted(x[0] for x in results), ['ALREADY_CHECKED_OUT','CHECKED_OUT'])

    def test_parallel_shift_assignment_only_once(self):
        def assign():
            try:return gates.assign_security_staff_shift(self.sa,self.ga,'NIGHT',self.day,'20:00','08:00')
            except ValueError:return 'DUPLICATE'
        results=self.parallel(assign)
        self.assertEqual(results.count('DUPLICATE'),1)
        self.assertEqual(len(self.sql("SELECT id FROM security_staff_shifts WHERE shift_name='NIGHT'")),1)

    def test_duplicate_shift_validation_and_exclusion_preserved(self):
        self.assertTrue(gates.assignment_conflict(self.sa,self.day,'day'))
        self.assertFalse(gates.assignment_conflict(self.sa,self.day,'DAY',self.sha))
        with self.assertRaises(ValueError):gates.assign_security_staff_shift(self.sa,self.ga,'DAY',self.day,'08:00','20:00')
        self.assertTrue(gates.update_shift_assignment(self.sha,self.ga,'DAY',self.day,'09:00','21:00'))

    def test_inactive_profile_gate_route_denies_operations(self):
        self.sql("UPDATE security_staff SET status='INACTIVE' WHERE id=?",(self.sa,))
        self.assertEqual(gates.check_in_security_staff(self.sha), ('NOT_FOUND',None))
        self.assertEqual(patrol.start_patrol(self.pa,self.sa), ('NOT_AUTHORIZED',None))
        self.sql("UPDATE security_staff SET status='ACTIVE' WHERE id=?",(self.sa,))
        gates.check_in_security_staff(self.sha)
        self.sql("UPDATE security_gates SET status='INACTIVE' WHERE id=?",(self.ga,))
        self.assertFalse(gates.security_staff_can_operate_gate(self.sa))
        self.sql("UPDATE patrol_routes SET status='INACTIVE' WHERE id=?",(self.ra,))
        self.assertEqual(patrol.start_patrol(self.pa,self.sa), ('NOT_AUTHORIZED',None))

    def test_pending_checkpoints_and_patrol_contract_preserved(self):
        self.assertEqual(patrol.log_patrol_checkpoint(self.pa,self.ca,self.sa), ('PATROL_NOT_ACTIVE',None))
        self.start()
        self.assertEqual(patrol.start_patrol(self.pa,self.sa)[0],'ALREADY_STARTED')
        self.assertEqual(patrol.complete_patrol(self.pa,self.sa), ('CHECKPOINTS_PENDING',{'TOTAL':1,'CHECKED':0,'PERCENT':0}))
        self.assertEqual(patrol.log_patrol_checkpoint(self.pa,self.ca,self.sa,'ISSUE_FOUND','Observed')[0], 'LOGGED')
        self.assertEqual(len(patrol.get_patrol_checkpoint_logs(self.pa)[0]),10)
        self.assertEqual(patrol.patrol_progress(self.pa), {'TOTAL':1,'CHECKED':1,'PERCENT':100})
        self.assertEqual(patrol.complete_patrol(self.pa,self.sa)[0],'COMPLETED')
        self.assertEqual(patrol.complete_patrol(self.pa,self.sa), ('PATROL_NOT_ACTIVE',None))

    def test_parallel_patrol_start_complete_only_once(self):
        results=self.parallel(lambda:patrol.start_patrol(self.pa,self.sa))
        self.assertEqual(sorted(x[0] for x in results), ['ALREADY_STARTED','STARTED'])
        patrol.log_patrol_checkpoint(self.pa,self.ca,self.sa)
        results=self.parallel(lambda:patrol.complete_patrol(self.pa,self.sa))
        self.assertEqual(sorted(x[0] for x in results), ['COMPLETED','PATROL_NOT_ACTIVE'])

    def test_duplicate_checkpoint_logging_preserved(self):
        self.start()
        patrol.log_patrol_checkpoint(self.pa,self.ca,self.sa)
        with self.assertRaises(sqlite3.IntegrityError):patrol.log_patrol_checkpoint(self.pa,self.ca,self.sa)
        self.assertEqual(len(patrol.get_patrol_checkpoint_logs(self.pa)),1)

    def test_foreign_checkpoint_or_wrong_guard_rejected(self):
        self.start()
        self.assertEqual(patrol.log_patrol_checkpoint(self.pa,self.cb,self.sa), ('INVALID_CHECKPOINT',None))
        self.assertEqual(patrol.log_patrol_checkpoint(self.pa,self.ca,self.sb), ('NOT_AUTHORIZED',None))
        self.assertEqual(patrol.complete_patrol(self.pa,self.sb), ('NOT_AUTHORIZED',None))

    def test_foreign_checkpoint_cannot_bypass_pending_completion(self):
        self.start()
        self.map('patrol_checkpoints',self.ca,self.b)
        self.assertEqual(patrol.get_patrol_checkpoints(self.ra), [])
        with self.assertRaises(PermissionError):patrol.complete_patrol(self.pa,self.sa)
        self.assertEqual(self.sql('SELECT status FROM patrol_assignments WHERE id=?',(self.pa,))[0][0],'IN_PROGRESS')

    def test_unmapped_checkpoint_cannot_bypass_pending_completion(self):
        self.start()
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='patrol_checkpoints' AND record_key=?",(str(self.ca),))
        with self.assertRaises(PermissionError):patrol.complete_patrol(self.pa,self.sa)

    def test_foreign_log_cannot_bypass_pending_completion(self):
        self.start()
        _,key=patrol.log_patrol_checkpoint(self.pa,self.ca,self.sa)
        self.map('patrol_checkpoint_logs',key,self.b)
        self.assertEqual(patrol.get_patrol_checkpoint_logs(self.pa), [])
        with self.assertRaises(PermissionError):patrol.complete_patrol(self.pa,self.sa)

    def test_inactive_checkpoint_log_does_not_count_for_active_one(self):
        self.start()
        patrol.log_patrol_checkpoint(self.pa,self.ca,self.sa)
        patrol.update_patrol_checkpoint(self.ca,'Checkpoint A','',1,status='INACTIVE')
        patrol.add_patrol_checkpoint(self.ra,'New active checkpoint')
        self.assertEqual(patrol.patrol_progress(self.pa), {'TOTAL':1,'CHECKED':0,'PERCENT':0})
        self.assertEqual(patrol.complete_patrol(self.pa,self.sa)[0],'CHECKPOINTS_PENDING')

    def test_missing_parent_or_child_mapping_and_mixed_owners_hidden(self):
        self.map('security_gates',self.ga,self.b)
        self.assertIsNone(gates.get_shift_assignment_by_id(self.sha))
        self.assertIsNone(patrol.get_security_incident_by_id(self.ia))
        self.assertEqual(gates.check_in_security_staff(self.sha), ('NOT_FOUND',None))
        self.map('security_gates',self.ga,self.a)
        self.map('patrol_routes',self.ra,self.b)
        self.assertIsNone(patrol.get_patrol_assignment_by_id(self.pa))
        self.assertEqual(patrol.get_patrol_checkpoints(self.ra), [])

    def test_unmapped_operation_hidden_with_multiple_societies(self):
        for table,key in [('security_staff_shifts',self.sha),('security_incidents',self.ia),('patrol_assignments',self.pa)]:
            self.sql('DELETE FROM sentinel_society_records WHERE table_name=? AND record_key=?',(table,str(key)))
        self.assertEqual(gates.get_security_staff_shifts(), [])
        self.assertEqual(patrol.get_security_incidents(), [])
        self.assertEqual(patrol.get_patrol_assignments(), [])
        self.assertFalse(gates.delete_shift_assignment(self.sha))

    def test_hidden_duplicate_shift_is_not_adopted(self):
        self.map('security_staff_shifts',self.sha,self.b)
        with self.assertRaises(PermissionError):gates.assign_security_staff_shift(self.sa,self.ga,'DAY',self.day,'08:00','20:00')
        self.assertEqual(self.sql("SELECT society_id FROM sentinel_society_records WHERE table_name='security_staff_shifts' AND record_key=?",(str(self.sha),))[0][0],self.b)

    def test_foreign_cascade_or_set_null_children_block_delete(self):
        self.start()
        _,key=patrol.log_patrol_checkpoint(self.pa,self.ca,self.sa)
        self.map('patrol_checkpoint_logs',key,self.b)
        with self.assertRaises(PermissionError):patrol.delete_patrol_assignment(self.pa)
        with self.assertRaises(PermissionError):patrol.delete_patrol_checkpoint(self.ca)
        self.assertEqual(len(self.sql('SELECT id FROM patrol_checkpoint_logs WHERE id=?',(key,))),1)
        self.assertTrue(gates.delete_shift_assignment(self.sha))
        self.map('security_incidents',self.ia,self.b)
        with self.assertRaises(PermissionError):gates.delete_security_gate(self.ga)
        self.assertEqual(self.sql('SELECT gate_id FROM security_incidents WHERE id=?',(self.ia,))[0][0],self.ga)

    def test_delete_cleans_owned_cascade_maps(self):
        self.start()
        _,key=patrol.log_patrol_checkpoint(self.pa,self.ca,self.sa)
        self.assertTrue(patrol.delete_patrol_assignment(self.pa))
        self.assertEqual(self.sql('SELECT id FROM patrol_checkpoint_logs WHERE id=?',(key,)), [])
        self.assertEqual(self.sql("SELECT record_key FROM sentinel_society_records WHERE table_name IN ('patrol_assignments','patrol_checkpoint_logs') AND society_id=?",(self.a,)), [])

    def test_delete_mapping_failure_restores_rows(self):
        self.sql("CREATE TRIGGER reject_delete BEFORE DELETE ON sentinel_society_records WHEN OLD.table_name='security_incidents' BEGIN SELECT RAISE(ABORT,'mapping failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):patrol.delete_security_incident(self.ia)
        self.assertIsNotNone(patrol.get_security_incident_by_id(self.ia))

    def test_incident_system_and_historical_names_preserved(self):
        key=patrol.report_security_incident(None,'System','System event','Description')
        self.assertEqual(patrol.get_security_incident_by_id(key)[2], 'System')
        self.assertTrue(patrol.update_incident_status(self.ia,'RESOLVED','Manager','Fixed'))
        row=patrol.get_security_incident_by_id(self.ia)
        self.assertEqual(row[11],'RESOLVED');self.assertEqual(row[15],'Fixed');self.assertTrue(row[16])
        self.assertTrue(gates.delete_shift_assignment(self.sha))
        self.assertTrue(gates.delete_security_gate(self.ga))
        row=patrol.get_security_incident_by_id(self.ia)
        self.assertIsNone(row[3]);self.assertEqual(row[4],'Gate A')

    def test_legacy_single_society_bridge_preserved(self):
        session.set_current_society(self.b)
        patrol.delete_patrol_assignment(self.pb)
        patrol.delete_patrol_route(self.rb)
        patrol.delete_security_incident(self.ib)
        gates.delete_shift_assignment(self.shb)
        gates.delete_security_gate(self.gb)
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        session.set_current_society(self.a)
        self.sql("DELETE FROM sentinel_society_records WHERE table_name IN ('security_staff_shifts','patrol_assignments','patrol_checkpoints') AND society_id=?",(self.a,))
        self.assertIsNotNone(gates.get_shift_assignment_by_id(self.sha))
        self.assertEqual(gates.check_in_security_staff(self.sha)[0],'CHECKED_IN')
        self.start()
        patrol.log_patrol_checkpoint(self.pa,self.ca,self.sa)
        self.assertEqual(patrol.complete_patrol(self.pa,self.sa)[0],'COMPLETED')

    def test_validation_and_cancelled_status_preserved(self):
        with self.assertRaises(ValueError):gates.add_security_gate('')
        with self.assertRaises(ValueError):patrol.add_patrol_route('Route',estimated_minutes=0)
        with self.assertRaises(ValueError):patrol.add_patrol_checkpoint(self.ra,'Checkpoint',sequence_number=0)
        with self.assertRaises(ValueError):patrol.report_security_incident(self.sa,'X','','X')
        gates.update_shift_status(self.sha,'CANCELLED')
        self.assertEqual(gates.check_in_security_staff(self.sha), ('CANCELLED',None))
        patrol.update_patrol_status(self.pa,'CANCELLED')
        self.assertEqual(patrol.start_patrol(self.pa,self.sa), ('CANCELLED',None))

    def test_patrol_route_names_are_unique_per_society(self):
        # Duplicate name in society A should be rejected.
        with self.assertRaises(ValueError):
            patrol.add_patrol_route('Route A')

        # The same route name should be allowed in society B.
        session.set_current_society(self.b)
        route_b = patrol.add_patrol_route('Route A')
        self.assertTrue(route_b)

        # Duplicate name in society B should be rejected too.
        with self.assertRaises(ValueError):
            patrol.add_patrol_route('Route A')

        session.set_current_society(self.a)


if __name__ == '__main__':
    unittest.main()
