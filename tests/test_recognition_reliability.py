"""Isolated Sentinel recognition regression tests.

Run from the project root:
    python -m unittest discover -s tests -p test_recognition_reliability.py -v

Tests use temporary SQLite databases and simulated camera/speech dependencies.
They never open a real camera or write to the project's society.db.
"""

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

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def module_stub(name, **attributes):
    module = types.ModuleType(name)
    module.__dict__.update(attributes)
    return module


def forbidden_connection():
    raise AssertionError("A test tried to access the live database")


def load_isolated_module(relative_path, name):
    cv = module_stub(
        "cv2",
        data=types.SimpleNamespace(haarcascades="test/"),
        CascadeClassifier=lambda path: Mock(empty=lambda: False),
        resize=lambda face, size: face,
        error=RuntimeError,
    )
    dependencies = {
        "cv2": cv,
        "pyttsx3": module_stub("pyttsx3", init=Mock()),
        "database.create_database": module_stub(
            "database.create_database", get_connection=forbidden_connection,
        ),
        "pages.helpers.security_helper": module_stub(
            "pages.helpers.security_helper",
            save_blacklisted_visitor_alert=Mock(),
            save_unknown_security_alert=Mock(),
        ),
        "ui.returning_visitor_popup": module_stub(
            "ui.returning_visitor_popup", show_returning_visitor_popup=Mock(),
        ),
        "database.resident_notification_db": module_stub(
            "database.resident_notification_db", create_notification=Mock(),
        ),
        "database.resident_activity_db": module_stub(
            "database.resident_activity_db", log_guest_activity=Mock(),
        ),
        "database.blacklist_db": module_stub(
            "database.blacklist_db", is_blacklisted=Mock(return_value=(False, None)),
        ),
        "database.society_staff_entry_db": module_stub(
            "database.society_staff_entry_db", toggle_staff_entry_exit=Mock(),
        ),
        "database.visit_log_db": module_stub(
            "database.visit_log_db", add_visit_log=Mock(),
        ),
    }
    spec = importlib.util.spec_from_file_location(name, PROJECT_ROOT / relative_path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, dependencies):
        spec.loader.exec_module(module)
    return module


recognition = load_isolated_module("recognize_face.py", "tested_recognition")
visitors = load_isolated_module("database/visitor_db.py", "tested_visitors")
security = load_isolated_module("security/ai_security_engine.py", "tested_security")


