"""Visit isolation, concurrency and legacy compatibility; temporary DB only."""
import importlib.util
import sqlite3
import sys
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from database import society_db as registry
from database import society_session as session

ROOT = Path(__file__).resolve().parents[1]
stub = types.ModuleType('database.create_database')
stub.get_connection = lambda: (_ for _ in ()).throw(AssertionError('Live DB blocked'))
spec = importlib.util.spec_from_file_location('isolated_visit_logs', ROOT/'database/visit_log_db.py')
logs = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'database.create_database': stub}): spec.loader.exec_module(logs)


class VisitLogScopeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)/'society.db'; self.addCleanup(session.clear_current_society)
        replacement = patch.object(logs, 'get_connection', self.connect)
        replacement.start(); self.addCleanup(replacement.stop)
        with closing(self.connect()) as conn:
            conn.executescript('''
                CREATE TABLE visitors(id INTEGER PRIMARY KEY,name TEXT,phone TEXT,visitor_type TEXT,
                    image_path TEXT,vehicle_number TEXT);
                INSERT INTO visitors VALUES(1,'Visitor A','111','Delivery','','CAR-A');
                CREATE TABLE visit_logs(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    visitor_id INTEGER REFERENCES visitors(id),flat_number TEXT,entry_time TEXT,
                    exit_time TEXT,status TEXT,entry_gate TEXT,exit_gate TEXT);
            ''')
        self.a = registry.initialize_societies(self.path, 'A', self.path.parent/'backups')['society']['id']
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-B','B','now')")
        self.b = self.sql("SELECT id FROM sentinel_societies WHERE society_code='SOC-B'")[0][0]
        self.sql("INSERT INTO visitors VALUES(2,'Visitor B','222','Guest','','CAR-B')")
        self.sql("INSERT INTO sentinel_society_records VALUES('visitors','2',?)", (self.b,))
        session.set_current_society(self.b); self.lb = logs.add_visit_log(2, '101')
        session.set_current_society(self.a); self.la = logs.add_visit_log(1, '101', status='Inside')

    def connect(self):
        conn = sqlite3.connect(self.path, timeout=30); conn.execute('PRAGMA foreign_keys=ON'); return conn
    def sql(self, query, args=()):
        with closing(self.connect()) as conn, conn: return conn.execute(query, args).fetchall()

    def test_lists_keep_legacy_and_detailed_formats(self):
        self.assertEqual([row[0] for row in logs.get_all_visit_logs()], [self.la])
        self.assertEqual(len(logs.get_visit_log_by_id(self.la)), 6)
        detailed = logs.get_detailed_visit_logs()[0]
        self.assertEqual(len(detailed), 13); self.assertEqual(detailed[2], 'Visitor A')
        session.set_current_society(self.b)
        self.assertEqual([row[0] for row in logs.get_all_visit_logs()], [self.lb])

    def test_search_scopes_every_or_branch(self):
        for keyword in ['Visitor', '101', 'IN', 'CAR', '2026', '1']:
            self.assertTrue(all(row[1] == 1 for row in logs.search_visit_logs(keyword)))
        for keyword in ['Visitor B', '222', 'CAR-B']:
            self.assertEqual(logs.search_visit_logs(keyword), [])
        self.assertEqual(logs.search_visit_logs(''), logs.get_all_visit_logs())

    def test_counts_active_and_today_scoped(self):
        self.assertEqual(logs.visit_count(), 1); self.assertEqual(logs.active_visit_count(), 1)
        self.assertEqual(logs.todays_visit_count(), 1); self.assertEqual(logs.todays_visitor_exit_count(), 0)
        self.assertEqual([row[0] for row in logs.get_active_visits()], [self.la])
        self.assertEqual(logs.get_active_visit_by_visitor(1)[0], self.la)
        self.assertIsNone(logs.get_active_visit_by_visitor(2))

    def test_foreign_read_exit_delete_and_entry_denied(self):
        self.assertIsNone(logs.get_visit_log_by_id(self.lb))
        self.assertFalse(logs.mark_exit(self.lb)); self.assertFalse(logs.mark_visitor_exit(2))
        self.assertFalse(logs.delete_visit_log(self.lb))
        with self.assertRaises(ValueError): logs.add_visit_log(2, '101')
        self.assertEqual(self.sql('SELECT status FROM visit_logs WHERE id=?', (self.lb,)), [('IN',)])

    def test_duplicate_entry_rejected(self):
        with self.assertRaises(ValueError): logs.add_visit_log(1, '101')

    def test_exit_once_and_completed_delete(self):
        with self.assertRaises(ValueError): logs.delete_visit_log(self.la)
        self.assertTrue(logs.mark_exit(self.la, exit_gate='Gate 2'))
        self.assertFalse(logs.mark_exit(self.la)); self.assertEqual(logs.active_visit_count(), 0)
        self.assertEqual(logs.todays_visitor_exit_count(), 1)
        self.assertEqual(self.sql('SELECT status,exit_gate FROM visit_logs WHERE id=?', (self.la,)), [('OUT','Gate 2')])
        self.assertTrue(logs.delete_visit_log(self.la))
        self.assertIsNone(registry.get_record_society('visit_logs', self.la, self.path))

    def test_missing_context_returns_empty_and_denies_entry(self):
        session.clear_current_society()
        self.assertEqual(logs.get_all_visit_logs(), []); self.assertEqual(logs.visit_count(), 0)
        self.assertEqual(logs.get_detailed_visit_logs(), []); self.assertFalse(logs.mark_exit(self.la))
        with self.assertRaises(ValueError): logs.add_visit_log(1, '101')

    def test_inactive_society_denied(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?", (self.a,))
        self.assertEqual(logs.get_all_visit_logs(), []); self.assertFalse(logs.mark_exit(self.la))
        with self.assertRaises(ValueError): logs.add_visit_log(1, '101')

    def test_missing_log_mapping_hidden_with_multiple_societies(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visit_logs' AND record_key=?", (str(self.la),))
        self.assertEqual(logs.get_all_visit_logs(), []); self.assertFalse(logs.mark_exit(self.la))

    def test_missing_visitor_mapping_hidden_with_multiple_societies(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visitors' AND record_key='1'")
        self.assertEqual(logs.get_all_visit_logs(), []); self.assertFalse(logs.mark_exit(self.la))
        with self.assertRaises(ValueError): logs.add_visit_log(1, '101')

    def test_mixed_log_and_visitor_owners_hidden(self):
        self.sql("UPDATE sentinel_society_records SET society_id=? WHERE table_name='visit_logs' AND record_key=?", (self.b,str(self.la)))
        self.assertEqual(logs.get_all_visit_logs(), [])
        session.set_current_society(self.b)
        self.assertEqual([r[0] for r in logs.get_all_visit_logs()], [self.lb])

    def test_new_entry_mapping_is_atomic(self):
        self.assertEqual(registry.get_record_society('visit_logs', self.la, self.path), self.a)
        logs.mark_exit(self.la)
        self.sql("CREATE TRIGGER map_failure BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='visit_logs' BEGIN SELECT RAISE(ABORT,'failure'); END")
        with self.assertRaises(sqlite3.IntegrityError): logs.add_visit_log(1, '101')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visit_logs'), [(2,)])

    def test_delete_mapping_failure_rolls_back(self):
        logs.mark_exit(self.la)
        self.sql("CREATE TRIGGER delete_failure BEFORE DELETE ON sentinel_society_records WHEN OLD.table_name='visit_logs' BEGIN SELECT RAISE(ABORT,'failure'); END")
        with self.assertRaises(sqlite3.IntegrityError): logs.delete_visit_log(self.la)
        self.assertIsNotNone(logs.get_visit_log_by_id(self.la))

    def test_optional_gate_columns_preserved(self):
        self.sql('ALTER TABLE visit_logs DROP COLUMN entry_gate'); self.sql('ALTER TABLE visit_logs DROP COLUMN exit_gate')
        self.assertEqual(logs.get_detailed_visit_logs()[0][9:11], ('Main Gate', None))
        self.assertTrue(logs.mark_exit(self.la)); self.assertTrue(logs.add_visit_log(1, '101'))

    def test_parallel_exit_only_once(self):
        def worker(_):
            session.set_current_society(self.a)
            try: return logs.mark_visitor_exit(1)
            finally: session.clear_current_society()
        with ThreadPoolExecutor(max_workers=4) as pool: result = list(pool.map(worker, range(4)))
        self.assertEqual(result.count(True), 1)

    def test_parallel_entry_only_once(self):
        logs.mark_exit(self.la)
        def worker(_):
            session.set_current_society(self.a)
            try:
                try: return bool(logs.add_visit_log(1, '101'))
                except ValueError: return False
            finally: session.clear_current_society()
        with ThreadPoolExecutor(max_workers=4) as pool: result = list(pool.map(worker, range(4)))
        self.assertEqual(result.count(True), 1)

    def test_validation_still_rejects_invalid_entry(self):
        for args in [(0,'101'), ('bad','101'), (1,''), (1,'101',None,'OUT')]:
            with self.assertRaises(ValueError): logs.add_visit_log(*args)

    def test_single_legacy_society_bridge_keeps_old_gate_rows_visible(self):
        self.sql('DELETE FROM visit_logs WHERE visitor_id=2')
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?', (self.b,))
        self.sql('DELETE FROM visitors WHERE id=2'); self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        self.sql("DELETE FROM sentinel_society_records WHERE table_name IN ('visitors','visit_logs')")
        self.assertEqual([r[0] for r in logs.get_all_visit_logs()], [self.la])
        self.assertTrue(logs.mark_exit(self.la)); key = logs.add_visit_log(1,'101')
        self.assertEqual(registry.get_record_society('visitors', 1, self.path), self.a)
        self.assertEqual(registry.get_record_society('visit_logs', key, self.path), self.a)

if __name__ == '__main__': unittest.main()
