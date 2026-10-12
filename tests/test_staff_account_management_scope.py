"""Staff management ownership tests reuse isolated account fixtures."""
import sqlite3
import unittest
import test_society_account_login as fixture

security = fixture.security
service = fixture.service
session = fixture.session
registry = fixture.registry


class StaffManagementScopeTests(unittest.TestCase):
    setUp = fixture.SocietyAccountLoginTests.setUp
    connect = fixture.SocietyAccountLoginTests.connect
    sql = fixture.SocietyAccountLoginTests.sql

    def test_foreign_account_details_hidden(self):
        self.assertIsNone(security.get_security_staff_account(2))
        self.assertIsNone(service.get_service_staff_account(2))
        self.assertFalse(security.staff_account_exists(2))

    def test_own_details_preserve_tuple_formats(self):
        self.assertEqual(len(security.get_security_staff_account(1)), 12)
        self.assertEqual(len(service.get_service_staff_account(1)), 12)
        self.assertTrue(security.staff_account_exists(1))

    def test_lists_only_include_selected_society(self):
        for sid in (self.a,self.b):
            session.set_current_society(sid)
            self.assertEqual([row[1] for row in security.get_all_security_staff_accounts()], [sid])
            self.assertEqual([row[1] for row in service.get_all_service_staff_accounts()], [sid])

    def test_counts_only_include_selected_society(self):
        self.assertEqual(security.security_staff_account_counts()['ALL'],1)
        self.assertEqual(service.service_staff_account_counts()['ALL'],1)

    def test_status_filters_and_counts_preserved(self):
        self.assertTrue(security.deactivate_security_staff_account(1))
        self.assertTrue(service.deactivate_service_staff_account(1))
        self.assertEqual(security.get_all_security_staff_accounts('ACTIVE'),[])
        self.assertEqual(len(security.get_all_security_staff_accounts('INACTIVE')),1)
        self.assertEqual(security.security_staff_account_counts()['INACTIVE'],1)
        self.assertEqual(service.service_staff_account_counts()['INACTIVE'],1)
        self.assertTrue(security.activate_security_staff_account(1))
        self.assertTrue(service.activate_service_staff_account(1))

    def test_foreign_password_reset_does_not_change_hashes(self):
        before = self.sql('SELECT password_hash FROM security_staff_accounts WHERE id=2')
        self.assertFalse(security.reset_security_staff_password(2,'NewPass1!'))
        self.assertEqual(self.sql('SELECT password_hash FROM security_staff_accounts WHERE id=2'), before)
        before = self.sql('SELECT password_hash FROM service_staff_accounts WHERE id=2')
        self.assertFalse(service.reset_service_staff_password(2,'NewPass1!'))
        self.assertEqual(self.sql('SELECT password_hash FROM service_staff_accounts WHERE id=2'), before)

    def test_foreign_password_change_rejected(self):
        self.assertFalse(security.change_security_staff_password(2,'Manager1!','NewPass1!'))

    def test_own_password_change_requires_current_password(self):
        self.assertFalse(security.change_security_staff_password(1,'wrong','NewPass1!'))
        self.assertTrue(security.change_security_staff_password(1,'Manager1!','NewPass1!'))
        self.assertIsNotNone(security.verify_security_staff_login('security_a','NewPass1!'))

    def test_foreign_account_status_or_role_cannot_change(self):
        self.assertFalse(security.update_security_staff_account(2,'hijacked','ADMIN'))
        self.assertFalse(security.lock_security_staff_account(2))
        self.assertFalse(service.deactivate_service_staff_account(2))
        self.assertEqual(self.sql('SELECT username,account_status FROM security_staff_accounts WHERE id=2'), [('security_b','ACTIVE')])
        self.assertEqual(self.sql('SELECT account_status FROM service_staff_accounts WHERE id=2'), [('ACTIVE',)])

    def test_own_security_username_update_preserved(self):
        self.assertTrue(security.update_security_staff_account(1,'new_guard','SECURITY'))
        self.assertIsNotNone(security.verify_security_staff_login('new_guard','Manager1!'))

    def test_foreign_account_delete_rejected(self):
        self.assertFalse(security.delete_security_staff_account(2))
        self.assertFalse(service.delete_service_staff_account(2))
        self.assertEqual(registry.get_record_society('security_staff_accounts',2,self.path),self.b)
        self.assertEqual(registry.get_record_society('service_staff_accounts',2,self.path),self.b)

    def test_own_delete_removes_owner_and_preserves_profile(self):
        self.assertTrue(security.delete_security_staff_account(1))
        self.assertTrue(service.delete_service_staff_account(1))
        self.assertIsNone(registry.get_record_society('security_staff_accounts',1,self.path))
        self.assertIsNone(registry.get_record_society('service_staff_accounts',1,self.path))
        self.assertEqual(self.sql('SELECT name FROM security_staff WHERE id=1'), [('Security A',)])
        self.assertEqual(self.sql('SELECT name FROM society_service_staff WHERE id=1'), [('Service A',)])

    def test_delete_mapping_failure_rolls_back_account_delete(self):
        self.sql("""CREATE TRIGGER refuse_map_delete BEFORE DELETE ON sentinel_society_records
                    BEGIN SELECT RAISE(ABORT,'simulated failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError): security.delete_security_staff_account(1)
        with self.assertRaises(sqlite3.IntegrityError): service.delete_service_staff_account(1)
        self.assertIsNotNone(security.get_security_staff_account(1))
        self.assertIsNotNone(service.get_service_staff_account(1))

    def test_missing_ownership_hides_accounts_and_blocks_changes(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='security_staff_accounts' AND record_key='1'")
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='society_service_staff' AND record_key='1'")
        self.assertIsNone(security.get_security_staff_account(1))
        self.assertIsNone(service.get_service_staff_account(1))
        self.assertFalse(security.reset_security_staff_password(1,'NewPass1!'))
        self.assertFalse(service.reset_service_staff_password(1,'NewPass1!'))
        self.assertEqual(security.security_staff_account_counts()['ALL'],0)
        self.assertEqual(service.service_staff_account_counts()['ALL'],0)

    def test_missing_context_returns_empty_and_blocks_mutations(self):
        session.clear_current_society()
        self.assertEqual(security.get_all_security_staff_accounts(),[])
        self.assertEqual(service.get_all_service_staff_accounts(),[])
        self.assertEqual(security.security_staff_account_counts()['ALL'],0)
        self.assertEqual(service.service_staff_account_counts()['ALL'],0)
        self.assertFalse(security.reset_security_staff_password(1,'NewPass1!'))
        self.assertFalse(service.delete_service_staff_account(1))

    def test_disabled_society_blocks_management(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        self.assertEqual(security.get_all_security_staff_accounts(),[])
        self.assertEqual(service.get_all_service_staff_accounts(),[])
        self.assertFalse(security.delete_security_staff_account(1))
        self.assertFalse(service.set_service_staff_account_status(1,'INACTIVE'))

    def test_delete_then_recreate_account_ownership_is_consistent(self):
        self.assertTrue(security.delete_security_staff_account(1))
        self.assertTrue(service.delete_service_staff_account(1))
        guard=security.create_security_staff_account(1,'NewPass1!','recreated_guard')
        worker=service.create_service_staff_account(1,'recreated_worker','NewPass1!')
        self.assertEqual(registry.get_record_society('security_staff_accounts',guard,self.path),self.a)
        self.assertEqual(registry.get_record_society('service_staff_accounts',worker,self.path),self.a)
        self.assertEqual(self.sql('PRAGMA foreign_key_check'),[])


if __name__ == '__main__':
    unittest.main()
