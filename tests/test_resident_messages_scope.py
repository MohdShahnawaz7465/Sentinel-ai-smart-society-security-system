"""Society isolation regression checks against disposable SQLite databases."""
import importlib.util
import io
import json
import sqlite3
import sys
import tempfile
import types
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch
from database import society_db as registry
from database import society_session as session

ROOT = Path(__file__).resolve().parents[1]


def load_helper(filename):
    stub = types.ModuleType('database.create_database')
    stub.get_connection = lambda: (_ for _ in ()).throw(AssertionError('Live DB blocked'))
    spec = importlib.util.spec_from_file_location('isolated_' + filename[:-3], ROOT/'database'/filename)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {'database.create_database': stub}):
        spec.loader.exec_module(module)
    return module


notifications = load_helper('resident_notification_db.py')
activity = load_helper('resident_activity_db.py')


class ResidentMessagesScopeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/'society.db'
        self.addCleanup(session.clear_current_society)
        for module in (notifications, activity):
            replacement = patch.object(module, 'get_connection', self.connect)
            replacement.start(); self.addCleanup(replacement.stop)
        with closing(self.connect()) as conn:
            conn.executescript('''
                CREATE TABLE residents(id INTEGER PRIMARY KEY,name TEXT,flat_number TEXT,
                    block TEXT,phone TEXT,email TEXT,status TEXT);
                INSERT INTO residents VALUES(1,'Resident A','101','A','111','a@mail','Active');
                CREATE TABLE resident_notifications(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    resident_id INTEGER REFERENCES residents(id),notification_type TEXT,title TEXT,
                    message TEXT,reference_type TEXT,reference_id INTEGER,is_read INTEGER DEFAULT 0,
                    created_time TEXT DEFAULT CURRENT_TIMESTAMP,read_time TEXT);
                CREATE TABLE resident_activity_logs(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    resident_id INTEGER REFERENCES residents(id),resident_name TEXT,flat_number TEXT,
                    action_type TEXT,action_details TEXT,reference_type TEXT,reference_id INTEGER,
                    result TEXT,event_time TEXT);
            ''')
        self.a = registry.initialize_societies(self.path, 'A', self.path.parent/'backups')['society']['id']
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-B','B','now')")
        self.b = self.sql("SELECT id FROM sentinel_societies WHERE society_code='SOC-B'")[0][0]
        self.sql("INSERT INTO residents VALUES(2,'Resident B','101','B','222','b@mail','Active')")
        self.sql("INSERT INTO sentinel_society_records VALUES('residents','2',?)", (self.b,))
        session.set_current_society(self.b)
        self.nb = self.notify(2); self.ab = activity.log_resident_activity(2, 'LOGIN')
        session.set_current_society(self.a)
        self.na = self.notify(1); self.aa = activity.log_resident_activity(1, 'LOGIN')

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=30)
        conn.execute('PRAGMA foreign_keys=ON'); return conn

    def sql(self, query, parameters=()):
        with closing(self.connect()) as conn, conn:
            return conn.execute(query, parameters).fetchall()

    def notify(self, resident=1):
        return notifications.create_notification(resident, 'VISITOR', 'Arrival', 'Visitor arrived', 9, 'VISITOR')

    def test_same_flat_resolves_selected_society(self):
        self.assertEqual(notifications.get_resident_by_flat(' 101 ')[0], 1)
        session.set_current_society(self.b)
        self.assertEqual(notifications.get_resident_by_flat('101')[0], 2)
        nid = notifications.notify_resident_by_flat('101', 'VISITOR', 'Hi', 'Hello')
        self.assertEqual(self.sql('SELECT resident_id FROM resident_notifications WHERE id=?', (nid,)), [(2,)])

    def test_new_rows_and_ownership_saved_together(self):
        for table, key in [('resident_notifications', self.na), ('resident_activity_logs', self.aa)]:
            self.assertEqual(registry.get_record_society(table, key, self.path), self.a)

    def test_notification_formats_unchanged(self):
        legacy = notifications.get_resident_notifications(1)[0]
        detailed = notifications.get_resident_notifications_detailed(1)[0]
        self.assertEqual(len(legacy), 7); self.assertEqual(len(detailed), 9)
        self.assertEqual(legacy[0], detailed[0]); self.assertEqual(detailed[4], 'VISITOR')
        self.assertEqual(len(notifications.get_notification_by_id(self.na, 1)), 9)

    def test_foreign_notification_reads_empty(self):
        self.assertEqual(notifications.get_resident_notifications(2), [])
        self.assertEqual(notifications.get_resident_notifications_detailed(2), [])
        self.assertIsNone(notifications.get_notification_by_id(self.nb, 2))
        self.assertEqual(notifications.count_unread_notifications(2), 0)

    def test_foreign_notification_mutations_denied(self):
        self.assertFalse(notifications.mark_notification_read(self.nb, 2))
        self.assertEqual(notifications.mark_all_notifications_read(2), 0)
        self.assertFalse(notifications.delete_notification(self.nb, 2))
        self.assertEqual(notifications.delete_all_read_notifications(2), 0)
        self.assertEqual(self.sql('SELECT is_read FROM resident_notifications WHERE id=?', (self.nb,)), [(0,)])

    def test_foreign_notification_creation_denied(self):
        with self.assertRaises(ValueError): self.notify(2)

    def test_read_marking_and_unread_filter_preserved(self):
        self.assertEqual(notifications.get_unread_notification_count(1), 1)
        self.assertTrue(notifications.mark_notification_as_read(self.na, 1))
        self.assertEqual(notifications.get_resident_notifications(1, unread_only=True), [])
        timestamp = notifications.get_notification_by_id(self.na, 1)[8]
        self.assertTrue(timestamp)
        notifications.mark_notification_read(self.na, 1)
        self.assertEqual(notifications.get_notification_by_id(self.na, 1)[8], timestamp)

    def test_bulk_read_and_delete_preserve_foreign_rows(self):
        second = self.notify(); self.assertEqual(notifications.mark_all_notifications_as_read(1), 2)
        self.assertEqual(notifications.delete_all_read_notifications(1), 2)
        self.assertEqual(self.sql('SELECT id FROM resident_notifications'), [(self.nb,)])
        for key in (self.na, second):
            self.assertIsNone(registry.get_record_society('resident_notifications', key, self.path))

    def test_single_delete_cleans_mapping(self):
        self.assertTrue(notifications.delete_notification(self.na, 1))
        self.assertIsNone(registry.get_record_society('resident_notifications', self.na, self.path))

    def test_mismatched_resident_cannot_read_or_delete(self):
        self.assertIsNone(notifications.get_notification_by_id(self.nb, 1))
        self.assertFalse(notifications.delete_notification(self.nb, 1))
        self.assertIsNone(activity.get_resident_activity_by_id(1, self.ab))

    def test_missing_context_fails_closed(self):
        session.clear_current_society()
        self.assertIsNone(notifications.get_resident_by_flat('101'))
        self.assertEqual(notifications.get_resident_notifications(1), [])
        self.assertFalse(notifications.mark_notification_read(self.na, 1))
        self.assertEqual(activity.get_resident_activities(1), [])
        self.assertEqual(activity.resident_activity_counts(1)['ALL'], 0)
        self.assertIsNone(activity.get_resident_activity_identity(1))
        with self.assertRaises(ValueError): self.notify()
        with self.assertRaises(ValueError): activity.log_resident_activity(1, 'LOGIN')

    def test_inactive_society_fails_closed(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?", (self.a,))
        self.assertEqual(notifications.get_resident_notifications(1), [])
        self.assertEqual(activity.get_resident_activities(1), [])
        with self.assertRaises(ValueError): self.notify()

    def test_unmapped_resident_fails_closed(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='residents' AND record_key='1'")
        self.assertEqual(activity.get_resident_activities(1), [])
        self.assertEqual(notifications.get_resident_notifications(1), [])
        with self.assertRaises(ValueError): activity.log_resident_activity(1, 'LOGIN')

    def test_missing_child_ownership_hidden_and_not_mutated(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='resident_notifications' AND record_key=?", (str(self.na),))
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='resident_activity_logs' AND record_key=?", (str(self.aa),))
        self.assertEqual(notifications.get_resident_notifications(1), [])
        self.assertEqual(notifications.get_unread_notification_count(1), 0)
        self.assertFalse(notifications.mark_notification_read(self.na, 1))
        self.assertFalse(notifications.delete_notification(self.na, 1))
        self.assertEqual(activity.get_resident_activities(1), [])
        self.assertEqual(activity.resident_activity_counts(1)['ALL'], 0)

    def test_mixed_child_owner_never_exposed_or_bulk_mutated(self):
        self.sql("UPDATE sentinel_society_records SET society_id=? WHERE table_name IN ('resident_notifications','resident_activity_logs') AND society_id=?", (self.b, self.a))
        self.assertEqual(notifications.get_resident_notifications(1), [])
        self.assertEqual(notifications.mark_all_notifications_read(1), 0)
        self.assertEqual(activity.get_resident_activities(1), [])
        session.set_current_society(self.b)
        self.assertEqual(notifications.get_resident_notifications(1), [])

    def test_inactive_resident_notification_rule_preserved(self):
        self.sql("UPDATE residents SET status='Inactive' WHERE id=1")
        self.assertIsNone(notifications.get_resident_by_flat('101'))
        self.assertEqual(notifications.get_unread_notification_count(1), 0)
        with self.assertRaises(ValueError): self.notify()
        # Activity audit historically supports inactive residents; preserve it.
        self.assertTrue(activity.log_resident_activity(1, 'DENIED', result='DENIED'))

    def test_legacy_optional_notification_columns_supported(self):
        self.sql('ALTER TABLE resident_notifications DROP COLUMN read_time')
        self.sql('ALTER TABLE resident_notifications DROP COLUMN reference_type')
        nid = self.notify(); self.assertTrue(notifications.mark_notification_read(nid, 1))
        self.assertEqual(notifications.mark_all_notifications_read(1), 1)
        row = notifications.get_notification_by_id(nid, 1)
        self.assertIsNone(row[4]); self.assertIsNone(row[8])
        self.assertEqual(len(notifications.get_resident_notifications_detailed(1)), 2)

    def test_activity_identity_and_ten_column_format_preserved(self):
        row = activity.get_resident_activity_by_id(1, self.aa)
        self.assertEqual(len(row), 10); self.assertEqual(row[2:4], ('Resident A', '101'))
        self.assertEqual(activity.get_resident_activity_identity(1), (1, 'Resident A', '101', 'Active'))
        self.assertIsNone(activity.get_resident_activity_identity(2))

    def test_activity_categories_keyword_dates_and_counts(self):
        activity.log_family_activity(1, 'ADDED', 8, details='keyword')
        activity.log_announcement_activity(1, 3)
        activity.log_guest_activity(1, 'ENTRY', 9, result='DENIED')
        self.assertEqual(len(activity.get_resident_activities(1, action_type='FAMILY')), 1)
        self.assertEqual(len(activity.get_resident_activities(1, action_type='COMMUNICATION')), 1)
        self.assertEqual(len(activity.search_resident_activities(1, 'keyword')), 1)
        self.assertEqual(len(activity.get_resident_activities(1, result='DENIED')), 1)
        self.assertEqual(len(activity.get_todays_resident_activities(1)), 4)
        counts = activity.resident_activity_counts(1)
        self.assertEqual(counts, {'ALL': 4, 'TODAY': 4, 'LOGIN': 1, 'FAMILY': 1, 'GUEST': 1, 'COMMUNICATION': 1, 'ATTENTION': 1})
        self.assertEqual(len(activity.get_recent_resident_activities(1, 2)), 2)

    def test_activity_foreign_history_counts_and_writes_denied(self):
        self.assertEqual(activity.get_resident_activities(2), [])
        self.assertEqual(activity.get_resident_action_types(2), [])
        self.assertEqual(activity.total_resident_activities(2), 0)
        self.assertIsNone(activity.safe_log_resident_activity(2, 'LOGIN'))
        self.assertEqual(self.sql('SELECT COUNT(*) FROM resident_activity_logs WHERE resident_id=2'), [(1,)])

    def test_activity_aliases_and_action_metadata_preserved(self):
        key = activity.add_resident_activity(1, 'CUSTOM_EVENT')
        self.assertIn('CUSTOM_EVENT', activity.get_resident_action_types(1))
        self.assertEqual(len(activity.get_my_activities(1)), 2)
        self.assertEqual(activity.get_my_activity_counts(1)['ALL'], 2)
        self.assertEqual(activity.get_resident_action_metadata('MEETING_RESPONSE')['category'], 'COMMUNICATION')
        self.assertTrue(key)

    def test_existing_input_validation_preserved(self):
        with self.assertRaises(ValueError): notifications.mark_notification_as_read(self.na)
        with self.assertRaises(ValueError): notifications.create_notification(1, '', 'Title', 'Message')
        with self.assertRaises(ValueError): activity.get_resident_activities(1, date_from='bad')
        with self.assertRaises(ValueError): activity.get_resident_activities(1, limit=0)
        with self.assertRaises(ValueError): activity.log_resident_activity(1, 'LOGIN', result='bad')

    def test_notification_mapping_failure_rolls_back_insert(self):
        self.sql("CREATE TRIGGER mapping_failure BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='resident_notifications' BEGIN SELECT RAISE(ABORT,'failure'); END")
        with self.assertRaises(sqlite3.IntegrityError): self.notify()
        self.assertEqual(len(self.sql('SELECT id FROM resident_notifications')), 2)

    def test_activity_mapping_failure_rolls_back_insert(self):
        self.sql("CREATE TRIGGER mapping_failure BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='resident_activity_logs' BEGIN SELECT RAISE(ABORT,'failure'); END")
        with self.assertRaises(sqlite3.IntegrityError): activity.log_resident_activity(1, 'LOGIN')
        self.assertEqual(len(self.sql('SELECT id FROM resident_activity_logs')), 2)

    def prepare_single_legacy_society(self):
        self.sql('DELETE FROM resident_notifications WHERE resident_id=2')
        self.sql('DELETE FROM resident_activity_logs WHERE resident_id=2')
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?', (self.b,))
        self.sql('DELETE FROM residents WHERE id=2')
        self.sql('DELETE FROM sentinel_societies WHERE id=?', (self.b,))
        self.sql("DELETE FROM sentinel_society_records WHERE table_name IN ('resident_notifications','resident_activity_logs')")

    def test_legacy_message_migration_preserves_content_and_backups(self):
        from database.resident_message_scope import migrate_legacy_resident_messages
        self.prepare_single_legacy_society()
        before = self.sql('SELECT * FROM resident_notifications')
        result = migrate_legacy_resident_messages(self.path)
        self.assertEqual(result['mapped'], {'resident_notifications': 1, 'resident_activity_logs': 1})
        self.assertEqual(self.sql('SELECT * FROM resident_notifications'), before)
        with closing(sqlite3.connect(result['backup'])) as conn:
            self.assertEqual(conn.execute('SELECT * FROM resident_notifications').fetchall(), before)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sentinel_society_records WHERE table_name='resident_notifications'").fetchone()[0], 0)
        self.assertEqual(len(notifications.get_resident_notifications(1)), 1)
        self.assertEqual(len(activity.get_resident_activities(1)), 1)
        again = migrate_legacy_resident_messages(self.path)
        self.assertIsNone(again['backup']); self.assertEqual(sum(again['mapped'].values()), 0)

    def test_legacy_migration_rejects_multiple_societies(self):
        from database.resident_message_scope import migrate_legacy_resident_messages
        with self.assertRaises(ValueError): migrate_legacy_resident_messages(self.path)

    def test_legacy_migration_does_not_claim_unowned_resident(self):
        from database.resident_message_scope import migrate_legacy_resident_messages
        self.prepare_single_legacy_society()
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='residents' AND record_key='1'")
        result = migrate_legacy_resident_messages(self.path)
        self.assertEqual(sum(result['mapped'].values()), 0)
        self.assertIsNone(registry.get_record_society('resident_notifications', self.na, self.path))

    def test_deletion_mapping_failure_restores_notification(self):
        self.sql("CREATE TRIGGER delete_failure BEFORE DELETE ON sentinel_society_records WHEN OLD.table_name='resident_notifications' BEGIN SELECT RAISE(ABORT,'failure'); END")
        with self.assertRaises(sqlite3.IntegrityError): notifications.delete_notification(self.na, 1)
        self.assertIsNotNone(notifications.get_notification_by_id(self.na, 1))


class GateSocietyContextTests(unittest.TestCase):
    def load_launcher(self):
        spec = importlib.util.spec_from_file_location('isolated_gate_launcher', ROOT/'gate_camera.py')
        launcher = importlib.util.module_from_spec(spec)
        stub = types.ModuleType('database.gate_camera_db'); stub.authorize_gate_camera = Mock()
        access = types.ModuleType('database.society_access_db'); access.portal_society_available = Mock()
        with patch.dict(sys.modules, {'database.gate_camera_db': stub, 'database.society_access_db': access}):
            spec.loader.exec_module(launcher)
        return launcher

    def test_verified_camera_has_context_and_clears_on_exit(self):
        launcher = self.load_launcher()
        session.clear_current_society()
        tk = types.ModuleType('tkinter'); tk.Tk = Mock(); tk.simpledialog = Mock()
        recognition = types.ModuleType('recognize_face')
        def run(control):
            self.assertEqual(session.get_current_society(), 7)
            self.assertEqual(control.society_id, 7)
            return 0
        recognition.run_gate_recognition = run
        with patch.dict(sys.modules, {'tkinter': tk, 'recognize_face': recognition}), \
                patch.object(launcher, 'authorize_gate_camera', return_value={'status':'VERIFIED'}), \
                patch.object(launcher.threading, 'Thread'), patch.object(launcher.signal, 'signal'), \
                patch.object(sys, 'argv', ['gate_camera.py','--society-id','7']), \
                patch.object(sys, 'stdin', io.StringIO(json.dumps({'pin':'654321'})+'\n')):
            self.assertEqual(launcher.main(), 0)
        self.assertIsNone(session.get_current_society()); tk.Tk.return_value.destroy.assert_called_once()

    def test_denied_camera_never_sets_context_or_imports_recognition(self):
        launcher = self.load_launcher(); session.clear_current_society()
        with patch.object(launcher, 'authorize_gate_camera', return_value={'status':'INVALID'}), \
                patch.object(launcher, 'set_current_society') as setter, \
                patch.object(sys, 'argv', ['gate_camera.py','--society-id','7']), \
                patch.object(sys, 'stdin', io.StringIO(json.dumps({'pin':'wrong'})+'\n')):
            self.assertEqual(launcher.main(), 1)
        setter.assert_not_called(); self.assertIsNone(session.get_current_society())


if __name__ == '__main__':
    unittest.main()
