"""Logged-in Security Staff patrol execution page.

Project destination:
    pages/security_staff_patrols.py
"""

import os
import shutil
from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES

from database.gate_shift_db import get_security_staff_gate_access
from database.incident_patrol_db import (
    complete_patrol,
    get_patrol_checkpoint_logs,
    get_patrol_checkpoints,
    get_todays_staff_patrols,
    log_patrol_checkpoint,
    patrol_progress,
    start_patrol,
)
from database.security_staff_activity_db import log_security_staff_activity


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATROL_EVIDENCE_DIRECTORY = os.path.join(PROJECT_ROOT, "patrol_evidence")

STATUS_COLORS = {
    "ASSIGNED": COLORS["primary"],
    "IN_PROGRESS": COLORS["warning"],
    "COMPLETED": COLORS["success"],
    "MISSED": COLORS["danger"],
    "CANCELLED": COLORS["text_muted"],
}

RESULT_COLORS = {
    "CLEAR": COLORS["success"],
    "ISSUE_FOUND": COLORS["danger"],
    "SKIPPED": COLORS["warning"],
}


class SecurityStaffPatrolsPage(ctk.CTkFrame):
    """Allow one authenticated guard to execute only their own patrols."""

    def __init__(self, parent, staff_session, back_callback=None):
        super().__init__(parent, fg_color="transparent")
        self.parent_frame = parent
        self.staff_session = self._normalise_session(staff_session)
        self.back_callback = back_callback
        self.patrols = []
        self.selected_assignment_id = None
        self.refresh_job = None

        self._build_header()
        self._build_summary()
        self._build_container()
        self.load_patrols()
        self._schedule_refresh()

    # =====================================================
    # SESSION
    # =====================================================

    @staticmethod
    def _normalise_session(session):
        if isinstance(session, dict):
            return {
                "staff_id": session.get("staff_id"),
                "name": session.get("name") or "Security Staff",
            }
        if isinstance(session, (tuple, list)) and len(session) >= 2:
            return {
                "staff_id": session[0],
                "name": session[1] or "Security Staff",
            }
        raise ValueError("Invalid Security Staff session.")

    # =====================================================
    # LAYOUT
    # =====================================================

    def _build_header(self):
        header = ctk.CTkFrame(self, corner_radius=14,
                     fg_color=COLORS["surface"],
                 )
        header.pack(fill="x", padx=22, pady=(18, 10))
        heading = ctk.CTkFrame(header, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        heading.pack(side="left", fill="x", expand=True, padx=18, pady=13)
        ctk.CTkLabel(
            heading,
            text="🚶 My Patrols",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            heading,
            text=(
                f"Today's assigned patrol rounds • "
                f"{self.staff_session['name']} (ID {self.staff_session['staff_id']})"
            ),
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(3, 0))
        ctk.CTkButton(
            header, text="↻ Refresh", width=100, command=self.load_patrols,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right", padx=(5, 18), pady=16)
        if self.back_callback:
            ctk.CTkButton(
                header,
                text="← Back",
                width=90,
                fg_color=COLORS["border"],
                command=self.back_callback,
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(side="right", padx=5, pady=16)

    def _build_summary(self):
        summary = ctk.CTkFrame(self, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        summary.pack(fill="x", padx=18, pady=(0, 8))
        self.total_label = self._summary_card(summary, "Assigned Today", "0", COLORS["primary"])
        self.active_label = self._summary_card(summary, "In Progress", "0", COLORS["warning"])
        self.completed_label = self._summary_card(summary, "Completed", "0", COLORS["success"])
        self.pending_label = self._summary_card(summary, "Pending", "0", COLORS["resident"])

    @staticmethod
    def _summary_card(parent, title, value, color):
        card = ctk.CTkFrame(parent, corner_radius=11,
                   fg_color=COLORS["surface"],
               )
        card.pack(side="left", fill="x", expand=True, padx=5)
        ctk.CTkLabel(card, text=title, font=FONTS["caption"],
            text_color=COLORS["text"],
        ).pack(pady=(8, 0))
        label = ctk.CTkLabel(
            card, text=value, font=FONTS["section_title"], text_color=color
        )
        label.pack(pady=(0, 8))
        return label

    def _build_container(self):
        self.patrol_container = ctk.CTkScrollableFrame(self,
                                    fg_color=COLORS["surface_alt"],
                                    corner_radius=SIZES["corner"],
                                    border_width=1,
                                    border_color=COLORS["border_soft"],
                                )
        self.patrol_container.pack(
            fill="both", expand=True, padx=22, pady=(0, 18)
        )

    # =====================================================
    # PATROL LIST
    # =====================================================

    def load_patrols(self):
        for widget in self.patrol_container.winfo_children():
            widget.destroy()
        try:
            self.patrols = get_todays_staff_patrols(
                self.staff_session["staff_id"]
            )
        except Exception as error:
            messagebox.showerror("Patrol Load Failed", str(error))
            self.patrols = []

        total = len(self.patrols)
        active = sum(1 for row in self.patrols if row[8] == "IN_PROGRESS")
        completed = sum(1 for row in self.patrols if row[8] == "COMPLETED")
        pending = sum(1 for row in self.patrols if row[8] == "ASSIGNED")
        self.total_label.configure(text=str(total))
        self.active_label.configure(text=str(active))
        self.completed_label.configure(text=str(completed))
        self.pending_label.configure(text=str(pending))

        if not self.patrols:
            ctk.CTkLabel(
                self.patrol_container,
                text=(
                    "🚶\n\nNo patrol is assigned to you today.\n"
                    "New patrol assignments will appear here."
                ),
                font=FONTS["body"],
                text_color=COLORS["text_muted"],
                justify="center",
            ).pack(pady=70)
            return

        for patrol in self.patrols:
            self._create_patrol_card(patrol)

    def _create_patrol_card(self, patrol):
        assignment_id = patrol[0]
        route_name = patrol[2]
        patrol_date, start_time, end_time, status = patrol[5:9]
        assigned_by, notes = patrol[9], patrol[10]
        actual_start, actual_end = patrol[11], patrol[12]
        progress = patrol_progress(assignment_id)

        card = ctk.CTkFrame(self.patrol_container, corner_radius=14,
                   fg_color=COLORS["surface"],
               )
        card.pack(fill="x", padx=8, pady=7)
        header = ctk.CTkFrame(card, fg_color="transparent",
                     corner_radius=SIZES["corner"],
                 )
        header.pack(fill="x", padx=16, pady=(13, 4))
        ctk.CTkLabel(
            header,
            text=f"🗺 {route_name}",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(side="left")
        ctk.CTkLabel(
            header,
            text=status,
            fg_color=STATUS_COLORS.get(status, COLORS["text_muted"]),
            corner_radius=7,
            font=FONTS["body_bold"],
            padx=9,
            pady=3,
            text_color=COLORS["text"],
        ).pack(side="right")

        details = (
            f"📅 {patrol_date}   ⏰ {start_time}–{end_time}\n"
            f"Progress: {progress['CHECKED']}/{progress['TOTAL']} checkpoints "
            f"({progress['PERCENT']}%)\n"
            f"Started: {actual_start or '-'}   |   Completed: {actual_end or '-'}\n"
            f"Assigned by: {assigned_by or '-'}"
        )
        if notes:
            details += f"\nNotes: {notes}"
        ctk.CTkLabel(
            card,
            text=details,
            justify="left",
            anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(fill="x", padx=16, pady=(2, 8))

        progress_bar = ctk.CTkProgressBar(card, height=10,
            fg_color=COLORS["surface_alt"],
            progress_color=COLORS["primary"],
            border_color=COLORS["border"],
        )
        progress_bar.pack(fill="x", padx=16, pady=(0, 8))
        progress_bar.set(progress["PERCENT"] / 100)

        if status == "IN_PROGRESS":
            self._render_checkpoints(card, patrol)

        actions = ctk.CTkFrame(card, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        actions.pack(fill="x", padx=12, pady=(3, 12))
        if status == "ASSIGNED":
            ctk.CTkButton(
                actions,
                text="▶ Start Patrol",
                width=125,
                fg_color=COLORS["success"],
                command=lambda aid=assignment_id: self.begin_patrol(aid),
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(side="left", padx=4)
        elif status == "IN_PROGRESS":
            ctk.CTkButton(
                actions,
                text="✓ Complete Patrol",
                width=140,
                fg_color=COLORS["success"],
                command=lambda aid=assignment_id: self.finish_patrol(aid),
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(side="left", padx=4)
        ctk.CTkButton(
            actions,
            text="View Log",
            width=95,
            command=lambda selected=patrol: self.show_patrol_log(selected),
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right", padx=4)

    def _render_checkpoints(self, card, patrol):
        assignment_id = patrol[0]
        route_id = patrol[1]
        checkpoints = get_patrol_checkpoints(route_id, active_only=True)
        logs = get_patrol_checkpoint_logs(assignment_id)
        logged_by_checkpoint = {row[2]: row for row in logs}

        area = ctk.CTkFrame(card, corner_radius=10,
                   fg_color=COLORS["surface"],
               )
        area.pack(fill="x", padx=16, pady=(2, 7))
        ctk.CTkLabel(
            area, text="Patrol Checkpoints", font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=12, pady=(9, 4))

        if not checkpoints:
            ctk.CTkLabel(
                area,
                text="This route has no active checkpoints.",
                text_color=COLORS["text_muted"],
                font=FONTS["body"],
            ).pack(anchor="w", padx=12, pady=(0, 10))
            return

        for checkpoint in checkpoints:
            checkpoint_id = checkpoint[0]
            log = logged_by_checkpoint.get(checkpoint_id)
            row = ctk.CTkFrame(area, fg_color=COLORS["surface_alt"], corner_radius=8)
            row.pack(fill="x", padx=10, pady=3)
            text = (
                f"{checkpoint[4]}. {checkpoint[2]} • {checkpoint[3] or '-'}\n"
                f"{checkpoint[5] or 'Inspect and verify this location.'}"
            )
            ctk.CTkLabel(
                row, text=text, justify="left", anchor="w", font=FONTS["caption"],
                text_color=COLORS["text"],
            ).pack(side="left", fill="x", expand=True, padx=10, pady=7)
            if log:
                result = log[6]
                ctk.CTkLabel(
                    row,
                    text=result.replace("_", " "),
                    fg_color=RESULT_COLORS.get(result, COLORS["text_muted"]),
                    corner_radius=7,
                    font=FONTS["body_bold"],
                    padx=7,
                    pady=3,
                    text_color=COLORS["text"],
                ).pack(side="right", padx=8)
            else:
                ctk.CTkButton(
                    row,
                    text="Check",
                    width=70,
                    command=lambda assignment=patrol, cp=checkpoint:
                        self.open_checkpoint_report(assignment, cp),
                    fg_color=COLORS["primary"],
                    hover_color=COLORS["primary_hover"],
                    text_color=COLORS["text"],
                    font=FONTS["button"],
                    corner_radius=10,
                    height=SIZES["button_height"],
                ).pack(side="right", padx=8)

    # =====================================================
    # PATROL ACTIONS
    # =====================================================

    def _active_duty_required(self):
        try:
            status, assignment = get_security_staff_gate_access(
                self.staff_session["staff_id"]
            )
        except Exception as error:
            messagebox.showerror("Duty Check Failed", str(error))
            return False, "Main Gate"
        gate_name = assignment[4] if assignment else "Main Gate"
        if status != "ALLOWED":
            messages = {
                "NO_SHIFT": "No gate duty is assigned for today.",
                "CHECK_IN_REQUIRED": "Check in to your gate duty before starting patrol.",
                "SHIFT_COMPLETED": "Your gate duty is already completed.",
                "SHIFT_CANCELLED": "Your gate duty was cancelled.",
                "MARKED_ABSENT": "Your gate duty is marked absent.",
            }
            messagebox.showwarning(
                "Active Duty Required",
                messages.get(status, "An active checked-in duty is required."),
            )
            return False, gate_name
        return True, gate_name

    def _log_activity(self, action, details, assignment_id, result="SUCCESS", gate="Main Gate"):
        try:
            log_security_staff_activity(
                staff_id=self.staff_session["staff_id"],
                staff_name=self.staff_session["name"],
                action_type=action,
                action_details=details,
                gate=gate,
                target_type="PatrolAssignment",
                target_id=assignment_id,
                result=result,
            )
        except Exception as error:
            print("Patrol activity-log error:", error)

    def begin_patrol(self, assignment_id):
        allowed, gate = self._active_duty_required()
        if not allowed:
            return
        if not messagebox.askyesno("Start Patrol", "Start this patrol now?"):
            return
        try:
            status, value = start_patrol(assignment_id, self.staff_session["staff_id"])
            if status == "STARTED":
                self._log_activity(
                    "PATROL_START", f"Started patrol #{assignment_id} at {value}",
                    assignment_id, gate=gate,
                )
                messagebox.showinfo("Patrol Started", f"Patrol started at {value}.")
            elif status == "ALREADY_STARTED":
                messagebox.showinfo("Already Started", f"Patrol started at {value}.")
            elif status == "CANCELLED":
                messagebox.showwarning("Patrol Cancelled", "This patrol was cancelled.")
            else:
                messagebox.showerror("Not Authorized", "This patrol does not belong to you.")
            self.load_patrols()
        except Exception as error:
            self._log_activity(
                "PATROL_START", f"Patrol #{assignment_id} start failed: {error}",
                assignment_id, result="FAILED", gate=gate,
            )
            messagebox.showerror("Start Failed", str(error))

    def finish_patrol(self, assignment_id):
        allowed, gate = self._active_duty_required()
        if not allowed:
            return
        if not messagebox.askyesno(
            "Complete Patrol", "Complete this patrol after all checkpoints are verified?"
        ):
            return
        try:
            status, value = complete_patrol(assignment_id, self.staff_session["staff_id"])
            if status == "COMPLETED":
                self._log_activity(
                    "PATROL_COMPLETE", f"Completed patrol #{assignment_id} at {value}",
                    assignment_id, gate=gate,
                )
                messagebox.showinfo("Patrol Completed", f"Patrol completed at {value}.")
            elif status == "CHECKPOINTS_PENDING":
                messagebox.showwarning(
                    "Checkpoints Pending",
                    f"Complete every checkpoint first.\n\n"
                    f"Progress: {value['CHECKED']}/{value['TOTAL']}",
                )
            elif status == "PATROL_NOT_ACTIVE":
                messagebox.showwarning("Patrol Not Active", "Start this patrol first.")
            else:
                messagebox.showerror("Not Authorized", "This patrol does not belong to you.")
            self.load_patrols()
        except Exception as error:
            self._log_activity(
                "PATROL_COMPLETE", f"Patrol #{assignment_id} completion failed: {error}",
                assignment_id, result="FAILED", gate=gate,
            )
            messagebox.showerror("Completion Failed", str(error))

    # =====================================================
    # CHECKPOINT REPORTING
    # =====================================================

    def open_checkpoint_report(self, patrol, checkpoint):
        window = ctk.CTkToplevel(self,
                     fg_color=COLORS["app_bg"],
                 )
        window.title(f"Checkpoint: {checkpoint[2]}")
        window.geometry("540x590")
        window.resizable(False, False)
        window.grab_set()
        selected_evidence = {"path": ""}

        ctk.CTkLabel(
            window,
            text=f"📍 {checkpoint[2]}",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=(20, 4))
        ctk.CTkLabel(
            window,
            text=f"Location: {checkpoint[3] or '-'}",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack()
        ctk.CTkLabel(
            window,
            text=checkpoint[5] or "Inspect and verify this checkpoint.",
            wraplength=460,
            justify="center",
            text_color=COLORS["text_muted"],
            font=FONTS["body"],
        ).pack(padx=20, pady=10)

        form = ctk.CTkFrame(window,
                   fg_color=COLORS["surface"],
                   corner_radius=SIZES["corner"],
               )
        form.pack(fill="both", expand=True, padx=25, pady=10)
        ctk.CTkLabel(form, text="Checkpoint Result", font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w", padx=15, pady=(14, 4)
        )
        result_menu = ctk.CTkOptionMenu(
            form, values=["CLEAR", "ISSUE_FOUND", "SKIPPED"],
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        )
        result_menu.set("CLEAR")
        result_menu.pack(fill="x", padx=15)
        ctk.CTkLabel(form, text="Notes", font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w", padx=15, pady=(12, 4)
        )
        notes = ctk.CTkTextbox(form, height=125,
                    fg_color=COLORS["surface_alt"],
                    text_color=COLORS["text"],
                    border_color=COLORS["border"],
                    font=FONTS["body"],
                )
        notes.pack(fill="x", padx=15)
        evidence_label = ctk.CTkLabel(form, text="No evidence selected", wraplength=430,
                             font=FONTS["body"],
                             text_color=COLORS["text"],
                         )
        evidence_label.pack(padx=15, pady=(12, 5))

        def choose_evidence():
            path = filedialog.askopenfilename(
                title="Choose Checkpoint Evidence",
                filetypes=[("Image Files", "*.jpg *.jpeg *.png")],
            )
            if path:
                selected_evidence["path"] = path
                evidence_label.configure(text=os.path.basename(path))

        ctk.CTkButton(form, text="Choose Evidence Image", command=choose_evidence,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(pady=5)

        def submit():
            result = result_menu.get()
            note_value = notes.get("1.0", "end").strip()
            if result in ("ISSUE_FOUND", "SKIPPED") and not note_value:
                messagebox.showwarning(
                    "Notes Required", "Explain why an issue was found or checkpoint was skipped."
                )
                return
            copied_path = ""
            try:
                allowed, gate = self._active_duty_required()
                if not allowed:
                    return
                if selected_evidence["path"]:
                    copied_path = self._copy_checkpoint_evidence(
                        selected_evidence["path"], patrol[0], checkpoint[0]
                    )
                status, log_id = log_patrol_checkpoint(
                    patrol[0], checkpoint[0], self.staff_session["staff_id"],
                    result=result, notes=note_value, snapshot_path=copied_path,
                )
                if status != "LOGGED":
                    raise ValueError(status.replace("_", " ").title())
                self._log_activity(
                    "PATROL_CHECKPOINT",
                    f"Checkpoint '{checkpoint[2]}' recorded as {result}",
                    patrol[0], gate=gate,
                )
                window.destroy()
                self.load_patrols()
                messagebox.showinfo("Checkpoint Saved", f"Checkpoint log #{log_id} saved.")
            except Exception as error:
                if copied_path:
                    full_path = os.path.join(PROJECT_ROOT, copied_path)
                    try:
                        if os.path.isfile(full_path):
                            os.remove(full_path)
                    except Exception:
                        pass
                messagebox.showerror("Checkpoint Failed", str(error))

        ctk.CTkButton(
            form, text="Save Checkpoint", height=SIZES["button_height"], fg_color=COLORS["success"], command=submit,
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(pady=15)

    @staticmethod
    def _copy_checkpoint_evidence(source, assignment_id, checkpoint_id):
        os.makedirs(PATROL_EVIDENCE_DIRECTORY, exist_ok=True)
        extension = os.path.splitext(source)[1].lower() or ".jpg"
        filename = (
            f"patrol_{assignment_id}_checkpoint_{checkpoint_id}_"
            f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}{extension}"
        )
        destination = os.path.join(PATROL_EVIDENCE_DIRECTORY, filename)
        shutil.copy2(source, destination)
        return os.path.relpath(destination, PROJECT_ROOT)

    def show_patrol_log(self, patrol):
        logs = get_patrol_checkpoint_logs(patrol[0])
        window = ctk.CTkToplevel(self,
                     fg_color=COLORS["app_bg"],
                 )
        window.title(f"Patrol Log #{patrol[0]}")
        window.geometry("700x600")
        window.grab_set()
        ctk.CTkLabel(
            window, text=f"📋 {patrol[2]} Patrol Log", font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=(18, 8))
        container = ctk.CTkScrollableFrame(window,
                        fg_color=COLORS["surface_alt"],
                        corner_radius=SIZES["corner"],
                        border_width=1,
                        border_color=COLORS["border_soft"],
                    )
        container.pack(fill="both", expand=True, padx=20, pady=(5, 18))
        if not logs:
            ctk.CTkLabel(container, text="No checkpoints recorded yet.",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(pady=50)
            return
        for log in logs:
            row = ctk.CTkFrame(container,
                      fg_color=COLORS["surface"],
                      corner_radius=SIZES["corner"],
                  )
            row.pack(fill="x", padx=7, pady=5)
            ctk.CTkLabel(
                row,
                text=(
                    f"{log[4]}. {log[3]} • {log[6].replace('_', ' ')}\n"
                    f"Time: {log[9]}\nNotes: {log[7] or '-'}\n"
                    f"Evidence: {log[8] or '-'}"
                ),
                justify="left", anchor="w", font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(fill="x", padx=12, pady=10)

    # =====================================================
    # AUTO REFRESH / CLEANUP
    # =====================================================

    def _schedule_refresh(self):
        if self.winfo_exists():
            self.refresh_job = self.after(15000, self._auto_refresh)

    def _auto_refresh(self):
        try:
            if self.winfo_exists():
                self.load_patrols()
                self._schedule_refresh()
        except Exception as error:
            print("Patrol auto-refresh error:", error)

    def destroy(self):
        if self.refresh_job:
            try:
                self.after_cancel(self.refresh_job)
            except Exception:
                pass
        self.refresh_job = None
        super().destroy()


def show_security_staff_patrols(parent, staff_session, back_callback=None):
    """Clear a container and show the logged-in guard's patrol page."""
    for widget in parent.winfo_children():
        widget.destroy()
    page = SecurityStaffPatrolsPage(
        parent,
        staff_session,
        back_callback=back_callback,
    )
    page.pack(fill="both", expand=True)
    return page


# Compatibility aliases.
show_my_patrols = show_security_staff_patrols
show_guard_patrols = show_security_staff_patrols
