"""Resident Emergency/SOS reporting and live status page."""

import os
import shutil
from datetime import datetime
from pathlib import Path

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from tkinter import filedialog, messagebox, simpledialog

from database.emergency_sos_db import (
    EMERGENCY_TYPES,
    PRIORITIES,
    cancel_reporter_sos,
    create_emergency_sos,
    emergency_sos_counts,
    get_emergency_sos_history,
    get_reporter_emergency_sos,
)
from database.resident_activity_db import safe_log_resident_activity


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SOS_ATTACHMENT_DIR = PROJECT_ROOT / "emergency_sos" / "resident_attachments"

STATUS_COLORS = {
    "RAISED": COLORS["danger"],
    "ACKNOWLEDGED": COLORS["warning"],
    "ASSIGNED": COLORS["warning"],
    "DISPATCHED": COLORS["primary"],
    "ARRIVED": COLORS["resident"],
    "RESOLUTION_SUBMITTED": COLORS["info"],
    "RESOLVED": COLORS["success"],
    "CANCELLED": COLORS["text_muted"],
}

PRIORITY_COLORS = {
    "CRITICAL": COLORS["danger"],
    "HIGH": COLORS["warning_hover"],
    "MEDIUM": COLORS["warning"],
    "LOW": COLORS["primary"],
}

TYPE_LABELS = {
    "MEDICAL": "🚑 Medical Emergency",
    "FIRE": "🔥 Fire Emergency",
    "SECURITY_THREAT": "🚨 Security Threat",
    "ACCIDENT": "⚠ Accident",
    "ELECTRICAL": "⚡ Electrical Emergency",
    "GAS_LEAK": "☢ Gas Leak",
    "LIFT_EMERGENCY": "🛗 Lift Emergency",
    "WATER_EMERGENCY": "💧 Water Emergency",
    "OTHER": "🆘 Other Emergency",
}


def _clean(value, fallback="-"):
    value = str(value or "").strip()
    return value if value else fallback


def _friendly(value):
    return _clean(value).replace("_", " ").title()


def _format_time(value):
    value = _clean(value)
    if value == "-":
        return value
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").strftime(
            "%d %b %Y • %I:%M:%S %p"
        )
    except ValueError:
        return value


def _back_to_portal(main_frame, resident):
    from pages.resident_portal import show_resident_portal

    show_resident_portal(main_frame, resident)


