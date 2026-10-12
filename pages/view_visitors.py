import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES, initialize_theme, configure_root, page_header
from tkinter import ttk, messagebox
from PIL import Image

import os
import subprocess
import sys

from database.visitor_db import (
    get_all_visitors,
    get_visitor_by_id,
    search_visitor,
    total_visitors,
    registered_visitor_count,
    pending_visitor_count,
    update_visitor_status,
    delete_visitor as db_delete_visitor,
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ==========================================================
# THEME
# ==========================================================

initialize_theme()


# ==========================================================
# VIEW VISITORS
# ==========================================================


class ViewVisitors(ctk.CTk):

    def __init__(self):

        super().__init__()
        configure_root(self)

        self.title("Visitor Management")

        self.geometry("1250x750")

        self.minsize(1000, 650)

        self.resizable(True, True)

        try:
            self.state("zoomed")
        except Exception:
            pass

        self.edit_process = None
        self.selected_photo = None

        # ==================================================
        # HEADER
        # ==================================================

        ctk.CTkLabel(
            self,
            text="👤 Visitor Management",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=15)

        # ==================================================
        # TOP BAR
        # ==================================================

        top = ctk.CTkFrame(
            self, fg_color=COLORS["surface"], corner_radius=SIZES["corner"]
        )

        top.pack(fill="x", padx=20)

        # Search
        self.search_entry = ctk.CTkEntry(
            top,
            width=300,
            placeholder_text="Search Visitor...",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            height=SIZES["button_height"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.search_entry.pack(side="left", padx=10, pady=10)

        ctk.CTkButton(
            top,
            text="🔍 Search",
            command=self.search_data,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="left", padx=5)

        self.filter_combo = ctk.CTkComboBox(
            top,
            width=150,
            values=[
                "All",
                "Pending",
                "Registered",
                "Inactive",
                "Blocked",
                "Approved",
                "Rejected",
            ],
            command=lambda _value: self.apply_filter(),
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
        )

        self.filter_combo.set("All")
        self.filter_combo.pack(side="left", padx=10)

        ctk.CTkButton(
            top,
            text="🔄 Refresh",
            command=self.refresh_data,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="left", padx=5)

        # ==================================================
        # STATISTICS
        # ==================================================

        statistics = ctk.CTkFrame(self, fg_color=COLORS["surface"])
        statistics.pack(fill="x", padx=20, pady=(10, 0))

        self.registered_label = ctk.CTkLabel(
            statistics,
            text="Registered : 0",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        )

        self.registered_label.pack(side="right", padx=20)

        self.pending_label = ctk.CTkLabel(
            statistics,
            text="Pending : 0",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        )

        self.pending_label.pack(side="right", padx=20)

        self.total_label = ctk.CTkLabel(
            statistics,
            text="Total : 0",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        )

        self.total_label.pack(side="right", padx=20)

        # ==================================================
        # TABLE
        # ==================================================

        columns = (
            "ID",
            "Name",
            "Phone",
            "Company",
            "Purpose",
            "Type",
            "Flat",
            "Vehicle",
            "Registration",
            "Approval",
            "Face",
        )

        table_frame = ctk.CTkFrame(
            self, fg_color=COLORS["surface"], corner_radius=SIZES["corner"]
        )
        table_frame.pack(fill="both", expand=True, padx=20, pady=12)
        table_frame.grid_rowconfigure(0, weight=1)
        table_frame.grid_columnconfigure(0, weight=1)

        style = ttk.Style(self)
        style.theme_use("default")

        style.configure(
            "Sentinel.Visitors.Treeview",
            background=COLORS["surface"],
            foreground=COLORS["text"],
            fieldbackground=COLORS["surface"],
            rowheight=36,
            font=FONTS["body"],
        )

        style.configure(
            "Sentinel.Visitors.Treeview.Heading",
            background=COLORS["primary"],
            foreground=COLORS["text"],
            font=FONTS["body_bold"],
            padding=8,
        )

        style.map(
            "Sentinel.Visitors.Treeview",
            background=[("selected", COLORS["primary_hover"])],
            foreground=[("selected", COLORS["text"])],
        )

        self.tree = ttk.Treeview(
            table_frame,
            style="Sentinel.Visitors.Treeview",
            columns=columns,
            show="headings",
            height=20,
        )

        # Column configuration
        column_widths = {
            "ID": 60,
            "Name": 150,
            "Phone": 120,
            "Company": 130,
            "Purpose": 150,
            "Type": 110,
            "Flat": 100,
            "Vehicle": 120,
            "Registration": 115,
            "Approval": 110,
            "Face": 105,
        }

        for col in columns:

            self.tree.heading(col, text=col)

            self.tree.column(col, width=column_widths[col], anchor="center")

        self.tree.grid(row=0, column=0, sticky="nsew")

        vertical_scroll = ttk.Scrollbar(
            table_frame, orient="vertical", command=self.tree.yview
        )

        horizontal_scroll = ttk.Scrollbar(
            table_frame, orient="horizontal", command=self.tree.xview
        )

        vertical_scroll.grid(row=0, column=1, sticky="ns")
        horizontal_scroll.grid(row=1, column=0, sticky="ew")

        self.tree.configure(
            yscrollcommand=vertical_scroll.set,
            xscrollcommand=horizontal_scroll.set,
        )

        # Double click = Edit
        self.tree.bind("<Double-1>", lambda event: self.edit_visitor())

        self.tree.bind("<<TreeviewSelect>>", self.show_selected_details)

        self.tree.tag_configure("pending", foreground=COLORS["warning"])

        self.tree.tag_configure("blocked", foreground=COLORS["danger"])

        self.tree.tag_configure("inactive", foreground=COLORS["text_muted"])

        self.tree.tag_configure("registered", foreground=COLORS["success"])

        # ==================================================
        # SELECTED VISITOR PREVIEW
        # ==================================================

        self.details_frame = ctk.CTkFrame(
            self, fg_color=COLORS["surface"], corner_radius=SIZES["corner"]
        )

        self.details_frame.pack(fill="x", padx=20, pady=(0, 10))

        self.photo_preview = ctk.CTkLabel(
            self.details_frame,
            text="📷 No visitor selected",
            width=90,
            height=90,
            font=FONTS["body"],
            text_color=COLORS["text"],
        )

        self.photo_preview.pack(side="left", padx=15, pady=10)

        self.details_label = ctk.CTkLabel(
            self.details_frame,
            text="Select a visitor to view details.",
            justify="left",
            anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text"],
        )

        self.details_label.pack(
            side="left", fill="x", expand=True, padx=10
        )

        # ==================================================
        # BOTTOM BUTTONS
        # ==================================================

        bottom = ctk.CTkFrame(
            self, fg_color=COLORS["surface"], corner_radius=SIZES["corner"]
        )

        bottom.pack(fill="x", padx=20, pady=(0, 15))

        ctk.CTkButton(
            bottom,
            text="✏ Edit Visitor",
            width=170,
            command=self.edit_visitor,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="left", padx=10)

        ctk.CTkButton(
            bottom,
            text="⏸ Deactivate",
            width=150,
            fg_color=COLORS["warning"],
            hover_color=COLORS["warning_hover"],
            command=self.deactivate_selected_visitor,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="left", padx=10)

        ctk.CTkButton(
            bottom,
            text="▶ Reactivate",
            width=150,
            fg_color=COLORS["success"],
            hover_color=COLORS["staff_hover"],
            command=self.reactivate_selected_visitor,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="left", padx=10)

        ctk.CTkButton(
            bottom,
            text="🗑 Delete Visitor",
            width=170,
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            command=self.delete_selected_visitor,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="left", padx=10)

        ctk.CTkButton(
            bottom,
            text="🔄 Refresh",
            width=170,
            command=self.refresh_data,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="left", padx=10)

        # ==================================================
        # LOAD DATA
        # ==================================================

        # Pack the expanding table last so details and actions remain visible.
        table_frame.pack_forget()
        table_frame.pack(fill="both", expand=True, padx=20, pady=12)

        self.load_data()

    # ==========================================================
    # LOAD ALL VISITORS
    # ==========================================================

    def load_data(self):

        # Clear table
        for row in self.tree.get_children():

            self.tree.delete(row)

        # Get visitors
        rows = get_all_visitors()

        self.all_visitors = rows

        # Insert visitors
        self.display_rows(rows)

        # Update statistics
        self.update_statistics()

    # ==========================================================
    # INSERT VISITOR INTO TABLE
    # ==========================================================

    def insert_visitor(self, visitor):

        registration_status = visitor[11] or "Pending"
        approval_status = visitor[12] or "PENDING"
        face_status = "Registered" if visitor[10] else "Missing"

        tag = str(registration_status).lower()

        if tag not in ("pending", "registered", "inactive", "blocked"):
            tag = ""

        self.tree.insert(
            "",
            "end",
            iid=str(visitor[0]),
            values=(
                visitor[0],  # ID
                visitor[1],  # Name
                visitor[2],  # Phone
                visitor[3],  # Company
                visitor[6],  # Purpose
                visitor[4],  # Visitor Type
                visitor[7],  # Visiting Flat
                visitor[8],  # Vehicle Number
                registration_status,
                approval_status,
                face_status,
            ),
            tags=(tag,),
        )

    # ==========================================================
    # DISPLAY VISITOR ROWS
    # ==========================================================

    def display_rows(self, rows):

        for item in self.tree.get_children():
            self.tree.delete(item)

        for visitor in rows:
            self.insert_visitor(visitor)

        if not rows:
            self.clear_selected_details()

    # ==========================================================
    # UPDATE STATISTICS
    # ==========================================================

    def update_statistics(self):

        self.total_label.configure(text=f"Total : {total_visitors()}")

        self.registered_label.configure(
            text=f"Registered : {registered_visitor_count()}"
        )

        self.pending_label.configure(
            text=f"Pending : {pending_visitor_count()}"
        )

    # ==========================================================
    # REFRESH
    # ==========================================================

    def refresh_data(self):

        self.search_entry.delete(0, "end")

        self.filter_combo.set("All")
        self.load_data()

    # ==========================================================
    # SEARCH VISITOR
    # ==========================================================

    def search_data(self):

        keyword = self.search_entry.get().strip()

        # Empty search = show all
        if keyword == "":

            self.load_data()

            return

        # Search database
        rows = search_visitor(keyword)

        self.all_visitors = rows
        self.display_rows(rows)

        # Keep total database count visible
        self.update_statistics()

    # ==========================================================
    # FILTER VISITORS
    # ==========================================================

    def apply_filter(self):

        selected_filter = self.filter_combo.get().strip()
        rows = getattr(self, "all_visitors", [])

        if selected_filter == "All":
            filtered_rows = rows

        elif selected_filter in ("Approved", "Rejected"):
            filtered_rows = [
                visitor
                for visitor in rows
                if str(visitor[12] or "PENDING").upper()
                == selected_filter.upper()
            ]

        else:
            filtered_rows = [
                visitor
                for visitor in rows
                if str(visitor[11] or "Pending").lower()
                == selected_filter.lower()
            ]

        self.display_rows(filtered_rows)

    # ==========================================================
    # GET SELECTED VISITOR ID
    # ==========================================================

    def get_selected_visitor_id(self):

        selected = self.tree.selection()

        if not selected:

            messagebox.showwarning(
                "Warning", "Please select a visitor first."
            )

            return None

        values = self.tree.item(selected[0])["values"]

        if not values:

            return None

        return values[0]

    # ==========================================================
    # SELECTED VISITOR DETAILS
    # ==========================================================

    def show_selected_details(self, _event=None):

        selected = self.tree.selection()

        if not selected:
            self.clear_selected_details()
            return

        values = self.tree.item(selected[0]).get("values", [])

        if not values:
            self.clear_selected_details()
            return

        visitor = get_visitor_by_id(values[0])

        if visitor is None:
            self.clear_selected_details()
            return

        email = visitor[15] or "-"
        id_proof = visitor[9] or "-"
        approval_by = visitor[13] or "-"
        approval_time = visitor[14] or "-"

        self.details_label.configure(
            text=(
                f"Name: {visitor[1] or '-'}    "
                f"Email: {email}\n"
                f"ID Proof: {id_proof}    "
                f"Face Folder: {visitor[10] or '-'}\n"
                f"Approved/Rejected By: {approval_by}    "
                f"Approval Time: {approval_time}"
            )
        )

        image_path = visitor[5] or ""

        if image_path and not os.path.isabs(image_path):
            image_path = os.path.join(BASE_DIR, image_path)

        if image_path and os.path.isfile(image_path):
            try:
                pil_image = Image.open(image_path)
                pil_image.load()

                self.selected_photo = ctk.CTkImage(
                    light_image=pil_image,
                    dark_image=pil_image,
                    size=(80, 80),
                )

                self.photo_preview.configure(
                    image=self.selected_photo, text=""
                )
                return

            except Exception as error:
                print("Visitor photo preview error:", error)

        self.selected_photo = None
        self.photo_preview.configure(image=None, text="📷\nNo Photo")

    def clear_selected_details(self):

        self.selected_photo = None

        self.photo_preview.configure(
            image=None, text="📷 No visitor selected"
        )

        self.details_label.configure(
            text="Select a visitor to view details."
        )

    # ==========================================================
    # EDIT VISITOR
    # ==========================================================

    def edit_visitor(self):

        visitor_id = self.get_selected_visitor_id()

        if visitor_id is None:

            return

        try:

            if (
                self.edit_process is not None
                and self.edit_process.poll() is None
            ):
                messagebox.showinfo(
                    "Editor Already Open",
                    "Close the current visitor editor before opening another.",
                )
                return

            self.edit_process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "pages.edit_visitor",
                    str(visitor_id),
                ],
                cwd=BASE_DIR,
            )

            self.after(500, self.check_edit_process)

        except Exception as e:

            messagebox.showerror(
                "Error", f"Unable to open Edit Visitor:\n\n{e}"
            )

    def check_edit_process(self):

        if self.edit_process is None:
            return

        if self.edit_process.poll() is None:
            self.after(500, self.check_edit_process)
            return

        self.edit_process = None
        self.load_data()

    # ==========================================================
    # DEACTIVATE VISITOR
    # ==========================================================

    def deactivate_selected_visitor(self):

        visitor_id = self.get_selected_visitor_id()

        if visitor_id is None:
            return

        visitor = get_visitor_by_id(visitor_id)

        if visitor is None:
            messagebox.showerror(
                "Visitor Missing", "The selected visitor no longer exists."
            )
            self.load_data()
            return

        if str(visitor[11] or "").lower() == "inactive":
            messagebox.showinfo(
                "Already Inactive", "This visitor is already inactive."
            )
            return

        confirm = messagebox.askyesno(
            "Deactivate Visitor",
            (
                f"Deactivate {visitor[1]}?\n\n"
                "An inactive visitor cannot be allowed through "
                "face recognition or QR entry. Historical visit "
                "records will be preserved."
            ),
        )

        if not confirm:
            return

        try:
            updated = update_visitor_status(visitor_id, "Inactive")

            if not updated:
                raise RuntimeError("Visitor status was not updated.")

            messagebox.showinfo(
                "Visitor Deactivated", f"{visitor[1]} is now inactive."
            )
            self.load_data()

        except Exception as error:
            messagebox.showerror("Database Error", str(error))

    # ==========================================================
    # REACTIVATE VISITOR
    # ==========================================================

    def reactivate_selected_visitor(self):

        visitor_id = self.get_selected_visitor_id()

        if visitor_id is None:
            return

        visitor = get_visitor_by_id(visitor_id)

        if visitor is None:
            messagebox.showerror(
                "Visitor Missing", "The selected visitor no longer exists."
            )
            self.load_data()
            return

        if not visitor[10]:
            messagebox.showerror(
                "Face Registration Required",
                (
                    "This visitor has no face dataset.\n\n"
                    "Open Edit Visitor and use Re-enrol Face first."
                ),
            )
            return

        confirm = messagebox.askyesno(
            "Reactivate Visitor",
            (
                f"Reactivate {visitor[1]}?\n\n"
                "The existing resident approval status will not "
                "be changed."
            ),
        )

        if not confirm:
            return

        try:
            updated = update_visitor_status(visitor_id, "Registered")

            if not updated:
                raise RuntimeError("Visitor status was not updated.")

            messagebox.showinfo(
                "Visitor Reactivated", f"{visitor[1]} is registered again."
            )
            self.load_data()

        except Exception as error:
            messagebox.showerror("Database Error", str(error))

    # ==========================================================
    # DELETE SELECTED VISITOR
    # ==========================================================

    def delete_selected_visitor(self):

        visitor_id = self.get_selected_visitor_id()

        if visitor_id is None:

            return

        selected = self.tree.selection()

        values = self.tree.item(selected[0])["values"]

        visitor_name = values[1]

        # Confirmation
        confirm = messagebox.askyesno(
            "Delete Visitor",
            f"Are you sure you want to delete:\n\n"
            f"{visitor_name}?\n\n"
            "Permanent deletion is allowed only when the visitor "
            "has no visit history and is not currently inside.\n\n"
            "For visitors with history, use Deactivate so security "
            "records remain complete.",
        )

        if not confirm:

            return

        try:

            deleted = db_delete_visitor(visitor_id)

            if not deleted:
                raise RuntimeError("Visitor was not deleted.")

            messagebox.showinfo(
                "Success", "Visitor deleted successfully."
            )

            self.load_data()

        except Exception as e:

            messagebox.showerror("Database Error", str(e))


# ==========================================================
# MAIN
# ==========================================================

if __name__ == "__main__":

    app = ViewVisitors()

    app.mainloop()