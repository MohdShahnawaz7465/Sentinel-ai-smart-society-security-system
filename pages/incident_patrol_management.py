"""Administrator emergency-incident and guard-patrol management page.

Project destination:
    pages/incident_patrol_management.py
"""

import os
from datetime import datetime
from tkinter import messagebox

import customtkinter as ctk

from database.incident_patrol_db import (
    add_patrol_checkpoint,
    add_patrol_route,
    assign_staff_patrol,
    delete_patrol_assignment,
    delete_patrol_checkpoint,
    delete_patrol_route,
    delete_security_incident,
    get_patrol_assignments,
    get_patrol_checkpoints,
    get_patrol_routes,
    get_security_incidents,
    incident_patrol_counts,
    patrol_progress,
    update_incident_status,
    update_patrol_checkpoint,
    update_patrol_route,
    update_patrol_status,
)
from database.security_staff_db import get_all_security_staff
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


SEVERITY_COLORS = {
    "LOW": COLORS["success"],
    "MEDIUM": COLORS["warning"],
    "HIGH": "#EA580C",
    "CRITICAL": COLORS["danger"],
}

STATUS_COLORS = {
    "OPEN": COLORS["danger"],
    "REVIEWING": COLORS["warning"],
    "RESOLVED": COLORS["success"],
    "CLOSED": "#475569",
    "ASSIGNED": COLORS["primary"],
    "IN_PROGRESS": "#D97706",
    "COMPLETED": COLORS["success"],
    "MISSED": COLORS["danger"],
    "CANCELLED": COLORS["text_disabled"],
    "ACTIVE": COLORS["success"],
    "INACTIVE": COLORS["text_disabled"],
}


