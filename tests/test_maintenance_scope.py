"""Maintenance security regression tests; all databases are disposable."""
import ast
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
from database.staff_work_scope import _owner_condition

ROOT = Path(__file__).resolve().parents[1]
stub = types.ModuleType('database.create_database')
stub.get_connection = lambda: (_ for _ in ()).throw(AssertionError('Live database blocked'))
notifications = types.ModuleType('database.resident_notification_db')
notifications.create_resident_notification = Mock()
spec = importlib.util.spec_from_file_location('isolated_maintenance', ROOT/'database/maintenance_db.py')
maintenance = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'database.create_database':stub, 'database.resident_notification_db':notifications}):
    spec.loader.exec_module(maintenance)

SCHEMA = r"""
CREATE TABLE residents(id INTEGER PRIMARY KEY, name TEXT, flat_number TEXT, block TEXT, status TEXT);
INSERT INTO residents VALUES(1,'Resident A','101','A','ACTIVE');
INSERT INTO residents VALUES(2,'Resident B','101','B','ACTIVE');
CREATE TABLE society_admins(id INTEGER PRIMARY KEY, role TEXT, account_status TEXT);
INSERT INTO society_admins VALUES(1,'SOCIETY_MANAGER','ACTIVE');
INSERT INTO society_admins VALUES(2,'SOCIETY_MANAGER','ACTIVE');
CREATE TABLE IF NOT EXISTS maintenance_bills(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            resident_id INTEGER NOT NULL,
            resident_name TEXT,
            flat_number TEXT NOT NULL,
            billing_month TEXT NOT NULL,
            bill_number TEXT NOT NULL UNIQUE,
            maintenance_amount REAL NOT NULL DEFAULT 0,
            water_amount REAL NOT NULL DEFAULT 0,
            parking_amount REAL NOT NULL DEFAULT 0,
            late_fee REAL NOT NULL DEFAULT 0,
            other_amount REAL NOT NULL DEFAULT 0,
            total_amount REAL NOT NULL DEFAULT 0,
            paid_amount REAL NOT NULL DEFAULT 0,
            balance_amount REAL NOT NULL DEFAULT 0,
            due_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'DRAFT',
            notes TEXT,
            issued_by INTEGER,
            issued_by_name TEXT,
            issued_time TEXT,
            paid_time TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            FOREIGN KEY (resident_id)
                REFERENCES residents(id)
                ON DELETE CASCADE,
            FOREIGN KEY (issued_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL,
            UNIQUE(resident_id, billing_month)
        );
CREATE TABLE IF NOT EXISTS maintenance_payments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bill_id INTEGER NOT NULL,
            resident_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            payment_method TEXT NOT NULL,
            transaction_reference TEXT,
            proof_path TEXT,
            resident_notes TEXT,
            payment_status TEXT NOT NULL DEFAULT 'SUBMITTED',
            submitted_time TEXT DEFAULT (datetime('now', 'localtime')),
            verified_by INTEGER,
            verified_by_name TEXT,
            verified_time TEXT,
            rejection_reason TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            FOREIGN KEY (bill_id)
                REFERENCES maintenance_bills(id)
                ON DELETE CASCADE,
            FOREIGN KEY (resident_id)
                REFERENCES residents(id)
                ON DELETE CASCADE,
            FOREIGN KEY (verified_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL
        );
CREATE TABLE IF NOT EXISTS maintenance_bill_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bill_id INTEGER NOT NULL,
            payment_id INTEGER,
            action_type TEXT NOT NULL,
            old_status TEXT,
            new_status TEXT,
            action_details TEXT,
            actor_type TEXT NOT NULL,
            actor_id INTEGER,
            actor_name TEXT,
            event_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (bill_id)
                REFERENCES maintenance_bills(id)
                ON DELETE CASCADE,
            FOREIGN KEY (payment_id)
                REFERENCES maintenance_payments(id)
                ON DELETE SET NULL
        );
"""


