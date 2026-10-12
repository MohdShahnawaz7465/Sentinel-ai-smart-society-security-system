"""Read-only visitor request monitor for Sentinel AI security staff."""

import os

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES, initialize_theme, configure_root, page_header
from PIL import Image

from database.create_database import get_connection
from database.society_session import begin_account_scope
from database.visit_request_scope import child_condition
from database.guest_pass_scope import pass_condition

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class VisitorApprovals(ctk.CTkFrame):

    def __init__(self, parent):
        super().__init__(parent, fg_color=COLORS["app_bg"])

        self.all_requests = []
        self.request_images = []
        self.refresh_job = None

        # ==================================================
        # HEADER
        # ==================================================

        title = ctk.CTkLabel(
            self,
            text="🚪 Visitor Request Monitor",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        )
        title.pack(pady=(20, 5))

        subtitle = ctk.CTkLabel(
            self,
            text=(
                "Read-only security view • Residents approve requests "
                "from their own portal"
            ),
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        )
        subtitle.pack(pady=(0, 15))

        # ==================================================
        # SEARCH AND FILTER BAR
        # ==================================================

        controls = ctk.CTkFrame(
            self, fg_color=COLORS["surface"], corner_radius=SIZES["corner"]
        )
        controls.pack(fill="x", padx=25, pady=(0, 10))

        self.search_entry = ctk.CTkEntry(
            controls,
            width=300,
            height=38,
            placeholder_text=("Search visitor, phone, flat, company or resident..."),
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
            placeholder_text_color=COLORS["text_muted"],
        )
        self.search_entry.pack(side="left", padx=10, pady=10)

        self.search_entry.bind("<Return>", lambda _event: self.apply_filters())

        ctk.CTkButton(
            controls,
            text="🔍 Search",
            width=100,
            command=self.apply_filters,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            controls,
            text="🔄 Refresh",
            width=100,
            command=self.refresh_requests,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="left", padx=5)

        self.status_filter = ctk.CTkComboBox(
            controls,
            width=150,
            values=["All", "Pending", "Approved", "Rejected"],
            command=lambda _value: self.apply_filters(),
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["text"],
            border_color=COLORS["border"],
            font=FONTS["body"],
        )
        self.status_filter.set("All")
        self.status_filter.pack(side="right", padx=10)

        # ==================================================
        # STATISTICS
        # ==================================================

        statistics = ctk.CTkFrame(
            self, fg_color=COLORS["surface"], corner_radius=SIZES["corner"]
        )
        statistics.pack(fill="x", padx=25, pady=(0, 10))

        self.total_label = self.create_stat_label(
            statistics, "Total", COLORS["primary"]
        )

        self.pending_label = self.create_stat_label(
            statistics, "Pending", COLORS["warning"]
        )

        self.approved_label = self.create_stat_label(
            statistics, "Approved", COLORS["success"]
        )

        self.rejected_label = self.create_stat_label(
            statistics, "Rejected", COLORS["danger"]
        )

        # ==================================================
        # REQUEST LIST
        # ==================================================

        self.visitor_container = ctk.CTkScrollableFrame(
            self,
            fg_color=COLORS["surface_alt"],
            corner_radius=SIZES["corner"],
            border_width=1,
            border_color=COLORS["border_soft"],
        )
        self.visitor_container.pack(fill="both", expand=True, padx=25, pady=10)

        self.load_visit_requests()
        self.schedule_refresh()

        self.bind("<Destroy>", self.on_destroy, add="+")

    # =====================================================
    # STAT LABEL
    # =====================================================

    def create_stat_label(self, parent, title, color):

        label = ctk.CTkLabel(
            parent, text=f"{title}: 0", font=FONTS["card_title"], text_color=color
        )

        label.pack(side="left", expand=True, padx=12, pady=10)

        return label

    # =====================================================
    # DATABASE QUERY
    # =====================================================

    def fetch_visit_requests(self):

        conn = get_connection()
        cursor = conn.cursor()

        try:
            society_id = begin_account_scope(conn)
            if society_id is None:
                return []
            scoped_pass = pass_condition().replace('guest_pass_history.', 'pass.').replace('?', ':selected_society')
            scoped_request = child_condition('visitor_visit_requests', 'req').replace('?', ':selected_society')
            cursor.execute(f"""
                SELECT
                    req.id,
                    req.visitor_id,
                    visitor.name,
                    visitor.phone,
                    visitor.email,
                    visitor.visitor_type,
                    visitor.company,
                    COALESCE(req.purpose, visitor.purpose),
                    req.flat_number,
                    resident.name,
                    req.request_time,
                    req.approval_status,
                    req.approved_by,
                    req.approval_time,
                    req.rejection_reason,
                    visitor.status,
                    visitor.face_folder,
                    visitor.image_path,
                    visitor.vehicle_number,
                    visitor.id_proof,
                    (
                        SELECT pass.id
                        FROM guest_pass_history pass
                        WHERE pass.visitor_id = req.visitor_id
                          AND LOWER(TRIM(pass.flat_number))=LOWER(TRIM(req.flat_number))
                          AND (pass.request_id=req.id OR (pass.request_id IS NULL AND (SELECT COUNT(*) FROM sentinel_societies)=1))
                          AND {scoped_pass}
                        ORDER BY pass.id DESC
                        LIMIT 1
                    ),
                    (
                        SELECT pass.pass_status
                        FROM guest_pass_history pass
                        WHERE pass.visitor_id = req.visitor_id
                          AND LOWER(TRIM(pass.flat_number))=LOWER(TRIM(req.flat_number))
                          AND (pass.request_id=req.id OR (pass.request_id IS NULL AND (SELECT COUNT(*) FROM sentinel_societies)=1))
                          AND {scoped_pass}
                        ORDER BY pass.id DESC
                        LIMIT 1
                    ),
                    (
                        SELECT pass.expiry_time
                        FROM guest_pass_history pass
                        WHERE pass.visitor_id = req.visitor_id
                          AND LOWER(TRIM(pass.flat_number))=LOWER(TRIM(req.flat_number))
                          AND (pass.request_id=req.id OR (pass.request_id IS NULL AND (SELECT COUNT(*) FROM sentinel_societies)=1))
                          AND {scoped_pass}
                        ORDER BY pass.id DESC
                        LIMIT 1
                    ),
                    (
                        SELECT pass.qr_path
                        FROM guest_pass_history pass
                        WHERE pass.visitor_id = req.visitor_id
                          AND LOWER(TRIM(pass.flat_number))=LOWER(TRIM(req.flat_number))
                          AND (pass.request_id=req.id OR (pass.request_id IS NULL AND (SELECT COUNT(*) FROM sentinel_societies)=1))
                          AND {scoped_pass}
                        ORDER BY pass.id DESC
                        LIMIT 1
                    )
                FROM visitor_visit_requests req
                JOIN visitors visitor
                  ON req.visitor_id = visitor.id
                LEFT JOIN residents resident
                  ON LOWER(TRIM(resident.flat_number))
                     = LOWER(TRIM(req.flat_number))
                 AND LOWER(resident.status) = 'active'
                 AND resident.id=(SELECT r.id FROM residents r JOIN sentinel_society_records own
                     ON own.table_name='residents' AND own.record_key=CAST(r.id AS TEXT)
                       AND own.society_id=:selected_society
                     WHERE LOWER(TRIM(r.flat_number))=LOWER(TRIM(req.flat_number))
                       AND LOWER(r.status)='active' ORDER BY r.id LIMIT 1)
                WHERE {scoped_request}
                ORDER BY req.id DESC
                LIMIT 200
            """, {"selected_society": society_id})

            return cursor.fetchall()

        finally:
            conn.close()

    # =====================================================
    # LOAD / REFRESH
    # =====================================================

    def load_visit_requests(self):

        try:
            self.all_requests = self.fetch_visit_requests()
            self.update_statistics()
            self.apply_filters()

        except Exception as error:
            self.clear_cards()

            ctk.CTkLabel(
                self.visitor_container,
                text=f"Unable to load visitor requests.\n\n{error}",
                font=FONTS["body"],
                text_color=COLORS["danger"],
            ).pack(pady=40)

    def refresh_requests(self):

        self.search_entry.delete(0, "end")

        self.status_filter.set("All")
        self.load_visit_requests()

    def update_statistics(self):

        total = len(self.all_requests)

        pending = sum(
            1
            for request in self.all_requests
            if str(request[11] or "PENDING").upper() == "PENDING"
        )

        approved = sum(
            1
            for request in self.all_requests
            if str(request[11] or "").upper() == "APPROVED"
        )

        rejected = sum(
            1
            for request in self.all_requests
            if str(request[11] or "").upper() == "REJECTED"
        )

        self.total_label.configure(text=f"Total: {total}")

        self.pending_label.configure(text=f"Pending: {pending}")

        self.approved_label.configure(text=f"Approved: {approved}")

        self.rejected_label.configure(text=f"Rejected: {rejected}")

    # =====================================================
    # SEARCH / FILTER
    # =====================================================

    def apply_filters(self):

        keyword = self.search_entry.get().strip().lower()
        selected_status = self.status_filter.get().strip().upper()

        filtered = []

        for request in self.all_requests:
            request_status = str(request[11] or "PENDING").upper()

            if selected_status != "ALL" and request_status != selected_status:
                continue

            searchable_values = (
                request[2],
                request[3],
                request[4],
                request[5],
                request[6],
                request[7],
                request[8],
                request[9],
                request[12],
                request[14],
            )

            searchable_text = " ".join(
                str(value or "") for value in searchable_values
            ).lower()

            if keyword and keyword not in searchable_text:
                continue

            filtered.append(request)

        self.display_requests(filtered)

    # =====================================================
    # REQUEST CARDS
    # =====================================================

    def clear_cards(self):

        for widget in self.visitor_container.winfo_children():
            widget.destroy()

        self.request_images.clear()

    def display_requests(self, requests):

        self.clear_cards()

        if not requests:
            ctk.CTkLabel(
                self.visitor_container,
                text="No matching visitor requests found.",
                font=FONTS["body"],
                text_color=COLORS["text"],
            ).pack(pady=40)
            return

        for request in requests:
            self.create_request_card(request)

    def create_request_card(self, request):

        (
            request_id,
            visitor_id,
            name,
            phone,
            email,
            visitor_type,
            company,
            purpose,
            flat,
            resident_name,
            request_time,
            approval_status,
            approved_by,
            approval_time,
            rejection_reason,
            registration_status,
            face_folder,
            image_path,
            vehicle_number,
            id_proof,
            pass_id,
            pass_status,
            pass_expiry,
            qr_path,
        ) = request

        card = ctk.CTkFrame(
            self.visitor_container,
            fg_color=COLORS["surface"],
            corner_radius=SIZES["corner"],
        )

        card.pack(fill="x", padx=10, pady=8)

        # -------------------------------------------------
        # PHOTO
        # -------------------------------------------------

        photo_label = ctk.CTkLabel(
            card,
            text="📷\nNo Photo",
            width=100,
            height=100,
            font=FONTS["body"],
            text_color=COLORS["text"],
        )

        photo_label.pack(side="left", padx=(15, 5), pady=15)

        resolved_image = image_path or ""

        if resolved_image and not os.path.isabs(resolved_image):
            resolved_image = os.path.join(BASE_DIR, resolved_image)

        if resolved_image and os.path.isfile(resolved_image):
            try:
                pil_image = Image.open(resolved_image)
                pil_image.load()

                card_image = ctk.CTkImage(
                    light_image=pil_image, dark_image=pil_image, size=(95, 95)
                )

                self.request_images.append(card_image)

                photo_label.configure(image=card_image, text="")

            except Exception as error:
                print("Visitor monitor photo error:", error)

        # -------------------------------------------------
        # INFORMATION
        # -------------------------------------------------

        face_status = "Registered" if face_folder else "Not Registered"

        pass_text = "Not Applicable"

        if str(visitor_type).lower() == "guest":
            pass_text = (
                f"{pass_status or 'Not Generated'}" f" | Expires: {pass_expiry or '-'}"
            )

        info = (
            f"Request #{request_id} • Visitor #{visitor_id}\n"
            f"{name} | {visitor_type}\n"
            f"Phone: {phone or '-'} | Email: {email or '-'}\n"
            f"Company: {company or '-'} | Purpose: {purpose or '-'}\n"
            f"Vehicle: {vehicle_number or '-'} | ID Proof: {id_proof or '-'}\n"
            f"Flat: {flat} | Resident: {resident_name or 'Not Found'}\n"
            f"Requested: {request_time or '-'}\n"
            f"Registration: {registration_status or 'Pending'} | "
            f"Face: {face_status}\n"
            f"Resident Decision: {approval_status or 'PENDING'}\n"
            f"Reviewed By: {approved_by or '-'} | "
            f"Decision Time: {approval_time or '-'}\n"
            f"Rejection Reason: {rejection_reason or '-'}\n"
            f"Guest Pass: {pass_text}"
        )

        ctk.CTkLabel(
            card,
            text=info,
            justify="left",
            anchor="w",
            font=FONTS["body"],
            text_color=COLORS["text"],
        ).pack(side="left", fill="x", expand=True, padx=15, pady=12)

        # -------------------------------------------------
        # READ-ONLY STATUS BADGE
        # -------------------------------------------------

        status_value = str(approval_status or "PENDING").upper()

        status_colors = {
            "PENDING": COLORS["warning"],
            "APPROVED": COLORS["success"],
            "REJECTED": COLORS["danger_hover"],
        }

        badge = ctk.CTkLabel(
            card,
            text=status_value,
            width=115,
            height=36,
            corner_radius=8,
            fg_color=status_colors.get(status_value, "#475569"),
            font=FONTS["body_bold"],
            text_color=COLORS["text"],
        )

        badge.pack(side="right", padx=15, pady=15)

    # =====================================================
    # AUTO REFRESH
    # =====================================================

    def schedule_refresh(self):

        if not self.winfo_exists():
            return

        self.refresh_job = self.after(10000, self.auto_refresh)

    def auto_refresh(self):

        self.refresh_job = None

        if not self.winfo_exists():
            return

        self.load_visit_requests()
        self.schedule_refresh()

    def on_destroy(self, event):

        if event.widget is not self:
            return

        if self.refresh_job is not None:
            try:
                self.after_cancel(self.refresh_job)
            except Exception:
                pass

            self.refresh_job = None


def show_visitor_approvals(parent):

    for widget in parent.winfo_children():
        widget.destroy()

    page = VisitorApprovals(parent)
    page.pack(fill="both", expand=True)