class IncidentPatrolManagement(ctk.CTkFrame):
    """Administrator console for incident response and patrol scheduling."""

    def __init__(self, parent, back_callback=None):
        super().__init__(parent, fg_color="transparent")
        self.parent_frame = parent
        self.back_callback = back_callback
        self.current_tab = "Incidents"
        self.editing_route_id = None
        self.editing_checkpoint_id = None
        self.route_map = {}
        self.staff_map = {}

        self._build_header()
        self._build_statistics()
        self._build_tabs()
        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.pack(fill="both", expand=True, padx=22, pady=(0, 18))
        self.show_incidents()
        apply_button_consistency(self)

    # =====================================================
    # PAGE SHELL
    # =====================================================

    def _build_header(self):
        header = ctk.CTkFrame(self, **frame_style("card"))
        header.pack(fill="x", padx=22, pady=(18, 10))
        text = ctk.CTkFrame(header, fg_color="transparent")
        text.pack(side="left", fill="x", expand=True, padx=18, pady=13)
        ctk.CTkLabel(
            text,
            text="🚨 Incident & Guard Patrol Management",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")
        ctk.CTkLabel(
            text,
            text="Review emergencies, configure patrol routes and monitor guard rounds",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(2, 0))
        ctk.CTkButton(
            header, text="↻ Refresh", width=100, command=self.refresh_page
        ).pack(side="right", padx=(5, 18), pady=16)
        if self.back_callback:
            ctk.CTkButton(
                header, text="← Back", width=90, fg_color=COLORS["surface_alt"], hover_color=COLORS["card_hover"],
                command=self.back_callback,
            ).pack(side="right", padx=5, pady=16)

    def _build_statistics(self):
        frame = ctk.CTkFrame(self, fg_color="transparent")
        frame.pack(fill="x", padx=18, pady=(0, 9))
        self.stat_labels = {}
        cards = (
            ("ACTIVE_INCIDENTS", "Active Incidents", "🚨"),
            ("CRITICAL_INCIDENTS", "Critical", "⚠"),
            ("TODAY_INCIDENTS", "Reported Today", "📋"),
            ("TODAY_PATROLS", "Today's Patrols", "📅"),
            ("IN_PROGRESS", "In Progress", "🚶"),
            ("COMPLETED", "Completed", "✅"),
        )
        for key, title, icon in cards:
            card = ctk.CTkFrame(frame, **frame_style("card"))
            card.pack(side="left", fill="x", expand=True, padx=4)
            ctk.CTkLabel(card, text=f"{icon} {title}", font=("Segoe UI", 11)).pack(
                pady=(8, 0)
            )
            label = ctk.CTkLabel(card, text="0", font=("Segoe UI", 21, "bold"))
            label.pack(pady=(0, 8))
            self.stat_labels[key] = label
        self.refresh_statistics()

    def _build_tabs(self):
        self.tabs = ctk.CTkSegmentedButton(
            self,
            values=["Incidents", "Routes & Checkpoints", "Patrol Assignments"],
            command=self.change_tab,
            height=38,
        )
        self.tabs.set("Incidents")
        self.tabs.pack(pady=(0, 12))

    def change_tab(self, value):
        self.current_tab = value
        if value == "Routes & Checkpoints":
            self.show_routes()
        elif value == "Patrol Assignments":
            self.show_assignments()
        else:
            self.show_incidents()

    def clear_content(self):
        for widget in self.content.winfo_children():
            widget.destroy()

    def refresh_statistics(self):
        try:
            counts = incident_patrol_counts()
            for key, label in self.stat_labels.items():
                label.configure(text=str(counts.get(key, 0)))
        except Exception as error:
            print("Incident/patrol statistics error:", error)

    def refresh_page(self):
        self.refresh_statistics()
        self.change_tab(self.current_tab)

    @staticmethod
    def _badge(parent, text, color):
        label = ctk.CTkLabel(
            parent, text=text, fg_color=color, corner_radius=7,
            font=("Segoe UI", 10, "bold"), padx=8, pady=3,
        )
        label.pack(side="right", padx=4)
        return label

    # =====================================================
    # INCIDENTS
    # =====================================================

    def show_incidents(self):
        self.current_tab = "Incidents"
        self.clear_content()
        panel = ctk.CTkFrame(self.content, **frame_style("card"))
        panel.pack(fill="both", expand=True)

        filters = ctk.CTkFrame(panel, fg_color="transparent")
        filters.pack(fill="x", padx=12, pady=12)
        self.incident_search = ctk.CTkEntry(
            filters, width=290, placeholder_text="Search incidents, staff, gate..."
        )
        self.incident_search.pack(side="left", padx=4)
        self.incident_search.bind("<Return>", lambda _event: self.load_incidents())
        self.incident_status = ctk.CTkOptionMenu(
            filters,
            values=["ALL", "OPEN", "REVIEWING", "RESOLVED", "CLOSED"],
            width=135,
            command=lambda _value: self.load_incidents(),
        )
        self.incident_status.set("ALL")
        self.incident_status.pack(side="left", padx=4)
        self.incident_severity = ctk.CTkOptionMenu(
            filters,
            values=["ALL", "LOW", "MEDIUM", "HIGH", "CRITICAL"],
            width=130,
            command=lambda _value: self.load_incidents(),
        )
        self.incident_severity.set("ALL")
        self.incident_severity.pack(side="left", padx=4)
        ctk.CTkButton(filters, text="Search", width=85, command=self.load_incidents).pack(
            side="left", padx=4
        )
        self.incident_count_label = ctk.CTkLabel(filters, text="0 incidents")
        self.incident_count_label.pack(side="right", padx=8)
        self.incident_list = ctk.CTkScrollableFrame(panel)
        self.incident_list.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.load_incidents()

    def load_incidents(self):
        for widget in self.incident_list.winfo_children():
            widget.destroy()
        try:
            rows = get_security_incidents(
                status=self.incident_status.get(),
                severity=self.incident_severity.get(),
                keyword=self.incident_search.get().strip(),
            )
        except Exception as error:
            messagebox.showerror("Incident Load Failed", str(error))
            return
        self.incident_count_label.configure(text=f"{len(rows)} incident(s)")
        if not rows:
            ctk.CTkLabel(
                self.incident_list, text="No incidents match these filters.",
                font=("Segoe UI", 15),
            ).pack(pady=55)
            return
        for incident in rows:
            self._incident_card(incident)

    def _incident_card(self, incident):
        incident_id = incident[0]
        staff_name, gate_name = incident[2], incident[4]
        incident_type, severity = incident[5], incident[6]
        title, description = incident[7], incident[8]
        location, snapshot, status = incident[9], incident[10], incident[11]
        reported, reviewed_by = incident[12], incident[13]
        resolution = incident[15]

        card = ctk.CTkFrame(self.incident_list, **frame_style("card"))
        card.pack(fill="x", padx=7, pady=6)
        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=14, pady=(11, 2))
        ctk.CTkLabel(
            header, text=f"#{incident_id}  {title}", font=("Segoe UI", 16, "bold")
        ).pack(side="left")
        self._badge(header, status, STATUS_COLORS.get(status, "#64748B"))
        self._badge(header, severity, SEVERITY_COLORS.get(severity, "#64748B"))
        details = (
            f"Type: {incident_type}   |   Reported by: {staff_name}   |   Gate: {gate_name}\n"
            f"Location: {location or '-'}   |   Time: {reported or '-'}\n"
            f"{description}"
        )
        if resolution:
            details += f"\nResolution: {resolution} • {reviewed_by or 'Administrator'}"
        ctk.CTkLabel(
            card, text=details, justify="left", anchor="w", wraplength=820,
            font=("Segoe UI", 12),
        ).pack(fill="x", padx=14, pady=(3, 8))
        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(fill="x", padx=11, pady=(0, 10))
        if snapshot:
            ctk.CTkButton(
                actions, text="View Evidence", width=105,
                command=lambda path=snapshot: self.open_evidence(path),
            ).pack(side="left", padx=3)
        if status == "OPEN":
            ctk.CTkButton(
                actions, text="Start Review", width=100, fg_color="#D97706",
                command=lambda iid=incident_id: self.change_incident_status(iid, "REVIEWING"),
            ).pack(side="left", padx=3)
        if status in ("OPEN", "REVIEWING"):
            ctk.CTkButton(
                actions, text="Resolve", width=85, fg_color="#16A34A",
                command=lambda iid=incident_id: self.open_resolution(iid),
            ).pack(side="left", padx=3)
        if status == "RESOLVED":
            ctk.CTkButton(
                actions, text="Close", width=75, fg_color="#475569",
                command=lambda iid=incident_id: self.change_incident_status(iid, "CLOSED"),
            ).pack(side="left", padx=3)
        ctk.CTkButton(
            actions, text="Delete", width=75, fg_color="#991B1B",
            command=lambda iid=incident_id: self.remove_incident(iid),
        ).pack(side="right", padx=3)

    def open_evidence(self, path):
        path = os.path.abspath(path)
        if not os.path.isfile(path):
            messagebox.showwarning("Evidence Missing", f"File was not found:\n{path}")
            return
        try:
            os.startfile(path)
        except AttributeError:
            messagebox.showinfo("Evidence Path", path)
        except Exception as error:
            messagebox.showerror("Evidence Error", str(error))

    def change_incident_status(self, incident_id, status, notes=""):
        try:
            update_incident_status(incident_id, status, "Administrator", notes)
            self.load_incidents()
            self.refresh_statistics()
        except Exception as error:
            messagebox.showerror("Status Update Failed", str(error))

    def open_resolution(self, incident_id):
        window = ctk.CTkToplevel(self)
        window.title(f"Resolve Incident #{incident_id}")
        window.geometry("520x360")
        window.grab_set()
        ctk.CTkLabel(window, text="Resolution Notes", font=("Segoe UI", 21, "bold")).pack(
            pady=(22, 10)
        )
        notes = ctk.CTkTextbox(window, width=450, height=190)
        notes.pack(padx=25, pady=8)

        def save():
            value = notes.get("1.0", "end").strip()
            if not value:
                messagebox.showwarning("Resolution Required", "Enter resolution notes.")
                return
            self.change_incident_status(incident_id, "RESOLVED", value)
            window.destroy()

        ctk.CTkButton(window, text="Resolve Incident", fg_color="#16A34A", command=save).pack(
            pady=12
        )

    def remove_incident(self, incident_id):
        if not messagebox.askyesno("Delete Incident", f"Delete incident #{incident_id} permanently?"):
            return
        try:
            delete_security_incident(incident_id)
            self.load_incidents()
            self.refresh_statistics()
        except Exception as error:
            messagebox.showerror("Delete Failed", str(error))

    # =====================================================
    # ROUTES AND CHECKPOINTS
    # =====================================================

    def show_routes(self):
        self.current_tab = "Routes & Checkpoints"
        self.clear_content()
        body = ctk.CTkFrame(self.content, fg_color="transparent")
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(0, weight=0, minsize=350)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        form = ctk.CTkScrollableFrame(body, width=330, label_text="Add / Edit Patrol Route")
        form.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        self._form_label(form, "Route Name *")
        self.route_name = ctk.CTkEntry(form, placeholder_text="Example: Perimeter Round")
        self.route_name.pack(fill="x", padx=12)
        self._form_label(form, "Description")
        self.route_description = ctk.CTkTextbox(form, height=95)
        self.route_description.pack(fill="x", padx=12)
        self._form_label(form, "Estimated Minutes")
        self.route_minutes = ctk.CTkEntry(form)
        self.route_minutes.insert(0, "30")
        self.route_minutes.pack(fill="x", padx=12)
        self._form_label(form, "Status")
        self.route_status = ctk.CTkOptionMenu(form, values=["ACTIVE", "INACTIVE"])
        self.route_status.set("ACTIVE")
        self.route_status.pack(fill="x", padx=12)
        self.save_route_button = ctk.CTkButton(form, text="Add Route", command=self.save_route)
        self.save_route_button.pack(fill="x", padx=12, pady=(18, 5))
        ctk.CTkButton(
            form, text="Clear", fg_color="#64748B", command=self.reset_route_form
        ).pack(fill="x", padx=12, pady=5)

        right = ctk.CTkFrame(body)
        right.grid(row=0, column=1, sticky="nsew")
        self.route_list = ctk.CTkScrollableFrame(right)
        self.route_list.pack(fill="both", expand=True, padx=12, pady=12)
        self.load_routes()

    @staticmethod
    def _form_label(parent, text):
        ctk.CTkLabel(parent, text=text, font=("Segoe UI", 12, "bold")).pack(
            anchor="w", padx=12, pady=(9, 2)
        )

    def save_route(self):
        name = self.route_name.get().strip()
        try:
            values = (
                name,
                self.route_description.get("1.0", "end").strip(),
                int(self.route_minutes.get().strip()),
                self.route_status.get(),
            )
            if self.editing_route_id:
                update_patrol_route(self.editing_route_id, *values)
                message = "Patrol route updated."
            else:
                route_id = add_patrol_route(*values)
                message = f"Patrol route #{route_id} created."
            messagebox.showinfo("Route Saved", message)
            self.reset_route_form()
            self.load_routes()
        except Exception as error:
            messagebox.showerror("Unable to Save Route", str(error))

    def reset_route_form(self):
        self.editing_route_id = None
        self.save_route_button.configure(text="Add Route")
        self.route_name.delete(0, "end")
        self.route_description.delete("1.0", "end")
        self.route_minutes.delete(0, "end")
        self.route_minutes.insert(0, "30")
        self.route_status.set("ACTIVE")

    def edit_route(self, route):
        self.editing_route_id = route[0]
        self.route_name.delete(0, "end")
        self.route_name.insert(0, route[1])
        self.route_description.delete("1.0", "end")
        self.route_description.insert("1.0", route[2] or "")
        self.route_minutes.delete(0, "end")
        self.route_minutes.insert(0, str(route[3]))
        self.route_status.set(route[4])
        self.save_route_button.configure(text="Update Route")

    def load_routes(self):
        for widget in self.route_list.winfo_children():
            widget.destroy()
        try:
            routes = get_patrol_routes()
        except Exception as error:
            messagebox.showerror("Route Load Failed", str(error))
            return
        if not routes:
            ctk.CTkLabel(
                self.route_list, text="No patrol routes created yet.", font=("Segoe UI", 15)
            ).pack(pady=55)
            return
        for route in routes:
            self._route_card(route)

    def _route_card(self, route):
        card = ctk.CTkFrame(self.route_list, **frame_style("card"))
        card.pack(fill="x", padx=7, pady=6)
        header = ctk.CTkFrame(card, fg_color="transparent")
        header.pack(fill="x", padx=14, pady=(11, 4))
        ctk.CTkLabel(
            header, text=f"🗺 {route[1]}", font=("Segoe UI", 16, "bold")
        ).pack(side="left")
        self._badge(header, route[4], STATUS_COLORS.get(route[4], "#64748B"))
        checkpoints = get_patrol_checkpoints(route[0])
        ctk.CTkLabel(
            card,
            text=f"{route[2] or 'No description'}\nEstimated: {route[3]} minutes • {len(checkpoints)} checkpoint(s)",
            justify="left", anchor="w", font=("Segoe UI", 12),
        ).pack(fill="x", padx=14, pady=(0, 5))
        for checkpoint in checkpoints:
            row = ctk.CTkFrame(card, **frame_style("subtle"))
            row.pack(fill="x", padx=14, pady=3)
            ctk.CTkLabel(
                row,
                text=(
                    f"{checkpoint[4]}. {checkpoint[2]} • {checkpoint[3] or '-'}\n"
                    f"{checkpoint[5] or 'No instructions'}"
                ),
                justify="left", anchor="w", font=("Segoe UI", 11),
            ).pack(side="left", fill="x", expand=True, padx=10, pady=6)
            ctk.CTkButton(
                row, text="Edit", width=55,
                command=lambda cp=checkpoint: self.open_checkpoint_form(route, cp),
            ).pack(side="right", padx=3)
            ctk.CTkButton(
                row, text="×", width=35, fg_color="#991B1B",
                command=lambda cid=checkpoint[0]: self.remove_checkpoint(cid),
            ).pack(side="right", padx=3)
        actions = ctk.CTkFrame(card, fg_color="transparent")
        actions.pack(fill="x", padx=11, pady=10)
        ctk.CTkButton(
            actions, text="+ Checkpoint", width=105,
            command=lambda selected=route: self.open_checkpoint_form(selected),
        ).pack(side="left", padx=3)
        ctk.CTkButton(
            actions, text="Edit Route", width=85,
            command=lambda selected=route: self.edit_route(selected),
        ).pack(side="left", padx=3)
        ctk.CTkButton(
            actions, text="Delete Route", width=95, fg_color="#991B1B",
            command=lambda rid=route[0], name=route[1]: self.remove_route(rid, name),
        ).pack(side="right", padx=3)

    def open_checkpoint_form(self, route, checkpoint=None):
        window = ctk.CTkToplevel(self)
        window.title("Edit Checkpoint" if checkpoint else "Add Checkpoint")
        window.geometry("500x570")
        window.grab_set()
        ctk.CTkLabel(
            window, text=f"📍 {route[1]} Checkpoint", font=("Segoe UI", 21, "bold")
        ).pack(pady=(20, 10))
        fields = ctk.CTkFrame(window)
        fields.pack(fill="both", expand=True, padx=25, pady=8)
        self._form_label(fields, "Checkpoint Name *")
        name = ctk.CTkEntry(fields)
        name.pack(fill="x", padx=12)
        self._form_label(fields, "Location")
        location = ctk.CTkEntry(fields)
        location.pack(fill="x", padx=12)
        self._form_label(fields, "Sequence Number")
        sequence = ctk.CTkEntry(fields)
        sequence.pack(fill="x", padx=12)
        self._form_label(fields, "Instructions")
        instructions = ctk.CTkTextbox(fields, height=95)
        instructions.pack(fill="x", padx=12)
        self._form_label(fields, "Status")
        status = ctk.CTkOptionMenu(fields, values=["ACTIVE", "INACTIVE"])
        status.set("ACTIVE")
        status.pack(fill="x", padx=12)
        if checkpoint:
            name.insert(0, checkpoint[2])
            location.insert(0, checkpoint[3] or "")
            sequence.insert(0, str(checkpoint[4]))
            instructions.insert("1.0", checkpoint[5] or "")
            status.set(checkpoint[6])
        else:
            sequence.insert(0, str(len(get_patrol_checkpoints(route[0])) + 1))

        def save():
            try:
                values = (
                    name.get().strip(), location.get().strip(),
                    int(sequence.get().strip()), instructions.get("1.0", "end").strip(),
                    status.get(),
                )
                if checkpoint:
                    update_patrol_checkpoint(checkpoint[0], *values)
                else:
                    add_patrol_checkpoint(
                        route[0], values[0], values[1], values[2], values[3], values[4]
                    )
                window.destroy()
                self.load_routes()
            except Exception as error:
                messagebox.showerror("Checkpoint Save Failed", str(error))

        ctk.CTkButton(fields, text="Save Checkpoint", command=save).pack(pady=18)

    def remove_checkpoint(self, checkpoint_id):
        if not messagebox.askyesno("Delete Checkpoint", "Delete this checkpoint?"):
            return
        try:
            delete_patrol_checkpoint(checkpoint_id)
            self.load_routes()
        except Exception as error:
            messagebox.showerror("Delete Failed", str(error))

    def remove_route(self, route_id, route_name):
        if not messagebox.askyesno(
            "Delete Route", f"Delete '{route_name}' and its checkpoints?"
        ):
            return
        try:
            delete_patrol_route(route_id)
            self.load_routes()
        except Exception as error:
            messagebox.showerror(
                "Delete Failed", "A route with patrol history cannot be deleted.\n\n" + str(error)
            )

    # =====================================================
    # PATROL ASSIGNMENTS
    # =====================================================

    def show_assignments(self):
        self.current_tab = "Patrol Assignments"
        self.clear_content()
        body = ctk.CTkFrame(self.content, fg_color="transparent")
        body.pack(fill="both", expand=True)
        body.grid_columnconfigure(0, weight=0, minsize=350)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)
        form = ctk.CTkScrollableFrame(body, width=330, label_text="Assign Guard Patrol")
        form.grid(row=0, column=0, sticky="nsew", padx=(0, 10))

        routes = get_patrol_routes(status="ACTIVE")
        staff = get_all_security_staff(status="ACTIVE")
        self.route_map = {f"#{r[0]} - {r[1]}": r[0] for r in routes}
        self.staff_map = {f"#{s[0]} - {s[1]}": s[0] for s in staff}
        self._form_label(form, "Patrol Route *")
        self.assignment_route = ctk.CTkOptionMenu(
            form, values=list(self.route_map) or ["No active routes"]
        )
        self.assignment_route.pack(fill="x", padx=12)
        self._form_label(form, "Security Guard *")
        self.assignment_staff = ctk.CTkOptionMenu(
            form, values=list(self.staff_map) or ["No active staff"]
        )
        self.assignment_staff.pack(fill="x", padx=12)
        self._form_label(form, "Patrol Date (YYYY-MM-DD) *")
        self.assignment_date = ctk.CTkEntry(form)
        self.assignment_date.insert(0, datetime.now().strftime("%Y-%m-%d"))
        self.assignment_date.pack(fill="x", padx=12)
        time_row = ctk.CTkFrame(form, fg_color="transparent")
        time_row.pack(fill="x", padx=8)
        for col, title in enumerate(("Start (HH:MM)", "End (HH:MM)")):
            time_row.grid_columnconfigure(col, weight=1)
            ctk.CTkLabel(time_row, text=title).grid(row=0, column=col, padx=4, pady=(9, 2))
        self.assignment_start = ctk.CTkEntry(time_row)
        self.assignment_start.grid(row=1, column=0, sticky="ew", padx=4)
        self.assignment_start.insert(0, "20:00")
        self.assignment_end = ctk.CTkEntry(time_row)
        self.assignment_end.grid(row=1, column=1, sticky="ew", padx=4)
        self.assignment_end.insert(0, "21:00")
        self._form_label(form, "Assigned By")
        self.assignment_by = ctk.CTkEntry(form)
        self.assignment_by.insert(0, "Administrator")
        self.assignment_by.pack(fill="x", padx=12)
        self._form_label(form, "Notes")
        self.assignment_notes = ctk.CTkTextbox(form, height=75)
        self.assignment_notes.pack(fill="x", padx=12)
        ctk.CTkButton(form, text="Assign Patrol", command=self.save_assignment).pack(
            fill="x", padx=12, pady=18
        )

        right = ctk.CTkFrame(body)
        right.grid(row=0, column=1, sticky="nsew")
        filters = ctk.CTkFrame(right, fg_color="transparent")
        filters.pack(fill="x", padx=12, pady=12)
        self.assignment_search = ctk.CTkEntry(
            filters, width=230, placeholder_text="Search guard or route..."
        )
        self.assignment_search.pack(side="left", padx=4)
        self.assignment_filter = ctk.CTkOptionMenu(
            filters,
            values=["ALL", "ASSIGNED", "IN_PROGRESS", "COMPLETED", "MISSED", "CANCELLED"],
            width=135, command=lambda _value: self.load_assignments(),
        )
        self.assignment_filter.set("ALL")
        self.assignment_filter.pack(side="left", padx=4)
        ctk.CTkButton(filters, text="Search", width=80, command=self.load_assignments).pack(
            side="left", padx=4
        )
        self.assignment_list = ctk.CTkScrollableFrame(right)
        self.assignment_list.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        self.load_assignments()

    def save_assignment(self):
        route_id = self.route_map.get(self.assignment_route.get())
        staff_id = self.staff_map.get(self.assignment_staff.get())
        if not route_id or not staff_id:
            messagebox.showwarning(
                "Missing Records", "Create an active route and active guard first."
            )
            return
        try:
            assignment_id = assign_staff_patrol(
                route_id, staff_id, self.assignment_date.get().strip(),
                self.assignment_start.get().strip(), self.assignment_end.get().strip(),
                self.assignment_by.get().strip() or "Administrator",
                self.assignment_notes.get("1.0", "end").strip(),
            )
            messagebox.showinfo("Patrol Assigned", f"Patrol assignment #{assignment_id} created.")
            self.assignment_notes.delete("1.0", "end")
            self.load_assignments()
            self.refresh_statistics()
        except Exception as error:
            messagebox.showerror("Assignment Failed", str(error))

    def load_assignments(self):
        for widget in self.assignment_list.winfo_children():
            widget.destroy()
        try:
            rows = get_patrol_assignments(
                status=self.assignment_filter.get(),
                keyword=self.assignment_search.get().strip(),
            )
        except Exception as error:
            messagebox.showerror("Patrol Load Failed", str(error))
            return
        if not rows:
            ctk.CTkLabel(
                self.assignment_list, text="No patrol assignments found.",
                font=("Segoe UI", 15),
            ).pack(pady=55)
            return
        for assignment in rows:
            card = ctk.CTkFrame(self.assignment_list, **frame_style("card"))
            card.pack(fill="x", padx=7, pady=6)
            header = ctk.CTkFrame(card, fg_color="transparent")
            header.pack(fill="x", padx=14, pady=(11, 3))
            ctk.CTkLabel(
                header,
                text=f"🚶 {assignment[4]} • {assignment[2]}",
                font=("Segoe UI", 16, "bold"),
            ).pack(side="left")
            self._badge(
                header, assignment[8], STATUS_COLORS.get(assignment[8], "#64748B")
            )
            progress = patrol_progress(assignment[0])
            details = (
                f"Date: {assignment[5]}   |   Time: {assignment[6]}–{assignment[7]}\n"
                f"Progress: {progress['CHECKED']}/{progress['TOTAL']} checkpoints "
                f"({progress['PERCENT']}%)\n"
                f"Started: {assignment[11] or '-'}   |   Completed: {assignment[12] or '-'}\n"
                f"Assigned by: {assignment[9] or '-'}   |   Notes: {assignment[10] or '-'}"
            )
            ctk.CTkLabel(
                card, text=details, justify="left", anchor="w", font=("Segoe UI", 12)
            ).pack(fill="x", padx=14, pady=(2, 8))
            actions = ctk.CTkFrame(card, fg_color="transparent")
            actions.pack(fill="x", padx=11, pady=(0, 10))
            if assignment[8] == "ASSIGNED":
                ctk.CTkButton(
                    actions, text="Mark Missed", width=90, fg_color="#DC2626",
                    command=lambda aid=assignment[0]: self.change_patrol_status(aid, "MISSED"),
                ).pack(side="left", padx=3)
                ctk.CTkButton(
                    actions, text="Cancel", width=75, fg_color="#64748B",
                    command=lambda aid=assignment[0]: self.change_patrol_status(aid, "CANCELLED"),
                ).pack(side="left", padx=3)
            ctk.CTkButton(
                actions, text="Delete", width=75, fg_color="#991B1B",
                command=lambda aid=assignment[0]: self.remove_assignment(aid),
            ).pack(side="right", padx=3)

    def change_patrol_status(self, assignment_id, status):
        if not messagebox.askyesno("Update Patrol", f"Mark this patrol as {status}?"):
            return
        try:
            update_patrol_status(assignment_id, status)
            self.load_assignments()
            self.refresh_statistics()
        except Exception as error:
            messagebox.showerror("Update Failed", str(error))

    def remove_assignment(self, assignment_id):
        if not messagebox.askyesno(
            "Delete Patrol", "Permanently delete this patrol and its checkpoint logs?"
        ):
            return
        try:
            delete_patrol_assignment(assignment_id)
            self.load_assignments()
            self.refresh_statistics()
        except Exception as error:
            messagebox.showerror("Delete Failed", str(error))


def show_incident_patrol_management(parent, back_callback=None):
    """Clear the parent and open the administrator management page."""
    for widget in parent.winfo_children():
        widget.destroy()
    page = IncidentPatrolManagement(parent, back_callback=back_callback)
    page.pack(fill="both", expand=True)
    return page


# Compatibility aliases.
show_incident_management = show_incident_patrol_management
show_patrol_management = show_incident_patrol_management

