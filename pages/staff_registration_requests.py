"""Manager review page for Society Staff registration and face enrollment.

Project destination:
    pages/staff_registration_requests.py

Only the authenticated Society Manager should open this page. Public requests
remain inactive until approval, face capture and later account creation.
"""

import os
import subprocess
import sys
from tkinter import messagebox, simpledialog

import customtkinter as ctk
from PIL import Image

from database.attachment_scope import resolve_society_attachment
from database.staff_registration_request_db import (
    approve_staff_registration_request,
    complete_staff_face_enrollment,
    get_staff_registration_requests,
    mark_staff_face_enrollment_failed,
    mark_staff_face_enrollment_started,
    reject_staff_registration_request,
    staff_registration_request_counts,
)
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAPTURE_SCRIPT = os.path.join(PROJECT_ROOT, "capture_faces.py")
TRAIN_SCRIPT = os.path.join(PROJECT_ROOT, "train_model.py")

FILTER_STATUSES = (
    "ALL",
    "PENDING",
    "APPROVED",
    "AWAITING_FACE",
    "FACE_COMPLETED",
    "REJECTED",
    "CANCELLED",
)

FILTER_GROUPS = (
    "ALL",
    "SECURITY",
    "SERVICE_STAFF",
)


class StaffRegistrationRequestsPage(ctk.CTkFrame):
    """Review and face-enroll Society Staff applicants."""

    def __init__(
        self,
        parent,
        manager_session,
        back_callback=None,
    ):
        super().__init__(parent, fg_color="transparent")

        self.parent_frame = parent
        self.manager = self._normalise_manager_session(manager_session)
        self.back_callback = back_callback
        self.search_job = None
        self.face_capture_running = False
        self.face_capture_process = None
        self.face_capture_context = None
        self.model_training_process = None
        self.model_training_context = None
        self.loaded_images = []

        self._build_page()
        self.load_requests()
        apply_button_consistency(self)

    # =====================================================
    # SESSION
    # =====================================================

    @staticmethod
    def _normalise_manager_session(session):
        if isinstance(session, dict):
            return {
                "id": session.get("admin_id") or session.get("id"),
                "name": (
                    session.get("full_name")
                    or session.get("name")
                    or "Society Manager"
                ),
                "role": session.get("role") or "SOCIETY_MANAGER",
            }

        if isinstance(session, (tuple, list)) and len(session) >= 2:
            return {
                "id": session[0],
                "name": session[1] or "Society Manager",
                "role": session[5] if len(session) > 5 else "SOCIETY_MANAGER",
            }

        return {
            "id": None,
            "name": "Society Manager",
            "role": "SOCIETY_MANAGER",
        }

    def _require_manager(self):
        if self.manager["id"] is None:
            messagebox.showerror(
                "Manager Session Required",
                "Please sign in again before reviewing staff requests.",
            )
            return False
        return True

    # =====================================================
    # PAGE LAYOUT
    # =====================================================

    def _build_page(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=25, pady=(20, 10))

        title_area = ctk.CTkFrame(header, fg_color="transparent")
        title_area.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            title_area,
            text="Society Staff Registration Requests",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w")

        ctk.CTkLabel(
            title_area,
            text=(
                "Review applicants, approve the correct staff profile and "
                "complete face enrollment."
            ),
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(4, 0))

        if callable(self.back_callback):
            ctk.CTkButton(
                header,
                text="← Back",
                width=110,
                height=38,
                fg_color=COLORS["surface_alt"],
                hover_color=COLORS["card_hover"],
                command=self.back_callback,
            ).pack(side="right", padx=(10, 0))

        ctk.CTkButton(
            header,
            text="↻ Refresh",
            width=110,
            height=38,
            command=self.load_requests,
        ).pack(side="right")

        self._build_summary()
        self._build_filters()

        self.request_container = ctk.CTkScrollableFrame(
            self,
            corner_radius=14,
        )
        self.request_container.pack(
            fill="both",
            expand=True,
            padx=25,
            pady=(5, 20),
        )

    def _build_summary(self):
        self.summary_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.summary_frame.pack(fill="x", padx=20, pady=(3, 10))

        self.summary_labels = {}
        cards = (
            ("PENDING", "Pending", "#F59E0B"),
            ("APPROVED", "Approved", "#4F46E5"),
            ("AWAITING_FACE", "Awaiting Face", "#A855F7"),
            ("FACE_COMPLETED", "Face Completed", "#22C55E"),
            ("REJECTED", "Rejected", "#EF4444"),
        )

        for key, title, color in cards:
            card = ctk.CTkFrame(
                self.summary_frame,
                height=82,
                **frame_style("card"),
            )
            card.pack(side="left", fill="x", expand=True, padx=5)
            card.pack_propagate(False)

            ctk.CTkLabel(
                card,
                text=title,
                font=("Segoe UI", 12, "bold"),
            ).pack(pady=(11, 2))

            value_label = ctk.CTkLabel(
                card,
                text="0",
                font=("Segoe UI", 23, "bold"),
                text_color=color,
            )
            value_label.pack()
            self.summary_labels[key] = value_label

    def _build_filters(self):
        filters = ctk.CTkFrame(self, **frame_style("card"))
        filters.pack(fill="x", padx=25, pady=(0, 10))

        self.search_entry = ctk.CTkEntry(
            filters,
            width=330,
            height=39,
            placeholder_text="Search name, phone, type or skills",
        )
        self.search_entry.pack(side="left", padx=10, pady=10)
        self.search_entry.bind("<KeyRelease>", self._schedule_search)

        self.status_filter = ctk.CTkOptionMenu(
            filters,
            values=list(FILTER_STATUSES),
            width=165,
            height=39,
            command=lambda _value: self.load_requests(),
        )
        self.status_filter.set("ALL")
        self.status_filter.pack(side="left", padx=5, pady=10)

        self.group_filter = ctk.CTkOptionMenu(
            filters,
            values=list(FILTER_GROUPS),
            width=160,
            height=39,
            command=lambda _value: self.load_requests(),
        )
        self.group_filter.set("ALL")
        self.group_filter.pack(side="left", padx=5, pady=10)

        ctk.CTkButton(
            filters,
            text="Clear Filters",
            width=125,
            height=39,
            fg_color="#4B5563",
            hover_color="#374151",
            command=self.clear_filters,
        ).pack(side="right", padx=10, pady=10)

    # =====================================================
    # DATA LOADING
    # =====================================================

    def _schedule_search(self, _event=None):
        if self.search_job is not None:
            self.after_cancel(self.search_job)
        self.search_job = self.after(300, self.load_requests)

    def clear_filters(self):
        self.search_entry.delete(0, "end")
        self.status_filter.set("ALL")
        self.group_filter.set("ALL")
        self.load_requests()

    def _update_summary(self):
        try:
            counts = staff_registration_request_counts()
        except Exception as error:
            print("Staff registration count error:", error)
            counts = {}

        for key, label in self.summary_labels.items():
            label.configure(text=str(counts.get(key, 0)))

    def _load_filtered_requests(self):
        selected_status = self.status_filter.get()
        database_status = selected_status

        if selected_status in {"AWAITING_FACE", "FACE_COMPLETED"}:
            database_status = "APPROVED"

        rows = get_staff_registration_requests(
            request_status=database_status,
            staff_group=self.group_filter.get(),
            keyword=self.search_entry.get().strip(),
            limit=500,
        )

        if selected_status == "AWAITING_FACE":
            rows = [
                row for row in rows
                if row["face_enrollment_status"] != "COMPLETED"
            ]
        elif selected_status == "FACE_COMPLETED":
            rows = [
                row for row in rows
                if row["face_enrollment_status"] == "COMPLETED"
            ]

        return rows

    def load_requests(self):
        self.search_job = None
        self.loaded_images.clear()

        for widget in self.request_container.winfo_children():
            widget.destroy()

        self._update_summary()

        try:
            requests = self._load_filtered_requests()
        except Exception as error:
            messagebox.showerror(
                "Request Loading Error",
                f"Unable to load staff registration requests.\n\n{error}",
            )
            return

        if not requests:
            ctk.CTkLabel(
                self.request_container,
                text="No staff registration requests match these filters.",
                font=("Segoe UI", 15),
                text_color="#9CA3AF",
            ).pack(pady=55)
            return

        for request in requests:
            self._create_request_card(request)

    # =====================================================
    # REQUEST CARDS
    # =====================================================

    @staticmethod
    def _status_color(status):
        return {
            "PENDING": "#F59E0B",
            "APPROVED": "#4F46E5",
            "REJECTED": "#EF4444",
            "CANCELLED": "#6B7280",
            "COMPLETED": "#22C55E",
            "IN_PROGRESS": "#A855F7",
            "FAILED": "#EF4444",
        }.get(status, "#9CA3AF")

    @staticmethod
    def _resolve_project_path(path):
        if not path:
            return ""
        try:
            return str(resolve_society_attachment(path, "staff_registration_upload"))
        except (PermissionError, FileNotFoundError, ValueError, OSError):
            return ""

    def _load_photo(self, path):
        resolved = self._resolve_project_path(path)
        if not resolved or not os.path.isfile(resolved):
            return None

        try:
            image = Image.open(resolved)
            staff_image = ctk.CTkImage(
                light_image=image,
                dark_image=image,
                size=(95, 95),
            )
            self.loaded_images.append(staff_image)
            return staff_image
        except Exception as error:
            print("Staff request photo error:", error)
            return None

    def _create_request_card(self, request):
        card = ctk.CTkFrame(
            self.request_container,
            **frame_style("card"),
        )
        card.pack(fill="x", padx=8, pady=7)

        photo = self._load_photo(request["photo_path"])
        if photo:
            ctk.CTkLabel(card, text="", image=photo).pack(
                side="left",
                padx=(14, 5),
                pady=14,
            )
        else:
            ctk.CTkLabel(
                card,
                text="",
                width=95,
                height=95,
                font=("Segoe UI Emoji", 42),
                fg_color=COLORS["surface_alt"],
                corner_radius=10,
            ).pack(side="left", padx=(14, 5), pady=14)

        details = ctk.CTkFrame(card, fg_color="transparent")
        details.pack(side="left", fill="both", expand=True, padx=12, pady=12)

        title_row = ctk.CTkFrame(details, fg_color="transparent")
        title_row.pack(fill="x")

        ctk.CTkLabel(
            title_row,
            text=f"{request['full_name']}  •  Request #{request['id']}",
            font=("Segoe UI", 17, "bold"),
        ).pack(side="left")

        ctk.CTkLabel(
            title_row,
            text=request["request_status"],
            font=("Segoe UI", 12, "bold"),
            text_color=self._status_color(request["request_status"]),
        ).pack(side="right", padx=8)

        group_text = request["staff_group"].replace("_", " ").title()
        info = (
            f"Group: {group_text}  |  Type: {request['staff_type']}\n"
            f"Phone: {request['phone']}  |  Email: {request['email'] or '-'}\n"
            f"Skills: {request['skills'] or '-'}\n"
            f"Address: {request['address'] or '-'}\n"
            f"Submitted: {request['submitted_time'] or '-'}"
        )

        ctk.CTkLabel(
            details,
            text=info,
            justify="left",
            anchor="w",
            font=("Segoe UI", 12),
        ).pack(fill="x", anchor="w", pady=(7, 3))

        face_status = request["face_enrollment_status"] or "NOT_STARTED"
        ctk.CTkLabel(
            details,
            text=f"Face Enrollment: {face_status.replace('_', ' ').title()}",
            font=("Segoe UI", 12, "bold"),
            text_color=self._status_color(face_status),
        ).pack(anchor="w", pady=(2, 0))

        if request["review_notes"]:
            ctk.CTkLabel(
                details,
                text=f"Manager Notes: {request['review_notes']}",
                justify="left",
                anchor="w",
                wraplength=680,
                text_color="#FBBF24",
            ).pack(fill="x", anchor="w", pady=(4, 0))

        actions = ctk.CTkFrame(card, fg_color="transparent", width=180)
        actions.pack(side="right", fill="y", padx=12, pady=12)

        if request["id_proof_path"]:
            ctk.CTkButton(
                actions,
                text="View ID Proof",
                width=150,
                height=32,
                fg_color="#4B5563",
                hover_color="#374151",
                command=lambda path=request["id_proof_path"]: self.open_document(path),
            ).pack(pady=3)

        if request["request_status"] == "PENDING":
            ctk.CTkButton(
                actions,
                text="Approve",
                width=150,
                height=34,
                fg_color="#15803D",
                hover_color="#166534",
                command=lambda item=request: self.approve_request(item),
            ).pack(pady=3)

            ctk.CTkButton(
                actions,
                text="Reject",
                width=150,
                height=34,
                fg_color="#DC2626",
                hover_color="#B91C1C",
                command=lambda item=request: self.reject_request(item),
            ).pack(pady=3)

        elif (
            request["request_status"] == "APPROVED"
            and face_status != "COMPLETED"
        ):
            button_text = (
                "Retry Face Capture"
                if face_status == "FAILED"
                else "Start Face Capture"
            )
            ctk.CTkButton(
                actions,
                text=button_text,
                width=150,
                height=36,
                fg_color="#0F172A",
                hover_color="#1E293B",
                command=lambda item=request: self.start_face_capture(item),
            ).pack(pady=3)

        elif face_status == "COMPLETED":
            ctk.CTkLabel(
                actions,
                text="Face Registered",
                font=("Segoe UI", 12, "bold"),
                text_color="#22C55E",
            ).pack(pady=8)

    # =====================================================
    # MANAGER ACTIONS
    # =====================================================

    def open_document(self, path):
        resolved = self._resolve_project_path(path)
        if not resolved or not os.path.isfile(resolved):
            messagebox.showerror("File Missing", "The selected document was not found.")
            return

        try:
            if os.name == "nt":
                os.startfile(resolved)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", resolved])
            else:
                subprocess.Popen(["xdg-open", resolved])
        except Exception as error:
            messagebox.showerror("Open File Error", str(error))

    def approve_request(self, request):
        if not self._require_manager():
            return

        confirmed = messagebox.askyesno(
            "Approve Staff Registration",
            (
                f"Approve {request['full_name']} as "
                f"{request['staff_type']}?\n\n"
                "A pending staff profile will be created. It will become "
                "active only after successful face enrollment."
            ),
        )
        if not confirmed:
            return

        notes = simpledialog.askstring(
            "Approval Notes",
            "Optional Manager notes:",
            parent=self,
        )

        try:
            result = approve_staff_registration_request(
                request_id=request["id"],
                manager_id=self.manager["id"],
                manager_name=self.manager["name"],
                review_notes=notes or "",
            )
        except Exception as error:
            messagebox.showerror(
                "Approval Failed",
                f"Unable to approve this request.\n\n{error}",
            )
            return

        messagebox.showinfo(
            "Request Approved",
            (
                f"The request was approved.\n"
                f"Profile ID: {result['profile_id']}\n\n"
                "Use Start Face Capture to complete enrollment."
            ),
        )
        self.load_requests()

    def reject_request(self, request):
        if not self._require_manager():
            return

        reason = simpledialog.askstring(
            "Reject Registration Request",
            f"Enter the rejection reason for {request['full_name']}:",
            parent=self,
        )
        if reason is None:
            return
        if not reason.strip():
            messagebox.showwarning(
                "Reason Required",
                "A rejection reason is required.",
            )
            return

        confirmed = messagebox.askyesno(
            "Confirm Rejection",
            "Reject this staff registration request?",
        )
        if not confirmed:
            return

        try:
            changed = reject_staff_registration_request(
                request_id=request["id"],
                manager_id=self.manager["id"],
                manager_name=self.manager["name"],
                review_notes=reason.strip(),
            )
        except Exception as error:
            messagebox.showerror("Rejection Failed", str(error))
            return

        if changed:
            messagebox.showinfo("Request Rejected", "The request was rejected.")
        else:
            messagebox.showwarning(
                "Request Changed",
                "This request is no longer pending.",
            )
        self.load_requests()

    # =====================================================
    # FACE CAPTURE
    # =====================================================

    def start_face_capture(self, request):
        if not self._require_manager():
            return
        if self.face_capture_running:
            messagebox.showwarning(
                "Face Capture Running",
                "Finish the current face capture before starting another.",
            )
            return
        if not os.path.isfile(CAPTURE_SCRIPT):
            messagebox.showerror(
                "Capture Script Missing",
                f"Could not find:\n{CAPTURE_SCRIPT}",
            )
            return
        if not request["approved_profile_id"]:
            messagebox.showerror(
                "Profile Missing",
                "Approve the request before starting face capture.",
            )
            return

        person_type = (
            "Security Staff"
            if request["staff_group"] == "SECURITY"
            else "Service Staff"
        )
        profile_id = request["approved_profile_id"]

        confirmed = messagebox.askyesno(
            "Start Face Enrollment",
            (
                f"Start camera enrollment for {request['full_name']}?\n\n"
                "The applicant should stand in front of the camera and "
                "follow the on-screen directions."
            ),
        )
        if not confirmed:
            return

        try:
            started = mark_staff_face_enrollment_started(request["id"])
        except Exception as error:
            messagebox.showerror("Enrollment Error", str(error))
            return

        if not started:
            messagebox.showwarning(
                "Enrollment Unavailable",
                "This request is not ready for face enrollment.",
            )
            self.load_requests()
            return

        self.face_capture_running = True
        self.load_requests()

        try:
            self.face_capture_process = subprocess.Popen(
                [
                    sys.executable,
                    CAPTURE_SCRIPT,
                    person_type,
                    str(profile_id),
                    request["full_name"],
                ],
                cwd=PROJECT_ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            self.face_capture_context = (request, person_type, profile_id)
            self.after(500, self._poll_face_capture)

        except Exception as error:
            self.face_capture_running = False
            self.face_capture_process = None
            self.face_capture_context = None
            try:
                mark_staff_face_enrollment_failed(request["id"], str(error))
            except Exception as database_error:
                print("Face enrollment failure logging error:", database_error)
            messagebox.showerror("Face Enrollment Error", str(error))
            self.load_requests()

    def _poll_face_capture(self):
        process = self.face_capture_process
        context = self.face_capture_context

        if process is None or context is None:
            self.face_capture_running = False
            return

        if process.poll() is None:
            self.after(500, self._poll_face_capture)
            return

        request, person_type, profile_id = context
        output, _unused = process.communicate()
        return_code = process.returncode

        self.face_capture_process = None
        self.face_capture_context = None

        try:
            safe_type = person_type.replace(" ", "")
            face_folder = os.path.join(
                "dataset",
                f"{safe_type}_{profile_id}",
            )

            if return_code == 0:
                result = complete_staff_face_enrollment(
                    request["id"],
                    face_folder,
                )
                self._start_model_training(request, result)
            else:
                output = (output or "").strip()
                detail = output[-1000:] if output else "Face capture was incomplete."
                mark_staff_face_enrollment_failed(request["id"], detail)
                self._finish_face_capture(False, request, None, detail)

        except Exception as error:
            try:
                mark_staff_face_enrollment_failed(request["id"], str(error))
            except Exception as database_error:
                print("Face enrollment failure logging error:", database_error)
            self._finish_face_capture(False, request, None, str(error))

    def _start_model_training(self, request, enrollment_result):
        """Retrain the unified model after a staff face is registered."""

        if not os.path.isfile(TRAIN_SCRIPT):
            self._finish_face_capture(
                False,
                request,
                enrollment_result,
                (
                    "Face images were registered, but train_model.py was "
                    f"not found at:\n{TRAIN_SCRIPT}"
                ),
            )
            return

        try:
            self.model_training_process = subprocess.Popen(
                [sys.executable, TRAIN_SCRIPT],
                cwd=PROJECT_ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
            )
            self.model_training_context = (
                request,
                enrollment_result,
            )
            self.after(500, self._poll_model_training)

        except Exception as error:
            self.model_training_process = None
            self.model_training_context = None
            self._finish_face_capture(
                False,
                request,
                enrollment_result,
                f"Face images were registered, but model training failed: {error}",
            )

    def _poll_model_training(self):
        process = self.model_training_process
        context = self.model_training_context

        if process is None or context is None:
            self.face_capture_running = False
            return

        if process.poll() is None:
            self.after(500, self._poll_model_training)
            return

        request, enrollment_result = context
        output, _unused = process.communicate()
        return_code = process.returncode

        self.model_training_process = None
        self.model_training_context = None

        if return_code == 0:
            self._finish_face_capture(
                True,
                request,
                enrollment_result,
                "",
            )
            return

        output = (output or "").strip()
        detail = output[-1500:] if output else "The training process failed."
        self._finish_face_capture(
            False,
            request,
            enrollment_result,
            detail,
        )

    def _finish_face_capture(self, success, request, result, detail):
        self.face_capture_running = False

        if success:
            messagebox.showinfo(
                "Staff Face Registration Completed",
                (
                    f"Face registration completed for {request['full_name']}.\n"
                    f"Profile ID: {result['profile_id']}\n"
                    f"Dataset: {result['face_folder']}\n\n"
                    "The unified face-recognition model was trained successfully.\n"
                    "The profile is ready for account creation."
                ),
            )
        else:
            if result is not None:
                messagebox.showerror(
                    "Model Training Failed",
                    (
                        "The face dataset was saved and the staff profile was "
                        "registered, but the recognition model could not be "
                        f"updated.\n\n{detail}\n\n"
                        "Run python train_model.py before using face entry."
                    ),
                )
            else:
                messagebox.showerror(
                    "Face Enrollment Incomplete",
                    (
                        "Face capture did not complete successfully. The Manager "
                        f"can retry it.\n\n{detail}"
                    ),
                )

        self.load_requests()


# ==========================================================
# PUBLIC PAGE FUNCTION
# ==========================================================

def show_staff_registration_requests(
    main_frame,
    manager_session,
    back_callback=None,
):
    """Clear main_frame and display Manager registration review."""

    for widget in main_frame.winfo_children():
        widget.destroy()

    page = StaffRegistrationRequestsPage(
        main_frame,
        manager_session=manager_session,
        back_callback=back_callback,
    )
    page.pack(fill="both", expand=True)
    return page


# Compatibility aliases for Manager navigation modules.
SocietyStaffRegistrationRequestsPage = StaffRegistrationRequestsPage
show_society_staff_registration_requests = show_staff_registration_requests
show_staff_requests = show_staff_registration_requests
