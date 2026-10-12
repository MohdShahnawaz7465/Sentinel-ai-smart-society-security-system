import os
import subprocess
import sys
from tkinter import messagebox


# ==========================================================
# PROJECT PATHS
# ==========================================================

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)

VIEW_RESIDENTS_SCRIPT = os.path.join(
    PROJECT_ROOT,
    "view_residents.py"
)


# ==========================================================
# RUNNING WINDOW REFERENCES
# ==========================================================

_resident_processes = {
    "registration": None,
    "view": None,
}


# ==========================================================
# PROCESS LAUNCH HELPER
# ==========================================================

def _launch_resident_process(
    process_key,
    display_name,
    command
):
    """Open one resident window using the current virtual environment."""

    existing_process = _resident_processes.get(
        process_key
    )

    if (
        existing_process is not None
        and existing_process.poll() is None
    ):
        messagebox.showwarning(
            "Already Open",
            f"{display_name} is already open."
        )
        return existing_process

    startupinfo = None

    if os.name == "nt":
        startupinfo = subprocess.STARTUPINFO()
        startupinfo.dwFlags |= (
            subprocess.STARTF_USESHOWWINDOW
        )
        startupinfo.wShowWindow = subprocess.SW_HIDE

    try:
        process = subprocess.Popen(
            command,
            cwd=PROJECT_ROOT,
            startupinfo=startupinfo
        )

        _resident_processes[process_key] = process

        return process

    except Exception as error:
        messagebox.showerror(
            f"{display_name} Error",
            (
                f"Could not open {display_name}.\n\n"
                f"{error}"
            )
        )
        return None


# ==========================================================
# REGISTER RESIDENT
# ==========================================================

def register_resident():
    """Open the authoritative resident-registration page."""

    return _launch_resident_process(
        process_key="registration",
        display_name="Resident Registration",
        command=[
            sys.executable,
            "-m",
            "pages.register_resident"
        ]
    )


# ==========================================================
# VIEW RESIDENTS
# ==========================================================

def view_residents():
    """Open the existing resident-list window."""

    if not os.path.isfile(VIEW_RESIDENTS_SCRIPT):
        messagebox.showerror(
            "File Not Found",
            (
                "The resident-list file was not found:\n\n"
                f"{VIEW_RESIDENTS_SCRIPT}"
            )
        )
        return None

    return _launch_resident_process(
        process_key="view",
        display_name="Resident List",
        command=[
            sys.executable,
            VIEW_RESIDENTS_SCRIPT
        ]
    )
