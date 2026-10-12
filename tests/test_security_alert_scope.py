"""Legacy alert helper isolation with disposable SQLite databases only.

Uses the test_security_event_scope fixture delivered in the preceding batch.
No live camera, UI, project database or notifications are started.
"""
import importlib.util
import sqlite3
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock, patch
import test_security_event_scope as fixture
from database import society_db as registry
from database import society_session as session

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('isolated_security_helper', ROOT / 'pages/helpers/security_helper.py')
helper = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'database.create_database': fixture.stub, 'database.security_event_db': fixture.events}):
    spec.loader.exec_module(helper)


class SecurityAlertScopeTests(unittest.TestCase):
    connect = fixture.SecurityEventScopeTests.connect
    sql = fixture.SecurityEventScopeTests.sql
    add = fixture.SecurityEventScopeTests.add

    def setUp(self):
        fixture.SecurityEventScopeTests.setUp(self)
        self.sql('''CREATE TABLE security_alerts(id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_name TEXT,alert_type TEXT,reason TEXT,gate TEXT,alert_time TEXT,
            reference_type TEXT,status TEXT,resolved_by TEXT,resolved_time TEXT)''')
        self.sql('''CREATE TABLE blacklist(id INTEGER PRIMARY KEY AUTOINCREMENT,
            visitor_id INTEGER,reason TEXT,status TEXT)''')
        self.sql("INSERT INTO blacklist VALUES(1,1,'Owned reason','ACTIVE')")
        self.sql("INSERT INTO blacklist VALUES(2,2,'Foreign reason','ACTIVE')")
        for key, owner in ((1, self.a), (2, self.b)):
            self.sql("INSERT INTO sentinel_society_records VALUES('blacklist',?,?)", (str(key), owner))
        replacement = patch.object(helper, 'get_connection', self.connect)
        replacement.start()
        self.addCleanup(replacement.stop)

    def save(self, **kwargs):
        fields = dict(person_name='Unknown', alert_type='Unknown Person Detected',
                      reason='Unrecognized', gate='Main Gate')
        fields.update(kwargs)
        return helper.save_security_alert(**fields)

    def test_legacy_and_unified_records_both_owned(self):
        result = self.save(snapshot_path='capture.jpg')
        self.assertEqual(set(result), {'alert_id', 'event_id'})
        self.assertEqual(registry.get_record_society('security_alerts', result['alert_id'], self.path), self.a)
        self.assertEqual(registry.get_record_society('security_events', result['event_id'], self.path), self.a)
        self.assertEqual(self.sql('SELECT reference_type,status FROM security_alerts'), [('SECURITY_EVENT', 'ACTIVE')])
        event = fixture.events.get_security_event_by_id(result['event_id'])
        self.assertEqual(event[2], 'Unknown')
        self.assertEqual(event[9], 'capture.jpg')

    def test_original_four_argument_call_preserved(self):
        result = helper.save_security_alert('Someone', 'Unknown alert', 'Reason', 'Side Gate')
        self.assertIsNotNone(result['event_id'])
        self.assertEqual(self.sql('SELECT person_name,alert_type,reason,gate FROM security_alerts'), [('Someone', 'Unknown alert', 'Reason', 'Side Gate')])

    def test_missing_context_writes_nothing(self):
        session.clear_current_society()
        with self.assertRaises(PermissionError):
            self.save()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM security_alerts'), [(0,)])
        self.assertEqual(self.sql('SELECT COUNT(*) FROM security_events'), [(2,)])
        self.notify.assert_not_called()

    def test_inactive_society_writes_nothing(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?", (self.a,))
        with self.assertRaises(PermissionError):
            self.save()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM security_alerts'), [(0,)])

    def test_foreign_profiles_rejected_before_legacy_insert(self):
        for kind in ('Resident', 'Family Member', 'Visitor', 'Blacklisted'):
            with self.assertRaises(PermissionError):
                self.save(person_id=2, person_type=kind, flat_number='101', notify_resident=True)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM security_alerts'), [(0,)])
        self.notify.assert_not_called()

    def test_missing_profile_ownership_rejected(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visitors' AND record_key='1'")
        with self.assertRaises(PermissionError):
            helper.save_blacklisted_visitor_alert(1)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM security_alerts'), [(0,)])

    def test_mixed_household_rejected(self):
        self.sql('UPDATE family_members SET resident_id=2 WHERE id=1')
        with self.assertRaises(PermissionError):
            self.save(person_id=1, person_type='Family Member')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM security_alerts'), [(0,)])

    def test_legacy_mapping_failure_rolls_back_and_skips_mirror(self):
        self.sql("CREATE TRIGGER deny_alert_map BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='security_alerts' BEGIN SELECT RAISE(ABORT,'mapping failure'); END")
        with patch.object(helper, 'add_security_event', Mock()) as mirror:
            with self.assertRaises(sqlite3.IntegrityError):
                self.save()
            mirror.assert_not_called()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM security_alerts'), [(0,)])

    def test_insert_failure_leaves_no_ownership(self):
        self.sql("CREATE TRIGGER deny_alert BEFORE INSERT ON security_alerts BEGIN SELECT RAISE(ABORT,'insert failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.save()
        self.assertEqual(self.sql("SELECT COUNT(*) FROM sentinel_society_records WHERE table_name='security_alerts'"), [(0,)])

    def test_mirror_failure_keeps_owned_legacy_evidence(self):
        self.sql("CREATE TRIGGER deny_event_map BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='security_events' BEGIN SELECT RAISE(ABORT,'mirror failure'); END")
        result = self.save()
        self.assertIsNone(result['event_id'])
        self.assertEqual(registry.get_record_society('security_alerts', result['alert_id'], self.path), self.a)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM security_events'), [(2,)])

    def test_unknown_wrapper_preserves_fields_and_notification_owner(self):
        result = helper.save_unknown_security_alert('unknown.jpg', gate='Gate 2', confidence=81,
                    flat_number='101', notes='Check face', notify_resident=True)
        event = fixture.events.get_security_event_by_id(result['event_id'])
        self.assertEqual((event[2], event[4], event[5], event[7], event[8], event[9], event[13]),
                         ('Unknown', '101', 81, 'DETECTED', 'Gate 2', 'unknown.jpg', 'Check face'))
        self.assertEqual(self.notify.call_args.kwargs['resident_id'], 1)

    def test_blacklist_wrapper_loads_owned_name_flat_and_reason(self):
        result = helper.save_blacklisted_visitor_alert(1, notify_resident=True)
        event = fixture.events.get_security_event_by_id(result['event_id'])
        self.assertEqual((event[1], event[2], event[3], event[4], event[13]),
                         ('Visitor A', 'Blacklisted', 1, '101', 'Owned reason'))
        self.assertEqual(self.notify.call_args.kwargs['resident_id'], 1)

    def test_foreign_blacklist_wrapper_rejected_even_with_supplied_text(self):
        with self.assertRaises(PermissionError):
            helper.save_blacklisted_visitor_alert(2, visitor_name='Fake own name', reason='Supplied', flat_number='101')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM security_alerts'), [(0,)])

    def test_foreign_or_unmapped_blacklist_reason_is_not_exposed(self):
        self.sql("UPDATE sentinel_society_records SET society_id=? WHERE table_name='blacklist' AND record_key='1'", (self.b,))
        result = helper.save_blacklisted_visitor_alert(1)
        self.assertEqual(fixture.events.get_security_event_by_id(result['event_id'])[13], 'Visitor is blacklisted')
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='blacklist' AND record_key='1'")
        result = helper.save_blacklisted_visitor_alert(1)
        self.assertEqual(fixture.events.get_security_event_by_id(result['event_id'])[13], 'Visitor is blacklisted')

    def test_inactive_blacklist_reason_ignored(self):
        self.sql("UPDATE blacklist SET status='INACTIVE' WHERE id=1")
        result = helper.save_blacklisted_visitor_alert(1)
        self.assertEqual(fixture.events.get_security_event_by_id(result['event_id'])[13], 'Visitor is blacklisted')

    def test_optional_legacy_and_blacklist_columns_supported(self):
        for column in ('reference_type', 'status', 'resolved_by', 'resolved_time'):
            self.sql(f'ALTER TABLE security_alerts DROP COLUMN {column}')
        self.sql('ALTER TABLE blacklist DROP COLUMN status')
        result = helper.save_blacklisted_visitor_alert(1)
        self.assertIsNotNone(result['event_id'])
        self.assertEqual(self.sql('SELECT reason FROM security_alerts'), [('Owned reason',)])

    def test_supplied_display_fields_and_status_preserved(self):
        result = helper.save_blacklisted_visitor_alert(1, visitor_name='Custom name', reason='Custom reason',
                                                     flat_number='102', gate='Side Gate', confidence=40)
        event = fixture.events.get_security_event_by_id(result['event_id'])
        self.assertEqual((event[1], event[4], event[7], event[8], event[13]),
                         ('Custom name', '102', 'BLOCKED', 'Side Gate', 'Custom reason'))

    def test_switching_society_resolves_its_own_visitor_and_owner(self):
        session.set_current_society(self.b)
        result = helper.save_blacklisted_visitor_alert(2, notify_resident=True)
        self.assertEqual(registry.get_record_society('security_alerts', result['alert_id'], self.path), self.b)
        self.assertEqual(fixture.events.get_security_event_by_id(result['event_id'])[1], 'Visitor B')
        self.assertEqual(self.notify.call_args.kwargs['resident_id'], 2)

    def test_parallel_alerts_map_each_store_to_correct_society(self):
        def work(index):
            session.set_current_society(self.a if index % 2 == 0 else self.b)
            try:
                return index, self.save(person_name=f'Capture {index}')
            finally:
                session.clear_current_society()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(work, range(8)))
        for index, result in results:
            owner = self.a if index % 2 == 0 else self.b
            for table, key in (('security_alerts', 'alert_id'), ('security_events', 'event_id')):
                self.assertEqual(registry.get_record_society(table, result[key], self.path), owner)


if __name__ == '__main__':
    unittest.main()
