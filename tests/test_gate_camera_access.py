"""Gate authorization and simulated camera close controls; no live camera/DB."""
import ast
import io
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import gate_camera
from database import gate_camera_db
import test_recognition_reliability as reliability


class GateCameraAccessTests(unittest.TestCase):
    def test_camera_purpose_is_always_used(self):
        with patch.object(gate_camera_db, 'portal_society_available', return_value=True), patch.object(
                gate_camera_db, 'verify_society_pin', return_value={'status': 'VERIFIED'}) as verify:
            gate_camera_db.authorize_gate_camera(1, '654321', 'test.db')
        verify.assert_called_once_with(1, '654321', 'CAMERA', 'test.db')

    def test_unscoped_society_never_checks_pin_or_starts_camera(self):
        with patch.object(gate_camera_db, 'portal_society_available', return_value=False), patch.object(
                gate_camera_db, 'verify_society_pin') as verify:
            self.assertEqual(gate_camera_db.authorize_gate_camera(2, '654321')['status'], 'ISOLATION_REQUIRED')
        verify.assert_not_called()

    def test_cancelled_close_keeps_camera_running(self):
        control = gate_camera.GateControl(1, io.StringIO(), lambda: None)
        with patch.object(gate_camera, 'authorize_gate_camera') as authorize:
            self.assertFalse(control.request_close())
        authorize.assert_not_called()
        self.assertFalse(control.stop_event.is_set())

    def test_wrong_close_pin_keeps_camera_running(self):
        control = gate_camera.GateControl(1, io.StringIO(), lambda: '123456')
        with patch.object(gate_camera, 'authorize_gate_camera', return_value={'status': 'INVALID'}):
            self.assertFalse(control.request_close())
        self.assertFalse(control.stop_event.is_set())

    def test_correct_close_pin_stops_camera(self):
        control = gate_camera.GateControl(1, io.StringIO(), lambda: '654321')
        with patch.object(gate_camera, 'authorize_gate_camera', return_value={'status': 'VERIFIED'}):
            self.assertTrue(control.request_close())
        self.assertTrue(control.stop_event.is_set())

    def test_registry_failure_requests_safe_cleanup(self):
        control = gate_camera.GateControl(1, io.StringIO(), lambda: None)
        with patch.object(gate_camera, 'portal_society_available', side_effect=RuntimeError('DB failed')):
            self.assertTrue(control.should_stop())

    def test_parent_stop_command_rechecks_secret(self):
        stream = io.StringIO(json.dumps({'action': 'STOP', 'pin': '654321'})+'\n')
        control = gate_camera.GateControl(1, stream, lambda: None)
        with patch.object(gate_camera, 'authorize_gate_camera', return_value={'status': 'VERIFIED'}) as authorize:
            control.listen()
        authorize.assert_called_once_with(1, '654321', None)
        self.assertTrue(control.stop_event.is_set())

    def test_invalid_stop_does_not_skip_next_authorization(self):
        lines = [{'action': 'STOP', 'pin': 'wrong'}, {'action': 'STOP', 'pin': '654321'}]
        control = gate_camera.GateControl(1, io.StringIO(''.join(json.dumps(x)+'\n' for x in lines)), lambda: None)
        with patch.object(gate_camera, 'authorize_gate_camera', side_effect=[{'status': 'INVALID'}, {'status': 'VERIFIED'}]) as authorize:
            control.listen()
        self.assertEqual(authorize.call_count, 2)

    def test_parent_disconnection_releases_orphan_camera(self):
        control = gate_camera.GateControl(1, io.StringIO(), lambda: None)
        control.listen()
        self.assertTrue(control.should_stop())

    def simulate_close(self, window_error=False):
        recognition = reliability.recognition
        frame = SimpleNamespace(size=1)
        camera = Mock(isOpened=lambda: True, read=Mock(return_value=(True, frame)))
        control = Mock(should_stop=lambda: False)
        control.request_close.side_effect = [False, True]
        cv = SimpleNamespace(VideoCapture=lambda index: camera, destroyAllWindows=Mock(),
                             cvtColor=lambda frame, code: frame, COLOR_BGR2GRAY=0,
                             imshow=Mock(), waitKey=lambda delay: ord('q'),
                             getWindowProperty=Mock(side_effect=RuntimeError('closed')) if window_error else Mock(return_value=1),
                             WND_PROP_VISIBLE=0, error=RuntimeError)
        with patch.multiple(recognition, cv2=cv, load_recognition_resources=Mock(),
                            face_cascade=Mock(detectMultiScale=lambda *args, **kwargs: [])):
            self.assertEqual(recognition.run_gate_recognition(control), 0)
        self.assertEqual(control.request_close.call_count, 2)
        self.assertEqual(camera.read.call_count, 2)
        camera.release.assert_called_once()
        cv.destroyAllWindows.assert_called_once()
        self.assertIsNone(recognition._gate_control)

    def test_q_rejected_then_authorized_and_released(self):
        self.simulate_close()

    def test_window_close_exception_cannot_bypass_pin(self):
        self.simulate_close(window_error=True)

    def test_app_lock_config_and_exit_wait_for_authorized_camera_stop(self):
        path = Path(__file__).resolve().parents[1] / 'main.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        for name in ('show_society_selection', 'show_society_configuration', 'close_application'):
            node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
            stop = Mock()
            namespace = {'gate_camera_running': lambda: True, 'stop_gate_camera': stop}
            exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), 'exec'), namespace)
            namespace[name]()
            stop.assert_called_once_with(after_stop=namespace[name])


if __name__ == '__main__':
    unittest.main()