class MaintenanceScopeTests(unittest.TestCase):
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
        p=patch.object(maintenance,'get_connection',self.connect)
        p.start();self.addCleanup(p.stop)
        p=patch.object(maintenance,'create_resident_notification',Mock())
        self.notify=p.start();self.addCleanup(p.stop)
        self.ba=self.create()
        self.da=self.create(month='2026-11',issue=False)
        self.pay_a=maintenance.submit_maintenance_payment(self.ba,1,40,'UPI','A-REF')
        session.set_current_society(self.b)
        self.bb=self.create(resident=2,manager=2)
        self.db=self.create(resident=2,manager=2,month='2026-11',issue=False)
        self.pay_b=maintenance.submit_maintenance_payment(self.bb,2,40,'UPI','B-REF')
        session.set_current_society(self.a)
        self.notify.reset_mock()

    def create(self,resident=1,manager=1,month='2026-10',issue=True,amount=100,due='2099-12-31'):
        return maintenance.create_maintenance_bill(resident,month,due,amount,manager_id=manager,issue_immediately=issue)

    def parallel(self,fn):
        def call(_):
            session.set_current_society(self.a)
            try:return fn()
            except ValueError:return 'DENIED'
            finally:session.clear_current_society()
        with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(call,range(2)))

    def test_bill_payment_history_and_count_contracts(self):
        rows=maintenance.get_all_maintenance_bills()
        self.assertEqual({r['id'] for r in rows},{self.ba,self.da})
        self.assertEqual(len(rows[0]),23)
        self.assertEqual([r['id'] for r in maintenance.get_resident_maintenance_bills(1)],[self.ba])
        self.assertEqual([r['id'] for r in maintenance.get_bill_payments(self.ba)],[self.pay_a])
        self.assertEqual(len(maintenance.get_bill_payments(self.ba)[0]),16)
        self.assertEqual(len(maintenance.get_pending_maintenance_payments()[0]),22)
        self.assertEqual(len(maintenance.get_maintenance_bill_history(self.ba)[0]),11)
        self.assertEqual(maintenance.maintenance_counts(), {'ALL':2,'DRAFT':1,'ISSUED':1,'PARTIALLY_PAID':0,'PAID':0,'OVERDUE':0,'CANCELLED':0,'PENDING_PAYMENTS':1,'TOTAL_BILLED':200.0,'TOTAL_PAID':0.0,'TOTAL_BALANCE':200.0})
        self.assertEqual(maintenance.maintenance_counts(1)['ALL'],1)

    def test_foreign_reads_and_resident_counts_hidden(self):
        with self.assertRaises(ValueError):maintenance.get_maintenance_bill_by_id(self.bb)
        self.assertEqual(maintenance.get_resident_maintenance_bills(2),[])
        self.assertEqual(maintenance.get_bill_payments(self.bb),[])
        self.assertEqual(maintenance.get_maintenance_bill_history(self.bb),[])
        self.assertEqual(maintenance.maintenance_counts(2)['ALL'],0)
        self.assertEqual([r['id'] for r in maintenance.get_pending_maintenance_payments()],[self.pay_a])

    def test_all_search_or_branches_are_scoped(self):
        for field in ('resident_name','flat_number','bill_number','billing_month'):
            before=self.sql(f'SELECT {field} FROM maintenance_bills WHERE id=?',(self.bb,))[0][0]
            self.sql(f'UPDATE maintenance_bills SET {field}=? WHERE id=?',('FOREIGN_MARKER',self.bb))
            self.assertEqual(maintenance.get_all_maintenance_bills(keyword='FOREIGN_MARKER'),[])
            self.sql(f'UPDATE maintenance_bills SET {field}=? WHERE id=?',(before,self.bb))

    def test_foreign_mutations_denied(self):
        calls=[lambda:maintenance.update_draft_bill(self.db,'2099-12-31',100,manager_id=1),
            lambda:maintenance.issue_bill(self.db,1),lambda:maintenance.submit_maintenance_payment(self.bb,2,20,'UPI'),
            lambda:maintenance.review_maintenance_payment(self.pay_b,True,1),
            lambda:maintenance.cancel_maintenance_bill(self.bb,1,reason='Cancel'),lambda:maintenance.delete_draft_bill(self.db)]
        for call in calls:
            with self.assertRaises(PermissionError):call()
        self.notify.assert_not_called()
        self.assertEqual(self.sql('SELECT status FROM maintenance_bills WHERE id=?',(self.bb,)),[('ISSUED',)])

    def test_foreign_resident_creation_and_wrong_resident_payment_denied(self):
        with self.assertRaises(PermissionError):self.create(resident=2,month='2026-12')
        with self.assertRaises(PermissionError):maintenance.submit_maintenance_payment(self.ba,2,20,'UPI')
        self.sql("INSERT INTO residents VALUES(3,'Other A','102','A','ACTIVE')")
        self.map('residents',3)
        with self.assertRaises(PermissionError):maintenance.submit_maintenance_payment(self.ba,3,20,'UPI')

    def test_manager_link_status_and_role_checks(self):
        with self.assertRaises(PermissionError):self.create(manager=2,month='2026-12')
        with self.assertRaises(PermissionError):maintenance.review_maintenance_payment(self.pay_a,True,2)
        for query in ["UPDATE society_admins SET account_status='INACTIVE' WHERE id=1", "UPDATE society_admins SET role='RESIDENT' WHERE id=1", "DELETE FROM sentinel_society_managers WHERE manager_id=1"]:
            self.sql(query)
            with self.assertRaises(PermissionError):maintenance.issue_bill(self.da,1)
            self.sql("UPDATE society_admins SET account_status='ACTIVE',role='SOCIETY_MANAGER' WHERE id=1")

    def test_missing_context_fails_closed(self):
        session.clear_current_society()
        self.assertEqual(maintenance.get_all_maintenance_bills(),[])
        self.assertEqual(maintenance.get_bill_payments(self.ba),[])
        self.assertEqual(maintenance.maintenance_counts()['ALL'],0)
        with self.assertRaises(PermissionError):self.create(month='2026-12')
        with self.assertRaises(PermissionError):maintenance.mark_overdue_bills()
        with self.assertRaises(PermissionError):maintenance.create_monthly_bills('2026-12','2099-12-31',100,manager_id=1)

    def test_inactive_society_and_resident_checks(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        self.assertEqual(maintenance.get_all_maintenance_bills(),[])
        with self.assertRaises(PermissionError):maintenance.review_maintenance_payment(self.pay_a,True,1)
        self.sql("UPDATE sentinel_societies SET status='ACTIVE' WHERE id=?",(self.a,))
        self.sql("UPDATE residents SET status='INACTIVE' WHERE id=1")
        with self.assertRaises(PermissionError):self.create(month='2026-12')
        with self.assertRaises(PermissionError):maintenance.submit_maintenance_payment(self.ba,1,20,'UPI')
        self.assertIsNotNone(maintenance.get_maintenance_bill_by_id(self.ba))

    def test_new_bill_payment_history_ownership_atomic(self):
        for table,key in [('maintenance_bills',self.ba),('maintenance_payments',self.pay_a)]:
            self.assertEqual(self.sql('SELECT society_id FROM sentinel_society_records WHERE table_name=? AND record_key=?',(table,str(key)))[0][0],self.a)
        for row in maintenance.get_maintenance_bill_history(self.ba):
            self.assertEqual(self.sql("SELECT society_id FROM sentinel_society_records WHERE table_name='maintenance_bill_history' AND record_key=?",(str(row['id']),))[0][0],self.a)

    def test_bill_mapping_failure_rolls_back_and_does_not_notify(self):
        self.reject_mapping('maintenance_bills')
        with self.assertRaises(sqlite3.IntegrityError):self.create(month='2026-12')
        self.assertEqual(self.sql("SELECT id FROM maintenance_bills WHERE billing_month='2026-12'"),[])
        self.notify.assert_not_called()

    def test_history_mapping_failure_rolls_back_entire_bill(self):
        self.reject_mapping('maintenance_bill_history')
        with self.assertRaises(sqlite3.IntegrityError):self.create(month='2026-12')
        self.assertEqual(self.sql("SELECT id FROM maintenance_bills WHERE billing_month='2026-12'"),[])
        self.notify.assert_not_called()

    def test_payment_and_history_mapping_failure_roll_back_submission(self):
        maintenance.review_maintenance_payment(self.pay_a,False,1,rejection_reason='Invalid')
        for table in ('maintenance_payments','maintenance_bill_history'):
            self.reject_mapping(table)
            with self.assertRaises(sqlite3.IntegrityError):maintenance.submit_maintenance_payment(self.ba,1,30,'UPI')
            self.sql('DROP TRIGGER reject_mapping')
        self.assertEqual(len(maintenance.get_bill_payments(self.ba)),1)

    def test_history_failure_rolls_back_review_balance_and_status(self):
        self.reject_mapping('maintenance_bill_history')
        with self.assertRaises(sqlite3.IntegrityError):maintenance.review_maintenance_payment(self.pay_a,True,1)
        self.assertEqual(maintenance.get_bill_payments(self.ba)[0]['payment_status'],'SUBMITTED')
        self.assertEqual(maintenance.get_maintenance_bill_by_id(self.ba)['paid_amount'],0)
        self.notify.assert_not_called()

    def test_partial_payment_then_full_payment_workflow(self):
        self.assertTrue(maintenance.review_maintenance_payment(self.pay_a,True,1,'Manager A'))
        bill=maintenance.get_maintenance_bill_by_id(self.ba)
        self.assertEqual((bill['status'],bill['paid_amount'],bill['balance_amount']),('PARTIALLY_PAID',40,60))
        payment=maintenance.submit_maintenance_payment(self.ba,1,60,'BANK_TRANSFER')
        self.assertTrue(maintenance.review_maintenance_payment(payment,True,1))
        bill=maintenance.get_maintenance_bill_by_id(self.ba)
        self.assertEqual((bill['status'],bill['paid_amount'],bill['balance_amount']),('PAID',100,0))
        self.assertTrue(bill['paid_time'])

    def test_rejection_preserves_balance_and_allows_resubmission(self):
        self.assertTrue(maintenance.review_maintenance_payment(self.pay_a,False,1,rejection_reason='No receipt'))
        payment=maintenance.get_bill_payments(self.ba)[0]
        self.assertEqual((payment['payment_status'],payment['rejection_reason']),('REJECTED','No receipt'))
        self.assertEqual(maintenance.get_maintenance_bill_by_id(self.ba)['balance_amount'],100)
        self.assertIsInstance(maintenance.submit_maintenance_payment(self.ba,1,50,'CASH'),int)

    def test_duplicate_pending_and_overpayment_denied(self):
        with self.assertRaises(ValueError):maintenance.submit_maintenance_payment(self.ba,1,20,'UPI')
        with self.assertRaises(ValueError):maintenance.submit_maintenance_payment(self.ba,1,101,'UPI')
        with self.assertRaises(ValueError):maintenance.submit_maintenance_payment(self.da,1,20,'UPI')

    def test_parallel_review_counts_payment_only_once(self):
        results=self.parallel(lambda:maintenance.review_maintenance_payment(self.pay_a,True,1))
        self.assertEqual(results.count(True),1)
        self.assertEqual(results.count('DENIED'),1)
        self.assertEqual(maintenance.get_maintenance_bill_by_id(self.ba)['paid_amount'],40)
        self.assertEqual(sum(r['action_type']=='PAYMENT_VERIFIED' for r in maintenance.get_maintenance_bill_history(self.ba)),1)

    def test_parallel_payment_submission_only_once(self):
        maintenance.review_maintenance_payment(self.pay_a,False,1,rejection_reason='Retry')
        results=self.parallel(lambda:maintenance.submit_maintenance_payment(self.ba,1,20,'UPI'))
        self.assertEqual(results.count('DENIED'),1)
        self.assertEqual(sum(r['payment_status']=='SUBMITTED' for r in maintenance.get_bill_payments(self.ba)),1)

    def test_parallel_bill_creation_only_once(self):
        results=self.parallel(lambda:self.create(month='2026-12'))
        self.assertEqual(results.count('DENIED'),1)
        self.assertEqual(len(self.sql("SELECT id FROM maintenance_bills WHERE resident_id=1 AND billing_month='2026-12'")),1)

    def test_cancelled_bill_pending_payment_cannot_reactivate_it(self):
        self.assertTrue(maintenance.cancel_maintenance_bill(self.ba,1,reason='Wrong month'))
        with self.assertRaises(ValueError):maintenance.review_maintenance_payment(self.pay_a,True,1)
        self.assertEqual(maintenance.get_maintenance_bill_by_id(self.ba)['status'],'CANCELLED')
        self.assertTrue(maintenance.review_maintenance_payment(self.pay_a,False,1,rejection_reason='Cancelled'))

    def test_review_rechecks_current_balance(self):
        self.sql('UPDATE maintenance_bills SET balance_amount=20 WHERE id=?',(self.ba,))
        with self.assertRaises(ValueError):maintenance.review_maintenance_payment(self.pay_a,True,1)
        self.assertEqual(maintenance.get_bill_payments(self.ba)[0]['payment_status'],'SUBMITTED')

    def test_draft_update_issue_and_delete_contract(self):
        self.assertTrue(maintenance.update_draft_bill(self.da,'2099-12-31',80,20,manager_id=1))
        self.assertEqual(maintenance.get_maintenance_bill_by_id(self.da)['total_amount'],100)
        self.assertTrue(maintenance.issue_bill(self.da,1))
        self.assertEqual(maintenance.get_maintenance_bill_by_id(self.da)['status'],'ISSUED')
        with self.assertRaises(ValueError):maintenance.delete_draft_bill(self.da)
        key=self.create(month='2026-12',issue=False)
        self.assertTrue(maintenance.delete_draft_bill(key))
        self.assertEqual(self.sql("SELECT record_key FROM sentinel_society_records WHERE table_name='maintenance_bills' AND record_key=?",(str(key),)),[])
        self.assertEqual(self.sql('SELECT id FROM maintenance_bill_history WHERE bill_id=?',(key,)),[])

    def test_foreign_or_unmapped_children_block_financial_mutations(self):
        self.map('maintenance_payments',self.pay_a,self.b)
        self.assertEqual(maintenance.get_bill_payments(self.ba),[])
        with self.assertRaises(PermissionError):maintenance.submit_maintenance_payment(self.ba,1,20,'UPI')
        with self.assertRaises(PermissionError):maintenance.cancel_maintenance_bill(self.ba,1,reason='Cancel')
        self.map('maintenance_payments',self.pay_a,self.a)
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='maintenance_payments' AND record_key=?",(str(self.pay_a),))
        with self.assertRaises(PermissionError):maintenance.review_maintenance_payment(self.pay_a,True,1)

    def test_foreign_history_cannot_be_cascaded_or_ignored(self):
        history=maintenance.get_maintenance_bill_history(self.da)[0]['id']
        self.map('maintenance_bill_history',history,self.b)
        with self.assertRaises(PermissionError):maintenance.delete_draft_bill(self.da)
        with self.assertRaises(PermissionError):maintenance.issue_bill(self.da,1)
        self.assertEqual(len(self.sql('SELECT id FROM maintenance_bill_history WHERE id=?',(history,))),1)

    def test_missing_parent_and_mixed_child_owners_hidden(self):
        self.map('residents',1,self.b)
        self.assertEqual(maintenance.get_all_maintenance_bills(),[])
        self.assertEqual(maintenance.get_bill_payments(self.ba),[])
        self.assertEqual(maintenance.get_maintenance_bill_history(self.ba),[])
        with self.assertRaises(PermissionError):maintenance.review_maintenance_payment(self.pay_a,True,1)
        self.map('residents',1,self.a)
        self.sql('UPDATE maintenance_payments SET resident_id=2 WHERE id=?',(self.pay_a,))
        self.assertEqual(maintenance.get_bill_payments(self.ba),[])
        with self.assertRaises(PermissionError):maintenance.cancel_maintenance_bill(self.ba,1,reason='Cancel')

    def test_foreign_payment_cannot_attach_to_owned_history(self):
        history=maintenance.get_maintenance_bill_history(self.da)[0]['id']
        self.sql('UPDATE maintenance_bill_history SET payment_id=? WHERE id=?',(self.pay_b,history))
        self.assertEqual(maintenance.get_maintenance_bill_history(self.da),[])
        with self.assertRaises(PermissionError):maintenance.delete_draft_bill(self.da)

    def test_unowned_bill_not_adopted_by_creation(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='maintenance_bills' AND record_key=?",(str(self.ba),))
        self.assertEqual(maintenance.get_resident_maintenance_bills(1),[])
        with self.assertRaises(PermissionError):self.create()

    def test_overdue_and_bulk_billing_only_selected_society(self):
        self.sql("UPDATE maintenance_bills SET due_date='2000-01-01' WHERE status='ISSUED'")
        self.assertEqual(maintenance.mark_overdue_bills(),1)
        self.assertEqual(self.sql('SELECT status FROM maintenance_bills WHERE id=?',(self.bb,)),[('ISSUED',)])
        result=maintenance.create_monthly_bills('2026-12','2099-12-31',100,manager_id=1)
        self.assertEqual(len(result['CREATED']),1)
        self.assertEqual(result['FAILED'],[])
        self.assertEqual(maintenance.create_monthly_bills('2026-12','2099-12-31',100,manager_id=1)['SKIPPED'],[1])

    def test_overdue_history_failure_rolls_back_whole_batch(self):
        self.sql("UPDATE maintenance_bills SET due_date='2000-01-01' WHERE id=?",(self.ba,))
        self.reject_mapping('maintenance_bill_history')
        with self.assertRaises(sqlite3.IntegrityError):maintenance.mark_overdue_bills()
        self.assertEqual(maintenance.get_maintenance_bill_by_id(self.ba)['status'],'ISSUED')

    def test_notification_failure_preserves_commit_and_owner(self):
        self.notify.side_effect=RuntimeError('Offline')
        self.assertTrue(maintenance.review_maintenance_payment(self.pay_a,True,1))
        self.assertEqual(maintenance.get_maintenance_bill_by_id(self.ba)['paid_amount'],40)
        self.assertEqual(self.notify.call_args.kwargs['resident_id'],1)

    def test_stale_notification_cannot_cross_societies(self):
        bill=maintenance.get_maintenance_bill_by_id(self.ba)
        session.set_current_society(self.b)
        self.assertIsNone(maintenance._notify_resident(bill,'Title','Message'))
        self.notify.assert_not_called()

    def test_delete_mapping_failure_rolls_back_bill_and_history(self):
        self.sql("CREATE TRIGGER reject_delete BEFORE DELETE ON sentinel_society_records WHEN OLD.table_name='maintenance_bills' BEGIN SELECT RAISE(ABORT,'mapping failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):maintenance.delete_draft_bill(self.da)
        self.assertIsNotNone(maintenance.get_maintenance_bill_by_id(self.da))
        self.assertEqual(len(maintenance.get_maintenance_bill_history(self.da)),1)

    def test_actual_manager_selector_scoped(self):
        tree=ast.parse((ROOT/'pages/maintenance_management.py').read_text(encoding='utf-8-sig'))
        node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_active_residents')
        context={'get_connection':self.connect,'_owner_condition':_owner_condition}
        exec(compile(ast.Module(body=[node],type_ignores=[]),'actual_maintenance_page','exec'),context)
        self.assertEqual([r['id'] for r in context['_active_residents']()],[1])
        session.clear_current_society()
        self.assertEqual(context['_active_residents'](),[])

    def test_finite_money_validation_and_original_inputs(self):
        for amount in (float('nan'),float('inf'),float('-inf'),-1,0):
            with self.assertRaises(ValueError):self.create(month='2026-12',amount=amount)
        with self.assertRaises(ValueError):maintenance.review_maintenance_payment(self.pay_a,'yes',1)
        with self.assertRaises(ValueError):maintenance.review_maintenance_payment(self.pay_a,False,1)
        with self.assertRaises(ValueError):maintenance.cancel_maintenance_bill(self.ba,1)
        with self.assertRaises(ValueError):maintenance.submit_maintenance_payment(self.ba,1,1,'INVALID')

    def test_optional_manager_arguments_keep_existing_workflow(self):
        key=self.create(manager=None,month='2026-12',issue=False)
        self.assertTrue(maintenance.issue_bill(key))
        self.assertEqual(maintenance.get_maintenance_bill_by_id(key)['status'],'ISSUED')

    def test_single_legacy_society_bridge_preserved(self):
        self.sql('DELETE FROM maintenance_bills WHERE resident_id=2')
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_society_managers WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        self.sql("DELETE FROM sentinel_society_records WHERE table_name IN ('maintenance_bills','maintenance_payments','maintenance_bill_history')")
        self.assertEqual(len(maintenance.get_all_maintenance_bills()),2)
        self.assertTrue(maintenance.review_maintenance_payment(self.pay_a,True,1))
        self.assertEqual(maintenance.get_maintenance_bill_by_id(self.ba)['paid_amount'],40)


if __name__ == '__main__':
    unittest.main()
