"""Unknown registration checks on disposable DBs; UI/file/camera calls are mocked."""
import ast
import subprocess
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from pathlib import Path
from unittest.mock import Mock, patch
import test_security_event_scope as fixture
from database import society_session as session
from database import society_db as registry
from database import unknown_registration_scope as scope
from database.visitor_scope import guard_visitor_delete, cleanup_deleted_visitor_maps

ROOT = Path(__file__).resolve().parents[1]
tree = ast.parse((ROOT / 'pages/register_unknown_visitor.py').read_text(encoding='utf-8-sig'))
names = ('_create_visitor_record', '_complete_visitor_registration', '_mark_unknown_registered',
         '_delete_incomplete_visitor', 'train_model_background', '_start_registration_worker')
nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]


class UnknownRegistrationScopeTests(unittest.TestCase):
    connect = fixture.SecurityEventScopeTests.connect
    sql = fixture.SecurityEventScopeTests.sql
    add = fixture.SecurityEventScopeTests.add

    def setUp(self):
        fixture.SecurityEventScopeTests.setUp(self)
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?', (self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?', (self.b,))
        for column in ('phone', 'company', 'visitor_type', 'image_path', 'purpose', 'vehicle_number',
                       'id_proof', 'face_folder', 'approval_status', 'approved_by', 'approval_time', 'email'):
            self.sql(f'ALTER TABLE visitors ADD COLUMN {column} TEXT')
        self.sql('''CREATE TABLE unknown_logs(id INTEGER PRIMARY KEY,image_path TEXT,date TEXT,time TEXT,
            gate TEXT,status TEXT,reviewed_by TEXT,reviewed_time TEXT,notes TEXT)''')
        self.sql("INSERT INTO unknown_logs VALUES(1,'unknown.jpg','2026-10-10','12-00-00','Main Gate','Pending',NULL,NULL,NULL)")
        self.sql("INSERT INTO sentinel_society_records VALUES('unknown_logs','1',?)", (self.a,))
        self.sql('''CREATE TABLE face_registry(id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_name TEXT,person_type TEXT,person_id INTEGER,dataset_path TEXT,
            UNIQUE(person_type,person_id))''')
        self.remove_dataset = Mock()
        self.context = {
            '__file__': str(ROOT / 'pages/register_unknown_visitor.py'),
            'get_connection': self.connect, 'begin_unknown_registration': scope.begin_unknown_registration,
            'require_snapshot': scope.require_snapshot, 'require_visitor': scope.require_visitor,
            'require_face_rows': scope.require_face_rows, 'guard_visitor_delete': guard_visitor_delete,
            'cleanup_deleted_visitor_maps': cleanup_deleted_visitor_maps,
            'remove_visitor_dataset': self.remove_dataset, 'subprocess': subprocess,
            'os': __import__('os'), 'sys': sys, 'threading': threading, 'copy_context': copy_context,
        }
        exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), 'registration', 'exec'), self.context)

    def create(self, image='unknown.jpg'):
        return self.context['_create_visitor_record']('New Visitor', '123', 'Company', 'Guest',
                        'Visit', '101', 'UP123', 'mail@example.com', image)

    def complete(self, key):
        return self.context['_complete_visitor_registration'](key, 'profile.jpg', f'dataset/Visitor_{key}')

    def mark(self, key):
        return self.context['_mark_unknown_registered']('unknown.jpg', key)

    def cleanup(self, key):
        return self.context['_delete_incomplete_visitor'](key)

    def test_new_visitor_and_ownership_saved_together(self):
        key = self.create()
        self.assertEqual(registry.get_record_society('visitors', key, self.path), self.a)
        self.assertEqual(self.sql('SELECT status,approval_status,email FROM visitors WHERE id=?', (key,)),
                         [('Active', 'PENDING', 'mail@example.com')])

    def test_missing_context_rejected(self):
        session.clear_current_society()
        with self.assertRaises(PermissionError):
            self.create()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visitors'), [(2,)])

    def test_inactive_society_rejected(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?", (self.a,))
        with self.assertRaises(PermissionError):
            self.create()

    def test_multiple_societies_keep_global_model_registration_disabled(self):
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time,status) VALUES('SOC-B','B','now','INACTIVE')")
        with self.assertRaises(PermissionError):
            self.create()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visitors'), [(2,)])

    def test_missing_or_processed_snapshot_rejected(self):
        with self.assertRaises(PermissionError):
            self.create(image='foreign.jpg')
        for status in ('Registered', 'Dismissed'):
            self.sql('UPDATE unknown_logs SET status=? WHERE id=1', (status,))
            with self.assertRaises(ValueError):
                self.create()

    def test_unmapped_single_legacy_snapshot_bound_in_same_transaction(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='unknown_logs'")
        self.create()
        self.assertEqual(registry.get_record_society('unknown_logs', 1, self.path), self.a)

    def test_visitor_mapping_failure_rolls_back_legacy_snapshot_binding(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='unknown_logs'")
        self.sql("CREATE TRIGGER fail_map BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='visitors' BEGIN SELECT RAISE(ABORT,'mapping failure'); END")
        with self.assertRaises(Exception):
            self.create()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visitors'), [(2,)])
        self.assertIsNone(registry.get_record_society('unknown_logs', 1, self.path))

    def test_duplicate_snapshot_registration_rejected(self):
        self.create()
        with self.assertRaises(ValueError):
            self.create()

    def test_complete_maps_face_and_preserves_visitor_paths(self):
        key = self.create()
        self.complete(key)
        face = self.sql('SELECT id FROM face_registry')[0][0]
        self.assertEqual(registry.get_record_society('face_registry', face, self.path), self.a)
        self.assertEqual(self.sql('SELECT image_path,face_folder FROM visitors WHERE id=?', (key,)),
                         [('profile.jpg', f'dataset/Visitor_{key}')])
        self.complete(key)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM face_registry'), [(1,)])

    def test_face_mapping_failure_rolls_back_paths_and_registry(self):
        key = self.create()
        self.sql("CREATE TRIGGER fail_face_map BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='face_registry' BEGIN SELECT RAISE(ABORT,'mapping failure'); END")
        with self.assertRaises(Exception):
            self.complete(key)
        self.assertEqual(self.sql('SELECT image_path,face_folder FROM visitors WHERE id=?', (key,)), [('unknown.jpg', None)])
        self.assertEqual(self.sql('SELECT COUNT(*) FROM face_registry'), [(0,)])

    def test_unmapped_visitor_cannot_complete_mark_or_cleanup(self):
        key = self.create()
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visitors' AND record_key=?", (str(key),))
        with self.assertRaises(PermissionError):
            self.complete(key)
        with self.assertRaises(PermissionError):
            self.mark(key)
        self.cleanup(key)
        self.remove_dataset.assert_not_called()
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visitors WHERE id=?', (key,)), [(1,)])

    def test_mark_registered_preserves_audit_row(self):
        key = self.create()
        self.complete(key)
        self.assertTrue(self.mark(key))
        self.assertEqual(self.sql('SELECT status,reviewed_by,notes FROM unknown_logs WHERE id=1'),
                         [('Registered', 'Security Admin', f'Registered as Visitor ID {key}')])
        self.assertEqual(registry.get_record_society('unknown_logs', 1, self.path), self.a)

    def test_optional_unknown_review_columns_supported(self):
        for column in ('reviewed_by', 'reviewed_time', 'notes'):
            self.sql(f'ALTER TABLE unknown_logs DROP COLUMN {column}')
        key = self.create()
        self.assertTrue(self.mark(key))

    def test_cleanup_removes_only_owned_visitor_faces_and_maps(self):
        key = self.create()
        self.complete(key)
        self.cleanup(key)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visitors'), [(2,)])
        self.assertEqual(self.sql('SELECT COUNT(*) FROM face_registry'), [(0,)])
        self.assertIsNone(registry.get_record_society('visitors', key, self.path))
        self.remove_dataset.assert_called_once_with(key)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM unknown_logs'), [(1,)])

    def test_cleanup_database_failure_does_not_delete_dataset(self):
        key = self.create()
        self.complete(key)
        self.sql("CREATE TRIGGER fail_cleanup BEFORE DELETE ON visitors BEGIN SELECT RAISE(ABORT,'delete failed'); END")
        self.cleanup(key)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM face_registry'), [(1,)])
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visitors WHERE id=?', (key,)), [(1,)])
        self.remove_dataset.assert_not_called()

    def test_cleanup_none_and_missing_visitor_are_safe(self):
        self.cleanup(None)
        self.cleanup(999)
        self.remove_dataset.assert_not_called()

    def test_worker_receives_context_without_changing_parent(self):
        seen = []
        def worker():
            seen.append(session.get_current_society())
            session.clear_current_society()
        thread = self.context['_start_registration_worker'](worker)
        thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(seen, [self.a])
        self.assertEqual(session.get_current_society(), self.a)

    def test_training_requires_society_and_preserves_callback_contract(self):
        callback = Mock()
        session.clear_current_society()
        with patch.object(subprocess, 'run', Mock()) as launch:
            self.context['train_model_background'](callback)
            launch.assert_not_called()
        self.assertFalse(callback.call_args.args[0])
        session.set_current_society(self.a)
        with patch.object(subprocess, 'run', return_value=Mock(returncode=0, stdout='trained', stderr='')) as launch:
            self.context['train_model_background'](callback)
            self.assertTrue(callback.call_args.args[0])
            self.assertEqual(callback.call_args.args[1], 'trained')
            self.assertEqual(launch.call_args.args[0][0], sys.executable)

    def test_popup_checks_snapshot_before_file_or_ui_access(self):
        node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'register_unknown_popup')
        context = dict(self.context, messagebox=Mock(), os=Mock())
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), 'popup', 'exec'), context)
        self.assertIsNone(context['register_unknown_popup']('missing.jpg'))
        context['messagebox'].showerror.assert_called_once()
        context['os'].path.isfile.assert_not_called()

    def test_parallel_creation_creates_one_visitor_for_snapshot(self):
        def work(_):
            session.set_current_society(self.a)
            try:
                try:
                    return self.create()
                except ValueError:
                    return None
            finally:
                session.clear_current_society()
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(work, range(4)))
        self.assertEqual(sum(key is not None for key in results), 1)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visitors'), [(3,)])


if __name__ == '__main__':
    unittest.main()
