"""Security Staff emergency incident reporting page.

Project destination:
    pages/report_security_incident.py
"""

import os
import shutil
from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from PIL import Image

from database.gate_shift_db import (
    get_active_security_gates,
    get_todays_security_staff_shifts,
)
from database.incident_patrol_db import report_security_incident
from database.security_staff_activity_db import log_security_staff_activity


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVIDENCE_DIRECTORY = os.path.join(PROJECT_ROOT, "incident_evidence")

INCIDENT_TYPES = (
    "Unauthorized Entry",
    "Suspicious Person",
    "Fire / Smoke",
    "Medical Emergency",
    "Theft / Vandalism",
    "Fight / Disturbance",
    "Lift / Electrical Failure",
    "Vehicle Incident",
    "Safety Hazard",
    "Other",
)

SEVERITY_HELP = {
    "LOW": "Minor issue; no immediate danger.",
    "MEDIUM": "Needs attention but is currently controlled.",
    "HIGH": "Serious risk requiring rapid administrator response.",
    "CRITICAL": "Immediate threat to life, property, or society security.",
}

SEVERITY_COLORS = {
    "LOW": COLORS["success"],
    "MEDIUM": COLORS["warning"],
    "HIGH": COLORS["warning_hover"],
    "CRITICAL": COLORS["danger"],
}


