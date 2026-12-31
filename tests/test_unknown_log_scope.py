"""Scoped unknown queue and actual camera writers on temporary SQLite files."""
import ast
import os
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock
import test_security_event_scope as fixture
from database import society_session as session
from database import society_db as registry
from database import unknown_log_scope as scope

ROOT = Path(__file__).resolve().parents[1]


def functions_from(relative, names, context):
    tree = ast.parse((ROOT / relative).read_text(encoding='utf-8-sig'))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), relative, 'exec'), context)
    return context


class UnknownLogScopeTests(unittest.TestCase):
    connect = fixture.SecurityEventScopeTests.connect
    sql = fixture.SecurityEventScopeTests.sql
    add = fixture.SecurityEventScopeTests.add

    def setUp(self):
        fixture.SecurityEventScopeTests.setUp(self)
        self.capture = str(self.path.parent / 'owned.jpg')
        Path(self.capture).write_bytes(b'test evidence')
        self.sql('''CREATE TABLE unknown_logs(id INTEGER PRIMARY KEY AUTOINCREMENT,image_path TEXT,
            date TEXT,time TEXT,gate TEXT,status TEXT,reviewed_by TEXT,reviewed_time TEXT,notes TEXT)''')
        for key, owner, status in ((1, self.a, 'Pending'), (2, self.b, 'Pending'), (3, self.a, 'Reviewed')):
            self.sql('INSERT INTO unknown_logs VALUES(?,?,?,?,?,?,?,?,?)',
                     (key, self.capture if key == 1 else f'capture{key}.jpg', '2026-10-11', '09-00-00', 'Main Gate', status, None, None, 'check'))
            self.sql("INSERT INTO sentinel_society_records VALUES('unknown_logs',?,?)", (str(key), owner))
        self.context = dict(get_connection=self.connect, _unknown_condition=scope.unknown_condition,
                    begin_unknown_record=scope.begin_unknown_record, snapshot_available_on=scope.snapshot_available_on)
        functions_from('pages/unknown_persons.py', (
            '_get_unknown_logs', '_get_unknown_status_counts', '_update_unknown_log', '_delete_unknown_log',
            '_unknown_snapshot_available', '_unknown_record_available'), self.context)

    def rows(self, **kwargs):
        return self.context['_get_unknown_logs'](**kwargs)

    def counts(self):
        return self.context['_get_unknown_status_counts']()

    def update(self, key=1, status='REVIEWED', notes='Reviewed'):
        return self.context['_update_unknown_log'](key, status, notes)

    def delete(self, key=1):
        return self.context['_delete_unknown_log'](key)

    def legacy_only(self):
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?', (self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?', (self.b,))

    def center_writer(self):
        context = dict(get_connection=self.connect, begin_unknown_capture=scope.begin_unknown_capture,
                       map_unknown=scope.map_unknown, datetime=datetime)
        return functions_from('pages/security_center.py', ('save_unknown_log',), context)['save_unknown_log']

    def recognition_writer(self, imwrite=None, mirror=None):
        cv = Mock()
        cv.imwrite = imwrite or Mock(return_value=True)
        context = dict(os=os, datetime=datetime, DB_PATH=str(self.path),
                       UNKNOWN_FACES_DIR=str(self.path.parent / 'unknown_faces'), cv2=cv,
                       begin_unknown_capture=scope.begin_unknown_capture, map_unknown=scope.map_unknown,
                       save_unknown_security_alert=mirror or Mock(return_value={}))
        writer = functions_from('recognize_face.py', ('save_unknown_face',), context)['save_unknown_face']
        return writer, cv, context

    def test_owned_queue_has_stable_nine_column_format(self):
        rows = self.rows()
        self.assertEqual({row[0] for row in rows}, {1, 3})
        self.assertTrue(all(len(row) == 9 for row in rows))
        self.assertEqual([row[0] for row in self.rows(status_filter='PENDING')], [1])
        self.assertEqual(len(self.rows(limit=1)), 1)

    def test_foreign_review_delete_and_record_lookup_denied(self):
        self.assertFalse(self.update(2))
        self.assertFalse(self.delete(2))
        self.assertFalse(self.context['_unknown_record_available'](2))
        self.assertEqual(self.sql('SELECT status,notes FROM unknown_logs WHERE id=2'), [('Pending', 'check')])

    def test_each_search_or_branch_is_scoped(self):
        for column in ('image_path', 'date', 'time', 'gate', 'status', 'notes'):
            self.sql(f'UPDATE unknown_logs SET {column}=? WHERE id=2', ('foreign-marker',))
            self.assertEqual(self.rows(keyword='foreign-marker'), [])

    def test_counters_and_review_metadata_preserved(self):
        self.assertEqual(self.counts(), {'ALL': 2, 'PENDING': 1, 'REVIEWED': 1, 'REGISTERED': 0, 'DISMISSED': 0})
        self.assertTrue(self.update(notes='Investigated'))
        self.assertEqual(self.sql('SELECT status,reviewed_by,notes FROM unknown_logs WHERE id=1'), [('Reviewed', 'Security Admin', 'Investigated')])
        self.assertEqual(self.counts()['REVIEWED'], 2)
        self.assertTrue(self.update(status='DISMISSED'))
        self.assertEqual(self.counts()['DISMISSED'], 1)

    def test_missing_context_returns_empty_and_denies_writes(self):
        session.clear_current_society()
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.counts()['ALL'], 0)
        self.assertFalse(self.update())
        self.assertFalse(self.delete())
        self.assertFalse(self.context['_unknown_snapshot_available'](self.capture))

    def test_inactive_society_returns_empty_and_denies_writes(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?", (self.a,))
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.counts()['ALL'], 0)
        self.assertFalse(self.update())
        self.assertFalse(self.delete())

    def test_unmapped_log_hidden_with_multiple_societies(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='unknown_logs' AND record_key='1'")
        self.assertEqual([row[0] for row in self.rows()], [3])
        self.assertFalse(self.update())
        self.assertFalse(self.delete())

    def test_single_legacy_bridge_preserves_old_camera_rows(self):
        self.legacy_only()
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='unknown_logs' AND record_key='1'")
        self.assertIn(1, [row[0] for row in self.rows()])
        self.assertTrue(self.update())
        self.assertEqual(registry.get_record_society('unknown_logs', 1, self.path), self.a)

    def test_legacy_mapping_failure_rolls_back_review(self):
        self.legacy_only()
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='unknown_logs' AND record_key='1'")
        self.sql("CREATE TRIGGER fail_map BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='unknown_logs' BEGIN SELECT RAISE(ABORT,'failure'); END")
        with self.assertRaises(Exception):
            self.update()
        self.assertEqual(self.sql('SELECT status FROM unknown_logs WHERE id=1'), [('Pending',)])

    def test_delete_removes_map_but_preserves_image(self):
        self.assertTrue(self.delete())
        self.assertIsNone(registry.get_record_society('unknown_logs', 1, self.path))
        self.assertTrue(Path(self.capture).is_file())
        self.assertFalse(self.delete())

    def test_delete_mapping_failure_restores_record(self):
        self.sql("CREATE TRIGGER fail_delete_map BEFORE DELETE ON sentinel_society_records WHEN OLD.table_name='unknown_logs' BEGIN SELECT RAISE(ABORT,'failure'); END")
        with self.assertRaises(Exception):
            self.delete()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM unknown_logs WHERE id=1'), [(1,)])

    def test_optional_columns_keep_format_and_search_working(self):
        for column in ('reviewed_by', 'reviewed_time', 'notes'):
            self.sql(f'ALTER TABLE unknown_logs DROP COLUMN {column}')
        self.assertEqual(len(self.rows()[0]), 9)
        self.assertTrue(self.rows(keyword='Main Gate'))
        self.assertTrue(self.update())

    def test_status_validation_and_missing_ids_preserved(self):
        with self.assertRaises(ValueError):
            self.update(status='invalid')
        self.assertFalse(self.update(999))
        self.assertFalse(self.delete(999))

    def test_snapshot_access_rechecked_after_society_switch(self):
        self.assertTrue(self.context['_unknown_snapshot_available'](self.capture))
        session.set_current_society(self.b)
        self.assertFalse(self.context['_unknown_snapshot_available'](self.capture))

    def test_shared_foreign_snapshot_path_denied(self):
        self.sql('UPDATE unknown_logs SET image_path=? WHERE id=2', (self.capture,))
        self.assertFalse(self.context['_unknown_snapshot_available'](self.capture))

    def test_actual_image_and_registration_actions_check_before_file_access(self):
        tree = ast.parse((ROOT / 'pages/unknown_persons.py').read_text(encoding='utf-8-sig'))
        page = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'UnknownPersonsPage')
        for name in ('open_image', 'open_registration', 'open_original_file'):
            method = next(n for n in page.body if isinstance(n, ast.FunctionDef) and n.name == name)
            method.decorator_list = []
            context = dict(self.context, messagebox=Mock(), os=Mock())
            exec(compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])), 'UI guard', 'exec'), context)
            if name == 'open_original_file':
                context[name]('foreign.jpg')
            else:
                context[name](Mock(), 'foreign.jpg')
            context['os'].path.isfile.assert_not_called()
            context['messagebox'].showwarning.assert_called_once()

    def test_center_writer_maps_new_pending_record(self):
        self.legacy_only()
        key = self.center_writer()(self.capture, 'Side Gate')
        self.assertEqual(registry.get_record_society('unknown_logs', key, self.path), self.a)
        self.assertEqual(self.sql('SELECT image_path,gate,status FROM unknown_logs WHERE id=?', (key,)), [(self.capture, 'Side Gate', 'Pending')])
        self.assertIsNone(self.center_writer()(None))

    def test_center_mapping_failure_rolls_back_record(self):
        self.legacy_only()
        self.sql("CREATE TRIGGER fail_capture_map BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='unknown_logs' BEGIN SELECT RAISE(ABORT,'failure'); END")
        before = self.sql('SELECT COUNT(*) FROM unknown_logs')
        with self.assertRaises(Exception):
            self.center_writer()(self.capture)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM unknown_logs'), before)

    def test_capture_denied_without_context_or_with_multiple_societies(self):
        writer, cv, _ = self.recognition_writer()
        with self.assertRaises(PermissionError):
            writer(Mock(size=1))
        cv.imwrite.assert_not_called()
        session.clear_current_society()
        with self.assertRaises(PermissionError):
            self.center_writer()(self.capture)
        with self.assertRaises(PermissionError):
            writer(Mock(size=1))
        cv.imwrite.assert_not_called()

    def test_actual_recognition_writer_maps_and_mirrors_once(self):
        self.legacy_only()
        mirror = Mock(return_value={})
        writer, cv, _ = self.recognition_writer(mirror=mirror)
        key = writer(Mock(size=1))
        cv.imwrite.assert_called_once()
        mirror.assert_called_once()
        self.assertEqual(registry.get_record_society('unknown_logs', key, self.path), self.a)
        self.assertEqual(self.sql('SELECT status FROM unknown_logs WHERE id=?', (key,)), [('Pending',)])

    def test_failed_camera_image_write_creates_no_record(self):
        self.legacy_only()
        writer, _, _ = self.recognition_writer(imwrite=Mock(return_value=False))
        before = self.sql('SELECT COUNT(*) FROM unknown_logs')
        self.assertIsNone(writer(Mock(size=1)))
        self.assertEqual(self.sql('SELECT COUNT(*) FROM unknown_logs'), before)

    def test_empty_camera_frame_does_not_touch_database_or_files(self):
        writer, cv, _ = self.recognition_writer()
        self.assertIsNone(writer(None))
        self.assertIsNone(writer(Mock(size=0)))
        cv.imwrite.assert_not_called()

    def test_recognition_mapping_failure_rolls_back_and_skips_alert(self):
        self.legacy_only()
        self.sql("CREATE TRIGGER fail_camera_map BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='unknown_logs' BEGIN SELECT RAISE(ABORT,'failure'); END")
        mirror = Mock()
        writer, _, _ = self.recognition_writer(mirror=mirror)
        before = self.sql('SELECT COUNT(*) FROM unknown_logs')
        with self.assertRaises(Exception):
            writer(Mock(size=1))
        mirror.assert_not_called()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM unknown_logs'), before)

    def test_mirror_failure_keeps_owned_capture_record(self):
        self.legacy_only()
        writer, _, _ = self.recognition_writer(mirror=Mock(side_effect=RuntimeError('mirror unavailable')))
        key = writer(Mock(size=1))
        self.assertEqual(registry.get_record_society('unknown_logs', key, self.path), self.a)

    def incident_helpers(self):
        if not (ROOT / 'unknown/save_unknown.py').exists():
            self.skipTest('unknown/save_unknown.py is not present in this repository checkout')
        context = dict(get_connection=self.connect, begin_unknown_capture=scope.begin_unknown_capture,
                       map_unknown=scope.map_unknown, unknown_condition=scope.unknown_condition,
                       datetime=datetime, DEFAULT_GATE='Main Gate', save_snapshot=Mock(return_value=self.capture),
                       add_security_event=Mock(return_value=99))
        return functions_from('unknown/save_unknown.py',
            ('_insert_unknown_log', 'get_unknown_log_by_image', 'save_unknown_face', 'save_unknown_log_only'), context)

    def test_incident_lookup_preserves_six_columns_and_hides_foreign_record(self):
        context = self.incident_helpers()
        self.assertEqual(len(context['get_unknown_log_by_image'](self.capture)), 6)
        self.assertIsNone(context['get_unknown_log_by_image']('capture2.jpg'))
        session.set_current_society(self.b)
        self.assertIsNone(context['get_unknown_log_by_image'](self.capture))

    def test_incident_writer_maps_record_and_log_only_does_not_duplicate_event(self):
        self.legacy_only()
        context = self.incident_helpers()
        self.assertEqual(context['save_unknown_face'](Mock()), self.capture)
        context['add_security_event'].assert_called_once()
        context['add_security_event'].reset_mock()
        self.assertEqual(context['save_unknown_log_only'](Mock()), self.capture)
        context['add_security_event'].assert_not_called()
        key = context['get_unknown_log_by_image'](self.capture)[0]
        self.assertEqual(registry.get_record_society('unknown_logs', key, self.path), self.a)

    def test_incident_missing_context_does_not_write_snapshot(self):
        context = self.incident_helpers()
        session.clear_current_society()
        with self.assertRaises(PermissionError):
            context['save_unknown_face'](Mock())
        context['save_snapshot'].assert_not_called()

    def test_incident_mapping_failure_keeps_database_unchanged(self):
        self.legacy_only()
        context = self.incident_helpers()
        self.sql("CREATE TRIGGER fail_incident_map BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='unknown_logs' BEGIN SELECT RAISE(ABORT,'failure'); END")
        before = self.sql('SELECT COUNT(*) FROM unknown_logs')
        self.assertIsNone(context['save_unknown_face'](Mock()))
        context['add_security_event'].assert_not_called()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM unknown_logs'), before)


if __name__ == '__main__':
    unittest.main()
