"""Regression tests for Security Center identity stability.

Run from the project root:
    python -m unittest discover -s tests -p test_security_identity_verification.py -v

Uses simulated frames, camera, widgets and database calls. No real camera or
project database is opened. Tests verify stability, not biometric accuracy.
"""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def stub(name, **attributes):
    module = types.ModuleType(name)
    module.__dict__.update(attributes)
    return module


def load_file(path, name, dependencies):
    spec = importlib.util.spec_from_file_location(name, PROJECT_ROOT / path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, dependencies):
        spec.loader.exec_module(module)
    return module


cv = stub(
    "cv2",
    data=types.SimpleNamespace(haarcascades="test/"),
    CascadeClassifier=lambda path: Mock(empty=lambda: False),
    rectangle=Mock(), putText=Mock(), cvtColor=lambda frame, code: frame,
    FONT_HERSHEY_SIMPLEX=0, COLOR_BGR2RGB=0, error=RuntimeError,
)
engine = load_file("security/ai_security_engine.py", "tested_identity_engine", {
    "cv2": cv,
    "database.create_database": stub("database.create_database", get_connection=Mock()),
})


def person(person_id=2, name="Mohd Shahnawaz", kind="Resident", box=(10, 10, 100, 100), distance=30):
    return engine.make_result(
        kind, name, distance, engine.RESIDENT_COLOR, box,
        person_id=person_id, flat_number="A-1", recognized=kind != "Unknown",
    )


class IdentityVerifierTests(unittest.TestCase):
    def setUp(self):
        self.verifier = engine.IdentityVerifier()

    def feed(self, people, start=0, stop=4, step=0.1):
        results = []
        for index in range(round((stop - start) / step) + 1):
            results = self.verifier.update(people, round(start + index * step, 5))
        return results

    def test_first_prediction_does_not_display_named_identity(self):
        result = self.verifier.update([person()], 0)[0]
        self.assertFalse(result["verified"])
        self.assertEqual(result["name"], "Unverified")
        self.assertIsNone(result["person_id"])
        self.assertFalse(result["event_ready"])

    def test_stable_identity_verifies_after_time_and_frames(self):
        result = self.feed([person()], stop=3.1)[0]
        self.assertTrue(result["verified"])
        self.assertEqual(result["name"], "Mohd Shahnawaz")
        self.assertEqual(result["person_id"], 2)
        self.assertTrue(result["event_ready"])

    def test_alternating_three_names_never_verify(self):
        identities = [person(), person(46, "haw", "Visitor"), person(47, "mahi", "Visitor")]
        for index in range(300):
            result = self.verifier.update([identities[index % 3]], index * 0.1)[0]
            self.assertFalse(result["verified"])
            self.assertFalse(result["event_ready"])
            self.assertNotIn(result["name"], {"Mohd Shahnawaz", "haw", "mahi"})

    def test_label_change_restarts_full_verification(self):
        self.feed([person(46, "haw", "Visitor")], stop=2)
        result = self.feed([person()], start=2.1, stop=5)[0]
        self.assertFalse(result["verified"])
        self.assertTrue(self.verifier.update([person()], 5.2)[0]["verified"])

    def test_confirmed_track_cannot_log_another_name(self):
        first = self.feed([person()], stop=3.1)[0]
        self.verifier.mark_event(first)
        second = self.feed([person(46, "haw", "Visitor")], start=3.2, stop=12)[0]
        self.assertEqual(second["verification_state"], "uncertain")
        self.assertFalse(second["verified"])
        self.assertFalse(second["event_ready"])

    def test_unknown_never_inherits_last_recognized_person(self):
        self.feed([person()], stop=3.1)
        result = self.verifier.update([person(None, "Unknown", "Unknown", distance=70)], 3.2)[0]
        self.assertEqual(result["type"], "Unknown")
        self.assertEqual(result["name"], "Unknown")
        self.assertIsNone(result["person_id"])
        self.assertFalse(result["verified"])

    def test_distinct_faces_verify_independently(self):
        first = person(box=(0, 0, 80, 80))
        second = person(46, "haw", "Visitor", box=(200, 0, 80, 80))
        result = self.feed([first, second], stop=3.1)
        self.assertTrue(all(row["verified"] for row in result))
        self.assertNotEqual(result[0]["track_id"], result[1]["track_id"])

    def test_detector_order_changes_do_not_mix_tracks(self):
        first = person(box=(0, 0, 80, 80))
        second = person(46, "haw", "Visitor", box=(200, 0, 80, 80))
        for index in range(33):
            people = [first, second] if index % 2 else [second, first]
            result = self.verifier.update(people, index * 0.1)
        self.assertTrue(all(row["verified"] for row in result))

    def test_two_faces_with_same_label_do_not_combine_votes(self):
        self.feed([person(box=(0, 0, 80, 80))], stop=2)
        second = person(box=(200, 0, 80, 80))
        result = self.verifier.update([person(box=(0, 0, 80, 80)), second], 2.1)
        self.assertFalse(result[1]["verified"])
        self.assertEqual(result[1]["verification_samples"], 1)

    def test_disappearance_requires_fresh_verification(self):
        first = self.feed([person()], stop=3.1)[0]
        self.verifier.update([], 4.2)
        result = self.verifier.update([person(46, "haw", "Visitor")], 4.3)[0]
        self.assertNotEqual(first["track_id"], result["track_id"])
        self.assertFalse(result["verified"])
        self.assertTrue(self.feed([person(46, "haw", "Visitor")], start=4.4, stop=7.4)[0]["verified"])

    def test_sparse_frames_cannot_verify(self):
        for index in range(20):
            self.assertFalse(self.verifier.update([person()], index * 0.7)[0]["verified"])

    def test_event_emitted_once_for_continuously_visible_face(self):
        result = self.feed([person()], stop=3.1)[0]
        self.verifier.mark_event(result)
        self.assertFalse(self.feed([person()], start=3.2, stop=10)[0]["event_ready"])

    def test_blacklist_activation_keeps_identity_and_emits_alert(self):
        result = self.feed([person(46, "haw", "Visitor")], stop=3.1)[0]
        self.verifier.mark_event(result)
        blocked = self.verifier.update([person(46, "haw", "Blacklisted")], 3.2)[0]
        self.assertTrue(blocked["verified"])
        self.assertTrue(blocked["event_ready"])
        self.assertEqual(blocked["type"], "Blacklisted")

    def test_invalid_scores_never_verify(self):
        for score in (-1, 55, 80, float("nan"), float("inf")):
            self.verifier.reset()
            result = self.feed([person(distance=score)], stop=4)[0]
            self.assertFalse(result["verified"])
            self.assertEqual(result["type"], "Unknown")


