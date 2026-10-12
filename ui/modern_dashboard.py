"""Manager-facing dashboard for Sentinel AI Smart Society.

Project destination:
    ui/modern_dashboard.py

The public ``refresh`` interface remains compatible with main.py.
"""

from datetime import datetime

import customtkinter as ctk

from database.create_database import get_connection
from database.report_scope import report_condition
from ui.analytics import Analytics
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


class ModernDashboard(ctk.CTkFrame):

    def __init__(self, parent):
        super().__init__(parent)

        self.configure(fg_color="transparent")
        self._last_activity_rows = []

        self.title_frame = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )
        self.title_frame.pack(
            fill="x",
            padx=20,
            pady=(12, 6)
        )

        ctk.CTkLabel(
            self.title_frame,
            text="🛡️ Society Manager Dashboard",
            font=FONTS["page_title"],
            text_color=COLORS["text"]
        ).pack(side="left")

        self.updated_label = ctk.CTkLabel(
            self.title_frame,
            text="Last updated: --",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"]
        )
        self.updated_label.pack(side="right", padx=5)

        ctk.CTkLabel(
            self,
            text=(
                "Live operational overview of residents, visitors, "
                "security and pending management work"
            ),
            font=FONTS["body"],
            text_color=COLORS["text_muted"]
        ).pack(anchor="w", padx=24, pady=(0, 8))

        # ==================================================
        # PRIMARY SUMMARY CARDS
        # ==================================================

        self.cards_frame = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )
        self.cards_frame.pack(
            fill="x",
            padx=20,
            pady=(3, 8)
        )

        self.residents_label = self.create_card(
            self.cards_frame,
            "🏠 Residents",
            0,
            COLORS["info"]
        )

        self.visitors_label = self.create_card(
            self.cards_frame,
            "🚶 Visitors",
            0,
            COLORS["success"]
        )

        self.alerts_label = self.create_card(
            self.cards_frame,
            "🚨 Open Alerts",
            0,
            COLORS["danger"]
        )

        self.unknown_label = self.create_card(
            self.cards_frame,
            "❓ Unknown",
            0,
            COLORS["warning"]
        )

        # ==================================================
        # MANAGER OPERATIONAL SUMMARY
        # ==================================================

        self.operations_frame = ctk.CTkFrame(self, **frame_style("card"))
        self.operations_frame.pack(
            fill="x",
            padx=24,
            pady=(4, 8)
        )

        ctk.CTkLabel(
            self.operations_frame,
            text="⚙️ Manager Action Centre",
            font=FONTS["section_title"],
            text_color=COLORS["text"]
        ).pack(anchor="w", padx=15, pady=(10, 6))

        operation_cards = ctk.CTkFrame(
            self.operations_frame,
            fg_color="transparent"
        )
        operation_cards.pack(fill="x", padx=10, pady=(0, 10))

        self.operation_labels = {}

        operation_definitions = [
            (
                "VISITORS_INSIDE",
                "🚪 Inside",
                "#22C55E"
            ),
            (
                "VISITOR_REQUESTS",
                "📨 Visitor Requests",
                "#3B82F6"
            ),
            (
                "PROFILE_REQUESTS",
                "📝 Profile Requests",
                "#8B5CF6"
            ),
            (
                "STAFF_ON_DUTY",
                "👮 Staff on Duty",
                "#06B6D4"
            ),
            (
                "ACTIVE_INCIDENTS",
                "⚠️ Incidents",
                "#F97316"
            ),
            (
                "ACTIVE_PATROLS",
                "🚶 Patrols",
                "#EAB308"
            ),
            (
                "SOCIETY_STAFF_INSIDE",
                "👷 Staff Inside",
                "#14B8A6"
            ),
            (
                "ACTIVE_WORK_ORDERS",
                "🛠 Active Work",
                "#A855F7"
            ),
            (
                "WORK_AWAITING_RESIDENT",
                "🏠 Resident Review",
                "#F59E0B"
            ),
            (
                "WORK_AWAITING_APPROVAL",
                "✅ Work Approval",
                "#F43F5E"
            )
        ]

        for index, (key, title, color) in enumerate(
            operation_definitions
        ):
            grid_row = index // 3
            grid_column = index % 3
            operation_cards.grid_columnconfigure(
                grid_column,
                weight=1
            )

            item = ctk.CTkFrame(operation_cards, **frame_style("subtle"))
            item.grid(
                row=grid_row,
                column=grid_column,
                sticky="ew",
                padx=4,
                pady=4
            )

            ctk.CTkLabel(
                item,
                text=title,
                font=FONTS["caption"],
                text_color=COLORS["text_secondary"]
            ).pack(pady=(8, 1))

            value_label = ctk.CTkLabel(
                item,
                text="0",
                font=("Segoe UI", 21, "bold"),
                text_color=color
            )
            value_label.pack(pady=(0, 8))

            self.operation_labels[key] = value_label

        # ==================================================
        # ANALYTICS AND LIVE ACTIVITY
        # ==================================================

        self.middle_frame = ctk.CTkFrame(
            self,
            fg_color="transparent"
        )
        self.middle_frame.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=(5, 15)
        )

        self.analytics_frame = ctk.CTkFrame(
            self.middle_frame,
            width=420,
            height=450,
            **frame_style("card")
        )
        self.analytics_frame.pack_propagate(False)
        self.analytics_frame.pack(
            side="left",
            fill="both",
            expand=True,
            padx=(0, 5)
        )

        self.activity_frame = ctk.CTkFrame(self.middle_frame, **frame_style("card"))
        self.activity_frame.pack(
            side="right",
            fill="both",
            expand=True,
            padx=(5, 0)
        )

        ctk.CTkLabel(
            self.analytics_frame,
            text="📊 Society Analytics",
            font=FONTS["section_title"],
            text_color=COLORS["text"]
        ).pack(pady=(12, 5))

        activity_header = ctk.CTkFrame(
            self.activity_frame,
            fg_color="transparent"
        )
        activity_header.pack(
            fill="x",
            padx=12,
            pady=(10, 2)
        )

        ctk.CTkLabel(
            activity_header,
            text="📢 Live Entry / Exit Activity",
            font=FONTS["section_title"],
            text_color=COLORS["text"]
        ).pack(side="left")

        self.activity_count_label = ctk.CTkLabel(
            activity_header,
            text="0 records",
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["info"]
        )
        self.activity_count_label.pack(side="right")

        self.analytics = Analytics(
            self.analytics_frame
        )
        self.analytics.pack(
            fill="both",
            expand=True
        )

        self.activity_body = ctk.CTkScrollableFrame(
            self.activity_frame,
            height=500
        )
        self.activity_body.pack(
            fill="both",
            expand=True,
            padx=10,
            pady=10
        )
        apply_button_consistency(self)

    # ======================================================
    # CARD CREATOR
    # ======================================================

    def create_card(
        self,
        parent,
        title,
        value,
        color
    ):

        card = ctk.CTkFrame(
            parent,
            width=140,
            height=108,
            **frame_style("card")
        )

        card.pack(
            side="left",
            padx=5,
            pady=6,
            expand=True,
            fill="x"
        )
        card.pack_propagate(False)

        title_lbl = ctk.CTkLabel(
            card,
            text=title,
            font=FONTS["card_title"],
            text_color=COLORS["text_secondary"]
        )
        title_lbl.pack(pady=(13, 3))

        value_lbl = ctk.CTkLabel(
            card,
            text=str(value),
            font=("Segoe UI", 32, "bold"),
            text_color=color
        )
        value_lbl.pack()

        return value_lbl

    # ======================================================
    # SAFE DATABASE HELPERS
    # ======================================================

    @staticmethod
    def _table_exists(cursor, table_name):
        cursor.execute(
            """
            SELECT 1
            FROM sqlite_master
            WHERE type = 'table'
              AND name = ?
            LIMIT 1
            """,
            (table_name,)
        )

        return cursor.fetchone() is not None

    @staticmethod
    def _table_columns(cursor, table_name):
        cursor.execute(
            f"PRAGMA table_info({table_name})"
        )

        return {
            row[1]
            for row in cursor.fetchall()
        }

    def _safe_count(
        self,
        cursor,
        table_name,
        where_clause="",
        parameters=(),
        required_columns=()
    ):
        """Return zero when an optional module/table is unavailable."""

        if not self._table_exists(
            cursor,
            table_name
        ):
            return 0

        columns = self._table_columns(
            cursor,
            table_name
        )

        if not set(required_columns).issubset(columns):
            return 0

        query = f"SELECT COUNT(*) FROM {table_name} WHERE {report_condition(cursor.connection, table_name)}"

        if where_clause:
            query += f" AND ({where_clause})"

        cursor.execute(
            query,
            parameters
        )

        row = cursor.fetchone()

        return int(
            row[0] or 0
        ) if row else 0

    def get_manager_summary(self):
        """Load optional Manager statistics without breaking the UI."""

        summary = {
            "VISITORS_INSIDE": 0,
            "VISITOR_REQUESTS": 0,
            "PROFILE_REQUESTS": 0,
            "STAFF_ON_DUTY": 0,
            "ACTIVE_INCIDENTS": 0,
            "ACTIVE_PATROLS": 0,
            "SOCIETY_STAFF_INSIDE": 0,
            "ACTIVE_WORK_ORDERS": 0,
            "WORK_AWAITING_RESIDENT": 0,
            "WORK_AWAITING_APPROVAL": 0
        }

        conn = get_connection()
        cursor = conn.cursor()

        try:
            conn.execute("BEGIN")
            summary["VISITORS_INSIDE"] = self._safe_count(
                cursor,
                "visit_logs",
                "LOWER(status) IN ('in', 'inside') "
                "AND exit_time IS NULL",
                required_columns=(
                    "status",
                    "exit_time"
                )
            )

            summary["VISITOR_REQUESTS"] = self._safe_count(
                cursor,
                "visitor_visit_requests",
                "UPPER(approval_status) = 'PENDING'",
                required_columns=(
                    "approval_status",
                )
            )

            summary["PROFILE_REQUESTS"] = self._safe_count(
                cursor,
                "resident_update_requests",
                "UPPER(request_status) = 'PENDING'",
                required_columns=(
                    "request_status",
                )
            )

            # Different earlier versions used either shift_status or status.
            if self._table_exists(
                cursor,
                "security_staff_shifts"
            ):
                shift_columns = self._table_columns(
                    cursor,
                    "security_staff_shifts"
                )

                shift_status_column = None

                if "shift_status" in shift_columns:
                    shift_status_column = "shift_status"
                elif "status" in shift_columns:
                    shift_status_column = "status"

                if shift_status_column:
                    summary["STAFF_ON_DUTY"] = self._safe_count(
                        cursor,
                        "security_staff_shifts",
                        f"UPPER({shift_status_column}) "
                        "IN ('ON_DUTY', 'CHECKED_IN', 'IN_PROGRESS')",
                        required_columns=(
                            shift_status_column,
                        )
                    )

            # Incident table names/status names are handled defensively.
            for incident_table in (
                "security_incidents",
                "incidents"
            ):
                if not self._table_exists(
                    cursor,
                    incident_table
                ):
                    continue

                incident_columns = self._table_columns(
                    cursor,
                    incident_table
                )

                if "incident_status" in incident_columns:
                    status_column = "incident_status"
                elif "status" in incident_columns:
                    status_column = "status"
                else:
                    continue

                summary["ACTIVE_INCIDENTS"] = self._safe_count(
                    cursor,
                    incident_table,
                    f"UPPER({status_column}) NOT IN "
                    "('RESOLVED', 'CLOSED', 'CANCELLED')",
                    required_columns=(
                        status_column,
                    )
                )
                break

            # Patrol assignments created by the Patrol Management module.
            if self._table_exists(
                cursor,
                "patrol_assignments"
            ):
                patrol_columns = self._table_columns(
                    cursor,
                    "patrol_assignments"
                )

                if "patrol_status" in patrol_columns:
                    patrol_status_column = "patrol_status"
                elif "status" in patrol_columns:
                    patrol_status_column = "status"
                else:
                    patrol_status_column = None

                if patrol_status_column:
                    summary["ACTIVE_PATROLS"] = self._safe_count(
                        cursor,
                        "patrol_assignments",
                        f"UPPER({patrol_status_column}) "
                        "IN ('ASSIGNED', 'IN_PROGRESS', 'STARTED')",
                        required_columns=(
                            patrol_status_column,
                        )
                    )

            summary["SOCIETY_STAFF_INSIDE"] = self._safe_count(
                cursor,
                "service_staff_visit_sessions",
                "UPPER(COALESCE(status, 'INSIDE')) = 'INSIDE' "
                "AND exit_time IS NULL",
                required_columns=("status", "exit_time")
            )

            summary["ACTIVE_WORK_ORDERS"] = self._safe_count(
                cursor,
                "service_work_orders",
                "UPPER(COALESCE(status, 'ASSIGNED')) IN ("
                "'ASSIGNED', 'ACCEPTED', 'AT_FLAT', 'IN_PROGRESS', "
                "'SUBMITTED', 'REWORK_REQUIRED')",
                required_columns=("status",)
            )

            summary["WORK_AWAITING_RESIDENT"] = self._safe_count(
                cursor,
                "service_work_orders",
                "UPPER(COALESCE(status, '')) = 'SUBMITTED' "
                "AND UPPER(COALESCE(resident_confirmation, 'PENDING')) "
                "= 'PENDING'",
                required_columns=(
                    "status",
                    "resident_confirmation",
                )
            )

            summary["WORK_AWAITING_APPROVAL"] = self._safe_count(
                cursor,
                "service_work_orders",
                "UPPER(COALESCE(status, '')) = 'SUBMITTED' "
                "AND UPPER(COALESCE(resident_confirmation, 'PENDING')) "
                "= 'CONFIRMED' "
                "AND UPPER(COALESCE(manager_approval, 'PENDING')) "
                "= 'PENDING'",
                required_columns=(
                    "status",
                    "resident_confirmation",
                    "manager_approval",
                )
            )

        except Exception as error:
            print(
                "Manager dashboard summary error:",
                error
            )

        finally:
            conn.close()

        return summary

    # ======================================================
    # REFRESH DASHBOARD
    # ======================================================

    def update_cards(
        self,
        residents,
        visitors,
        alerts,
        unknown
    ):
        self.residents_label.configure(
            text=str(residents)
        )
        self.visitors_label.configure(
            text=str(visitors)
        )
        self.alerts_label.configure(
            text=str(alerts)
        )
        self.unknown_label.configure(
            text=str(unknown)
        )

    def update_manager_summary(self):
        summary = self.get_manager_summary()

        for key, label in self.operation_labels.items():
            label.configure(
                text=str(
                    summary.get(key, 0)
                )
            )

    def refresh(
        self,
        residents,
        visitors,
        alerts,
        unknown,
        activity_rows
    ):
        """Refresh data while preserving the existing main.py contract."""

        self.update_cards(
            residents,
            visitors,
            alerts,
            unknown
        )

        self.update_manager_summary()

        try:
            self.analytics.refresh()
        except Exception as error:
            print(
                "Dashboard analytics refresh error:",
                error
            )

        self._last_activity_rows = list(
            activity_rows or []
        )

        self.updated_label.configure(
            text=(
                "Last updated: "
                + datetime.now().strftime(
                    "%d %b %Y, %I:%M:%S %p"
                )
            )
        )

        self._render_activity(
            self._last_activity_rows
        )

    # ======================================================
    # LIVE ACTIVITY
    # ======================================================

    def _render_activity(self, activity_rows):
        for widget in self.activity_body.winfo_children():
            widget.destroy()

        count = len(activity_rows)
        self.activity_count_label.configure(
            text=(
                f"{count} record"
                if count == 1
                else f"{count} records"
            )
        )

        if count == 0:
            ctk.CTkLabel(
                self.activity_body,
                text=(
                    "📭\n\nNo Recent Activity\n"
                    "New entry and exit records will appear here."
                ),
                font=("Segoe UI", 15),
                justify="center",
                text_color="#A3A3A3"
            ).pack(pady=45)

            return

        for row in activity_rows:
            # Existing main.py supplies six values. A defensive check keeps
            # one malformed legacy record from breaking the entire page.
            if len(row) < 6:
                continue

            (
                person_name,
                person_type,
                status,
                flat_number,
                entry_time,
                exit_time
            ) = row[:6]

            normalised_status = str(
                status or ""
            ).upper()

            if normalised_status in (
                "IN",
                "INSIDE"
            ):
                activity_time = entry_time
                color = "#2ECC71"
                icon = "🟢"
                direction = "Entry"
            else:
                activity_time = exit_time or entry_time
                color = "#E74C3C"
                icon = "🔴"
                direction = "Exit"

            card = ctk.CTkFrame(
                self.activity_body,
                fg_color="#2a2a2a",
                corner_radius=12,
                border_width=1,
                border_color="#383838"
            )
            card.pack(
                fill="x",
                pady=6,
                padx=5
            )

            left = ctk.CTkFrame(
                card,
                width=7,
                fg_color=color,
                corner_radius=5
            )
            left.pack(
                side="left",
                fill="y",
                padx=(0, 8)
            )

            info = ctk.CTkFrame(
                card,
                fg_color="transparent"
            )
            info.pack(
                fill="both",
                expand=True,
                padx=8,
                pady=8
            )

            top_row = ctk.CTkFrame(
                info,
                fg_color="transparent"
            )
            top_row.pack(fill="x")

            ctk.CTkLabel(
                top_row,
                text=f"{icon} {person_name or 'Unknown'}",
                font=("Segoe UI", 15, "bold")
            ).pack(side="left")

            ctk.CTkLabel(
                top_row,
                text=direction,
                text_color=color,
                font=("Segoe UI", 12, "bold")
            ).pack(side="right")

            ctk.CTkLabel(
                info,
                text=(
                    f"{person_type or '-'}  •  "
                    f"Flat {flat_number or '-'}"
                ),
                font=("Segoe UI", 12),
                text_color="#D1D5DB"
            ).pack(anchor="w", pady=(2, 0))

            ctk.CTkLabel(
                info,
                text=(
                    str(activity_time)
                    if activity_time
                    else "Time unavailable"
                ),
                font=("Segoe UI", 11),
                text_color="#9CA3AF"
            ).pack(anchor="w", pady=(2, 0))
