import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES, initialize_theme, configure_root, page_header
from tkinter import ttk, messagebox

from database.family_member_db import (
    get_family_members,
    delete_family_member
)
from database.create_database import get_connection

initialize_theme()


class FamilyMembers(ctk.CTk):

    def __init__(self, resident_id=None):

        super().__init__()
        configure_root(self)

        self.resident_id = resident_id

        self.title("Family Members")
        self.geometry("1100x700")
        self.minsize(900, 600)
        self.resizable(True, True)

        try:
            self.state("zoomed")
        except Exception:
            pass

        # ==================================================
        # HEADER
        # ==================================================

        ctk.CTkLabel(
            self,
            text="👨‍👩‍👧‍👦 Family Members",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=(20, 5))

        self.resident_label = ctk.CTkLabel(
            self,
            text="Resident: Loading...",
            font=FONTS["body"],
            text_color=COLORS["text"],
        )

        self.resident_label.pack(pady=(0, 15))

        # ==================================================
        # TOP BAR
        # ==================================================

        top = ctk.CTkFrame(self,
                  fg_color=COLORS["surface"],
                  corner_radius=SIZES["corner"],
              )

        top.pack(
            fill="x",
            padx=20,
            pady=10
        )

        self.search_entry = ctk.CTkEntry(
            top,
            width=300,
            height=38,
            placeholder_text="Search family member...",
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )

        self.search_entry.pack(
            side="left",
            padx=10,
            pady=10
        )

        ctk.CTkButton(
            top,
            text="🔍 Search",
            width=120,
            command=self.search_data,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(
            side="left",
            padx=5
        )

        ctk.CTkButton(
            top,
            text="🔄 Refresh",
            width=120,
            command=self.load_data,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(
            side="left",
            padx=5
        )

        self.count_label = ctk.CTkLabel(
            top,
            text="Family Members: 0",
            font=FONTS["card_title"],
            text_color=COLORS["text"],
        )

        self.count_label.pack(
            side="right",
            padx=20
        )

        # ==================================================
        # TABLE
        # ==================================================

        columns = (
            "ID",
            "Name",
            "Relation",
            "Phone",
            "Age",
            "Gender",
            "Status"
        )

        table_frame = ctk.CTkFrame(
            self,
            fg_color=COLORS["surface"],
            corner_radius=SIZES["corner"]
        )
        table_frame.grid_rowconfigure(0, weight=1)
        table_frame.grid_columnconfigure(0, weight=1)

        style = ttk.Style(self)
        style.theme_use("default")
        style.configure(
            "Sentinel.Family.Treeview",
            background=COLORS["surface"],
            fieldbackground=COLORS["surface"],
            foreground=COLORS["text"],
            font=FONTS["body"],
            rowheight=36
        )
        style.configure(
            "Sentinel.Family.Treeview.Heading",
            background=COLORS["primary"],
            foreground=COLORS["text"],
            font=FONTS["body_bold"],
            padding=8
        )
        style.map(
            "Sentinel.Family.Treeview",
            background=[("selected", COLORS["primary_hover"])],
            foreground=[("selected", COLORS["text"])]
        )

        self.tree = ttk.Treeview(
            table_frame,
            style="Sentinel.Family.Treeview",
            columns=columns,
            show="headings",
            height=17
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
            "Name",
            width=200,
            anchor="center"
        )

        self.tree.column(
            "Relation",
            width=150,
            anchor="center"
        )

        self.tree.column(
            "Phone",
            width=160,
            anchor="center"
        )

        self.tree.column(
            "Age",
            width=80,
            anchor="center"
        )

        self.tree.column(
            "Gender",
            width=100,
            anchor="center"
        )

        self.tree.column(
            "Status",
            width=120,
            anchor="center"
        )

        self.tree.grid(row=0, column=0, sticky="nsew")

        vertical_scroll = ttk.Scrollbar(
            table_frame,
            orient="vertical",
            command=self.tree.yview
        )
        vertical_scroll.grid(row=0, column=1, sticky="ns")

        horizontal_scroll = ttk.Scrollbar(
            table_frame,
            orient="horizontal",
            command=self.tree.xview
        )
        horizontal_scroll.grid(row=1, column=0, sticky="ew")

        self.tree.configure(
            yscrollcommand=vertical_scroll.set,
            xscrollcommand=horizontal_scroll.set
        )

        # ==================================================
        # BOTTOM BUTTONS
        # ==================================================

        bottom = ctk.CTkFrame(self,
                     fg_color=COLORS["surface"],
                     corner_radius=SIZES["corner"],
                 )

        bottom.pack(
            fill="x",
            padx=20,
            pady=(0, 15)
        )

        ctk.CTkButton(
            bottom,
            text="➕ Add Member",
            width=170,
            height=SIZES["button_height"],
            font=FONTS["button"],
            command=self.add_member,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            corner_radius=10,
        ).pack(
            side="left",
            padx=10,
            pady=10
        )

        ctk.CTkButton(
            bottom,
            text="✏ Edit Member",
            width=170,
            command=self.edit_selected,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(
            side="left",
            padx=10,
            pady=10
        )

        ctk.CTkButton(
            bottom,
            text="🗑 Delete Member",
            width=160,
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            command=self.delete_member,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(
            side="left",
            padx=10
        )

        ctk.CTkButton(
            bottom,
            text="📷 Register Face",
            width=160,
            command=self.register_face,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(
            side="left",
            padx=10
        )

        # ==================================================
        # INITIAL LOAD
        # ==================================================

        table_frame.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=15
        )

        self.load_resident_info()
        self.load_data()

    # ==========================================================
    # RESIDENT INFORMATION
    # ==========================================================

    def load_resident_info(self):

        if self.resident_id is None:

            self.resident_label.configure(
                text="Resident: All Family Members"
            )

            return

        try:

            conn = get_connection()

            cursor = conn.cursor()

            cursor.execute(
                """
                SELECT name, flat_number
                FROM residents
                WHERE id = ?
                """,
                (self.resident_id,)
            )

            resident = cursor.fetchone()

            conn.close()

            if resident:

                self.resident_label.configure(
                    text=(
                        f"Resident: {resident[0]}   "
                        f"|   Flat: {resident[1]}"
                    )
                )

            else:

                self.resident_label.configure(
                    text="Resident: Unknown"
                )

        except Exception as e:

            self.resident_label.configure(
                text=f"Resident ID: {self.resident_id}"
            )

    # ==========================================================
    # LOAD FAMILY MEMBERS
    # ==========================================================

    def load_data(self):

        # Clear table

        for row in self.tree.get_children():

            self.tree.delete(row)

        # Get members

        if self.resident_id is not None:

            rows = get_family_members(
                self.resident_id
            )

        else:

            rows = self.get_all_family_members()

        # Insert rows

        for member in rows:

            self.tree.insert(
                "",
                "end",
                values=(
                    member[0],   # ID
                    member[2],   # Name
                    member[3],   # Relation
                    member[4],   # Phone
                    member[5],   # Age
                    member[6],   # Gender
                    member[9]    # Status
                )
            )

        self.count_label.configure(
            text=f"Family Members: {len(rows)}"
        )

    # ==========================================================
    # GET ALL FAMILY MEMBERS
    # ==========================================================

    def get_all_family_members(self):

        try:

            conn = get_connection()

            cursor = conn.cursor()

            cursor.execute(
                """
                SELECT *
                FROM family_members
                ORDER BY id DESC
                """
            )

            rows = cursor.fetchall()

            conn.close()

            return rows

        except Exception as e:

            messagebox.showerror(
                "Database Error",
                str(e)
            )

            return []

    # ==========================================================
    # SEARCH
    # ==========================================================

    def search_data(self):

        keyword = (
            self.search_entry
            .get()
            .strip()
            .lower()
        )

        if not keyword:

            self.load_data()

            return

        # Clear table

        for row in self.tree.get_children():

            self.tree.delete(row)

        # Get data

        if self.resident_id is not None:

            rows = get_family_members(
                self.resident_id
            )

        else:

            rows = self.get_all_family_members()

        # Filter

        filtered = []

        for member in rows:

            searchable = " ".join(
                [
                    str(member[2] or ""),
                    str(member[3] or ""),
                    str(member[4] or ""),
                    str(member[6] or "")
                ]
            ).lower()

            if keyword in searchable:

                filtered.append(member)

        # Display

        for member in filtered:

            self.tree.insert(
                "",
                "end",
                values=(
                    member[0],
                    member[2],
                    member[3],
                    member[4],
                    member[5],
                    member[6],
                    member[9]
                )
            )

        self.count_label.configure(
            text=f"Family Members: {len(filtered)}"
        )

    # ==========================================================
    # GET SELECTED MEMBER
    # ==========================================================

    def get_selected_member_id(self):

        selected = self.tree.selection()

        if not selected:

            messagebox.showwarning(
                "Warning",
                "Please select a family member first."
            )

            return None

        values = self.tree.item(
            selected[0]
        )["values"]

        return values[0]

    # ==========================================================
    # ADD MEMBER
    # ==========================================================

    def add_member(self):

        try:

            from pages.add_family_member import AddFamilyMember

            window = AddFamilyMember(
                self,
                self.resident_id
            )

            window.grab_set()

            self.wait_window(window)

            self.load_data()

        except Exception as e:

            messagebox.showerror(
                "Error",
                f"Unable to open Add Family Member:\n\n{e}"
            )

    # ==========================================================
    # EDIT SELECTED
    # ==========================================================

    def edit_selected(self):

        selected = self.tree.selection()

        if not selected:

            messagebox.showwarning(
                "No Selection",
                "Please select a family member first."
            )

            return

        values = self.tree.item(
            selected[0],
            "values"
        )

        member_id = int(values[0])

        try:

            from pages.edit_family_member import EditFamilyMember

            window = EditFamilyMember(
                self,
                member_id
            )

            window.grab_set()

            self.wait_window(window)

            # Refresh the existing Treeview
            self.load_data()

        except Exception as e:

            messagebox.showerror(
                "Error",
                f"Unable to edit family member:\n\n{e}"
            )

    # ==========================================================
    # DELETE MEMBER
    # ==========================================================

    def delete_member(self):

        member_id = self.get_selected_member_id()

        if member_id is None:
            return

        selected = self.tree.selection()

        values = self.tree.item(
            selected[0]
        )["values"]

        member_name = values[1]

        confirm = messagebox.askyesno(
            "Delete Family Member",
            (
                f"Are you sure you want to delete:\n\n"
                f"{member_name}?\n\n"
                f"This action cannot be undone."
            )
        )

        if not confirm:
            return

        try:

            delete_family_member(
                member_id
            )

            messagebox.showinfo(
                "Success",
                "Family member deleted successfully."
            )

            self.load_data()

        except Exception as e:

            messagebox.showerror(
                "Database Error",
                str(e)
            )

    # ==========================================================
    # REGISTER FACE
    # ==========================================================

    def register_face(self):

        member_id = self.get_selected_member_id()

        if member_id is None:
            return

        selected = self.tree.selection()

        values = self.tree.item(
            selected[0]
        )["values"]

        member_name = values[1]

        messagebox.showinfo(
            "Register Face",
            (
                f"Family Member:\n"
                f"{member_name}\n\n"
                f"Member ID: {member_id}\n\n"
                f"Face registration will be connected "
                f"in the next part."
            )
        )


# ==========================================================
# RUN DIRECTLY
# ==========================================================

if __name__ == "__main__":

    app = FamilyMembers(
        resident_id=47
    )

    app.mainloop()
