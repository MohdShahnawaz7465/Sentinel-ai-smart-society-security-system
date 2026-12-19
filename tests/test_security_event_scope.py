"""Security-event isolation using disposable SQLite files; no live camera or DB."""
import importlib.util
import sqlite3
import sys
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch
from database import society_db as registry
from database import society_session as session

ROOT = Path(__file__).resolve().parents[1]
stub = types.ModuleType('database.create_database')
stub.get_connection = lambda: (_ for _ in ()).throw(AssertionError('Live database blocked'))
spec = importlib.util.spec_from_file_location('isolated_security_event_db', ROOT / 'database/security_event_db.py')
events = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'database.create_database': stub}):
    spec.loader.exec_module(events)


class SecurityEventScopeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'society.db'
        self.addCleanup(session.clear_current_society)
        with closing(self.connect()) as conn:
            conn.executescript('''
                CREATE TABLE residents(id INTEGER PRIMARY KEY,name TEXT,flat_number TEXT,status TEXT);
                INSERT INTO residents VALUES(1,'Owner A','101','Active');
                CREATE TABLE family_members(id INTEGER PRIMARY KEY,resident_id INTEGER,name TEXT,status TEXT);
                INSERT INTO family_members VALUES(1,1,'Family A','Active');
                CREATE TABLE visitors(id INTEGER PRIMARY KEY,name TEXT,visiting_flat TEXT,status TEXT);
                INSERT INTO visitors VALUES(1,'Visitor A','101','Registered');
                CREATE TABLE security_events(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person_name TEXT,person_type TEXT,person_id INTEGER,flat_number TEXT,
                    confidence REAL,event_type TEXT,status TEXT,gate TEXT,snapshot_path TEXT,
                    image_path TEXT,event_time TEXT,review_status TEXT,notes TEXT);
            ''')
        self.a = registry.initialize_societies(self.path, 'A', self.path.parent / 'backups')['society']['id']
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-B','B','now')")
        self.b = self.sql("SELECT id FROM sentinel_societies WHERE society_code='SOC-B'")[0][0]
        self.sql("INSERT INTO residents VALUES(2,'Owner B','101','Active')")
        self.sql("INSERT INTO family_members VALUES(2,2,'Family B','Active')")
        self.sql("INSERT INTO visitors VALUES(2,'Visitor B','101','Registered')")
        for table in ('residents', 'family_members', 'visitors'):
            self.sql('INSERT INTO sentinel_society_records VALUES(?,?,?)', (table, '2', self.b))
        conn_patch = patch.object(events, 'get_connection', self.connect)
        conn_patch.start()
        self.addCleanup(conn_patch.stop)
        notification = patch.object(events, '_create_security_notification', Mock())
        self.notify = notification.start()
        self.addCleanup(notification.stop)
        session.set_current_society(self.a)
        self.own = self.add()
        session.set_current_society(self.b)
        self.foreign = self.add(name='Foreign marker', notes='foreign only')
        session.set_current_society(self.a)
        self.notify.reset_mock()

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.execute('PRAGMA foreign_keys=ON')
        return conn

    def sql(self, query, args=()):
        with closing(self.connect()) as conn, conn:
            return conn.execute(query, args).fetchall()

    def add(self, name='Unknown A', person_type='Unknown', person_id=None, **kwargs):
        kwargs.setdefault('notify_resident', False)
        return events.add_security_event(name, person_type, 42.5, 'Detected', 'capture.jpg', person_id=person_id, **kwargs)

    def test_lists_and_legacy_formats_preserved(self):
        self.assertEqual([row[0] for row in events.get_all_security_events()], [self.own])
        self.assertEqual(len(events.get_security_event_by_id(self.own)), 14)
        self.assertEqual(len(events.get_recent_security_alerts()[0]), 8)
        self.assertEqual(len(events.get_security_event_by_id(self.own, detailed=False)), 14)
        self.assertEqual([row[0] for row in events.get_security_events_detailed()], [self.own])
        self.assertEqual([row[0] for row in events.get_recent_security_alerts_detailed()], [self.own])

    def test_snapshot_open_is_denied_when_path_is_shared_across_societies(self):
        self.assertFalse(
            events.security_event_snapshot_is_scoped(self.own, 'capture.jpg')
        )
        self.assertFalse(
            events.security_event_snapshot_is_scoped(self.foreign, 'capture.jpg')
        )

    def test_snapshot_open_requires_current_owned_event_and_unique_path(self):
        own_unique = events.add_security_event(
            'Private marker', 'Unknown', 50.0, 'Detected', 'private-a.jpg',
            notify_resident=False,
        )
        self.assertTrue(
            events.security_event_snapshot_is_scoped(own_unique, 'private-a.jpg')
        )
        self.assertFalse(
            events.security_event_snapshot_is_scoped(self.foreign, 'private-a.jpg')
        )

    def test_foreign_reads_and_mutations_denied(self):
        self.assertIsNone(events.get_security_event_by_id(self.foreign))
        self.assertFalse(events.update_alert_status(self.foreign, 'RESOLVED'))
        self.assertFalse(events.update_security_event_notes(self.foreign, 'changed'))
        self.assertFalse(events.delete_security_event(self.foreign))
        self.assertEqual(self.sql('SELECT review_status,notes FROM security_events WHERE id=?', (self.foreign,)), [('NEW', 'foreign only')])

    def test_every_search_or_branch_is_scoped(self):
        for field in ('person_name', 'person_type', 'status', 'event_type', 'gate', 'notes', 'flat_number'):
            self.sql(f'UPDATE security_events SET {field}=? WHERE id=?', ('FOREIGN_MATCH', self.foreign))
            self.assertEqual(events.search_security_events('FOREIGN_MATCH'), [])
            self.assertEqual(events.get_security_events_detailed(keyword='FOREIGN_MATCH'), [])
            self.assertEqual(events.get_recent_security_alerts_detailed(keyword='FOREIGN_MATCH'), [])
            self.sql(f'UPDATE security_events SET {field}=? WHERE id=?', ('Unknown' if field == 'person_type' else '', self.foreign))

    def test_counts_and_review_status_contract(self):
        self.assertEqual(events.total_events(), 1)
        self.assertEqual(events.total_unknown_detected(), 1)
        self.assertEqual(events.total_security_alerts(), 1)
        self.assertEqual(events.get_new_alert_count(), 1)
        self.assertEqual(events.get_alert_status_counts(), {'ALL': 1, 'NEW': 1, 'REVIEWED': 0, 'RESOLVED': 0})
        self.assertTrue(events.update_alert_status(self.own, 'reviewed'))
        self.assertEqual(events.get_alert_status_counts()['REVIEWED'], 1)
        self.assertTrue(events.update_alert_status(self.own, 'resolved'))
        self.assertEqual(events.total_security_alerts(), 0)
        self.assertEqual(events.get_new_alert_count(), 0)
        self.assertEqual(events.get_alert_status_counts()['RESOLVED'], 1)

    def test_known_person_totals_and_non_alert_review_rule(self):
        for kind in ('Resident', 'Family Member', 'Visitor', 'Blacklisted'):
            self.add(person_type=kind, person_id=1)
        self.assertEqual(events.total_residents_detected(), 1)
        self.assertEqual(events.total_family_members_detected(), 1)
        self.assertEqual(events.total_visitors_detected(), 1)
        self.assertEqual(events.total_blacklisted_detected(), 1)
        resident = events.get_security_events_detailed(person_type='Resident')[0][0]
        self.assertFalse(events.update_alert_status(resident, 'RESOLVED'))

    def test_missing_context_fails_closed(self):
        session.clear_current_society()
        self.assertEqual(events.get_all_security_events(), [])
        self.assertEqual(events.get_recent_security_alerts(), [])
        self.assertEqual(events.get_security_events_detailed(), [])
        self.assertEqual(events.total_events(), 0)
        self.assertFalse(events.update_alert_status(self.own, 'REVIEWED'))
        self.assertFalse(events.update_security_event_notes(self.own, 'x'))
        self.assertFalse(events.delete_security_event(self.own))
        with self.assertRaises(PermissionError):
            self.add()

    def test_inactive_society_fails_closed(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?", (self.a,))
        self.assertEqual(events.get_security_events_detailed(), [])
        self.assertEqual(events.get_alert_status_counts()['ALL'], 0)
        self.assertFalse(events.delete_security_event(self.own))
        with self.assertRaises(PermissionError):
            self.add()

    def test_unmapped_event_hidden_and_not_mutated(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='security_events' AND record_key=?", (str(self.own),))
        self.assertEqual(events.get_all_security_events(), [])
        self.assertFalse(events.update_alert_status(self.own, 'REVIEWED'))
        self.assertFalse(events.delete_security_event(self.own))

    def test_insert_and_mapping_atomic(self):
        key = self.add()
        self.assertEqual(registry.get_record_society('security_events', key, self.path), self.a)
        count = self.sql('SELECT COUNT(*) FROM security_events')
        self.sql("CREATE TRIGGER deny_event_map BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='security_events' BEGIN SELECT RAISE(ABORT,'mapping failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.add(flat_number='101', notify_resident=True)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM security_events'), count)
        self.notify.assert_not_called()

    def test_foreign_and_unmapped_identity_cannot_write_or_notify(self):
        for kind in ('Resident', 'Family Member', 'Visitor', 'Blacklisted'):
            with self.assertRaises(PermissionError):
                self.add(person_type=kind, person_id=2, flat_number='101', notify_resident=True)
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visitors' AND record_key='1'")
        with self.assertRaises(PermissionError):
            self.add(person_type='Visitor', person_id=1)
        self.notify.assert_not_called()

    def test_mixed_family_household_rejected(self):
        self.sql('UPDATE family_members SET resident_id=2 WHERE id=1')
        with self.assertRaises(PermissionError):
            self.add(person_type='Family Member', person_id=1)

    def test_notification_same_flat_selects_current_society(self):
        self.add(flat_number='101', notify_resident=True)
        self.assertEqual(self.notify.call_args.kwargs['resident_id'], 1)
        session.set_current_society(self.b)
        self.add(person_type='Visitor', person_id=2, notify_resident=True)
        self.assertEqual(self.notify.call_args.kwargs['resident_id'], 2)

    def test_family_and_resident_notification_resolution(self):
        for kind in ('Resident', 'Family Member', 'Visitor'):
            self.add(person_type=kind, person_id=1, notify_resident=True)
            self.assertEqual(self.notify.call_args.kwargs['resident_id'], 1)

    def test_inactive_or_unmapped_resident_does_not_receive_notification(self):
        self.sql("UPDATE residents SET status='Inactive' WHERE id=1")
        self.add(flat_number='101', notify_resident=True)
        self.notify.assert_not_called()
        self.sql("UPDATE residents SET status='Active' WHERE id=1")
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='residents' AND record_key='1'")
        self.add(flat_number='101', notify_resident=True)
        self.notify.assert_not_called()

    def test_mixed_identity_history_hidden(self):
        key = self.add(person_type='Visitor', person_id=1)
        self.sql("UPDATE sentinel_society_records SET society_id=? WHERE table_name='visitors' AND record_key='1'", (self.b,))
        self.assertIsNone(events.get_security_event_by_id(key))
        self.assertFalse(events.delete_security_event(key))

    def test_deleted_identity_keeps_owned_audit_history(self):
        key = self.add(person_type='Visitor', person_id=1)
        self.sql('DELETE FROM visitors WHERE id=1')
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visitors' AND record_key='1'")
        self.assertIsNotNone(events.get_security_event_by_id(key))

    def test_delete_removes_mapping_atomically_and_keeps_capture_reference(self):
        self.assertTrue(events.delete_security_event(self.own))
        self.assertIsNone(registry.get_record_society('security_events', self.own, self.path))
        self.assertEqual(self.sql('SELECT snapshot_path FROM security_events WHERE id=?', (self.foreign,)), [('capture.jpg',)])
        self.assertFalse(events.delete_security_event(self.own))

    def test_mapping_delete_failure_restores_event(self):
        self.sql("CREATE TRIGGER deny_map_delete BEFORE DELETE ON sentinel_society_records WHEN OLD.table_name='security_events' BEGIN SELECT RAISE(ABORT,'mapping failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            events.delete_security_event(self.own)
        self.assertIsNotNone(events.get_security_event_by_id(self.own))

    def test_notes_and_input_validation_preserved(self):
        self.assertTrue(events.update_security_event_notes(self.own, '  checked  '))
        self.assertEqual(events.get_security_event_by_id(self.own)[13], 'checked')
        with self.assertRaises(ValueError):
            events.update_alert_status(self.own, 'invalid')
        with self.assertRaises(ValueError):
            self.add(person_type='Unknown', person_id=1)

    def test_optional_identity_columns_and_image_fallback_preserved(self):
        for column in ('person_id', 'flat_number', 'event_type', 'gate', 'notes', 'image_path'):
            self.sql(f'ALTER TABLE security_events DROP COLUMN {column}')
        key = self.add()
        row = events.get_security_event_by_id(key)
        self.assertEqual(len(row), 14)
        self.assertIsNone(row[3])
        self.assertEqual(row[8], 'Main Gate')
        self.assertEqual(row[9:11], ('capture.jpg', 'capture.jpg'))

    def test_filters_limits_and_switching_society(self):
        events.update_alert_status(self.own, 'REVIEWED')
        self.assertEqual(events.get_security_events_detailed(review_status='NEW'), [])
        self.assertEqual(len(events.get_security_events_detailed(review_status='REVIEWED', limit=1)), 1)
        self.assertEqual(events.get_recent_security_alerts_detailed(review_status='NEW'), [])
        session.set_current_society(self.b)
        self.assertEqual([row[0] for row in events.get_all_security_events()], [self.foreign])

    def test_parallel_writes_preserve_all_ownership(self):
        def work(index):
            session.set_current_society(self.a if index % 2 == 0 else self.b)
            try:
                return index, self.add(name=f'Capture {index}')
            finally:
                session.clear_current_society()
        with ThreadPoolExecutor(max_workers=4) as pool:
            written = list(pool.map(work, range(8)))
        self.assertEqual(len({key for _, key in written}), 8)
        for index, key in written:
            self.assertEqual(registry.get_record_society('security_events', key, self.path), self.a if index % 2 == 0 else self.b)


if __name__ == '__main__':
    unittest.main()
