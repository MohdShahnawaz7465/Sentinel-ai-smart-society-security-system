"""Assigned Society Staff emergency-response workspace."""

import os
import shutil
from datetime import datetime
from pathlib import Path

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from tkinter import filedialog, messagebox

from database.emergency_sos_db import (
    emergency_sos_counts,
    get_assigned_staff_sos,
    get_emergency_sos_history,
    update_staff_sos_status,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent
SOS_RESPONSE_DIR = PROJECT_ROOT / "emergency_sos" / "staff_responses"

STATUS_COLORS = {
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


def _clean(value, fallback="-"):
    value = str(value or "").strip()
    return value if value else fallback


def _friendly(value):
    return _clean(value).replace("_", " ").title()


def _normalise_session(session):
    """Accept the unified portal dictionary and older tuple sessions."""
    if isinstance(session, dict):
        staff_group = _clean(session.get("staff_group"), "SECURITY").upper()
        if staff_group not in ("SECURITY", "SERVICE_STAFF"):
            staff_group = "SECURITY"
        staff_id = session.get("staff_id") or session.get("id")
        name = session.get("name") or session.get("staff_name")
        return {
            "staff_id": int(staff_id),
            "name": _clean(name, "Society Staff"),
            "staff_group": staff_group,
            "staff_type": _clean(session.get("staff_type"), _friendly(staff_group)),
        }

    if isinstance(session, (tuple, list)) and len(session) >= 2:
        return {
            "staff_id": int(session[0]),
            "name": _clean(session[1], "Society Staff"),
            "staff_group": "SECURITY",
            "staff_type": "Security",
        }

    raise ValueError("A valid Society Staff session is required.")


class SocietyStaffEmergencySOSPage(ctk.CTkFrame):
    """Show only SOS requests assigned by the Manager to this worker."""

    def __init__(self, parent, staff_session, back_callback=None):
        super().__init__(parent, fg_color="transparent")

        self.parent_frame = parent
        self.staff_session = _normalise_session(staff_session)
        self.staff_id = self.staff_session["staff_id"]
        self.staff_name = self.staff_session["name"]
        self.staff_group = self.staff_session["staff_group"]
        self.back_callback = back_callback
        self.show_all_value = ctk.BooleanVar(value=False)
        self.auto_refresh_id = None

        self.pack(fill="both", expand=True)
        self._build_header()
        self._build_summary()
        self._build_container()
        self.refresh()

    def _build_header(self):
        header = ctk.CTkFrame(self, corner_radius=16,
                     fg_color=COLORS["surface"],
                 )
        header.pack(fill="x", padx=22, pady=(18, 8))

        left = ctk.CTkFrame(header, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        left.pack(side="left", fill="x", expand=True, padx=18, pady=14)
        ctk.CTkLabel(
            left,
            text="🚨 Assigned Emergency Responses",
            font=FONTS["page_title"],
            text_color=COLORS["danger"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            left,
            text=(
                f"{self.staff_name} • {self.staff_session['staff_type']}\n"
                "Only Manager-assigned emergencies are visible here."
            ),
            justify="left",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(anchor="w", pady=(3, 0))

        ctk.CTkButton(
            header,
            text="← Staff Portal",
            width=150,
            command=self.go_back,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="right", padx=18)

    def _build_summary(self):
        self.summary = ctk.CTkFrame(self, fg_color="transparent",
                           corner_radius=SIZES["corner"],
                       )
        self.summary.pack(fill="x", padx=17, pady=4)
        self.active_label = self._summary_card("Active Assignments", "0", COLORS["primary"])
        self.critical_label = self._summary_card("Critical", "0", COLORS["danger"])
        self.manager_label = self._summary_card("Awaiting Manager", "0", COLORS["info"])
        self.resolved_label = self._summary_card("Resolved", "0", COLORS["success"])

    def _summary_card(self, title, value, color):
        card = ctk.CTkFrame(self.summary, corner_radius=13,
                   fg_color=COLORS["surface"],
               )
        card.pack(side="left", fill="x", expand=True, padx=5, pady=4)
        ctk.CTkLabel(card, text=title, font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(
            pady=(10, 1)
        )
        label = ctk.CTkLabel(
            card, text=value, font=FONTS["section_title"], text_color=color
        )
        label.pack(pady=(0, 10))
        return label

    def _build_container(self):
        section = ctk.CTkFrame(self, corner_radius=14,
                      fg_color=COLORS["surface"],
                  )
        section.pack(fill="both", expand=True, padx=22, pady=(8, 18))

        bar = ctk.CTkFrame(section, fg_color="transparent",
                  corner_radius=SIZES["corner"],
              )
        bar.pack(fill="x", padx=15, pady=(12, 4))
        ctk.CTkLabel(
            bar, text="My Emergency Assignments", font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(side="left")
        ctk.CTkCheckBox(
            bar,
            text="Show completed history",
            variable=self.show_all_value,
            command=self.refresh,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            font=FONTS["body"],
        ).pack(side="right", padx=(10, 0))
        ctk.CTkButton(
            bar, text="↻ Refresh", width=100, command=self.refresh,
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

    def _cancel_refresh(self):
        if self.auto_refresh_id is not None:
            try:
                self.after_cancel(self.auto_refresh_id)
            except Exception:
                pass
            self.auto_refresh_id = None

    def go_back(self):
        self._cancel_refresh()
        if callable(self.back_callback):
            self.back_callback()

    def refresh(self):
        self._cancel_refresh()
        for widget in self.request_container.winfo_children():
            widget.destroy()

        try:
            counts = emergency_sos_counts(
                staff_group=self.staff_group,
                staff_id=self.staff_id,
            )
            requests = get_assigned_staff_sos(
                self.staff_group,
                self.staff_id,
                active_only=not self.show_all_value.get(),
            )
        except Exception as error:
            messagebox.showerror("Emergency Response Error", str(error))
            return

        self.active_label.configure(text=str(counts["ACTIVE"]))
        self.critical_label.configure(text=str(counts["CRITICAL"]))
        self.manager_label.configure(text=str(counts["AWAITING_MANAGER"]))
        self.resolved_label.configure(text=str(counts["RESOLVED"]))

        if not requests:
            ctk.CTkLabel(
                self.request_container,
                text=(
                    "🛡\n\nNo active emergency response is assigned to you.\n"
                    "Assignments must come from the Society Manager."
                ),
                justify="center",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(pady=70)
        else:
            for request in requests:
                self._request_card(request)

        if self.winfo_exists():
            self.auto_refresh_id = self.after(5000, self.refresh)

    def _request_card(self, request):
        status = request["status"]
        status_color = STATUS_COLORS.get(status, COLORS["text_muted"])
        priority_color = PRIORITY_COLORS.get(request["priority"], COLORS["text_muted"])

        card = ctk.CTkFrame(
            self.request_container,
            corner_radius=14,
            border_width=2 if request["priority"] == "CRITICAL" else 0,
            border_color=COLORS["danger"],
            fg_color=COLORS["surface"],
        )
        card.pack(fill="x", padx=7, pady=7)

        accent = ctk.CTkFrame(card, width=8, fg_color=priority_color, corner_radius=4)
        accent.pack(side="left", fill="y")
        accent.pack_propagate(False)

        info = ctk.CTkFrame(card, fg_color="transparent",
                   corner_radius=SIZES["corner"],
               )
        info.pack(side="left", fill="both", expand=True, padx=15, pady=11)
        ctk.CTkLabel(
            info,
            text=(
                f"🚨 {request['request_number']} • {_friendly(request['emergency_type'])} "
                f"• {request['priority']}"
            ),
            font=FONTS["card_title"],
            text_color=priority_color,
        ).pack(anchor="w")
        ctk.CTkLabel(
            info,
            text=(
                f"Status: {_friendly(status)}\n"
                f"Location: {request['location']} • Flat: {_clean(request['flat_number'])}\n"
                f"Reporter: {request['reporter_name']} • Phone: {_clean(request['reporter_phone'])}\n"
                f"Emergency: {request['description']}\n"
                f"Raised: {_clean(request['created_time'])}"
            ),
            justify="left",
            anchor="w",
            wraplength=760,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(fill="x", pady=(5, 0))

        actions = ctk.CTkFrame(card, fg_color="transparent",
                      corner_radius=SIZES["corner"],
                  )
        actions.pack(side="right", padx=12, pady=9)

        if status == "ASSIGNED":
            self._button(
                actions,
                "🚗 Mark Dispatched",
                COLORS["primary"],
                lambda item=request: self.advance(item, "DISPATCHED"),
            )
        elif status == "DISPATCHED":
            self._button(
                actions,
                "📍 Mark Arrived",
                COLORS["resident"],
                lambda item=request: self.advance(item, "ARRIVED"),
            )
        elif status == "ARRIVED":
            self._button(
                actions,
                "✅ Submit Resolution",
                COLORS["success"],
                lambda item=request: self.open_resolution(item),
            )
        elif status == "RESOLUTION_SUBMITTED":
            ctk.CTkLabel(
                actions,
                text="⏳ Awaiting\nManager Closure",
                justify="center",
                text_color=COLORS["info"],
                font=FONTS["body_bold"],
            ).pack(pady=5)

        self._button(
            actions,
            "View Timeline",
            COLORS["border"],
            lambda item=request: self.show_timeline(item),
        )

    @staticmethod
    def _button(parent, text, color, command):
        ctk.CTkButton(
            parent,
            text=text,
            width=145,
            height=SIZES["button_height"],
            fg_color=color,
            command=command,
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        ).pack(pady=4)

    def advance(self, request, new_status):
        prompt = {
            "DISPATCHED": "Confirm that you are now travelling to the emergency location?",
            "ARRIVED": "Confirm that you have arrived at the emergency location?",
        }[new_status]
        if not messagebox.askyesno("Confirm Response Stage", prompt, parent=self):
            return
        try:
            update_staff_sos_status(
                request["id"],
                self.staff_group,
                self.staff_id,
                new_status,
                staff_name=self.staff_name,
                notes=(
                    "Responder dispatched to emergency location."
                    if new_status == "DISPATCHED"
                    else "Responder arrived at emergency location."
                ),
            )
            messagebox.showinfo(
                "Response Updated",
                f"SOS status changed to {_friendly(new_status)}.",
            )
            self.refresh()
        except Exception as error:
            messagebox.showerror("Update Failed", str(error))

    def open_resolution(self, request):
        window = ctk.CTkToplevel(self,
                     fg_color=COLORS["app_bg"],
                 )
        window.title(f"Submit Resolution - {request['request_number']}")
        window.geometry("650x570")
        window.resizable(False, False)
        window.transient(self.winfo_toplevel())
        window.grab_set()

        ctk.CTkLabel(
            window,
            text="Submit Emergency Resolution",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=(20, 5))
        ctk.CTkLabel(
            window,
            text=(
                f"{request['request_number']} • {_friendly(request['emergency_type'])}\n"
                f"{request['location']}"
            ),
            justify="center",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(pady=(0, 12))

        ctk.CTkLabel(
            window,
            text="Response and Resolution Notes *",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=45, pady=(10, 4))
        notes = ctk.CTkTextbox(window, width=560, height=190,
                    fg_color=COLORS["surface_alt"],
                    text_color=COLORS["text"],
                    border_color=COLORS["border"],
                    font=FONTS["body"],
                )
        notes.pack(padx=30, pady=(0, 10))

        attachment_value = ctk.StringVar(value="")
        ctk.CTkLabel(
            window,
            text="Optional Resolution Photo",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=45, pady=(8, 4))
        attachment_row = ctk.CTkFrame(window, fg_color="transparent",
                             corner_radius=SIZES["corner"],
                         )
        attachment_row.pack(fill="x", padx=45)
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
                title="Select Resolution Photo",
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

        submit_button = ctk.CTkButton(
            window,
            text="Submit to Manager for Closure",
            width=320,
            height=SIZES["button_height"],
            fg_color=COLORS["success"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        )
        submit_button.pack(pady=22)

        def submit():
            resolution = notes.get("1.0", "end").strip()
            if not resolution:
                messagebox.showwarning(
                    "Resolution Required",
                    "Enter what action was taken and the current safety condition.",
                    parent=window,
                )
                return
            copied = ""
            submit_button.configure(state="disabled", text="Submitting...")
            try:
                if attachment_value.get().strip():
                    copied = self._copy_attachment(
                        attachment_value.get().strip(), request["id"]
                    )
                update_staff_sos_status(
                    request["id"],
                    self.staff_group,
                    self.staff_id,
                    "RESOLUTION_SUBMITTED",
                    staff_name=self.staff_name,
                    notes=resolution,
                    attachment_path=copied,
                )
                messagebox.showinfo(
                    "Resolution Submitted",
                    "The response report was sent to the Manager for final closure.",
                    parent=window,
                )
                window.destroy()
                self.refresh()
            except Exception as error:
                if copied and os.path.exists(copied):
                    try:
                        os.remove(copied)
                    except OSError:
                        pass
                messagebox.showerror("Submission Failed", str(error), parent=window)
                submit_button.configure(
                    state="normal", text="Submit to Manager for Closure"
                )

        submit_button.configure(command=submit)

    def _copy_attachment(self, source, sos_id):
        path = Path(source)
        if not path.is_file():
            raise ValueError("Selected resolution photo was not found.")
        if path.suffix.lower() not in (".jpg", ".jpeg", ".png"):
            raise ValueError("Resolution attachment must be a JPG or PNG image.")
        SOS_RESPONSE_DIR.mkdir(parents=True, exist_ok=True)
        destination = SOS_RESPONSE_DIR / (
            f"sos_{int(sos_id)}_{self.staff_group.lower()}_{self.staff_id}_"
            f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}{path.suffix.lower()}"
        )
        shutil.copy2(path, destination)
        return os.path.relpath(destination, PROJECT_ROOT)

    def show_timeline(self, request):
        window = ctk.CTkToplevel(self,
                     fg_color=COLORS["app_bg"],
                 )
        window.title(f"Emergency Timeline - {request['request_number']}")
        window.geometry("720x660")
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
                f"{_friendly(request['emergency_type'])} • {request['priority']}\n"
                f"{request['location']} • Flat {_clean(request['flat_number'])}\n\n"
                f"{request['description']}"
            ),
            justify="center",
            wraplength=640,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(pady=(0, 15))

        for event in get_emergency_sos_history(request["id"]):
            ctk.CTkLabel(
                body,
                text=(
                    f"• {_clean(event['event_time'])} • {_friendly(event['action_type'])}\n"
                    f"  {_clean(event['action_details'])}"
                ),
                justify="left",
                anchor="w",
                wraplength=640,
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(fill="x", padx=16, pady=5)

        ctk.CTkButton(body, text="Close", command=window.destroy,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(pady=16)


def show_society_staff_emergency_sos(
    main_frame,
    staff_session,
    back_callback=None,
):
    for widget in main_frame.winfo_children():
        widget.destroy()
    return SocietyStaffEmergencySOSPage(
        main_frame,
        staff_session,
        back_callback=back_callback,
    )


show_staff_sos = show_society_staff_emergency_sos
