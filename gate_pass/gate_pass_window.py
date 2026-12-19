"""Guest Pass display window for Sentinel AI."""

import os
import shutil
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from PIL import Image, UnidentifiedImageError

from database.create_database import get_connection
from database.society_session import begin_account_scope, get_current_society
from database.guest_pass_scope import latest_pass_on, expire_pass_on


GATE_PASS_DIR = os.path.dirname(
    os.path.abspath(__file__)
)

PROJECT_ROOT = os.path.dirname(
    GATE_PASS_DIR
)


# ==========================================================
# PATH HELPERS
# ==========================================================

def resolve_qr_path(qr_path):
    """Resolve absolute and project-relative QR paths safely."""

    qr_path = str(
        qr_path or ""
    ).strip()

    if not qr_path:
        return ""

    normalized_path = os.path.normpath(
        qr_path
    )

    if os.path.isabs(normalized_path):
        return normalized_path

    return os.path.normpath(
        os.path.join(
            PROJECT_ROOT,
            normalized_path
        )
    )


# ==========================================================
# PASS INFORMATION
# ==========================================================

def get_latest_guest_pass(visitor_id, qr_path=None):
    """Return the latest matching Guest Pass database record."""

    conn = get_connection()
    try:
        if begin_account_scope(conn) is None:
            return None
        return latest_pass_on(conn, visitor_id, qr_path)
    finally:
        conn.close()


def mark_pass_expired(pass_id):
    """Only expire an owned ACTIVE pass whose expiry has actually elapsed."""
    conn = get_connection()
    try:
        changed = expire_pass_on(conn, pass_id)
        conn.commit()
        return changed
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ==========================================================
# GUEST PASS WINDOW
# ==========================================================