class RecognitionGateTests(unittest.TestCase):
    def observe_range(self, gate, keys, start, stop, step=0.25):
        actions = []
        now = start
        while now <= stop:
            for key in keys:
                if gate.observe(key, now)[0]:
                    actions.append((key, now))
            gate.finish_frame(set(keys), now)
            now += step
        return actions

    def test_multiple_faces_verify_independently(self):
        gate = recognition.RecognitionGate()
        keys = [("Resident", 1), ("Resident", 2)]
        self.assertEqual(self.observe_range(gate, keys, 0, 10), [(keys[0], 3), (keys[1], 3)])

    def test_continuous_presence_never_toggles_again(self):
        gate = recognition.RecognitionGate()
        self.assertEqual(len(self.observe_range(gate, [("Resident", 1)], 0, 100)), 1)

    def test_brief_loss_does_not_rearm(self):
        gate = recognition.RecognitionGate()
        key = ("Resident", 1)
        self.observe_range(gate, [key], 0, 40)
        gate.finish_frame(set(), 40.25)
        self.assertEqual(self.observe_range(gate, [key], 40.75, 60), [])

    def test_real_absence_and_cooldown_allow_next_scan(self):
        gate = recognition.RecognitionGate()
        key = ("Resident", 1)
        self.observe_range(gate, [key], 0, 4)
        gate.finish_frame(set(), 4.25)
        gate.finish_frame(set(), 7)
        self.assertEqual(self.observe_range(gate, [key], 7.25, 32.75), [])
        self.assertTrue(gate.observe(key, 33)[0])

    def test_speech_delay_does_not_count_as_absence(self):
        gate = recognition.RecognitionGate()
        key = ("Resident", 1)
        self.observe_range(gate, [key], 0, 4)
        self.assertEqual(self.observe_range(gate, [key], 40, 60), [])

    def test_gapped_detections_restart_verification(self):
        gate = recognition.RecognitionGate()
        key = ("Resident", 1)
        self.assertFalse(gate.observe(key, 0)[0])
        self.assertFalse(gate.observe(key, 4)[0])
        self.assertEqual(self.observe_range(gate, [key], 4.25, 7), [(key, 7)])


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = str(Path(self.directory.name) / "society.db")
        self.patches = [
            patch.object(recognition, "DB_PATH", self.path),
            patch.object(visitors, "get_connection", self.connect),
            patch.object(security, "get_connection", self.connect),
            patch.object(recognition, "create_notification", Mock()),
            patch.object(recognition, "log_guest_activity", Mock()),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        with closing(self.connect()) as conn, conn:
            conn.executescript("""
                CREATE TABLE residents(
                    id INTEGER PRIMARY KEY, name TEXT, flat_number TEXT,
                    phone TEXT, status TEXT
                );
                CREATE TABLE family_members(
                    id INTEGER PRIMARY KEY, name TEXT, relation TEXT,
                    phone TEXT, age INTEGER, gender TEXT, resident_id INTEGER,
                    status TEXT
                );
                CREATE TABLE visitors(
                    id INTEGER PRIMARY KEY, name TEXT, phone TEXT, company TEXT,
                    visitor_type TEXT, image_path TEXT, purpose TEXT,
                    visiting_flat TEXT, vehicle_number TEXT, id_proof TEXT,
                    face_folder TEXT, status TEXT, approval_status TEXT
                );
                CREATE TABLE blacklist(
                    id INTEGER PRIMARY KEY, visitor_id INTEGER,
                    reason TEXT, status TEXT
                );
                CREATE TABLE visit_logs(
                    id INTEGER PRIMARY KEY, visitor_id INTEGER,
                    flat_number TEXT, entry_time TEXT, exit_time TEXT,
                    status TEXT, entry_gate TEXT, exit_gate TEXT
                );
                CREATE TABLE face_logs(
                    id INTEGER PRIMARY KEY, person_name TEXT, person_type TEXT,
                    person_id INTEGER, flat_number TEXT, entry_time TEXT,
                    status TEXT, exit_time TEXT
                );
                CREATE TABLE visitor_visit_requests(
                    id INTEGER PRIMARY KEY, visitor_id INTEGER,
                    flat_number TEXT, approval_status TEXT
                );
                INSERT INTO residents VALUES(1, 'Resident', 'A-1', '123', 'Active');
                INSERT INTO family_members VALUES(
                    1, 'Family', 'Brother', '123', 25, 'Male', 1, 'Active'
                );
                INSERT INTO visitors VALUES(
                    1, 'Delivery', '123', 'Company', 'Delivery', '', '',
                    'A-1', '', '', '', 'Registered', 'APPROVED'
                );
                INSERT INTO visitors VALUES(
                    2, 'Other', '456', 'Company', 'Service', '', '',
                    'A-1', '', '', '', 'Registered', 'APPROVED'
                );
                INSERT INTO visitor_visit_requests VALUES(1, 1, 'A-1', 'APPROVED');
            """)

        # Visitor reads now require a selected society. Bind only the disposable
        # fixture; never grant context globally or touch the real project DB.
        society = registry.initialize_societies(
            self.path, 'Recognition Test Society', Path(self.path).parent/'backups'
        )['society']
        session.set_current_society(society['id'])
        self.addCleanup(session.clear_current_society)

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    def sql(self, statement, parameters=()):
        with closing(self.connect()) as conn, conn:
            return conn.execute(statement, parameters).fetchall()

    def approve_entry(self, visitor_id=1, flat="A-1"):
        return recognition.mark_approved_visitor_entry(1, visitor_id, "Delivery", flat)

    def test_wrong_visitor_cannot_use_approval(self):
        self.assertFalse(self.approve_entry(visitor_id=2))
        self.assertEqual(self.sql("SELECT * FROM visit_logs"), [])

    def test_wrong_flat_cannot_use_approval(self):
        self.assertFalse(self.approve_entry(flat="A-2"))
        self.assertEqual(self.sql("SELECT approval_status FROM visitor_visit_requests"), [("APPROVED",)])

    def test_active_blacklist_blocks_approved_entry(self):
        self.sql("INSERT INTO blacklist VALUES(1, 1, 'Blocked', 'ACTIVE')")
        self.assertFalse(self.approve_entry())
        self.assertEqual(self.sql("SELECT * FROM visit_logs"), [])
        self.assertEqual(self.sql("SELECT approval_status FROM visitor_visit_requests"), [("APPROVED",)])

    def test_inactive_blacklist_allows_approved_entry(self):
        self.sql("INSERT INTO blacklist VALUES(1, 1, 'Old block', 'INACTIVE')")
        self.assertTrue(self.approve_entry())
        self.assertEqual(self.sql("SELECT approval_status FROM visitor_visit_requests"), [("USED",)])

    def test_approval_is_consumed_once_even_concurrently(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: self.approve_entry(), range(2)))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM visit_logs"), [(1,)])

    def test_legacy_inside_status_prevents_duplicate_entry(self):
        self.sql("INSERT INTO visit_logs(visitor_id, flat_number, status) VALUES(1, 'A-1', 'Inside')")
        self.assertFalse(self.approve_entry())
        self.assertEqual(recognition.get_last_visitor_status(1), "IN")

    def test_gate_entry_serializes_duplicate_requests(self):
        visitor = visitors.get_visitor_by_id(1)
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: visitors.allow_visitor_entry(visitor), range(2)))
        self.assertEqual(sorted(result[0] for result in results), ["ALLOWED", "ALREADY_INSIDE"])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM visit_logs"), [(1,)])

    def test_gate_entry_rechecks_current_approval(self):
        stale_visitor = visitors.get_visitor_by_id(1)
        self.sql("UPDATE visitors SET approval_status='REJECTED' WHERE id=1")
        self.assertEqual(visitors.allow_visitor_entry(stale_visitor)[0], "REJECTED")
        self.assertEqual(self.sql("SELECT * FROM visit_logs"), [])

    def test_gate_entry_rechecks_active_blacklist(self):
        visitor = visitors.get_visitor_by_id(1)
        self.sql("INSERT INTO blacklist VALUES(1, 1, 'Blocked', 'ACTIVE')")
        self.assertEqual(visitors.allow_visitor_entry(visitor)[0], "BLACKLISTED")

    def test_gate_exit_happens_once_even_concurrently(self):
        self.sql("INSERT INTO visit_logs(visitor_id, flat_number, status) VALUES(1, 'A-1', 'Inside')")
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: visitors.mark_visitor_exit(1), range(2)))
        self.assertEqual(sum(result is not None for result in results), 1)
        self.assertEqual(self.sql("SELECT status, exit_gate FROM visit_logs"), [("OUT", "Main Gate")])

    def test_recognition_exit_happens_once(self):
        self.sql("INSERT INTO visit_logs(visitor_id, flat_number, status) VALUES(1, 'A-1', 'Inside')")
        self.assertTrue(recognition.mark_visitor_exit(1))
        self.assertFalse(recognition.mark_visitor_exit(1))

    def test_face_entry_deduplicates_concurrent_calls(self):
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: recognition.mark_entry("Resident", "Resident", 1, "A-1"), range(2)))
        self.assertEqual(sorted(results), [False, True])
        self.assertEqual(self.sql("SELECT COUNT(*) FROM face_logs"), [(1,)])

    def test_pending_request_is_not_duplicated(self):
        first = recognition.create_visitor_visit_request(1, "A-1")
        self.assertEqual(recognition.create_visitor_visit_request(1, "A-1"), first)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM visitor_visit_requests WHERE approval_status='PENDING'"), [(1,)])

    def test_blocked_visitor_cannot_create_request(self):
        self.sql("INSERT INTO blacklist VALUES(1, 1, 'Blocked', 'ACTIVE')")
        self.assertIsNone(recognition.create_visitor_visit_request(1, "A-1"))

    def test_disabled_resident_and_family_are_rejected(self):
        self.sql("UPDATE residents SET status='Inactive' WHERE id=1")
        self.assertIsNone(recognition.get_person_details("Resident", 1))
        self.assertIsNone(recognition.get_person_details("Family Member", 1))
        self.assertIsNone(security.resolve_person_details("Resident", 1))
        self.assertIsNone(security.resolve_person_details("Family Member", 1))

    def test_deleted_identity_is_unknown_in_security_engine(self):
        security.label_map = {0: {"person_type": "Visitor", "person_id": 99, "person_name": "Deleted"}}
        security.recognizer = Mock(predict=lambda face: (0, 10.0))
        with patch.object(security, "load_recognition_model", return_value=True):
            result = security.recognize_face_details(types.SimpleNamespace(size=1))
        self.assertFalse(result["recognized"])
        self.assertEqual(result["person_type"], "Unknown")

    def test_blacklist_is_resolved_from_current_database(self):
        self.sql("INSERT INTO blacklist VALUES(1, 1, 'Blocked', 'ACTIVE')")
        security.label_map = {0: {"person_type": "Visitor", "person_id": 1, "person_name": "Old name"}}
        security.recognizer = Mock(predict=lambda face: (0, 10.0))
        with patch.object(security, "load_recognition_model", return_value=True):
            result = security.recognize_face_details(types.SimpleNamespace(size=1))
        self.assertEqual(result["person_type"], "Blacklisted")
        self.assertEqual(result["person_name"], "Delivery")
        self.assertEqual(result["blacklist_reason"], "Blocked")

    def test_unregistered_visitor_cannot_use_approval(self):
        self.sql("UPDATE visitors SET status='Pending' WHERE id=1")
        self.assertFalse(self.approve_entry())
        self.assertEqual(self.sql("SELECT * FROM visit_logs"), [])

    def test_prediction_error_returns_unknown(self):
        security.recognizer = Mock()
        security.recognizer.predict.side_effect = RuntimeError("Bad model")
        with patch.object(security, "load_recognition_model", return_value=True):
            self.assertFalse(security.recognize_face_details(types.SimpleNamespace(size=1))["recognized"])

    def test_database_error_returns_unknown(self):
        security.label_map = {0: {"person_type": "Resident", "person_id": 1, "person_name": "Resident"}}
        security.recognizer = Mock(predict=lambda face: (0, 10.0))
        with patch.object(security, "load_recognition_model", return_value=True), patch.object(security, "get_connection", side_effect=sqlite3.OperationalError("Locked")):
            self.assertFalse(security.recognize_face_details(types.SimpleNamespace(size=1))["recognized"])

    def test_invalid_confidence_never_recognizes(self):
        security.label_map = {0: {"person_type": "Resident", "person_id": 1, "person_name": "Resident"}}
        with patch.object(security, "load_recognition_model", return_value=True):
            for confidence in (55.0, 100.0, float("nan"), float("inf")):
                security.recognizer = Mock(predict=lambda face, score=confidence: (0, score))
                self.assertFalse(security.recognize_face_details(types.SimpleNamespace(size=1))["recognized"])


