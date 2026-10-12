"""PIN-protected launcher for the existing recognition workflow.

Main sends credentials through a private stdin pipe, never command arguments.
The child rechecks authorization before importing recognition/opening a camera.
Q/window close require a fresh Gate Camera PIN. Hardware errors still release
resources immediately. Operating-system process termination is outside app PIN
controls. Importing this launcher starts neither camera nor UI.
"""
import argparse
import json
import signal
import sys
import threading
from database.gate_camera_db import authorize_gate_camera
from database.society_access_db import portal_society_available
from database.society_session import set_current_society, clear_current_society


class GateControl:
    def __init__(self, society_id, stream, ask_pin, database_path=None):
        self.society_id = society_id
        self.stream = stream
        self.ask_pin = ask_pin
        self.database_path = database_path
        self.stop_event = threading.Event()

    def request_close(self):
        pin = self.ask_pin()
        if pin is None:
            return False
        try:
            result = authorize_gate_camera(self.society_id, pin, self.database_path)
            if result['status'] == 'VERIFIED':
                self.stop_event.set()
                return True
            print('Camera remains open: Gate Camera PIN rejected.', flush=True)
            return False
        except Exception:
            print('Camera remains open: unable to authorize closure.', flush=True)
            return False
        finally:
            pin = None

    def should_stop(self):
        if self.stop_event.is_set():
            return True
        try:
            return not portal_society_available(self.society_id, self.database_path)
        except Exception:
            # A database/authorization failure must stop recognition safely.
            return True

    def listen(self):
        try:
            for line in self.stream:
                try:
                    message = json.loads(line)
                    if message.get('action') != 'STOP':
                        continue
                    result = authorize_gate_camera(self.society_id, message.get('pin'), self.database_path)
                    message.clear()
                    if result['status'] == 'VERIFIED':
                        self.stop_event.set()
                        return
                except (ValueError, TypeError, AttributeError):
                    continue
        finally:
            # Parent crash/pipe closure must not leave an orphan camera running.
            self.stop_event.set()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--society-id', required=True, type=int)
    args = parser.parse_args()
    try:
        message = json.loads(sys.stdin.readline())
        result = authorize_gate_camera(args.society_id, message.get('pin'))
        message.clear()
        if result['status'] != 'VERIFIED':
            print('Gate Camera authorization denied.', flush=True)
            return 1
    except Exception:
        print('Gate Camera authorization failed.', flush=True)
        return 1

    from tkinter import Tk, simpledialog
    root = Tk()
    root.withdraw()
    def ask_pin():
        return simpledialog.askstring('Close Gate Camera',
                                      'Enter Gate Camera PIN to close recognition:',
                                      show='*', parent=root)
    control = GateControl(args.society_id, sys.stdin, ask_pin)
    listener = threading.Thread(target=control.listen, daemon=True)
    listener.start()
    # Ctrl+C is not an ordinary exit shortcut for a PIN-controlled gate session.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    try:
        set_current_society(args.society_id)
        from recognize_face import run_gate_recognition
        return run_gate_recognition(control)
    finally:
        clear_current_society()
        control.stop_event.set()
        root.destroy()


if __name__ == '__main__':
    raise SystemExit(main())
