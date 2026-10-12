import customtkinter as ctk
from tkinter import ttk, messagebox, simpledialog
from datetime import datetime
from PIL import Image
import os

from database.visit_log_db import (
    get_all_visit_logs,
    get_detailed_visit_logs,
    get_visit_log_by_id,
    get_active_visits,
    search_visit_logs,
    mark_exit,
    visit_count,
    active_visit_count,
    todays_visit_count,
    todays_visitor_exit_count
)

from database.visitor_db import (
    get_all_visitors,
    get_visitor_by_id,
    allow_visitor_entry
)


BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# ==========================================================
# VISITOR LOG WINDOW
# ==========================================================

class ViewVisitLogs(ctk.CTk):

    def __init__(self):

        super().__init__()

        self.title("Visitor Entry / Exit")

        self.geometry("1250x700")

        self.minsize(1050, 650)

        self.resizable(True, True)

        try:
            self.state("zoomed")
        except Exception:
            pass

        self.refresh_job = None

        # ==================================================
        # HEADER
        # ==================================================

        ctk.CTkLabel(
            self,
            text="🚪 Visitor Entry / Exit",
            font=("Segoe UI", 28, "bold")
        ).pack(pady=15)

        ctk.CTkLabel(
            self,
            text="Sentinel AI Smart Society Management System",
            font=("Segoe UI", 14)
        ).pack()

        # ==================================================
        # STATISTICS BAR
        # ==================================================

        stats = ctk.CTkFrame(self)

        stats.pack(
            fill="x",
            padx=20,
            pady=15
        )

        self.total_label = ctk.CTkLabel(
            stats,
            text="Total Visits : 0",
            font=("Segoe UI", 15, "bold")
        )

        self.total_label.pack(
            side="left",
            padx=20,
            pady=10
        )

        self.inside_label = ctk.CTkLabel(
            stats,
            text="Currently Inside : 0",
            font=("Segoe UI", 15, "bold")
        )

        self.inside_label.pack(
            side="right",
            padx=20,
            pady=10
        )

        self.today_exit_label = ctk.CTkLabel(
            stats,
            text="Today's Exits : 0",
            font=("Segoe UI", 15, "bold")
        )

        self.today_exit_label.pack(
            side="right",
            padx=20,
            pady=10
        )

        self.today_entry_label = ctk.CTkLabel(
            stats,
            text="Today's Entries : 0",
            font=("Segoe UI", 15, "bold")
        )

        self.today_entry_label.pack(
            side="right",
            padx=20,
            pady=10
        )

        # ==================================================
        # SEARCH / FILTER BAR
        # ==================================================

        filter_frame = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )

        filter_frame.pack(
            fill="x",
            padx=20,
            pady=(0, 10)
        )

        self.search_entry = ctk.CTkEntry(
            filter_frame,
            width=300,
            height=40,
            placeholder_text="Search visitor name or flat..."
        )

        self.search_entry.pack(
            side="left",
            padx=5
        )

        ctk.CTkButton(
            filter_frame,
            text="🔍 Search",
            width=120,
            height=40,
            command=self.search_logs
        ).pack(
            side="left",
            padx=5
        )

        ctk.CTkButton(
            filter_frame,
            text="👥 Inside",
            width=120,
            height=40,
            command=self.show_inside
        ).pack(
            side="left",
            padx=5
        )

        ctk.CTkButton(
            filter_frame,
            text="📋 All Visits",
            width=120,
            height=40,
            command=self.load_data
        ).pack(
            side="left",
            padx=5
        )

        # ==================================================
        # BOTTOM BUTTONS
        # ==================================================

        bottom = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )

        # IMPORTANT:
        # Pack bottom FIRST so the table cannot consume this space.
        bottom.pack(
            side="bottom",
            fill="x",
            padx=20,
            pady=(5, 15)
        )

        ctk.CTkButton(
            bottom,
            text="🚪 Record Entry",
            width=180,
            height=45,
            font=("Segoe UI", 14, "bold"),
            command=self.record_entry
        ).pack(
            side="left",
            padx=10
        )

        ctk.CTkButton(
            bottom,
            text="🚶 Mark Exit",
            width=180,
            height=45,
            font=("Segoe UI", 14, "bold"),
            fg_color="#d97706",
            hover_color="#b45309",
            command=self.record_exit
        ).pack(
            side="left",
            padx=10
        )

        ctk.CTkButton(
            bottom,
            text="🔄 Refresh",
            width=180,
            height=45,
            command=self.load_data
        ).pack(
            side="left",
            padx=10
        )

        # ==================================================
        # VISIT LOG TABLE
        # ==================================================

        columns = (
            "ID",
            "Visitor ID",
            "Visitor",
            "Phone",
            "Type",
            "Flat",
            "Entry Time",
            "Entry Gate",
            "Exit Time",
            "Exit Gate",
            "Status"
        )

        # ==================================================
        # TABLE CONTAINER
        # ==================================================

        table_frame = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )

        table_frame.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=10
        )

        # ==================================================
        # VISIT LOG TABLE
        # ==================================================

        self.tree = ttk.Treeview(
            table_frame,
            columns=columns,
            show="headings",
            height=16
        )

        for col in columns:

            self.tree.heading(
                col,
                text=col
            )

        self.tree.column(
            "ID",
            width=70,
            anchor="center"
        )

        self.tree.column(
            "Visitor",
            width=160,
            anchor="center"
        )

        self.tree.column(
            "Visitor ID",
            width=80,
            anchor="center"
        )

        self.tree.column(
            "Phone",
            width=115,
            anchor="center"
        )

        self.tree.column(
            "Type",
            width=100,
            anchor="center"
        )

        self.tree.column(
            "Flat",
            width=120,
            anchor="center"
        )

        self.tree.column(
            "Entry Time",
            width=165,
            anchor="center"
        )

        self.tree.column(
            "Entry Gate",
            width=110,
            anchor="center"
        )

        self.tree.column(
            "Exit Time",
            width=165,
            anchor="center"
        )

        self.tree.column(
            "Exit Gate",
            width=110,
            anchor="center"
        )

        self.tree.column(
            "Status",
            width=130,
            anchor="center"
        )

        # ==================================================
        # VERTICAL SCROLLBAR
        # ==================================================

        scrollbar = ttk.Scrollbar(
            table_frame,
            orient="vertical",
            command=self.tree.yview
        )

        horizontal_scrollbar = ttk.Scrollbar(
            table_frame,
            orient="horizontal",
            command=self.tree.xview
        )

        self.tree.configure(
            yscrollcommand=scrollbar.set,
            xscrollcommand=horizontal_scrollbar.set
        )

        horizontal_scrollbar.pack(
            side="bottom",
            fill="x"
        )

        self.tree.pack(
            side="left",
            fill="both",
            expand=True
        )

        scrollbar.pack(
            side="right",
            fill="y"
        )

        # ==================================================
        # DOUBLE CLICK VISITOR
        # ==================================================

        self.tree.bind(
            "<Double-1>",
            self.show_visitor_details
        )

        # ==================================================
        # TABLE STYLE
        # ==================================================

        style = ttk.Style()

        style.theme_use("default")

        style.configure(
            "Treeview",
            background="#1f1f1f",
            foreground="white",
            fieldbackground="#1f1f1f",
            rowheight=35,
            font=("Segoe UI", 11)
        )

        style.configure(
            "Treeview.Heading",
            background="#2563eb",
            foreground="white",
            font=("Segoe UI", 11, "bold"),
            padding=8
        )

        style.map(
            "Treeview",
            background=[
                ("selected", "#1d4ed8")
            ],
            foreground=[
                ("selected", "white")
            ]
        )

        # ==================================================
        # STATUS ROW COLORS
        # ==================================================

        self.tree.tag_configure(
            "inside",
            foreground="#22c55e"
        )

        self.tree.tag_configure(
            "exited",
            foreground="#9ca3af"
        )

        self.tree.tag_configure(
            "approved",
            foreground="#f59e0b"
        )

        # ==================================================
        # LOAD INITIAL DATA
        # ==================================================

        self.load_data()

        # ==================================================
        # START AUTO REFRESH
        # ==================================================

        self.schedule_auto_refresh()

        self.protocol(
            "WM_DELETE_WINDOW",
            self.close_window
        )

    # ==========================================================
    # DISPLAY VISIT LOG
    # ==========================================================

    def display_logs(self, rows):

        # Clear table

        for row in self.tree.get_children():

            self.tree.delete(row)

        # Insert records

        for log in rows:

            # Detailed visit-log order returned by visit_log_db.py:
            # 0 log ID, 1 visitor ID, 2 name, 3 phone, 4 type,
            # 5 flat, 6 entry time, 7 exit time, 8 status,
            # 9 entry gate, 10 exit gate, 11 image, 12 vehicle.
            visitor_id = log[1]
            visitor_name = log[2] or "Unknown Visitor"
            visitor_phone = log[3] or ""
            visitor_type = log[4] or ""
            flat_number = log[5] or ""
            entry_time = log[6] or ""
            exit_time = log[7] or ""
            status = log[8] or ""
            entry_gate = log[9] or "Main Gate"
            exit_gate = log[10] or ""

            # Determine row color
            status_lower = str(status).lower()

            if status_lower in ("inside", "in"):

                tag = "inside"

            elif status_lower in ("exited", "out"):

                tag = "exited"

            elif status_lower == "approved":

                tag = "approved"

            else:

                tag = ""

            self.tree.insert(
                "",
                "end",
                values=(
                    log[0],
                    visitor_id,
                    visitor_name,
                    visitor_phone,
                    visitor_type,
                    flat_number,
                    entry_time,
                    entry_gate,
                    exit_time,
                    exit_gate,
                    status
                ),
                tags=(tag,)
            )

    # ==========================================================
    # LOAD ALL VISIT LOGS
    # ==========================================================

    def load_data(self):

        rows = get_detailed_visit_logs()

        self.display_logs(rows)

        self.update_statistics()

    # ==========================================================
    # SEARCH VISIT LOGS
    # ==========================================================

    def search_logs(self):

        keyword = self.search_entry.get().strip().lower()

        if not keyword:

            self.load_data()

            return

        rows = get_detailed_visit_logs()

        results = []

        for log in rows:

            searchable_values = (
                log[0],
                log[1],
                log[2],
                log[3],
                log[4],
                log[5],
                log[6],
                log[7],
                log[8],
                log[9],
                log[10],
                log[12]
            )

            searchable_text = " ".join(
                str(value or "")
                for value in searchable_values
            ).lower()

            if keyword in searchable_text:
                results.append(log)

        self.display_logs(results)

    # ==========================================================
    # SHOW CURRENTLY INSIDE
    # ==========================================================

    def show_inside(self):

        rows = [
            log
            for log in get_detailed_visit_logs()
            if str(log[8] or "").lower()
                in ("in", "inside")
            and not log[7]
        ]

        self.display_logs(rows)

        self.inside_label.configure(
            text=f"Currently Inside : {len(rows)}"
        )

    # ==========================================================
    # SHOW VISITOR DETAILS
    # ==========================================================

    def show_visitor_details(self, event=None):

        selected = self.tree.selection()

        if not selected:

            return

        # Get selected row
        values = self.tree.item(
            selected[0]
        )["values"]

        if not values:

            return

        # Visit log ID
        log_id = values[0]

        selected_log = get_visit_log_by_id(
            log_id
        )

        if selected_log is None:

            messagebox.showerror(
                "Error",
                "Visit record not found."
            )

            return

        visitor_id = selected_log[1]

        # Get visitor
        visitor = get_visitor_by_id(
            visitor_id
        )

        if visitor is None:

            messagebox.showwarning(
                "Visitor Not Found",
                "The visitor associated with this visit "
                "could not be found."
            )

            return

        # ==================================================
        # Visitor fields according to your visitors table
        # ==================================================

        name = visitor[1]
        phone = visitor[2]
        company = visitor[3]
        visitor_type = visitor[4]
        image_path = visitor[5]
        purpose = visitor[6]
        visiting_flat = visitor[7]
        vehicle_number = visitor[8]
        id_proof = visitor[9]
        face_folder = visitor[10]
        status = visitor[11]

        # Visit information
        entry_time = selected_log[3] or ""
        exit_time = selected_log[4] or ""
        visit_status = selected_log[5] or ""
        entry_gate = values[7] or "Main Gate"
        exit_gate = values[9] or ""

        # ==================================================
        # POPUP
        # ==================================================

        popup = ctk.CTkToplevel(self)

        popup.title("Visitor Details")

        popup.geometry("600x700")

        popup.resizable(False, False)

        popup.transient(self)

        popup.grab_set()

        # ==================================================
        # HEADER
        # ==================================================

        ctk.CTkLabel(
            popup,
            text="👤 Visitor Details",
            font=("Segoe UI", 26, "bold")
        ).pack(pady=(25, 5))

        ctk.CTkLabel(
            popup,
            text="Sentinel AI Smart Society Management System",
            font=("Segoe UI", 13)
        ).pack(pady=(0, 20))

        # ==================================================
        # VISITOR PHOTO
        # ==================================================

        photo_frame = ctk.CTkFrame(
            popup,
            width=180,
            height=180,
            corner_radius=15
        )

        photo_frame.pack(
            pady=10
        )

        photo_preview = ctk.CTkLabel(
            photo_frame,
            text="📷\nNo Photo",
            width=160,
            height=160,
            font=("Segoe UI", 16)
        )

        photo_preview.pack(
            padx=10,
            pady=10
        )

        # --------------------------------------------------
        # Load visitor image
        # --------------------------------------------------

        if image_path:

            try:

                resolved_image_path = image_path

                if not os.path.isabs(
                    resolved_image_path
                ):
                    resolved_image_path = os.path.join(
                        BASE_DIR,
                        resolved_image_path
                    )

                if os.path.exists(resolved_image_path):

                    image = Image.open(
                        resolved_image_path
                    )

                    photo = ctk.CTkImage(
                        light_image=image,
                        dark_image=image,
                        size=(160, 160)
                    )

                    photo_preview.configure(
                        image=photo,
                        text=""
                    )

                    photo_preview.image = photo

            except Exception:

                photo_preview.configure(
                    image=None,
                    text="📷\nUnable to load photo"
                )

        # ==================================================
        # DETAILS FRAME
        # ==================================================

        details = ctk.CTkScrollableFrame(
            popup,
            width=520,
            height=500
        )

        details.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=10
        )

        # ==================================================
        # HELPER
        # ==================================================

        def add_detail(label, value):

            row = ctk.CTkFrame(
                details,
                fg_color="transparent"
            )

            row.pack(
                fill="x",
                pady=5
            )

            ctk.CTkLabel(
                row,
                text=label,
                width=170,
                anchor="w",
                font=("Segoe UI", 13, "bold")
            ).pack(
                side="left"
            )

            ctk.CTkLabel(
                row,
                text=str(value) if value else "Not provided",
                anchor="w",
                justify="left",
                wraplength=300
            ).pack(
                side="left",
                fill="x",
                expand=True
            )

        # ==================================================
        # VISITOR INFORMATION
        # ==================================================

        ctk.CTkLabel(
            details,
            text="👤 Visitor Information",
            font=("Segoe UI", 18, "bold")
        ).pack(
            anchor="w",
            pady=(5, 10)
        )

        add_detail(
            "Visitor ID",
            visitor_id
        )

        add_detail(
            "Name",
            name
        )

        add_detail(
            "Phone",
            phone
        )

        add_detail(
            "Company",
            company
        )

        add_detail(
            "Visitor Type",
            visitor_type
        )

        # ==================================================
        # VISIT INFORMATION
        # ==================================================

        ctk.CTkLabel(
            details,
            text="🚪 Visit Information",
            font=("Segoe UI", 18, "bold")
        ).pack(
            anchor="w",
            pady=(25, 10)
        )

        add_detail(
            "Purpose",
            purpose
        )

        add_detail(
            "Visiting Flat",
            visiting_flat
        )

        add_detail(
            "Vehicle Number",
            vehicle_number
        )

        add_detail(
            "Entry Time",
            entry_time
        )

        add_detail(
            "Entry Gate",
            entry_gate
        )

        add_detail(
            "Exit Time",
            exit_time
        )

        add_detail(
            "Exit Gate",
            exit_gate
        )

        add_detail(
            "Visit Status",
            visit_status
        )

        # ==================================================
        # REGISTRATION INFORMATION
        # ==================================================

        ctk.CTkLabel(
            details,
            text="📋 Registration Information",
            font=("Segoe UI", 18, "bold")
        ).pack(
            anchor="w",
            pady=(25, 10)
        )

        add_detail(
            "ID Proof",
            id_proof
        )

        add_detail(
            "Face Folder",
            face_folder
        )

        add_detail(
            "Registration Status",
            status
        )

        add_detail(
            "Image Path",
            image_path
        )

        # ==================================================
        # CLOSE
        # ==================================================

        ctk.CTkButton(
            popup,
            text="❌ Close",
            width=180,
            height=42,
            fg_color="#dc2626",
            hover_color="#b91c1c",
            command=popup.destroy
        ).pack(
            pady=15
        )

    # ==========================================================
    # RECORD VISITOR ENTRY
    # ==========================================================

    def record_entry(self):

        # Manual entry is available only for registered, approved,
        # permanent visitors. One-time Guests must use Scan QR so their
        # pass is validated and consumed correctly.
        visitors = [
            visitor
            for visitor in get_all_visitors()
            if str(visitor[11] or "").lower() == "registered"
            and str(visitor[12] or "PENDING").upper() == "APPROVED"
            and str(visitor[4] or "").lower() != "guest"
        ]

        if not visitors:

            messagebox.showwarning(
                "No Visitors",
                "No approved permanent visitors are available.\n\n"
                "One-time Guests must enter through Scan QR."
            )

            return

        # ------------------------------------------------------
        # Popup
        # ------------------------------------------------------

        popup = ctk.CTkToplevel(self)

        popup.title("Record Visitor Entry")

        popup.geometry("520x620")

        popup.resizable(False, False)

        popup.transient(self)

        popup.grab_set()

        # ------------------------------------------------------
        # Header
        # ------------------------------------------------------

        ctk.CTkLabel(
            popup,
            text="🚪 Record Visitor Entry",
            font=("Segoe UI", 24, "bold")
        ).pack(pady=(25, 10))

        ctk.CTkLabel(
            popup,
            text="Record a visitor entering the society",
            font=("Segoe UI", 13)
        ).pack(pady=(0, 20))

        # ------------------------------------------------------
        # Visitor Selection
        # ------------------------------------------------------

        ctk.CTkLabel(
            popup,
            text="Select Visitor",
            font=("Segoe UI", 14, "bold")
        ).pack(anchor="w", padx=40)

        visitor_names = []

        visitor_map = {}

        for visitor in visitors:

            visitor_id = visitor[0]
            visitor_name = visitor[1]

            # Display name with ID
            display_name = f"{visitor_name}  (ID: {visitor_id})"

            visitor_names.append(display_name)

            visitor_map[display_name] = visitor_id

        visitor_combo = ctk.CTkComboBox(
            popup,
            width=400,
            height=42,
            values=visitor_names
        )

        visitor_combo.pack(
            padx=40,
            pady=(5, 20)
        )

        visitor_combo.set(
            visitor_names[0]
        )

        # ------------------------------------------------------
        # Flat Number
        # ------------------------------------------------------

        ctk.CTkLabel(
            popup,
            text="Flat Number",
            font=("Segoe UI", 14, "bold")
        ).pack(anchor="w", padx=40)

        flat_entry = ctk.CTkEntry(
            popup,
            width=400,
            height=42,
            placeholder_text="Example: 101"
        )

        flat_entry.pack(
            padx=40,
            pady=(5, 20)
        )

        def update_selected_flat(_selected_name=None):

            selected_name = visitor_combo.get().strip()
            selected_id = visitor_map.get(selected_name)
            selected_visitor = get_visitor_by_id(selected_id)

            flat_entry.configure(state="normal")
            flat_entry.delete(0, "end")

            if selected_visitor:
                flat_entry.insert(
                    0,
                    selected_visitor[7] or ""
                )

            flat_entry.configure(state="disabled")

        visitor_combo.configure(
            command=update_selected_flat
        )

        update_selected_flat()

        # ------------------------------------------------------
        # Entry Gate
        # ------------------------------------------------------

        ctk.CTkLabel(
            popup,
            text="Entry Gate",
            font=("Segoe UI", 14, "bold")
        ).pack(anchor="w", padx=40)

        gate_combo = ctk.CTkComboBox(
            popup,
            width=400,
            height=42,
            values=[
                "Main Gate",
                "Gate 2",
                "Service Gate"
            ]
        )

        gate_combo.set("Main Gate")
        gate_combo.pack(
            padx=40,
            pady=(5, 20)
        )

        # ------------------------------------------------------
        # Entry Time
        # ------------------------------------------------------

        current_time = datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        ctk.CTkLabel(
            popup,
            text="Entry Time",
            font=("Segoe UI", 14, "bold")
        ).pack(anchor="w", padx=40)

        time_label = ctk.CTkLabel(
            popup,
            text=current_time,
            font=("Segoe UI", 14)
        )

        time_label.pack(
            anchor="w",
            padx=40,
            pady=(5, 20)
        )

        # ------------------------------------------------------
        # SAVE ENTRY
        # ------------------------------------------------------

        def save_entry():

            selected_visitor = visitor_combo.get().strip()

            flat_number = flat_entry.get().strip()

            if not selected_visitor:

                messagebox.showerror(
                    "Validation",
                    "Please select a visitor.",
                    parent=popup
                )

                return

            if not flat_number:

                messagebox.showerror(
                    "Validation",
                    "Please enter the flat number.",
                    parent=popup
                )

                return

            visitor_id = visitor_map.get(
                selected_visitor
            )

            if visitor_id is None:

                messagebox.showerror(
                    "Error",
                    "Invalid visitor selected.",
                    parent=popup
                )

                return

            try:

                current_visitor = get_visitor_by_id(
                    visitor_id
                )

                status_code, detail = allow_visitor_entry(
                    current_visitor,
                    gate=gate_combo.get().strip()
                )

                if status_code != "ALLOWED":
                    failure_messages = {
                        "ALREADY_INSIDE": (
                            "This visitor is already inside."
                        ),
                        "PENDING_APPROVAL": (
                            "Resident approval is still pending."
                        ),
                        "REJECTED": (
                            "The resident rejected this visit."
                        ),
                        "REGISTRATION_INCOMPLETE": (
                            "Visitor registration is incomplete."
                        ),
                        "BLACKLISTED": (
                            f"Visitor is blacklisted: {detail or '-'}"
                        ),
                        "INVALID": (
                            "Visitor record was not found."
                        )
                    }

                    messagebox.showwarning(
                        "Entry Not Allowed",
                        failure_messages.get(
                            status_code,
                            f"Entry failed: {status_code} {detail or ''}"
                        ),
                        parent=popup
                    )
                    return

                messagebox.showinfo(
                    "Success",
                    "Visitor entry recorded successfully.",
                    parent=popup
                )

                popup.destroy()

                self.load_data()

            except Exception as e:

                messagebox.showerror(
                    "Database Error",
                    str(e),
                    parent=popup
                )

        # ------------------------------------------------------
        # Buttons
        # ------------------------------------------------------

        button_frame = ctk.CTkFrame(
            popup,
            fg_color="transparent"
        )

        button_frame.pack(
            pady=10
        )

        ctk.CTkButton(
            button_frame,
            text="🚪 Record Entry",
            width=170,
            height=45,
            font=("Segoe UI", 14, "bold"),
            command=save_entry
        ).pack(
            side="left",
            padx=10
        )

        ctk.CTkButton(
            button_frame,
            text="❌ Cancel",
            width=150,
            height=45,
            fg_color="#dc2626",
            hover_color="#b91c1c",
            command=popup.destroy
        ).pack(
            side="left",
            padx=10
        )

    # ==========================================================
    # MARK VISITOR EXIT
    # ==========================================================

    def record_exit(self):

        # Get selected row
        selected = self.tree.selection()

        if not selected:

            messagebox.showwarning(
                "No Selection",
                "Please select a visitor log first."
            )

            return

        # Get row values
        values = self.tree.item(
            selected[0]
        )["values"]

        log_id = values[0]
        visitor_name = values[2]
        status = values[10]

        # ------------------------------------------------------
        # Check status
        # ------------------------------------------------------

        if str(status).lower() not in ("inside", "in"):

            messagebox.showwarning(
                "Invalid Exit",
                f"{visitor_name} is not currently marked as Inside."
            )

            return

        # ------------------------------------------------------
        # Confirmation
        # ------------------------------------------------------

        confirm = messagebox.askyesno(
            "Mark Visitor Exit",
            f"Mark {visitor_name} as exited?"
        )

        if not confirm:
            return

        exit_gate = simpledialog.askstring(
            "Exit Gate",
            "Enter the exit gate name:",
            initialvalue="Main Gate",
            parent=self
        )

        if exit_gate is None:
            return

        exit_gate = exit_gate.strip()

        if not exit_gate:
            messagebox.showwarning(
                "Exit Gate Required",
                "Please enter the gate used for this exit."
            )
            return

        try:

            # Current exit time
            exit_time = datetime.now().strftime(
                "%Y-%m-%d %H:%M:%S"
            )

            # Update database
            exit_updated = mark_exit(
                log_id=log_id,
                exit_time=exit_time,
                exit_gate=exit_gate
            )

            if not exit_updated:

                messagebox.showwarning(
                    "Exit Not Recorded",
                    f"{visitor_name} does not have an active entry."
                )

                self.load_data()

                return

            messagebox.showinfo(
                "Success",
                f"{visitor_name} exit recorded successfully."
            )

            # Refresh table
            self.load_data()

        except Exception as e:

            messagebox.showerror(
                "Database Error",
                str(e)
            )

    # ==========================================================
    # UPDATE STATISTICS
    # ==========================================================

    def update_statistics(self):

        self.total_label.configure(
            text=f"Total Visits : {visit_count()}"
        )

        self.inside_label.configure(
            text=f"Currently Inside : {active_visit_count()}"
        )

        self.today_entry_label.configure(
            text=f"Today's Entries : {todays_visit_count()}"
        )

        self.today_exit_label.configure(
            text=f"Today's Exits : {todays_visitor_exit_count()}"
        )

    # ==========================================================
    # AUTO-REFRESH SCHEDULER
    # ==========================================================

    def schedule_auto_refresh(self):

        if not self.winfo_exists():
            return

        self.refresh_job = self.after(
            5000,
            self.auto_refresh
        )

    # ==========================================================
    # AUTO REFRESH
    # ==========================================================

    def auto_refresh(self):

        try:
            self.load_data()

        except Exception as e:

            print("Auto refresh error:", e)

        self.refresh_job = None
        self.schedule_auto_refresh()

    # ==========================================================
    # CLOSE WINDOW
    # ==========================================================

    def close_window(self):

        if self.refresh_job is not None:
            try:
                self.after_cancel(
                    self.refresh_job
                )
            except Exception:
                pass

            self.refresh_job = None

        self.destroy()


# ==========================================================
# MAIN
# ==========================================================

if __name__ == "__main__":

    app = ViewVisitLogs()

    app.mainloop()
