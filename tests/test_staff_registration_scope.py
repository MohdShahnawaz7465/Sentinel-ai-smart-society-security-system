"""Regression tests for society-isolated staff registration requests.

Only disposable databases are used.  The flat-work fixture provides two active
societies and valid linked Manager accounts without touching the real DB.
"""
import unittest
from contextlib import closing
from unittest.mock import patch

import test_staff_work_scope as fixture
from database import society_session as session
from database import society_db as registry
from database import staff_registration_request_db as requests
from database.create_database import _ensure_staff_registration_pending_phone_index


class StaffRegistrationRequestScopeTests(unittest.TestCase):
    connect = fixture.StaffWorkScopeTests.connect
    sql = fixture.StaffWorkScopeTests.sql
    map = fixture.StaffWorkScopeTests.map
    reject_mapping = fixture.StaffWorkScopeTests.reject_mapping

    # The fixture's setUp builds each society's work-order test records by calling
    # self.create(), so expose its helper without inheriting its other test cases.
    def create(self, **kwargs):
        return fixture.StaffWorkScopeTests.create(self, **kwargs)

    def setUp(self):
        fixture.StaffWorkScopeTests.setUp(self)

        with closing(self.connect()) as conn:
            conn.executescript('''
                ALTER TABLE security_staff ADD COLUMN registration_request_id INTEGER;
                ALTER TABLE security_staff ADD COLUMN face_folder TEXT;
                ALTER TABLE society_service_staff ADD COLUMN registration_request_id INTEGER;
                ALTER TABLE society_service_staff ADD COLUMN face_folder TEXT;

                CREATE TABLE staff_registration_requests(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    full_name TEXT NOT NULL,
                    phone TEXT NOT NULL,
                    email TEXT,
                    staff_group TEXT NOT NULL,
                    staff_type TEXT NOT NULL,
                    skills TEXT,
                    address TEXT,
                    photo_path TEXT,
                    id_proof_path TEXT,
                    request_status TEXT NOT NULL DEFAULT 'PENDING',
                    manager_id INTEGER,
                    manager_name TEXT,
                    review_notes TEXT,
                    approved_profile_id INTEGER,
                    face_enrollment_status TEXT NOT NULL DEFAULT 'NOT_STARTED',
                    face_folder TEXT,
                    submitted_time TEXT DEFAULT (datetime('now','localtime')),
                    reviewed_time TEXT,
                    face_enrolled_time TEXT
                );
                CREATE INDEX idx_staff_registration_pending_phone
                    ON staff_registration_requests(LOWER(TRIM(phone)))
                    WHERE UPPER(COALESCE(request_status, 'PENDING')) = 'PENDING';
                CREATE TABLE face_registry(
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person_name TEXT,
                    person_type TEXT,
                    person_id INTEGER,
                    dataset_path TEXT,
                    UNIQUE(person_type, person_id)
                );
            ''')
            conn.commit()

        self.request_patcher = patch.object(requests, 'get_connection', self.connect)
        self.request_patcher.start()
        self.addCleanup(self.request_patcher.stop)
        session.set_current_society(self.a)

    def submit(self, name='Applicant', phone='9000000001', staff_group='SERVICE_STAFF'):
        return requests.submit_staff_registration_request(
            full_name=name,
            phone=phone,
            staff_group=staff_group,
            staff_type='PLUMBER' if staff_group == 'SERVICE_STAFF' else 'GUARD',
            email=f'{name.lower().replace(" ", ".")}@example.test',
        )

    def test_request_reads_and_counts_are_selected_society_scoped(self):
        request_a = self.submit('Applicant A')
        self.assertEqual(registry.get_record_society(
            'staff_registration_requests', request_a, self.path), self.a)
        self.assertEqual([r['id'] for r in requests.get_staff_registration_requests()], [request_a])
        self.assertEqual(requests.staff_registration_request_counts()['ALL'], 1)

        session.set_current_society(self.b)
        request_b = self.submit('Applicant B', '9000000002')
        self.assertIsNone(requests.get_staff_registration_request(request_a))
        self.assertEqual([r['id'] for r in requests.get_staff_registration_requests()], [request_b])
        self.assertEqual(requests.get_requests_awaiting_face_enrollment(), [])
        self.assertEqual(requests.staff_registration_request_counts()['ALL'], 1)

        session.set_current_society(self.a)
        self.assertEqual([r['id'] for r in requests.get_staff_registration_requests()], [request_a])
        self.assertEqual(requests.staff_registration_request_counts()['ALL'], 1)

    def test_pending_phone_duplicate_is_local_to_each_society(self):
        request_a = self.submit('Applicant A', '9000000009')
        with self.assertRaisesRegex(ValueError, 'already exists'):
            self.submit('Applicant A duplicate', '9000000009')

        session.set_current_society(self.b)
        request_b = self.submit('Applicant B same phone', '9000000009')
        self.assertNotEqual(request_a, request_b)
        self.assertEqual(requests.staff_registration_request_counts()['PENDING'], 1)

        session.set_current_society(self.a)
        self.assertEqual(requests.staff_registration_request_counts()['PENDING'], 1)

    def test_foreign_manager_cannot_approve_or_reject_request(self):
        request_a = self.submit('Applicant A')
        session.set_current_society(self.b)

        with self.assertRaisesRegex(ValueError, 'not found in this society'):
            requests.approve_staff_registration_request(request_a, 2, 'Manager B')
        with self.assertRaisesRegex(ValueError, 'not found in this society'):
            requests.reject_staff_registration_request(request_a, 2, 'Manager B', 'Not allowed')
        self.assertFalse(requests.cancel_staff_registration_request(request_a, '9000000001'))
        self.assertEqual(self.sql(
            'SELECT request_status,manager_id FROM staff_registration_requests WHERE id=?',
            (request_a,)), [('PENDING', None)])

        session.set_current_society(self.a)
        result = requests.approve_staff_registration_request(request_a, 1, 'Manager A')
        self.assertFalse(result['already_approved'])
        self.assertEqual(registry.get_record_society(
            'staff_registration_requests', request_a, self.path), self.a)
        self.assertEqual(registry.get_record_society(
            'society_service_staff', result['profile_id'], self.path), self.a)
        self.assertEqual(self.sql(
            'SELECT request_status,approved_profile_id FROM staff_registration_requests WHERE id=?',
            (request_a,)), [('APPROVED', result['profile_id'])])

    def test_unmapped_historical_request_fails_closed_when_multiple_societies_exist(self):
        self.sql('''INSERT INTO staff_registration_requests(
            full_name,phone,staff_group,staff_type,request_status
        ) VALUES('Unmapped Historic','9000000099','SERVICE_STAFF','PLUMBER','PENDING')''')
        historic_id = self.sql(
            "SELECT id FROM staff_registration_requests WHERE phone='9000000099'")[0][0]

        self.assertIsNone(requests.get_staff_registration_request(historic_id))
        self.assertNotIn(historic_id, [r['id'] for r in requests.get_staff_registration_requests()])
        with self.assertRaisesRegex(ValueError, 'not found in this society'):
            requests.reject_staff_registration_request(historic_id, 1, 'Manager A', 'Should remain hidden')
        self.assertIsNone(registry.get_record_society(
            'staff_registration_requests', historic_id, self.path))

    def test_missing_or_inactive_society_fails_closed(self):
        request_a = self.submit()
        session.clear_current_society()
        self.assertEqual(requests.get_staff_registration_requests(), [])
        self.assertIsNone(requests.get_staff_registration_request(request_a))
        self.assertEqual(requests.staff_registration_request_counts()['ALL'], 0)
        with self.assertRaises(PermissionError):
            self.submit('No Context', '9000000003')

        session.set_current_society(self.a)
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?", (self.a,))
        self.assertEqual(requests.get_staff_registration_requests(), [])
        with self.assertRaises(PermissionError):
            self.submit('Inactive Society', '9000000004')

    def test_startup_migrates_old_global_unique_phone_index_once(self):
        with closing(self.connect()) as conn:
            # Recreate the exact legacy constraint, then run the startup migration.
            conn.execute("DROP INDEX IF EXISTS idx_staff_registration_pending_phone")
            conn.execute("""
                CREATE UNIQUE INDEX idx_staff_registration_pending_phone
                ON staff_registration_requests(LOWER(TRIM(phone)))
                WHERE UPPER(COALESCE(request_status, 'PENDING')) = 'PENDING'
            """)
            _ensure_staff_registration_pending_phone_index(conn.cursor())
            info = conn.execute(
                "PRAGMA index_list('staff_registration_requests')"
            ).fetchall()
            index = next(row for row in info if row[1] == 'idx_staff_registration_pending_phone')
            self.assertEqual(index[2], 0, 'pending phone index must no longer be globally unique')
            conn.execute("INSERT INTO staff_registration_requests(full_name,phone,staff_group,staff_type) VALUES('A','9000000033','SERVICE_STAFF','PLUMBER')")
            conn.execute("INSERT INTO staff_registration_requests(full_name,phone,staff_group,staff_type) VALUES('B','9000000033','SERVICE_STAFF','PLUMBER')")
            conn.commit()
            # A second startup is idempotent and leaves the usable index in place.
            _ensure_staff_registration_pending_phone_index(conn.cursor())
            conn.commit()
            self.assertEqual(conn.execute(
                "SELECT COUNT(*) FROM staff_registration_requests WHERE phone='9000000033'"
            ).fetchone()[0], 2)

    def test_request_owner_mapping_failure_rolls_back_submission(self):
        self.sql("CREATE TRIGGER reject_request_map BEFORE INSERT ON sentinel_society_records "
                 "WHEN NEW.table_name='staff_registration_requests' "
                 "BEGIN SELECT RAISE(ABORT,'mapping failure'); END")
        with self.assertRaises(Exception):
            self.submit('Mapping Failure', '9000000010')
        self.assertEqual(self.sql(
            "SELECT COUNT(*) FROM staff_registration_requests WHERE phone='9000000010'"), [(0,)])
        self.assertIsNone(registry.get_record_society(
            'staff_registration_requests', 1, self.path))


if __name__ == '__main__':
    unittest.main()
