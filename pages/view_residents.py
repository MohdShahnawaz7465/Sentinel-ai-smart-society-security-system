import customtkinter as ctk
import os
import subprocess
import sys
from tkinter import ttk, messagebox
from PIL import Image

from database.resident_db import (
    get_all_residents,
    delete_resident,
    search_resident,
    resident_count,
    active_resident_count,
    get_resident_by_id
)
from ui.theme import configure_treeview_style


# ========================================================
# PROJECT PATHS
# ========================================================

PROJECT_ROOT = os.path.dirname(
    os.path.abspath(__file__)
)

EDIT_RESIDENT_SCRIPT = os.path.join(
    PROJECT_ROOT,
    "pages",
    "edit_resident.py"
)

TRAIN_MODEL_SCRIPT = os.path.join(
    PROJECT_ROOT,
    "train_model.py"
)


class ViewResidents(ctk.CTkFrame):

    def __init__(self, parent):

        super().__init__(parent)

        self.configure(fg_color="transparent")

        self.edit_process = None

        # =====================================
        # TITLE
        # =====================================

        title = ctk.CTkLabel(
            self,
            text="Resident Management",
            font=("Segoe UI", 28, "bold")
        )

        title.pack(pady=(15, 20))

        # =====================================
        # TOP BAR
        # =====================================

        top_frame = ctk.CTkFrame(
            self,
            corner_radius=12
        )

        top_frame.pack(
            fill="x",
            padx=20,
            pady=(0, 15)
        )

        self.search_entry = ctk.CTkEntry(
            top_frame,
            width=280,
            placeholder_text="Search Resident..."
        )

        self.search_entry.pack(
            side="left",
            padx=15,
            pady=15
        )

        ctk.CTkButton(
            top_frame,
            text="Search",
            width=120,
            command=self.search_data
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            top_frame,
            text="Refresh",
            width=120,
            command=self.load_data
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            top_frame,
            text="Edit",
            width=120,
            fg_color="#0F172A",
            command=self.edit_selected
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            top_frame,
            text="Delete",
            width=120,
            fg_color="#dc2626",
            hover_color="#b91c1c",
            command=self.delete_selected
        ).pack(side="left", padx=5)

        # =====================================
        # STATISTICS
        # =====================================

        stats_frame = ctk.CTkFrame(self)

        stats_frame.pack(
            fill="x",
            padx=20,
            pady=(0, 15)
        )

        self.total_label = ctk.CTkLabel(
            stats_frame,
            text="Total Residents : 0",
            font=("Segoe UI", 15, "bold")
        )

        self.total_label.pack(
            side="left",
            padx=20,
            pady=10
        )

        self.active_label = ctk.CTkLabel(
            stats_frame,
            text="Active : 0",
            font=("Segoe UI", 15, "bold")
        )

        self.active_label.pack(
            side="left",
            padx=20
        )

        self.inactive_label = ctk.CTkLabel(
            stats_frame,
            text="Inactive : 0",
            font=("Segoe UI", 15, "bold")
        )

        self.inactive_label.pack(
            side="left",
            padx=20
        )

        self.pending_label = ctk.CTkLabel(
            stats_frame,
            text="Pending : 0",
            font=("Segoe UI", 15, "bold")
        )

        self.pending_label.pack(
            side="left",
            padx=20
        )

        # =====================================
        # MAIN AREA
        # =====================================

        body = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )

        body.pack(
            fill="both",
            expand=True,
            padx=20
        )

        # =====================================
        # TREEVIEW
        # =====================================

        tree_frame = ctk.CTkFrame(body)

        tree_frame.pack(
            side="left",
            fill="both",
            expand=True
        )

        columns = (
            "ID",
            "Name",
            "Block",
            "Flat",
            "Phone",
            "Email",
            "Vehicle",
            "Status"
        )

        configure_treeview_style(ttk.Style(self))

        self.tree = ttk.Treeview(
            tree_frame,
            columns=columns,
            show="headings",
            height=18
        )

        for col in columns:

            self.tree.heading(col, text=col)

            self.tree.column(
                col,
                width=120,
                anchor="center"
            )

        self.tree.pack(
            fill="both",
            expand=True,
            padx=10,
            pady=10
        )

        scrollbar = ttk.Scrollbar(
            tree_frame,
            orient="vertical",
            command=self.tree.yview
        )

        self.tree.configure(
            yscrollcommand=scrollbar.set
        )

        scrollbar.pack(
            side="right",
            fill="y"
        )

        # =====================================
        # PHOTO PREVIEW
        # =====================================

        preview_frame = ctk.CTkFrame(
            body,
            width=260
        )

        preview_frame.pack(
            side="right",
            fill="y",
            padx=(15, 0)
        )

        preview_frame.pack_propagate(False)

        ctk.CTkLabel(
            preview_frame,
            text="Resident Photo",
            font=("Segoe UI", 18, "bold")
        ).pack(pady=15)

        self.photo_preview = ctk.CTkLabel(
            preview_frame,
            text="\nNo Photo",
            width=220,
            height=220
        )

        self.photo_preview.pack(pady=15)

        self.info_label = ctk.CTkLabel(
            preview_frame,
            text="Select any resident",
            wraplength=220,
            justify="left"
        )

        self.info_label.pack(padx=10)

        # =====================================

        self.tree.bind(
            "<<TreeviewSelect>>",
            self.show_preview
        )

        self.tree.bind(
            "<Double-1>",
            self.open_details
        )

        self.load_data()

    # ====================================================
    # RESOLVE RESIDENT PHOTO
    # ====================================================

    def resolve_photo_path(self, photo_path):
        if not photo_path:
            return None

        if os.path.isabs(photo_path):
            resolved_path = photo_path
        else:
            resolved_path = os.path.join(
                PROJECT_ROOT,
                photo_path
            )

        if os.path.isfile(resolved_path):
            return resolved_path

        return None

    # ====================================================
    # LOAD ALL RESIDENTS
    # ====================================================

    def load_data(self):

        for item in self.tree.get_children():
            self.tree.delete(item)

        residents = get_all_residents()

        for row in residents:

            self.tree.insert(
                "",
                "end",
                values=(
                    row[0],   # ID
                    row[1],   # Name
                    row[5],   # Block
                    row[2],   # Flat
                    row[3],   # Phone
                    row[4],   # Email
                    row[6],   # Vehicle
                    row[11]   # Status
                )
            )

        total = len(residents)
        active = sum(
            1
            for row in residents
            if str(row[11] or "").strip().lower()
            == "active"
        )
        inactive = sum(
            1
            for row in residents
            if str(row[11] or "").strip().lower()
            == "inactive"
        )
        pending = sum(
            1
            for row in residents
            if str(row[11] or "").strip().lower()
            == "pending"
        )

        self.total_label.configure(
            text=f"Total Residents : {total}"
        )

        self.active_label.configure(
            text=f"Active : {active}"
        )

        self.inactive_label.configure(
            text=f"Inactive : {inactive}"
        )

        self.pending_label.configure(
            text=f"Pending : {pending}"
        )

    # ====================================================
    # SEARCH
    # ====================================================

    def search_data(self):

        keyword = self.search_entry.get().strip()

        if keyword == "":
            self.load_data()
            return

        for item in self.tree.get_children():
            self.tree.delete(item)

        residents = search_resident(keyword)

        for row in residents:

            self.tree.insert(
                "",
                "end",
                values=(
                    row[0],
                    row[1],
                    row[5],
                    row[2],
                    row[3],
                    row[4],
                    row[6],
                    row[11]
                )
            )

    # ====================================================
    # PHOTO PREVIEW
    # ====================================================

    def show_preview(self, event=None):

        selected = self.tree.selection()

        if not selected:
            return

        resident_id = self.tree.item(selected[0])["values"][0]

        resident = get_resident_by_id(resident_id)

        if resident is None:
            return

        photo = resident[9]

        info = f"""
👤 {resident[1]}

🏢 Block : {resident[5]}

🚪 Flat : {resident[2]}

📞 {resident[3]}

📧 {resident[4]}

🚗 {resident[6]}

👨 Family : {resident[8]}

🟢 {resident[11]}
"""

        self.info_label.configure(text=info)

        resolved_photo = self.resolve_photo_path(
            photo
        )

        if resolved_photo:

            img = ctk.CTkImage(
                light_image=Image.open(resolved_photo),
                dark_image=Image.open(resolved_photo),
                size=(190,190)
            )

            self.photo_preview.configure(
                image=img,
                text=""
            )

            self.photo_preview.image = img

        else:

            self.photo_preview.configure(
                image=None,
                text="\nNo Photo"
            )

            self.photo_preview.image = None

                # ====================================================
    # OPEN DETAILS WINDOW
    # ====================================================

    def open_details(self, event=None):

        selected = self.tree.selection()

        if not selected:
            return

        resident_id = self.tree.item(selected[0])["values"][0]

        resident = get_resident_by_id(resident_id)

        if resident is None:
            return

        details = ctk.CTkToplevel(self)
        details.title("Resident Details")
        details.geometry("650x650")
        details.resizable(False, False)

        ctk.CTkLabel(
            details,
            text="Resident Details",
            font=("Segoe UI", 26, "bold")
        ).pack(pady=20)

        # ===========================
        # Photo
        # ===========================

        preview = ctk.CTkLabel(
            details,
            text="\nNo Photo",
            width=180,
            height=180
        )

        preview.pack(pady=10)

        resolved_photo = self.resolve_photo_path(
            resident[9]
        )

        if resolved_photo:

            img = ctk.CTkImage(
                light_image=Image.open(resolved_photo),
                dark_image=Image.open(resolved_photo),
                size=(180,180)
            )

            preview.configure(
                image=img,
                text=""
            )

            preview.image = img

        # ===========================
        # Information
        # ===========================

        info_frame = ctk.CTkFrame(details)
        info_frame.pack(fill="x", padx=30, pady=20)

        fields = [

            ("👤 Name", resident[1]),
            ("🏢 Block", resident[5]),
            ("🚪 Flat", resident[2]),
            ("📞 Phone", resident[3]),
            ("📧 Email", resident[4]),
            ("🚗 Vehicle", resident[6]),
            ("📞 Emergency", resident[7]),
            ("👨 Family", resident[8]),
            ("📂 Face Folder", resident[10]),
            ("🟢 Status", resident[11])

        ]

        for title, value in fields:

            row = ctk.CTkFrame(
                info_frame,
                fg_color="transparent"
            )

            row.pack(fill="x", pady=4)

            ctk.CTkLabel(
                row,
                text=title,
                width=170,
                anchor="w",
                font=("Segoe UI", 14, "bold")
            ).pack(side="left")

            ctk.CTkLabel(
                row,
                text=str(value),
                anchor="w",
                font=("Segoe UI", 14)
            ).pack(side="left")

        # ===========================
        # Buttons
        # ===========================

        button_frame = ctk.CTkFrame(
            details,
            fg_color="transparent"
        )

        button_frame.pack(pady=20)

        ctk.CTkButton(
            button_frame,
            text="Edit",
            width=160,
            command=lambda: [
                details.destroy(),
                self.edit_selected()
            ]
        ).pack(
            side="left",
            padx=10
        )

        ctk.CTkButton(
            button_frame,
            text="Close",
            width=160,
            fg_color="#dc2626",
            hover_color="#b91c1c",
            command=details.destroy
        ).pack(
            side="left",
            padx=10
        )

            # ====================================================
    # EDIT SELECTED RESIDENT
    # ====================================================

    def wait_for_edit_process(self):
        """Refresh the table after the external edit window closes."""

        if self.edit_process is None:
            return

        if self.edit_process.poll() is None:
            self.after(
                500,
                self.wait_for_edit_process
            )
            return

        self.edit_process = None

        if self.winfo_exists():
            self.load_data()

    def edit_selected(self):

        selected = self.tree.selection()

        if not selected:

            messagebox.showwarning(
                "Warning",
                "Please select a resident first."
            )

            return

        resident_id = self.tree.item(selected[0])["values"][0]

        if (
            self.edit_process is not None
            and self.edit_process.poll() is None
        ):
            messagebox.showwarning(
                "Edit Already Open",
                "Close the current Edit Resident window first."
            )
            return

        if not os.path.isfile(EDIT_RESIDENT_SCRIPT):
            messagebox.showerror(
                "File Not Found",
                f"Edit Resident file was not found:\n\n{EDIT_RESIDENT_SCRIPT}"
            )
            return

        try:
            self.edit_process = subprocess.Popen(
                [
                    sys.executable,
                    EDIT_RESIDENT_SCRIPT,
                    str(resident_id)
                ],
                cwd=PROJECT_ROOT
            )

            self.after(
                500,
                self.wait_for_edit_process
            )

        except Exception as e:

            messagebox.showerror(
                "Error",
                str(e)
            )

    # ====================================================
    # DELETE RESIDENT
    # ====================================================

    def retrain_after_delete(self):
        """Remove deleted identities from trainer.yml and labels.json."""

        if not os.path.isfile(TRAIN_MODEL_SCRIPT):
            return False, "train_model.py was not found."

        try:
            result = subprocess.run(
                [
                    sys.executable,
                    TRAIN_MODEL_SCRIPT
                ],
                cwd=PROJECT_ROOT
            )

            if result.returncode == 0:
                return True, None

            return (
                False,
                "train_model.py returned an error."
            )

        except Exception as error:
            return False, str(error)

    def delete_selected(self):

        selected = self.tree.selection()

        if not selected:

            messagebox.showwarning(
                "Warning",
                "Please select a resident."
            )

            return

        resident_id = self.tree.item(selected[0])["values"][0]

        resident_name = self.tree.item(selected[0])["values"][1]

        confirm = messagebox.askyesno(

            "Delete Resident",

            f"Delete resident\n\n{resident_name} ?"

        )

        if not confirm:
            return

        try:

            deleted = delete_resident(resident_id)

            if not deleted:
                messagebox.showerror(
                    "Not Deleted",
                    "The resident record was not found."
                )
                self.load_data()
                return

            training_success, training_error = (
                self.retrain_after_delete()
            )

            if not training_success:
                messagebox.showwarning(
                    "Resident Deleted - Training Required",
                    (
                        "The resident database record was deleted, but "
                        "the face model could not be retrained.\n\n"
                        f"{training_error}\n\n"
                        "Run Train Model before starting recognition."
                    )
                )
                self.load_data()
                return

            messagebox.showinfo(
                "Success",
                (
                    "Resident deleted successfully.\n\n"
                    "Resident account: Removed\n"
                    "Family records: Removed\n"
                    "Face registry: Cleaned\n"
                    "LBPH model: Retrained\n"
                    "Historical security logs: Preserved"
                )
            )

            self.load_data()

        except Exception as e:

            messagebox.showerror(
                "Error",
                str(e)
            )


# ========================================================
# RUN WINDOW
# ========================================================

if __name__ == "__main__":

    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme("blue")

    app = ctk.CTk()

    app.geometry("1400x800")

    page = ViewResidents(app)

    page.pack(
        fill="both",
        expand=True
    )

    app.mainloop()
