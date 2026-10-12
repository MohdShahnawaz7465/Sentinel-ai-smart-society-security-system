"""Ownership isolation tests using temporary SQLite, never the project DB."""
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from database import society_db as registry
from database import society_scope_db as scope


class SocietyScopeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.path = self.root / 'society.db'
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.executescript('''
                CREATE TABLE society_admins(id INTEGER PRIMARY KEY, role TEXT);
                CREATE TABLE residents(id INTEGER PRIMARY KEY, name TEXT, flat_number TEXT);
                CREATE TABLE visitors(id INTEGER PRIMARY KEY, name TEXT);
                CREATE TABLE visit_logs(id INTEGER PRIMARY KEY,
                    visitor_id INTEGER REFERENCES visitors(id), notes TEXT);
                CREATE TABLE settings(setting_key TEXT PRIMARY KEY,setting_value TEXT);
                INSERT INTO residents VALUES(1,'Resident A','101');
                INSERT INTO visitors VALUES(1,'Visitor A');
                INSERT INTO settings VALUES('name','A');
            ''')
        self.a = registry.initialize_societies(self.path, 'Society A', self.root / 'backups')['society']['id']
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-B','Society B','now')")
        self.b = self.sql("SELECT id FROM sentinel_societies WHERE society_code='SOC-B'")[0][0]
        scope.insert_owned_record(self.b, 'residents', {'id': 2, 'name': 'Resident B', 'flat_number': '101'}, self.path)
        scope.insert_owned_record(self.b, 'visitors', {'id': 2, 'name': 'Visitor B'}, self.path)

    def sql(self, query, parameters=()):
        with closing(sqlite3.connect(self.path)) as conn, conn:
            return conn.execute(query, parameters).fetchall()

    def test_same_flat_number_returns_only_own_society(self):
        for society, name in ((self.a, 'Resident A'), (self.b, 'Resident B')):
            rows = scope.list_owned_records(society, 'residents', {'flat_number': '101'}, database_path=self.path)
            self.assertEqual([row['name'] for row in rows], [name])

    def test_foreign_record_not_returned(self):
        self.assertIsNone(scope.get_owned_record(self.a, 'residents', 2, self.path))
        self.assertIsNone(scope.get_owned_record(self.b, 'residents', 1, self.path))

    def test_unowned_rows_hidden_from_both_societies(self):
        self.sql("INSERT INTO visitors VALUES(99,'Unowned')")
        for society in (self.a, self.b):
            self.assertIsNone(scope.get_owned_record(society, 'visitors', 99, self.path))

    def test_insert_assigns_correct_ownership_atomically(self):
        row = scope.insert_owned_record(self.b, 'visitors', {'name': 'New B'}, self.path)
        self.assertEqual(registry.get_record_society('visitors', row['id'], self.path), self.b)
        self.assertIsNone(scope.get_owned_record(self.a, 'visitors', row['id'], self.path))

    def test_owned_foreign_key_accepted(self):
        row = scope.insert_owned_record(self.b, 'visit_logs', {'visitor_id': 2, 'notes': 'B'}, self.path)
        self.assertEqual(row['visitor_id'], 2)

    def test_cross_society_foreign_key_rolls_back_insert(self):
        with self.assertRaises(scope.SocietyScopeError):
            scope.insert_owned_record(self.a, 'visit_logs', {'visitor_id': 2}, self.path)
        self.assertEqual(self.sql('SELECT * FROM visit_logs'), [])
        self.assertEqual(self.sql("SELECT * FROM sentinel_society_records WHERE table_name='visit_logs'"), [])

    def test_default_foreign_key_also_checked(self):
        self.sql('CREATE TABLE default_links(id INTEGER PRIMARY KEY, visitor_id INTEGER DEFAULT 2 REFERENCES visitors(id), notes TEXT)')
        with self.assertRaises(scope.SocietyScopeError):
            scope.insert_owned_record(self.a, 'default_links', {'notes': 'default FK'}, self.path)
        self.assertEqual(self.sql('SELECT * FROM default_links'), [])

    def test_missing_foreign_key_rolls_back_insert(self):
        with self.assertRaises(sqlite3.IntegrityError):
            scope.insert_owned_record(self.a, 'visit_logs', {'visitor_id': 999}, self.path)
        self.assertEqual(self.sql('SELECT * FROM visit_logs'), [])

    def test_nullable_foreign_key_supported(self):
        row = scope.insert_owned_record(self.a, 'visit_logs', {'notes': 'No visitor'}, self.path)
        self.assertIsNone(row['visitor_id'])

    def test_foreign_update_rejected_and_row_preserved(self):
        with self.assertRaises(scope.SocietyScopeError):
            scope.update_owned_record(self.a, 'residents', 2, {'name': 'Changed'}, self.path)
        self.assertEqual(scope.get_owned_record(self.b, 'residents', 2, self.path)['name'], 'Resident B')

    def test_own_update_preserves_ownership(self):
        row = scope.update_owned_record(self.a, 'residents', 1, {'name': 'Updated A'}, self.path)
        self.assertEqual(row['name'], 'Updated A')
        self.assertEqual(registry.get_record_society('residents', 1, self.path), self.a)

    def test_cross_society_relationship_update_rolls_back_all_fields(self):
        row = scope.insert_owned_record(self.a, 'visit_logs', {'visitor_id': 1, 'notes': 'original'}, self.path)
        with self.assertRaises(scope.SocietyScopeError):
            scope.update_owned_record(self.a, 'visit_logs', row['id'], {'visitor_id': 2, 'notes': 'changed'}, self.path)
        self.assertEqual(scope.get_owned_record(self.a, 'visit_logs', row['id'], self.path), row)

    def test_primary_key_change_rejected(self):
        with self.assertRaises(ValueError):
            scope.update_owned_record(self.a, 'residents', 1, {'id': 5}, self.path)
        self.assertIsNotNone(scope.get_owned_record(self.a, 'residents', 1, self.path))

    def test_mapping_failure_rolls_back_business_insert(self):
        self.sql("""CREATE TRIGGER refuse_owner BEFORE INSERT ON sentinel_society_records
                    BEGIN SELECT RAISE(ABORT,'simulated ownership failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            scope.insert_owned_record(self.a, 'visitors', {'name': 'Never saved'}, self.path)
        self.assertEqual(self.sql("SELECT * FROM visitors WHERE name='Never saved'"), [])

    def test_disabled_or_missing_society_rejected(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?", (self.b,))
        for society in (self.b, 999):
            with self.assertRaises(scope.SocietyScopeError):
                scope.list_owned_records(society, 'residents', database_path=self.path)
            with self.assertRaises(scope.SocietyScopeError):
                scope.insert_owned_record(society, 'visitors', {'name': 'Denied'}, self.path)

    def test_registry_and_unknown_tables_rejected(self):
        for table in ('sentinel_societies', 'sqlite_sequence', 'missing', 'visitors; DROP TABLE residents'):
            with self.assertRaises(ValueError):
                scope.list_owned_records(self.a, table, database_path=self.path)

    def test_unknown_column_and_sql_value_handled_safely(self):
        with self.assertRaises(ValueError):
            scope.list_owned_records(self.a, 'visitors', {'bad_column': 'x'}, database_path=self.path)
        rows = scope.list_owned_records(self.a, 'visitors', {'name': "' OR 1=1 --"}, database_path=self.path)
        self.assertEqual(rows, [])

    def test_pagination_limits_and_null_filter(self):
        scope.insert_owned_record(self.a, 'visitors', {'name': None}, self.path)
        self.assertEqual(len(scope.list_owned_records(self.a, 'visitors', {'name': None}, database_path=self.path)), 1)
        self.assertEqual(len(scope.list_owned_records(self.a, 'visitors', limit=1, offset=1, database_path=self.path)), 1)
        for limit in (0, 501, True):
            with self.assertRaises(ValueError):
                scope.list_owned_records(self.a, 'visitors', limit=limit, database_path=self.path)

    def test_text_primary_key_and_original_schema_preserved(self):
        before = self.sql('PRAGMA table_info(settings)')
        row = scope.insert_owned_record(self.b, 'settings', {'setting_key': 'b_name', 'setting_value': 'B'}, self.path)
        self.assertEqual(scope.get_owned_record(self.b, 'settings', 'b_name', self.path), row)
        self.assertIsNone(scope.get_owned_record(self.a, 'settings', 'b_name', self.path))
        self.assertEqual(self.sql('PRAGMA table_info(settings)'), before)

    def test_parallel_inserts_never_mix_society_ownership(self):
        def save(index):
            society = self.a if index % 2 else self.b
            row = scope.insert_owned_record(society, 'visitors', {'name': f'V{index}'}, self.path)
            return society, row['id']
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(save, range(20)))
        for society, key in results:
            self.assertEqual(registry.get_record_society('visitors', key, self.path), society)
            self.assertIsNone(scope.get_owned_record(self.b if society == self.a else self.a, 'visitors', key, self.path))
        self.assertEqual(self.sql('PRAGMA foreign_key_check'), [])


if __name__ == '__main__':
    unittest.main()