class CameraCleanupTests(unittest.TestCase):
    def test_import_does_not_initialize_speech_or_camera(self):
        module = load_isolated_module("recognize_face.py", "fresh_recognition")
        self.assertIsNone(module.engine)
        self.assertIsNone(module.recognizer)
        self.assertIsNone(module.face_cascade)

    def exercise_failure(self, camera):
        cleanup = Mock()
        cv = types.SimpleNamespace(
            VideoCapture=lambda index: camera,
            destroyAllWindows=cleanup,
            error=RuntimeError,
        )
        with patch.object(recognition, "cv2", cv), patch.object(recognition, "load_recognition_resources", return_value=True):
            self.assertEqual(recognition.run_recognition(), 1)
        camera.release.assert_called_once()
        cleanup.assert_called_once()

    def test_unavailable_camera_is_released(self):
        self.exercise_failure(Mock(isOpened=lambda: False))

    def test_failed_read_is_released(self):
        self.exercise_failure(Mock(isOpened=lambda: True, read=lambda: (False, None)))

    def test_unexpected_read_exception_is_released(self):
        camera = Mock(isOpened=lambda: True)
        camera.read.side_effect = RuntimeError("Disconnected")
        self.exercise_failure(camera)

    def test_keyboard_interrupt_is_released(self):
        camera = Mock(isOpened=lambda: True)
        camera.read.side_effect = KeyboardInterrupt()
        cleanup = Mock()
        cv = types.SimpleNamespace(VideoCapture=lambda index: camera, destroyAllWindows=cleanup, error=RuntimeError)
        with patch.object(recognition, "cv2", cv), patch.object(recognition, "load_recognition_resources", return_value=True):
            self.assertEqual(recognition.run_recognition(), 0)
        camera.release.assert_called_once()
        cleanup.assert_called_once()




