"""Manager-only visual system health dashboard."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from tkinter import messagebox

import customtkinter as ctk

from startup_check import run_startup_checks
from utils.app_logger import LOG_DIRECTORY, LOG_FILE, get_app_logger
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


STATUS_COLORS = {"PASS": COLORS["success"], "WARN": COLORS["warning"], "FAIL": COLORS["danger"]}
STATUS_ICONS = {"PASS": "✅", "WARN": "⚠", "FAIL": "❌"}


def _manager_id(session):
    if isinstance(session, dict):
        return session.get("id") or session.get("admin_id")
    if isinstance(session, (tuple, list)) and session:
        return session[0]
    return None


def _open_path(path):
    target = str(Path(path).resolve())
    try:
        if os.name == "nt":
            os.startfile(target)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])
    except Exception as error:
        messagebox.showerror("Open Failed", str(error))


class SystemHealthPage(ctk.CTkFrame):
    def __init__(self, parent, admin_session=None, back_callback=None):
        super().__init__(parent, fg_color="transparent")
        self.admin_session = admin_session
        self.back_callback = back_callback
        self.manager_id = _manager_id(admin_session)
        self.logger = get_app_logger("sentinel_ai.health")

        if self.manager_id is None:
            ctk.CTkLabel(self, text="🔒 Manager Access Required", font=("Segoe UI", 28, "bold")).pack(pady=(100, 10))
            return

        self._build_header()
        self._build_summary()
        self.results_frame = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.results_frame.pack(fill="both", expand=True, padx=20, pady=(0, 20))
        self.run_checks(False)
        apply_button_consistency(self)

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=24, pady=(18, 12))
        if callable(self.back_callback):
            ctk.CTkButton(header, text="← Back", width=90, command=self.back_callback).pack(side="left", padx=(0, 12))
        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(title_box, text="🩺 Sentinel AI System Health", font=("Segoe UI", 28, "bold")).pack(anchor="w")
        ctk.CTkLabel(
            title_box,
            text="Runtime, dependencies, database, AI model, backup and camera diagnostics",
            text_color=COLORS["text_muted"],
        ).pack(anchor="w")
        ctk.CTkButton(
            header,
            text="Test Camera",
            width=105,
            fg_color="#7C3AED",
            hover_color="#6D28D9",
            command=lambda: self.run_checks(True),
        ).pack(side="right", padx=(8, 0))
        ctk.CTkButton(header, text="↻ Run Checks", width=110, command=lambda: self.run_checks(False)).pack(side="right")

    def _build_summary(self):
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(fill="x", padx=20, pady=(0, 8))
        self.summary_labels = {}
        for index, (status, title) in enumerate((("PASS", "Passed"), ("WARN", "Warnings"), ("FAIL", "Failed"))):
            card = ctk.CTkFrame(frame, **frame_style("card"))
            card.grid(row=0, column=index, sticky="nsew", padx=5)
            frame.grid_columnconfigure(index, weight=1)
            ctk.CTkLabel(card, text=title, font=("Segoe UI", 13, "bold")).pack(pady=(10, 2))
            label = ctk.CTkLabel(card, text="0", font=("Segoe UI", 26, "bold"), text_color=STATUS_COLORS[status])
            label.pack(pady=(0, 10))
            self.summary_labels[status] = label
        action = ctk.CTkFrame(frame, **frame_style("card"))
        action.grid(row=0, column=3, sticky="nsew", padx=5)
        frame.grid_columnconfigure(3, weight=1)
        ctk.CTkLabel(action, text="Application Logs", font=("Segoe UI", 13, "bold")).pack(pady=(10, 4))
        ctk.CTkButton(action, text="Open Logs Folder", width=130, height=30, command=lambda: _open_path(LOG_DIRECTORY)).pack(pady=(0, 10))

    def run_checks(self, include_camera=False):
        try:
            report = run_startup_checks(check_camera_device=include_camera)
        except Exception as error:
            self.logger.exception("System health check failed")
            messagebox.showerror("Health Check Failed", str(error))
            return
        for status, label in self.summary_labels.items():
            label.configure(text=str(report["counts"].get(status, 0)))
        for widget in self.results_frame.winfo_children():
            widget.destroy()

        categories = {}
        for item in report["results"]:
            categories.setdefault(item["category"], []).append(item)
        for category, items in categories.items():
            section = ctk.CTkFrame(self.results_frame, **frame_style("card"))
            section.pack(fill="x", padx=5, pady=6)
            ctk.CTkLabel(section, text=category, font=("Segoe UI", 18, "bold")).pack(anchor="w", padx=14, pady=(12, 5))
            for item in items:
                row = ctk.CTkFrame(section, **frame_style("subtle"))
                row.pack(fill="x", padx=12, pady=3)
                ctk.CTkLabel(
                    row,
                    text=f"{STATUS_ICONS[item['status']]}  {item['name']}",
                    width=220,
                    anchor="w",
                    font=("Segoe UI", 13, "bold"),
                    text_color=STATUS_COLORS[item["status"]],
                ).pack(side="left", padx=10, pady=8)
                ctk.CTkLabel(row, text=item["detail"], anchor="w", justify="left", wraplength=750).pack(
                    side="left", fill="x", expand=True, padx=(0, 10), pady=8
                )

        if report["counts"]["FAIL"]:
            self.logger.warning("System health reported %s failure(s)", report["counts"]["FAIL"])
        else:
            self.logger.info("System health check passed with %s warning(s)", report["counts"]["WARN"])


def show_system_health(parent, admin_session=None, back_callback=None):
    for widget in parent.winfo_children():
        widget.destroy()
    page = SystemHealthPage(parent, admin_session, back_callback)
    page.pack(fill="both", expand=True)
    return page