class SecurityCenterIntegrationTests(unittest.TestCase):
    def setUp(self):
        colors = {key: "test-color" for key in (
            "app_bg", "card", "text_secondary", "text", "success", "warning", "danger",
        )}
        dependencies = {
            "cv2": cv,
            "customtkinter": stub("customtkinter", CTkImage=lambda **options: object()),
            "PIL": stub("PIL", Image=types.SimpleNamespace(fromarray=lambda frame: frame)),
            "ui.notification": stub("ui.notification", show_notification=Mock()),
            "ui.layout": stub("ui.layout", create_page=Mock()),
            "ui.theme": stub("ui.theme", COLORS=colors, FONTS={"card_title": ()}, SIZES={"card_corner": 12}, frame_style=Mock()),
            "security.ai_security_engine": engine,
            "security.snapshot_manager": stub("security.snapshot_manager", save_snapshot=Mock(return_value="evidence.jpg")),
            "security.person_tracker": stub("security.person_tracker", should_process=Mock(return_value=True), update_tracker=Mock()),
            "database.security_event_db": stub("database.security_event_db", add_security_event=Mock()),
            "database.create_database": stub("database.create_database", get_connection=Mock()),
        }
        self.page = load_file("pages/security_center.py", "tested_security_center", dependencies)
        for name in ("camera_label", "name_label", "type_label", "confidence_label", "status_label"):
            setattr(self.page, name, Mock())
        self.page.camera = Mock(read=lambda: (True, types.SimpleNamespace(size=1)))
        self.page.add_event = Mock()
        self.page.save_unknown_log = Mock(return_value=1)
        self.page._schedule_next_frame = Mock()

    def frame(self, people, now):
        with patch.object(self.page, "recognize_person", return_value=people), patch.object(self.page.time, "monotonic", return_value=now):
            self.page.update_camera()

    def test_alternating_predictions_save_no_named_snapshots_or_events(self):
        identities = [person(), person(46, "haw", "Visitor"), person(47, "mahi", "Visitor")]
        for index in range(100):
            self.frame([identities[index % 3]], index * 0.1)
        self.page.save_snapshot.assert_not_called()
        self.page.add_security_event.assert_not_called()
        self.page.show_notification.assert_not_called()

    def test_stable_resident_saves_one_correct_event(self):
        for index in range(70):
            self.frame([person()], index * 0.1)
        self.page.save_snapshot.assert_called_once()
        self.page.add_security_event.assert_called_once()
        event = self.page.add_security_event.call_args.kwargs
        self.assertEqual(event["name"], "Mohd Shahnawaz")
        self.assertEqual(event["person_id"], 2)
        self.assertEqual(event["event_type"], "RESIDENT_RECOGNIZED")

    def test_other_label_on_confirmed_face_never_saves_new_named_event(self):
        for index in range(40):
            self.frame([person()], index * 0.1)
        for index in range(40, 100):
            self.frame([person(46, "haw", "Visitor")], index * 0.1)
        self.page.add_security_event.assert_called_once()
        self.assertEqual(self.page.name_label.configure.call_args.kwargs["text"], "Unverified")

    def test_unknown_creates_unknown_log_without_reusing_resident(self):
        for index in range(40):
            self.frame([person()], index * 0.1)
        for index in range(40, 80):
            self.frame([person(None, "Unknown", "Unknown", distance=70)], index * 0.1)
        self.page.save_unknown_log.assert_called_once_with("evidence.jpg", gate="Main Gate")
        self.assertEqual(self.page.add_security_event.call_args.kwargs["person_type"], "Unknown")
        self.assertIsNone(self.page.add_security_event.call_args.kwargs["person_id"])

    def test_stop_camera_clears_verification_state(self):
        self.frame([person()], 0)
        self.assertTrue(self.page.identity_verifier.tracks)
        self.page.stop_security_camera()
        self.assertEqual(self.page.identity_verifier.tracks, {})
        self.page.camera_label.after_cancel.assert_not_called()
        self.assertIsNone(self.page.camera)


if __name__ == "__main__":
    unittest.main(verbosity=2)