class ResidentEmergencySOSPage(ctk.CTkFrame):
    """Resident-owned emergency reporting interface."""

    def __init__(self, parent, resident, back_callback=None):
        super().__init__(parent, fg_color="transparent")

        self.parent_frame = parent
        self.resident = resident
        self.resident_id = int(resident[0])
        self.resident_name = _clean(resident[1], "Resident")
        self.flat_number = _clean(resident[2])
        self.phone = _clean(resident[3] if len(resident) > 3 else "", "")
        self.back_callback = back_callback
        self.auto_refresh_id = None

        self.pack(fill="both", expand=True)
        self._build_header()
        self._build_summary()
        self._build_requests()
        self.refresh()

    def _build_header(self):
        header = ctk.CTkFrame(self, corner_radius=16,
                     fg_color=COLORS["surface"],
                 )
        header.pack(fill="x", padx=25, pady=(20, 10))

        left = ctk.CTkFrame(header, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        left.pack(side="left", fill="x", expand=True, padx=20, pady=16)

        ctk.CTkLabel(
            left,
            text="🚨 Emergency & SOS",
            font=FONTS["page_title"],
            text_color=COLORS["danger"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            left,
            text=(
                f"{self.resident_name} • Flat {self.flat_number}\n"
                "Use SOS only for an urgent safety, medical or property emergency."
            ),
            justify="left",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(anchor="w", pady=(4, 0))

        actions = ctk.CTkFrame(header, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        actions.pack(side="right", padx=20, pady=12)
        ctk.CTkButton(
            actions,
            text="🚨 RAISE SOS",
            width=180,
            height=52,
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_dark"],
            font=FONTS["button"],
            command=self.open_sos_form,
            text_color=COLORS["text"],
            corner_radius=10,
        ).pack(pady=(0, 7))
        ctk.CTkButton(
            actions,
            text="← Back to Portal",
            width=180,
            command=self.go_back,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack()

    def _build_summary(self):
        self.summary = ctk.CTkFrame(self, fg_color="transparent",
                           corner_radius=SIZES["corner"],
                       )
        self.summary.pack(fill="x", padx=20, pady=5)
        self.active_label = self._summary_card("Active", "0", COLORS["warning"])
        self.critical_label = self._summary_card("Critical", "0", COLORS["danger"])
        self.resolved_label = self._summary_card("Resolved", "0", COLORS["success"])
        self.all_label = self._summary_card("All Requests", "0", COLORS["primary"])

    def _summary_card(self, title, value, color):
        card = ctk.CTkFrame(self.summary, corner_radius=14,
                   fg_color=COLORS["surface"],
               )
        card.pack(side="left", fill="x", expand=True, padx=5, pady=5)
        ctk.CTkLabel(
            card, text=title, font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(pady=(11, 1))
        label = ctk.CTkLabel(
            card, text=value, font=FONTS["page_title"], text_color=color
        )
        label.pack(pady=(0, 11))
        return label

    def _build_requests(self):
        section = ctk.CTkFrame(self, corner_radius=15,
                      fg_color=COLORS["surface"],
                  )
        section.pack(fill="both", expand=True, padx=25, pady=(8, 20))

        title_row = ctk.CTkFrame(section, fg_color="transparent",
                        corner_radius=SIZES["corner"],
                    )
        title_row.pack(fill="x", padx=15, pady=(13, 5))
        ctk.CTkLabel(
            title_row, text="My SOS Requests", font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(side="left")
        ctk.CTkButton(
            title_row, text="↻ Refresh", width=105, command=self.refresh,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right")

        self.request_container = ctk.CTkScrollableFrame(
            section, fg_color="transparent",
            corner_radius=SIZES["corner"],
            border_width=1,
            border_color=COLORS["border_soft"],
        )
        self.request_container.pack(fill="both", expand=True, padx=10, pady=(5, 12))

    def go_back(self):
        if self.auto_refresh_id is not None:
            try:
                self.after_cancel(self.auto_refresh_id)
            except Exception:
                pass
        if callable(self.back_callback):
            self.back_callback()
        else:
            _back_to_portal(self.parent_frame, self.resident)

    def refresh(self):
        if self.auto_refresh_id is not None:
            try:
                self.after_cancel(self.auto_refresh_id)
            except Exception:
                pass
            self.auto_refresh_id = None

        for widget in self.request_container.winfo_children():
            widget.destroy()
        try:
            counts = emergency_sos_counts("RESIDENT", self.resident_id)
            requests = get_reporter_emergency_sos("RESIDENT", self.resident_id)
        except Exception as error:
            messagebox.showerror("SOS Error", str(error))
            return

        self.active_label.configure(text=str(counts["ACTIVE"] + counts["UNASSIGNED"]))
        self.critical_label.configure(text=str(counts["CRITICAL"]))
        self.resolved_label.configure(text=str(counts["RESOLVED"]))
        self.all_label.configure(text=str(counts["ALL"]))

        if not requests:
            ctk.CTkLabel(
                self.request_container,
                text=(
                    "🛡\n\nNo SOS requests have been raised.\n"
                    "Use the red button only when urgent help is required."
                ),
                justify="center",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(pady=65)
        else:
            for request in requests:
                self._request_card(request)

        if self.winfo_exists():
            self.auto_refresh_id = self.after(5000, self.refresh)

    def _request_card(self, request):
        status = request["status"]
        status_color = STATUS_COLORS.get(status, COLORS["text_muted"])
        priority_color = PRIORITY_COLORS.get(request["priority"], COLORS["text_muted"])

        card = ctk.CTkFrame(self.request_container, corner_radius=14,
                   fg_color=COLORS["surface"],
               )
        card.pack(fill="x", padx=7, pady=7)
        bar = ctk.CTkFrame(card, width=7, fg_color=status_color, corner_radius=4)
        bar.pack(side="left", fill="y")
        bar.pack_propagate(False)

        info = ctk.CTkFrame(card, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        info.pack(side="left", fill="both", expand=True, padx=15, pady=12)

        top = ctk.CTkFrame(info, fg_color="transparent",
                  corner_radius=SIZES["corner"],
              )
        top.pack(fill="x")
        ctk.CTkLabel(
            top,
            text=(
                f"{TYPE_LABELS.get(request['emergency_type'], '🆘 Emergency')} "
                f"• {request['request_number']}"
            ),
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        ).pack(side="left")
        ctk.CTkLabel(
            top,
            text=request["priority"],
            font=FONTS["body_bold"],
            text_color=priority_color,
        ).pack(side="right")

        assignment = request["assigned_staff_name"] or "Waiting for Manager assignment"
        ctk.CTkLabel(
            info,
            text=(
                f"Status: {_friendly(status)}\n"
                f"Location: {request['location']}\n"
                f"Response: {assignment}\n"
                f"Raised: {_format_time(request['created_time'])}"
            ),
            justify="left",
            anchor="w",
            font=FONTS["body"],
            text_color=status_color,
        ).pack(fill="x", pady=(6, 0))

        buttons = ctk.CTkFrame(card, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        buttons.pack(side="right", padx=13, pady=10)
        ctk.CTkButton(
            buttons,
            text="View Timeline",
            width=120,
            command=lambda item=request: self.show_details(item),
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(pady=4)

        if status in ("RAISED", "ACKNOWLEDGED"):
            ctk.CTkButton(
                buttons,
                text="Cancel SOS",
                width=120,
                fg_color=COLORS["text_muted"],
                hover_color=COLORS["border"],
                command=lambda item=request: self.cancel_sos(item),
                text_color=COLORS["text"],
                font=FONTS["button"],
                corner_radius=10,
                height=SIZES["button_height"],
            ).pack(pady=4)

    def open_sos_form(self):
        window = ctk.CTkToplevel(self,
                     fg_color=COLORS["app_bg"],
                 )
        window.title("Raise Emergency SOS")
        window.geometry("650x720")
        window.resizable(False, False)
        window.transient(self.winfo_toplevel())
        window.grab_set()

        ctk.CTkLabel(
            window,
            text="🚨 Raise Emergency SOS",
            font=FONTS["page_title"],
            text_color=COLORS["danger"],
        ).pack(pady=(20, 4))
        ctk.CTkLabel(
            window,
            text="Your identity and Flat number are added automatically.",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(pady=(0, 12))

        form = ctk.CTkScrollableFrame(window, corner_radius=14,
                   fg_color=COLORS["surface_alt"],
                   border_width=1,
                   border_color=COLORS["border_soft"],
               )
        form.pack(fill="both", expand=True, padx=28, pady=(0, 16))

        self._label(form, "Emergency Type *")
        emergency_type = ctk.StringVar(value="MEDICAL")
        ctk.CTkOptionMenu(
            form, variable=emergency_type, values=list(EMERGENCY_TYPES), width=520,
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        ).pack(pady=(0, 8))

        self._label(form, "Priority *")
        priority = ctk.StringVar(value="HIGH")
        ctk.CTkOptionMenu(
            form, variable=priority, values=list(PRIORITIES), width=520,
            fg_color=COLORS["primary"],
            button_color=COLORS["primary_hover"],
            button_hover_color=COLORS["primary"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            dropdown_fg_color=COLORS["surface"],
            dropdown_hover_color=COLORS["card_hover"],
            dropdown_text_color=COLORS["text"],
            dropdown_font=FONTS["body"],
        ).pack(pady=(0, 8))

        location = self._entry(form, "Exact Location *", f"Flat {self.flat_number}")

        self._label(form, "Describe the Emergency *")
        description = ctk.CTkTextbox(form, width=520, height=120,
                          fg_color=COLORS["surface_alt"],
                          text_color=COLORS["text"],
                          border_color=COLORS["border"],
                          font=FONTS["body"],
                      )
        description.pack(pady=(0, 8))

        attachment_value = ctk.StringVar(value="")
        self._label(form, "Optional Photo")
        attachment_row = ctk.CTkFrame(form, fg_color="transparent",
                             corner_radius=SIZES["corner"],
                         )
        attachment_row.pack(fill="x", padx=10, pady=(0, 8))
        ctk.CTkEntry(
            attachment_row, textvariable=attachment_value, state="readonly",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            placeholder_text_color=COLORS["text_muted"],
        ).pack(side="left", fill="x", expand=True, padx=(0, 8))

        def browse():
            path = filedialog.askopenfilename(
                parent=window,
                title="Select Emergency Photo",
                filetypes=[("Images", "*.jpg *.jpeg *.png"), ("All files", "*.*")],
            )
            if path:
                attachment_value.set(path)

        ctk.CTkButton(
            attachment_row, text="Browse", width=90, command=browse,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right")

        ctk.CTkLabel(
            form,
            text=(
                "For immediate life-threatening danger, also call the local emergency "
                "service. Raising this SOS alerts the society response workflow."
            ),
            wraplength=510,
            justify="left",
            text_color=COLORS["warning"],
            font=FONTS["body"],
        ).pack(padx=10, pady=10)

        submit_button = ctk.CTkButton(
            form,
            text="🚨 Confirm and Raise SOS",
            height=48,
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_dark"],
            font=FONTS["button"],
            text_color=COLORS["text"],
            corner_radius=10,
        )
        submit_button.pack(fill="x", padx=10, pady=(4, 18))

        def submit():
            details = description.get("1.0", "end").strip()
            place = location.get().strip()
            if not details or not place:
                messagebox.showwarning(
                    "Missing Emergency Details",
                    "Enter the exact location and emergency description.",
                    parent=window,
                )
                return
            confirmed = messagebox.askyesno(
                "Confirm Emergency SOS",
                (
                    f"Raise a {priority.get()} {emergency_type.get().replace('_', ' ')} "
                    f"SOS for {place}?\n\nThe Society Manager and response team will be alerted."
                ),
                icon="warning",
                parent=window,
            )
            if not confirmed:
                return

            submit_button.configure(state="disabled", text="Raising SOS...")
            copied_attachment = ""
            try:
                if attachment_value.get().strip():
                    copied_attachment = self._copy_attachment(
                        attachment_value.get().strip()
                    )
                sos_id = create_emergency_sos(
                    reporter_type="RESIDENT",
                    reporter_id=self.resident_id,
                    reporter_name=self.resident_name,
                    reporter_phone=self.phone,
                    flat_number=self.flat_number,
                    emergency_type=emergency_type.get(),
                    priority=priority.get(),
                    description=details,
                    location=place,
                    attachment_path=copied_attachment,
                )
                safe_log_resident_activity(
                    self.resident_id,
                    "EMERGENCY_SOS_RAISED",
                    f"Raised {priority.get()} {emergency_type.get()} SOS at {place}.",
                    "EMERGENCY_SOS",
                    sos_id,
                    "SUCCESS",
                )
                messagebox.showwarning(
                    "SOS Raised Successfully",
                    "Your emergency SOS has been sent. Stay at a safe location and keep your phone available.",
                    parent=window,
                )
                window.destroy()
                self.refresh()
            except Exception as error:
                if copied_attachment and os.path.exists(copied_attachment):
                    try:
                        os.remove(copied_attachment)
                    except OSError:
                        pass
                messagebox.showerror("SOS Failed", str(error), parent=window)
                submit_button.configure(state="normal", text="🚨 Confirm and Raise SOS")

        submit_button.configure(command=submit)

    @staticmethod
    def _label(parent, text):
        ctk.CTkLabel(
            parent, text=text, font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=10, pady=(10, 4))

    def _entry(self, parent, label, default=""):
        self._label(parent, label)
        entry = ctk.CTkEntry(parent, width=520, height=38,
                    fg_color=COLORS["surface_alt"],
                    text_color=COLORS["text"],
                    border_color=COLORS["border"],
                    font=FONTS["body"],
                    placeholder_text_color=COLORS["text_muted"],
                )
        entry.pack(pady=(0, 8))
        if default:
            entry.insert(0, default)
        return entry

    def _copy_attachment(self, source):
        path = Path(source)
        if not path.is_file():
            raise ValueError("Selected emergency photo was not found.")
        if path.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            raise ValueError("Emergency attachment must be a JPG or PNG image.")
        SOS_ATTACHMENT_DIR.mkdir(parents=True, exist_ok=True)
        destination = SOS_ATTACHMENT_DIR / (
            f"resident_{self.resident_id}_{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}"
            f"{path.suffix.lower()}"
        )
        shutil.copy2(path, destination)
        return os.path.relpath(destination, PROJECT_ROOT)

    def cancel_sos(self, request):
        reason = simpledialog.askstring(
            "Cancel SOS",
            f"Why are you cancelling {request['request_number']}?",
            parent=self,
        )
        if not reason or not reason.strip():
            return
        if not messagebox.askyesno(
            "Confirm Cancellation",
            "Cancel this emergency SOS request?",
            parent=self,
        ):
            return
        try:
            cancel_reporter_sos(
                request["id"], "RESIDENT", self.resident_id, reason.strip()
            )
            safe_log_resident_activity(
                self.resident_id,
                "EMERGENCY_SOS_CANCELLED",
                f"Cancelled SOS {request['request_number']}: {reason.strip()}",
                "EMERGENCY_SOS",
                request["id"],
                "CANCELLED",
            )
            messagebox.showinfo("SOS Cancelled", "The SOS request was cancelled.")
            self.refresh()
        except Exception as error:
            messagebox.showerror("Cancellation Failed", str(error))

    def show_details(self, request):
        window = ctk.CTkToplevel(self,
                     fg_color=COLORS["app_bg"],
                 )
        window.title(f"SOS Timeline - {request['request_number']}")
        window.geometry("720x680")
        window.transient(self.winfo_toplevel())
        window.grab_set()

        body = ctk.CTkScrollableFrame(window,
                   fg_color=COLORS["surface_alt"],
                   corner_radius=SIZES["corner"],
                   border_width=1,
                   border_color=COLORS["border_soft"],
               )
        body.pack(fill="both", expand=True, padx=18, pady=18)
        ctk.CTkLabel(
            body,
            text=f"🚨 {request['request_number']}",
            font=FONTS["page_title"],
            text_color=STATUS_COLORS.get(request["status"]),
        ).pack(pady=(5, 3))
        ctk.CTkLabel(
            body,
            text=(
                f"{TYPE_LABELS.get(request['emergency_type'], _friendly(request['emergency_type']))}\n"
                f"Priority: {request['priority']}  •  Status: {_friendly(request['status'])}\n"
                f"Location: {request['location']}\n\n{request['description']}"
            ),
            justify="center",
            wraplength=640,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(pady=(0, 14))

        response = ctk.CTkFrame(body, corner_radius=12,
                       fg_color=COLORS["surface"],
                   )
        response.pack(fill="x", padx=8, pady=8)
        ctk.CTkLabel(
            response,
            text=(
                f"Assigned responder: {_clean(request['assigned_staff_name'])}\n"
                f"Acknowledged: {_format_time(request['acknowledged_time'])}\n"
                f"Dispatched: {_format_time(request['dispatched_time'])}\n"
                f"Arrived: {_format_time(request['arrived_time'])}\n"
                f"Resolution: {_clean(request['resolution_notes'])}"
            ),
            justify="left",
            anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(fill="x", padx=15, pady=12)

        ctk.CTkLabel(
            body, text="Response Timeline", font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=10, pady=(15, 5))
        for event in get_emergency_sos_history(request["id"]):
            ctk.CTkLabel(
                body,
                text=(
                    f"• {_friendly(event['action_type'])} — {_format_time(event['event_time'])}\n"
                    f"  {_clean(event['action_details'])}"
                ),
                justify="left",
                anchor="w",
                wraplength=640,
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(fill="x", padx=15, pady=5)

        ctk.CTkButton(body, text="Close", command=window.destroy,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(pady=16)


def show_resident_emergency_sos(main_frame, resident, back_callback=None):
    for widget in main_frame.winfo_children():
        widget.destroy()
    return ResidentEmergencySOSPage(
        main_frame,
        resident,
        back_callback=back_callback,
    )


show_resident_sos = show_resident_emergency_sos