class GuestPassWindow(ctk.CTkToplevel):

    def __init__(
        self,
        parent,
        visitor_name,
        visitor_id,
        qr_path
    ):
        super().__init__(parent, fg_color=COLORS["app_bg"])

        self.opened_society = get_current_society()
        self.pass_id = None
        self.parent_window = parent
        self.visitor_name = str(
            visitor_name or "Guest"
        ).strip()
        self.visitor_id = int(visitor_id)
        self.stored_qr_path = str(
            qr_path or ""
        ).strip()
        self.qr_path = resolve_qr_path(
            self.stored_qr_path
        )
        self.qr_image = None

        self.title("Guest Gate Pass")
        self.geometry("560x760")
        self.minsize(500, 650)
        self.resizable(True, True)
        self.transient(parent)

        self.protocol(
            "WM_DELETE_WINDOW",
            self.close_window
        )

        # ==================================================
        # HEADER
        # ==================================================

        ctk.CTkLabel(
            self,
            text="🛡 SENTINEL AI",
            font=FONTS["card_title"],
            text_color=COLORS["primary"]
        ).pack(pady=(20, 2))

        ctk.CTkLabel(
            self,
            text="SMART SOCIETY GUEST PASS",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=(2, 15))

        # ==================================================
        # PASS DETAILS
        # ==================================================

        details = ctk.CTkFrame(self,
                      fg_color=COLORS["surface"],
                      corner_radius=SIZES["corner"],
                  )
        details.pack(
            fill="x",
            padx=35,
            pady=10
        )

        self.add_detail(
            details,
            "Guest Name",
            self.visitor_name
        )

        self.add_detail(
            details,
            "Guest ID",
            self.visitor_id
        )

        pass_record = None

        try:
            pass_record = get_latest_guest_pass(
                self.visitor_id,
                self.stored_qr_path
            )
        except Exception as error:
            print(
                "Unable to load Guest Pass information:",
                error
            )

        if pass_record:
            (
                pass_id,
                pass_status,
                created_time,
                expiry_time,
                stored_path,
                flat_number,
                is_expired
            ) = pass_record

            self.pass_id = pass_id
            self.stored_qr_path = stored_path
            self.qr_path = resolve_qr_path(stored_path)
            if is_expired and str(pass_status).upper() == "ACTIVE":
                try:
                    mark_pass_expired(
                        pass_id
                    )
                    pass_status = "EXPIRED"
                except Exception as error:
                    print(
                        "Unable to update expired Guest Pass:",
                        error
                    )

            self.add_detail(
                details,
                "Pass ID",
                pass_id
            )

            self.add_detail(
                details,
                "Visiting Flat",
                flat_number or "-"
            )

            self.add_detail(
                details,
                "Created",
                created_time or "-"
            )

            self.add_detail(
                details,
                "Expires",
                expiry_time or "-"
            )

            status_color = {
                "ACTIVE": COLORS["success"],
                "USED": COLORS["primary"],
                "REVOKED": COLORS["danger"],
                "EXPIRED": COLORS["warning"]
            }.get(
                str(pass_status).upper(),
                "#94A3B8"
            )

            self.add_detail(
                details,
                "Pass Status",
                pass_status or "UNKNOWN",
                value_color=status_color
            )

        else:
            self.qr_path = ""
            self.add_detail(
                details,
                "Pass Status",
                "Database record not found",
                value_color=COLORS["danger"]
            )

        # ==================================================
        # QR IMAGE
        # ==================================================

        qr_frame = ctk.CTkFrame(self,
                       fg_color=COLORS["surface"],
                       corner_radius=SIZES["corner"],
                   )
        qr_frame.pack(
            padx=35,
            pady=15
        )

        self.qr_label = ctk.CTkLabel(
            qr_frame,
            text="QR image unavailable",
            width=300,
            height=300,
            font=FONTS["body"],
            text_color=COLORS["text"],
        )

        self.qr_label.pack(
            padx=15,
            pady=15
        )

        self.load_qr_image()

        ctk.CTkLabel(
            self,
            text=(
                "Present this pass at the society gate.\n"
                "Entry is allowed only after live database verification."
            ),
            justify="center",
            font=FONTS["body"],
            text_color=COLORS["text_muted"]
        ).pack(pady=(0, 10))

        # ==================================================
        # BUTTONS
        # ==================================================

        buttons = ctk.CTkFrame(
            self,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        buttons.pack(pady=(5, 20))

        self.save_button = ctk.CTkButton(
            buttons,
            text="💾 Save Copy",
            width=135,
            command=self.save_copy,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color="#FFFFFF",
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        )
        self.save_button.pack(
            side="left",
            padx=6
        )

        self.print_button = ctk.CTkButton(
            buttons,
            text="🖨 Print",
            width=115,
            command=self.print_pass,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color="#FFFFFF",
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        )
        self.print_button.pack(
            side="left",
            padx=6
        )

        ctk.CTkButton(
            buttons,
            text="Close",
            width=115,
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            command=self.close_window,
            text_color="#FFFFFF",
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(
            side="left",
            padx=6
        )

        if not os.path.isfile(self.qr_path):
            self.save_button.configure(
                state="disabled"
            )
            self.print_button.configure(
                state="disabled"
            )

    # =====================================================
    # DETAIL ROW
    # =====================================================

    def add_detail(
        self,
        parent,
        label,
        value,
        value_color=None
    ):

        row = ctk.CTkFrame(
            parent,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )
        row.pack(
            fill="x",
            padx=15,
            pady=4
        )

        ctk.CTkLabel(
            row,
            text=label,
            width=140,
            anchor="w",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(side="left")

        ctk.CTkLabel(
            row,
            text=str(value),
            anchor="w",
            font=FONTS["body"],
            text_color=value_color
        ).pack(
            side="left",
            fill="x",
            expand=True
        )

    # =====================================================
    # LOAD QR IMAGE
    # =====================================================

    def _authorized_pass(self):
        if get_current_society() != self.opened_society or self.pass_id is None:
            return False
        record = get_latest_guest_pass(self.visitor_id, self.stored_qr_path)
        return bool(record and record[0] == self.pass_id)

    def load_qr_image(self):

        if not self._authorized_pass():
            self.qr_label.configure(text="Guest Pass is unavailable in the selected society.")
            return

        if not self.qr_path:
            self.qr_label.configure(
                text="QR path was not provided."
            )
            return

        if not os.path.isfile(self.qr_path):
            self.qr_label.configure(
                text=(
                    "QR image file was not found.\n\n"
                    f"Expected:\n{self.qr_path}"
                )
            )
            return

        try:
            with Image.open(self.qr_path) as source_image:
                source_image.verify()

            with Image.open(self.qr_path) as source_image:
                qr_source = source_image.convert("RGB").copy()

            self.qr_image = ctk.CTkImage(
                light_image=qr_source,
                dark_image=qr_source,
                size=(290, 290)
            )

            self.qr_label.configure(
                image=self.qr_image,
                text=""
            )

        except (
            OSError,
            UnidentifiedImageError
        ) as error:
            self.qr_label.configure(
                text=(
                    "QR image is damaged or unreadable.\n\n"
                    f"{error}"
                )
            )

    # =====================================================
    # SAVE COPY
    # =====================================================

    def save_copy(self):

        if not self._authorized_pass():
            messagebox.showerror("Access Denied", "This pass is unavailable in the selected society.", parent=self)
            return

        if not os.path.isfile(self.qr_path):
            messagebox.showerror(
                "QR Missing",
                "The Guest Pass QR file could not be found.",
                parent=self
            )
            return

        default_name = os.path.basename(
            self.qr_path
        )

        destination = filedialog.asksaveasfilename(
            parent=self,
            title="Save Guest Pass Copy",
            initialfile=default_name,
            defaultextension=".png",
            filetypes=[
                ("PNG Image", "*.png")
            ]
        )

        if not destination:
            return

        if not self._authorized_pass():
            messagebox.showerror("Access Denied", "This pass is unavailable in the selected society.", parent=self)
            return

        try:
            shutil.copy2(
                self.qr_path,
                destination
            )

            messagebox.showinfo(
                "Copy Saved",
                f"Guest Pass saved to:\n\n{destination}",
                parent=self
            )

        except Exception as error:
            messagebox.showerror(
                "Save Error",
                f"Unable to save Guest Pass copy.\n\n{error}",
                parent=self
            )

    # =====================================================
    # PRINT
    # =====================================================

    def print_pass(self):

        if not self._authorized_pass():
            messagebox.showerror("Access Denied", "This pass is unavailable in the selected society.", parent=self)
            return

        if not os.path.isfile(self.qr_path):
            messagebox.showerror(
                "QR Missing",
                "The Guest Pass QR file could not be found.",
                parent=self
            )
            return

        if os.name != "nt" or not hasattr(os, "startfile"):
            messagebox.showinfo(
                "Print Not Available",
                (
                    "Automatic printing is available on Windows.\n\n"
                    "Use Save Copy and print the PNG manually."
                ),
                parent=self
            )
            return

        confirmed = messagebox.askyesno(
            "Print Guest Pass",
            "Send this Guest Pass QR to the default printer?",
            parent=self
        )

        if not confirmed:
            return

        if not self._authorized_pass():
            messagebox.showerror("Access Denied", "This pass is unavailable in the selected society.", parent=self)
            return

        try:
            os.startfile(
                self.qr_path,
                "print"
            )

        except Exception as error:
            messagebox.showerror(
                "Print Error",
                (
                    "Unable to print the Guest Pass.\n\n"
                    f"{error}"
                ),
                parent=self
            )

    # =====================================================
    # CLOSE
    # =====================================================

    def close_window(self):

        try:
            self.grab_release()
        except Exception:
            pass

        self.destroy()


# ==========================================================
# PUBLIC COMPATIBILITY FUNCTION
# ==========================================================

def show_gate_pass(visitor_name, visitor_id, qr_path):
    """Open the Guest Pass using the application's existing Tk root."""

    parent = tk._default_root

    if parent is None:
        raise RuntimeError(
            "Guest Pass window requires the main application window."
        )

    window = GuestPassWindow(
        parent=parent,
        visitor_name=visitor_name,
        visitor_id=visitor_id,
        qr_path=qr_path
    )

    window.grab_set()
    window.focus_force()

    return window