class SimulatedCameraWorkflowTests(unittest.TestCase):
    class Frame:
        size = 1

        def __getitem__(self, slices):
            face = SimulatedCameraWorkflowTests.Frame()
            face.label = slices[1].start
            return face

    def run_camera(self, identities, details, blacklist=False):
        counter = {"frame": 0}
        frame = self.Frame()
        camera = Mock(isOpened=lambda: True, read=lambda: (True, frame))
        boxes = [(index, 10, 10, 10) for index in identities]
        cv = types.SimpleNamespace(
            VideoCapture=lambda index: camera,
            destroyAllWindows=Mock(),
            cvtColor=lambda image, code: image,
            resize=lambda image, size: image,
            putText=Mock(),
            rectangle=Mock(),
            imshow=Mock(),
            getWindowProperty=lambda title, prop: 1,
            FONT_HERSHEY_SIMPLEX=0,
            COLOR_BGR2GRAY=0,
            WND_PROP_VISIBLE=0,
            error=RuntimeError,
        )

        def wait_key(delay):
            counter["frame"] += 1
            return ord("q") if counter["frame"] >= 160 else 0

        cv.waitKey = wait_key
        detector = Mock(detectMultiScale=lambda image, **options: boxes)
        predictor = Mock(predict=lambda image: (image.label, 10.0))
        entry = Mock(return_value=True)
        exit_action = Mock(return_value=True)
        alert = Mock()
        staff = Mock(return_value={"action": "EXIT_DENIED_ACTIVE_FLAT", "work_order": {"flat_number": "A-1"}})
        with patch.multiple(
            recognition,
            cv2=cv,
            load_recognition_resources=Mock(return_value=True),
            face_cascade=detector,
            recognizer=predictor,
            label_map=identities,
            speak=Mock(),
            get_person_details=Mock(side_effect=lambda kind, person_id: details[person_id]),
            get_last_status=Mock(return_value=None),
            mark_entry=entry,
            mark_exit=exit_action,
            is_blacklisted=Mock(return_value=(blacklist, "Blocked" if blacklist else None)),
            save_blacklisted_visitor_alert=alert,
            get_last_visitor_status=Mock(return_value=None),
            toggle_staff_entry_exit=staff,
        ), patch.object(recognition.time, "monotonic", side_effect=lambda: counter["frame"] * 0.25):
            self.assertEqual(recognition.run_recognition(), 0)
        camera.release.assert_called_once()
        cv.destroyAllWindows.assert_called_once()
        return entry, exit_action, alert, staff

    def test_two_residents_enter_once_each_in_full_loop(self):
        identities = {
            1: {"person_name": "One", "person_type": "Resident", "person_id": 1},
            2: {"person_name": "Two", "person_type": "Resident", "person_id": 2},
        }
        entry, exit_action, _, _ = self.run_camera(identities, {1: ("One", "A-1", "123"), 2: ("Two", "A-2", "456")})
        self.assertEqual(entry.call_count, 2)
        exit_action.assert_not_called()

    def test_blacklist_alert_only_once_in_full_loop(self):
        identities = {1: {"person_name": "Blocked", "person_type": "Visitor", "person_id": 1}}
        entry, exit_action, alert, _ = self.run_camera(identities, {1: ("Blocked", "123", "Company", "Delivery", None)}, blacklist=True)
        alert.assert_called_once()
        entry.assert_not_called()
        exit_action.assert_not_called()

    def test_guest_face_alone_does_not_grant_entry(self):
        identities = {1: {"person_name": "Guest", "person_type": "Visitor", "person_id": 1}}
        entry, exit_action, _, _ = self.run_camera(identities, {1: ("Guest", "123", "", "Guest", "A-1")})
        entry.assert_not_called()
        exit_action.assert_not_called()

    def test_staff_active_flat_denial_is_preserved(self):
        identities = {1: {"person_name": "Staff", "person_type": "Service Staff", "person_id": 1}}
        entry, _, _, staff = self.run_camera(identities, {1: ("Staff", "123", "Plumber", "Plumbing", "ACTIVE", "REGISTERED")})
        staff.assert_called_once()
        entry.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