class ReportSecurityIncidentPage(ctk.CTkFrame):
    """Incident form tied to the currently authenticated Security Staff member."""

    def __init__(
        self,
        parent,
        staff_session,
        gate_assignment=None,
        back_callback=None,
        success_callback=None,
    ):
        super().__init__(parent, fg_color="transparent")
        self.parent_frame = parent
        self.staff_session = self._normalise_session(staff_session)
        self.gate_assignment = gate_assignment
        self.back_callback = back_callback
        self.success_callback = success_callback
        self.selected_evidence_path = ""
        self.evidence_preview_image = None
        self.gate_id = None
        self.gate_name = "Main Gate"

        self._resolve_gate()
        self._build_page()

    # =====================================================
    # SESSION AND GATE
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

    def _resolve_gate(self):
        """Prefer supplied/current duty gate, then use the active Main Gate."""
        assignment = self.gate_assignment
        if assignment is None:
            try:
                assignments = get_todays_security_staff_shifts(
                    staff_id=self.staff_session["staff_id"]
                )
                if assignments:
                    priority = {"ON_DUTY": 0, "ASSIGNED": 1, "COMPLETED": 2}
                    assignments.sort(key=lambda row: priority.get(row[9], 9))
                    assignment = assignments[0]
            except Exception as error:
                print("Incident page duty lookup error:", error)

        if assignment and len(assignment) > 4:
            self.gate_id = assignment[3]
            self.gate_name = assignment[4] or "Main Gate"
            return

        try:
            gates = get_active_security_gates()
            main_gate = next(
                (gate for gate in gates if gate[1].lower() == "main gate"),
                gates[0] if gates else None,
            )
            if main_gate:
                self.gate_id = main_gate[0]
                self.gate_name = main_gate[1]
        except Exception as error:
            print("Incident page gate lookup error:", error)

    # =====================================================
    # LAYOUT
    # =====================================================

    def _build_page(self):
        header = ctk.CTkFrame(self, corner_radius=14,
                     fg_color=COLORS["surface"],
                 )
        header.pack(fill="x", padx=25, pady=(20, 12))
        heading = ctk.CTkFrame(header, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        heading.pack(side="left", fill="x", expand=True, padx=18, pady=14)
        ctk.CTkLabel(
            heading,
            text="🚨 Report Emergency Incident",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            heading,
            text="Report security, safety, medical, fire, or property incidents immediately",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(3, 0))
        if self.back_callback:
            ctk.CTkButton(
                header,
                text="← Back",
                width=95,
                fg_color=COLORS["border"],
                command=self.back_callback,
                hover_color=COLORS["primary_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(side="right", padx=18, pady=17)

        identity = ctk.CTkFrame(self, corner_radius=12,
                       fg_color=COLORS["surface"],
                   )
        identity.pack(fill="x", padx=25, pady=(0, 10))
        ctk.CTkLabel(
            identity,
            text=(
                f"Reporting Guard: {self.staff_session['name']} "
                f"(ID {self.staff_session['staff_id']})"
            ),
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(side="left", padx=16, pady=10)
        ctk.CTkLabel(
            identity,
            text=f"Assigned Gate: {self.gate_name}",
            font=FONTS["body_bold"],
            text_color=COLORS["primary"],
        ).pack(side="right", padx=16, pady=10)

        body = ctk.CTkFrame(self, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        body.pack(fill="both", expand=True, padx=25, pady=(0, 20))
        body.grid_columnconfigure(0, weight=3)
        body.grid_columnconfigure(1, weight=2)
        body.grid_rowconfigure(0, weight=1)

        form = ctk.CTkScrollableFrame(body, label_text="Incident Details",
                   fg_color=COLORS["surface_alt"],
                   corner_radius=SIZES["corner"],
                   border_width=1,
                   border_color=COLORS["border_soft"],
               )
        form.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self._label(form, "Incident Type *")
        self.incident_type_menu = ctk.CTkOptionMenu(form, values=list(INCIDENT_TYPES),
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
        self.incident_type_menu.set("Suspicious Person")
        self.incident_type_menu.pack(fill="x", padx=15)

        self._label(form, "Severity *")
        self.severity_menu = ctk.CTkOptionMenu(
            form,
            values=["LOW", "MEDIUM", "HIGH", "CRITICAL"],
            command=self.change_severity,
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
        self.severity_menu.set("MEDIUM")
        self.severity_menu.pack(fill="x", padx=15)
        self.severity_help = ctk.CTkLabel(
            form,
            text=SEVERITY_HELP["MEDIUM"],
            text_color=SEVERITY_COLORS["MEDIUM"],
            font=FONTS["caption"],
            wraplength=500,
            justify="left",
        )
        self.severity_help.pack(anchor="w", padx=15, pady=(4, 0))

        self._label(form, "Incident Title *")
        self.title_entry = ctk.CTkEntry(
            form, placeholder_text="Short, clear incident summary",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.title_entry.pack(fill="x", padx=15)

        self._label(form, "Exact Location")
        self.location_entry = ctk.CTkEntry(
            form, placeholder_text="Example: Block B parking area",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.location_entry.pack(fill="x", padx=15)

        self._label(form, "Detailed Description *")
        self.description_text = ctk.CTkTextbox(form, height=150,
                                    fg_color=COLORS["surface_alt"],
                                    text_color=COLORS["text"],
                                    border_color=COLORS["border"],
                                    font=FONTS["body"],
                                )
        self.description_text.pack(fill="x", padx=15)
        ctk.CTkLabel(
            form,
            text="Include who/what was seen, current risk, and actions already taken.",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", padx=15, pady=(3, 10))

        buttons = ctk.CTkFrame(form, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        buttons.pack(fill="x", padx=11, pady=(5, 18))
        self.submit_button = ctk.CTkButton(
            buttons,
            text="🚨 Submit Incident",
            height=SIZES["button_height"],
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            command=self.submit_incident,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        )
        self.submit_button.pack(side="left", fill="x", expand=True, padx=4)
        ctk.CTkButton(
            buttons,
            text="Clear",
            width=90,
            height=SIZES["button_height"],
            fg_color=COLORS["text_muted"],
            command=self.clear_form,
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(side="left", padx=4)

        evidence = ctk.CTkFrame(body, corner_radius=13,
                       fg_color=COLORS["surface"],
                   )
        evidence.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        ctk.CTkLabel(
            evidence,
            text="📷 Evidence Image",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=(18, 5))
        ctk.CTkLabel(
            evidence,
            text="Optional: attach a JPG, JPEG, or PNG image.",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
        ).pack(pady=(0, 12))
        self.preview_frame = ctk.CTkFrame(evidence, width=310, height=245,
                                 fg_color=COLORS["surface"],
                                 corner_radius=SIZES["corner"],
                             )
        self.preview_frame.pack(padx=18, pady=8)
        self.preview_frame.pack_propagate(False)
        self.preview_label = ctk.CTkLabel(
            self.preview_frame,
            text="No evidence selected",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        )
        self.preview_label.pack(fill="both", expand=True)
        self.evidence_path_label = ctk.CTkLabel(
            evidence,
            text="",
            font=FONTS["caption"],
            wraplength=310,
            justify="center",
            text_color=COLORS["text"],
        )
        self.evidence_path_label.pack(padx=15, pady=5)
        ctk.CTkButton(
            evidence,
            text="Choose Evidence Image",
            width=200,
            command=self.choose_evidence,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(pady=7)
        ctk.CTkButton(
            evidence,
            text="Remove Evidence",
            width=200,
            fg_color=COLORS["text_muted"],
            command=self.remove_evidence,
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(pady=5)
        ctk.CTkLabel(
            evidence,
            text=(
                "Emergency reporting is always available.\n"
                "For immediate danger, contact emergency services first."
            ),
            font=FONTS["body_bold"],
            text_color=COLORS["warning"],
            justify="center",
            wraplength=310,
        ).pack(side="bottom", padx=15, pady=20)

    @staticmethod
    def _label(parent, text):
        ctk.CTkLabel(parent, text=text, font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            anchor="w", padx=15, pady=(10, 3)
        )

    # =====================================================
    # EVIDENCE
    # =====================================================

    def change_severity(self, severity):
        self.severity_help.configure(
            text=SEVERITY_HELP.get(severity, ""),
            text_color=SEVERITY_COLORS.get(severity, COLORS["text_muted"]),
        )

    def choose_evidence(self):
        path = filedialog.askopenfilename(
            title="Choose Incident Evidence",
            filetypes=[
                ("Image Files", "*.jpg *.jpeg *.png"),
                ("JPEG Images", "*.jpg *.jpeg"),
                ("PNG Images", "*.png"),
            ],
        )
        if not path:
            return
        try:
            with Image.open(path) as source:
                image_data = source.convert("RGB").copy()
            self.evidence_preview_image = ctk.CTkImage(
                light_image=image_data,
                dark_image=image_data,
                size=(300, 225),
            )
            self.preview_label.configure(image=self.evidence_preview_image, text="")
            self.selected_evidence_path = path
            self.evidence_path_label.configure(text=os.path.basename(path))
        except Exception as error:
            messagebox.showerror("Invalid Image", str(error))

    def remove_evidence(self):
        self.selected_evidence_path = ""
        self.evidence_preview_image = None
        self.preview_label.configure(image=None, text="No evidence selected")
        self.evidence_path_label.configure(text="")

    def _save_evidence_copy(self):
        if not self.selected_evidence_path:
            return ""
        os.makedirs(EVIDENCE_DIRECTORY, exist_ok=True)
        extension = os.path.splitext(self.selected_evidence_path)[1].lower() or ".jpg"
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = (
            f"incident_staff_{self.staff_session['staff_id']}_{timestamp}{extension}"
        )
        destination = os.path.join(EVIDENCE_DIRECTORY, filename)
        shutil.copy2(self.selected_evidence_path, destination)
        return os.path.relpath(destination, PROJECT_ROOT)

    # =====================================================
    # SUBMIT
    # =====================================================

    def submit_incident(self):
        title = self.title_entry.get().strip()
        description = self.description_text.get("1.0", "end").strip()
        if not title or not description:
            messagebox.showwarning(
                "Missing Details",
                "Incident title and detailed description are required.",
            )
            return
        severity = self.severity_menu.get()
        confirmation = messagebox.askyesno(
            "Submit Incident",
            f"Submit this {severity} incident to the administrator?",
        )
        if not confirmation:
            return

        self.submit_button.configure(state="disabled", text="Submitting...")
        evidence_path = ""
        try:
            evidence_path = self._save_evidence_copy()
            incident_id = report_security_incident(
                staff_id=self.staff_session["staff_id"],
                staff_name=self.staff_session["name"],
                gate_id=self.gate_id,
                gate_name=self.gate_name,
                incident_type=self.incident_type_menu.get(),
                severity=severity,
                title=title,
                description=description,
                location=self.location_entry.get().strip(),
                snapshot_path=evidence_path,
            )

            try:
                log_security_staff_activity(
                    staff_id=self.staff_session["staff_id"],
                    staff_name=self.staff_session["name"],
                    action_type="INCIDENT_REPORT",
                    action_details=(
                        f"Reported {severity} incident #{incident_id}: {title}"
                    ),
                    gate=self.gate_name,
                    target_type="SecurityIncident",
                    target_id=incident_id,
                    result="SUCCESS",
                )
            except Exception as log_error:
                print("Incident activity-log error:", log_error)

            messagebox.showinfo(
                "Incident Submitted",
                (
                    f"Incident #{incident_id} was reported successfully.\n\n"
                    "The administrator can now review it."
                ),
            )
            self.clear_form()
            if self.success_callback:
                self.success_callback(incident_id)
        except Exception as error:
            if evidence_path:
                full_path = os.path.join(PROJECT_ROOT, evidence_path)
                try:
                    if os.path.isfile(full_path):
                        os.remove(full_path)
                except Exception:
                    pass
            messagebox.showerror("Incident Submission Failed", str(error))
        finally:
            self.submit_button.configure(state="normal", text="🚨 Submit Incident")

    def clear_form(self):
        self.incident_type_menu.set("Suspicious Person")
        self.severity_menu.set("MEDIUM")
        self.change_severity("MEDIUM")
        self.title_entry.delete(0, "end")
        self.location_entry.delete(0, "end")
        self.description_text.delete("1.0", "end")
        self.remove_evidence()


def show_report_security_incident(
    parent,
    staff_session,
    gate_assignment=None,
    back_callback=None,
    success_callback=None,
):
    """Clear a container and open the Security Staff incident form."""
    for widget in parent.winfo_children():
        widget.destroy()
    page = ReportSecurityIncidentPage(
        parent,
        staff_session,
        gate_assignment=gate_assignment,
        back_callback=back_callback,
        success_callback=success_callback,
    )
    page.pack(fill="both", expand=True)
    return page


# Compatibility alias.
show_incident_report = show_report_security_incident

