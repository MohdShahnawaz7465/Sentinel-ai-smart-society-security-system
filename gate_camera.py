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

    try:
        import customtkinter as ctk
        from ui.theme import COLORS, FONTS, initialize_theme, configure_root, get_brand_logo

        initialize_theme()
        root = ctk.CTk()
        configure_root(root)
        root.withdraw()

        def ask_pin():
            result = {"pin": None}
            dialog = ctk.CTkToplevel(root, fg_color=COLORS["app_bg"])
            dialog.title("Close Gate Camera")
            dialog.geometry("400x260")
            dialog.resizable(False, False)
            dialog.attributes("-topmost", True)

            card = ctk.CTkFrame(
                dialog,
                fg_color=COLORS["surface"],
                corner_radius=14,
                border_width=1,
                border_color=COLORS["border"],
            )
            card.pack(fill="both", expand=True, padx=16, pady=16)

            logo = get_brand_logo((28, 28))
            ctk.CTkLabel(
                card,
                text="  Authorize Camera Lock" if logo else "🔒 Authorize Camera Lock",
                image=logo,
                compound="left",
                font=FONTS["section_title"],
                text_color=COLORS["text"],
            ).pack(pady=(18, 4))

            ctk.CTkLabel(
                card,
                text="Enter the 6-digit Gate Camera PIN to stop recognition.",
                font=FONTS["caption"],
                text_color=COLORS["text_secondary"],
            ).pack(pady=(0, 12))

            entry = ctk.CTkEntry(
                card,
                placeholder_text="••••••",
                show="•",
                height=40,
                width=260,
                justify="center",
                font=("Segoe UI", 15, "bold"),
                fg_color=COLORS["surface"],
                border_color=COLORS["border"],
                text_color=COLORS["text"],
            )
            entry.pack(pady=(0, 14))
            entry.focus_set()

            def _submit(_evt=None):
                result["pin"] = entry.get()
                dialog.destroy()

            def _cancel():
                result["pin"] = None
                dialog.destroy()

            entry.bind("<Return>", _submit)
            dialog.protocol("WM_DELETE_WINDOW", _cancel)

            btns = ctk.CTkFrame(card, fg_color="transparent")
            btns.pack(pady=(0, 14))
            ctk.CTkButton(
                btns,
                text="Lock Camera",
                width=120,
                height=36,
                fg_color=COLORS["primary"],
                hover_color=COLORS["primary_hover"],
                text_color="#FFFFFF",
                font=FONTS["button"],
                command=_submit,
            ).pack(side="left", padx=6)
            ctk.CTkButton(
                btns,
                text="Cancel",
                width=100,
                height=36,
                fg_color=COLORS["surface"],
                hover_color=COLORS["surface_alt"],
                border_width=1,
                border_color=COLORS["border"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                command=_cancel,
            ).pack(side="left", padx=6)

            dialog.grab_set()
            root.wait_window(dialog)
            return result["pin"]
    except Exception:
        from tkinter import Tk, simpledialog
        root = Tk()
        root.withdraw()

        def ask_pin():
            return simpledialog.askstring(
                'Close Gate Camera',
                'Enter Gate Camera PIN to close recognition:',
                show='*',
                parent=root,
            )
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
