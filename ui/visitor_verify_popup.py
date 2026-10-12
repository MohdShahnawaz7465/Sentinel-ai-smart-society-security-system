"""Visitor verification popup for Sentinel AI gate entry."""

import os

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
from PIL import Image
from tkinter import messagebox

from database.db_helper import allow_visitor_entry


BASE_DIR = os.path.dirname(
    os.path.dirname(os.path.abspath(__file__))
)


class VisitorVerifyPopup(ctk.CTkToplevel):

    def __init__(
        self,
        parent,
        visitor,
        allow_callback=None
    ):
        super().__init__(parent, fg_color=COLORS["app_bg"])

        self.title("Visitor Verification")
        self.geometry("620x720")
        self.minsize(540, 620)
        self.resizable(True, True)

        self.visitor = visitor
        self.allow_callback = allow_callback
        self.entry_in_progress = False
        self.visitor_photo = None

        parent_window = parent.winfo_toplevel()

        if parent_window is not self:
            self.transient(
                parent_window
            )

        self.grab_set()
        self.protocol(
            "WM_DELETE_WINDOW",
            self.close_popup
        )

        # ==================================================
        # HEADER
        # ==================================================

        ctk.CTkLabel(
            self,
            text="🔍 Visitor Verification",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(pady=(20, 5))

        ctk.CTkLabel(
            self,
            text=(
                "Review the visitor identity and security status "
                "before allowing entry."
            ),
            font=FONTS["body"],
            text_color=COLORS["text_muted"]
        ).pack(pady=(0, 12))

        # Confirmed visitors column order:
        # 0  id
        # 1  name
        # 2  phone
        # 3  company
        # 4  visitor_type
        # 5  image_path
        # 6  purpose
        # 7  visiting_flat
        # 8  vehicle_number
        # 9  id_proof
        # 10 face_folder
        # 11 registration status
        # 12 approval status
        # 13 approved_by
        # 14 approval_time
        # 15 email

        self.visitor_id = visitor[0]
        self.visitor_name = visitor[1] or "-"
        self.phone = visitor[2] or "-"
        self.company = visitor[3] or "-"
        self.visitor_type = visitor[4] or "-"
        self.image_path = visitor[5] or ""
        self.purpose = visitor[6] or "-"
        self.flat_number = visitor[7] or "-"
        self.vehicle_number = visitor[8] or "-"
        self.id_proof = visitor[9] or "-"
        self.face_folder = visitor[10] or ""
        self.registration_status = visitor[11] or "Pending"
        self.approval_status = visitor[12] or "PENDING"
        self.approved_by = visitor[13] or "-"
        self.approval_time = visitor[14] or "-"
        self.email = visitor[15] or "-"

        # ==================================================
        # SCROLLABLE CONTENT
        # ==================================================

        content = ctk.CTkScrollableFrame(
            self,
            fg_color=COLORS["surface_alt"],
            corner_radius=SIZES["corner"],
            border_width=1,
            border_color=COLORS["border_soft"],
        )

        content.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=10
        )

        # ==================================================
        # PHOTO
        # ==================================================

        self.photo_label = ctk.CTkLabel(
            content,
            text="📷\nNo Photo",
            width=150,
            height=150,
            corner_radius=12,
            font=FONTS["body"],
            text_color=COLORS["text"],
        )

        self.photo_label.pack(
            pady=(10, 15)
        )

        self.load_visitor_photo()

        # ==================================================
        # VISITOR DETAILS
        # ==================================================

        info = ctk.CTkFrame(content,
                   fg_color=COLORS["surface"],
                   corner_radius=SIZES["corner"],
               )

        info.pack(
            fill="x",
            padx=10,
            pady=10
        )

        self.add_detail_row(
            info,
            "Visitor ID",
            self.visitor_id
        )

        self.add_detail_row(
            info,
            "Name",
            self.visitor_name
        )

        self.add_detail_row(
            info,
            "Phone",
            self.phone
        )

        self.add_detail_row(
            info,
            "Email",
            self.email
        )

        self.add_detail_row(
            info,
            "Company",
            self.company
        )

        self.add_detail_row(
            info,
            "Type",
            self.visitor_type
        )

        self.add_detail_row(
            info,
            "Purpose",
            self.purpose
        )

        self.add_detail_row(
            info,
            "Flat No",
            self.flat_number
        )

        self.add_detail_row(
            info,
            "Vehicle",
            self.vehicle_number
        )

        self.add_detail_row(
            info,
            "ID Proof",
            self.id_proof
        )

        # ==================================================
        # SECURITY STATUS
        # ==================================================

        security = ctk.CTkFrame(content,
                       fg_color=COLORS["surface"],
                       corner_radius=SIZES["corner"],
                   )

        security.pack(
            fill="x",
            padx=10,
            pady=10
        )

        ctk.CTkLabel(
            security,
            text="Security Status",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(pady=(12, 8))

        registration_color = (
            COLORS["success"]
            if str(self.registration_status).lower()
            == "registered"
            else COLORS["warning"]
        )

        approval_colors = {
            "APPROVED": COLORS["success"],
            "PENDING": COLORS["warning"],
            "REJECTED": COLORS["danger"]
        }

        face_status = (
            "Registered"
            if self.face_folder
            else "Not Registered"
        )

        self.add_status_row(
            security,
            "Registration",
            self.registration_status,
            registration_color
        )

        self.add_status_row(
            security,
            "Resident Approval",
            self.approval_status,
            approval_colors.get(
                str(self.approval_status).upper(),
                COLORS["warning"]
            )
        )

        self.add_status_row(
            security,
            "Face",
            face_status,
            COLORS["success"] if self.face_folder else COLORS["warning"]
        )

        self.add_detail_row(
            security,
            "Reviewed By",
            self.approved_by
        )

        self.add_detail_row(
            security,
            "Review Time",
            self.approval_time
        )

        # ==================================================
        # ACTION BUTTONS
        # ==================================================

        button_frame = ctk.CTkFrame(
            self,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        button_frame.pack(
            pady=(10, 20)
        )

        self.allow_button = ctk.CTkButton(
            button_frame,
            text="✅ Allow Entry",
            width=170,
            height=44,
            fg_color=COLORS["success"],
            hover_color=COLORS["staff_hover"],
            command=self.allow_entry,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        )

        self.allow_button.pack(
            side="left",
            padx=10
        )

        self.deny_button = ctk.CTkButton(
            button_frame,
            text="❌ Close / Deny",
            width=170,
            height=44,
            fg_color=COLORS["danger"],
            hover_color=COLORS["danger_hover"],
            command=self.close_popup,
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
        )

        self.deny_button.pack(
            side="left",
            padx=10
        )

    # =====================================================
    # UI HELPERS
    # =====================================================

    def add_detail_row(
        self,
        parent,
        label,
        value
    ):

        frame = ctk.CTkFrame(
            parent,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        frame.pack(
            fill="x",
            padx=12,
            pady=4
        )

        ctk.CTkLabel(
            frame,
            text=label,
            width=145,
            anchor="w",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(side="left")

        ctk.CTkLabel(
            frame,
            text=str(value),
            anchor="w",
            justify="left",
            wraplength=330,
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(
            side="left",
            fill="x",
            expand=True
        )

    def add_status_row(
        self,
        parent,
        label,
        value,
        color
    ):

        frame = ctk.CTkFrame(
            parent,
            fg_color="transparent",
            corner_radius=SIZES["corner"],
        )

        frame.pack(
            fill="x",
            padx=12,
            pady=4
        )

        ctk.CTkLabel(
            frame,
            text=label,
            width=145,
            anchor="w",
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        ).pack(side="left")

        ctk.CTkLabel(
            frame,
            text=str(value),
            anchor="w",
            text_color=color,
            font=FONTS["body_bold"]
        ).pack(side="left")

    def load_visitor_photo(self):

        image_path = self.image_path

        if image_path and not os.path.isabs(image_path):
            image_path = os.path.join(
                BASE_DIR,
                image_path
            )

        if not image_path or not os.path.isfile(image_path):
            return

        try:
            pil_image = Image.open(image_path)
            pil_image.load()

            self.visitor_photo = ctk.CTkImage(
                light_image=pil_image,
                dark_image=pil_image,
                size=(145, 145)
            )

            self.photo_label.configure(
                image=self.visitor_photo,
                text=""
            )

        except Exception as error:
            print(
                "Visitor verification photo error:",
                error
            )

    # =====================================================
    # ALLOW ENTRY
    # =====================================================

    def allow_entry(self):

        if self.entry_in_progress:
            return

        # Guest entry depends on the callback to consume the one-time
        # pass after the guarded database entry succeeds.
        if (
            str(self.visitor_type).lower() == "guest"
            and self.allow_callback is None
        ):
            messagebox.showerror(
                "Guest Pass Handler Missing",
                (
                    "Guest entry cannot continue because the "
                    "one-time pass handler is unavailable."
                ),
                parent=self
            )
            return

        self.entry_in_progress = True
        self.allow_button.configure(
            state="disabled",
            text="Checking..."
        )
        self.deny_button.configure(
            state="disabled"
        )

        try:
            status, detail = allow_visitor_entry(
                self.visitor
            )

            if status == "ALLOWED":

                if self.allow_callback:
                    try:
                        self.allow_callback(
                            self.visitor
                        )
                    except Exception as callback_error:
                        print(
                            "Visitor entry callback error:",
                            callback_error
                        )

                        messagebox.showwarning(
                            "Entry Recorded",
                            (
                                "Visitor entry was recorded, but the "
                                "post-entry update could not finish.\n\n"
                                f"{callback_error}"
                            ),
                            parent=self
                        )

                        self.destroy()
                        return

                messagebox.showinfo(
                    "Entry Allowed",
                    (
                        f"{self.visitor_name} is approved.\n"
                        "Visitor entry has been recorded successfully."
                    ),
                    parent=self
                )

                self.destroy()
                return

            self.show_entry_failure(
                status,
                detail
            )

        except Exception as error:
            messagebox.showerror(
                "Entry Error",
                f"Unable to verify visitor entry.\n\n{error}",
                parent=self
            )

        finally:
            if self.winfo_exists():
                self.entry_in_progress = False
                self.allow_button.configure(
                    state="normal",
                    text="✅ Allow Entry"
                )
                self.deny_button.configure(
                    state="normal"
                )

    # =====================================================
    # ENTRY RESULT MESSAGES
    # =====================================================

    def show_entry_failure(self, status, detail):

        messages = {
            "PENDING_APPROVAL": (
                "warning",
                "Approval Pending",
                "Resident approval is still pending."
            ),
            "REJECTED": (
                "error",
                "Entry Rejected",
                "The resident rejected this visitor request."
            ),
            "NOT_APPROVED": (
                "warning",
                "Not Approved",
                "This visitor does not have valid resident approval."
            ),
            "REGISTRATION_INCOMPLETE": (
                "warning",
                "Registration Incomplete",
                "Visitor face registration or model training is incomplete."
            ),
            "BLACKLISTED": (
                "error",
                "Blacklisted Visitor",
                f"Entry blocked.\nReason: {detail or 'Not provided'}"
            ),
            "ALREADY_INSIDE": (
                "warning",
                "Already Inside",
                "This visitor is already inside the society."
            ),
            "INVALID": (
                "error",
                "Invalid Visitor",
                "The visitor record was not found."
            ),
            "GUEST_PASS_NOT_FOUND": (
                "error",
                "Guest Pass Missing",
                "No Guest Pass was found for this visitor."
            ),
            "GUEST_PASS_EXPIRED": (
                "error",
                "Guest Pass Expired",
                "This Guest Pass has expired."
            ),
            "GUEST_PASS_USED": (
                "error",
                "Guest Pass Used",
                "This one-time Guest Pass has already been used."
            ),
            "GUEST_PASS_REVOKED": (
                "error",
                "Guest Pass Revoked",
                "The resident revoked this Guest Pass."
            ),
            "GUEST_PASS_INACTIVE": (
                "error",
                "Guest Pass Inactive",
                f"Guest Pass status: {detail or 'UNKNOWN'}"
            ),
            "ERROR": (
                "error",
                "Database Error",
                f"Unable to record visitor entry.\n{detail or ''}"
            )
        }

        level, title, message = messages.get(
            status,
            (
                "error",
                "Entry Denied",
                (
                    "Visitor entry could not be authorized.\n"
                    f"Status: {status}\n"
                    f"Details: {detail or '-'}"
                )
            )
        )

        if level == "warning":
            messagebox.showwarning(
                title,
                message,
                parent=self
            )
        else:
            messagebox.showerror(
                title,
                message,
                parent=self
            )

    # =====================================================
    # CLOSE
    # =====================================================

    def close_popup(self):

        if self.entry_in_progress:
            return

        try:
            self.grab_release()
        except Exception:
            pass

        self.destroy()
