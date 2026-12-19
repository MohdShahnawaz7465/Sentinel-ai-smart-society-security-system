"""Manager-facing dashboard for Sentinel AI Smart Society.

Upstream White SaaS design: Clean light slate canvas, crisp white cards,
hairline borders, uniform responsive grids, and scrollable container so
nothing ever clips or overflows on standard laptop screens.
The public ``refresh`` interface remains fully compatible with main.py.
"""

from __future__ import annotations

from datetime import datetime
import customtkinter as ctk

from database.create_database import get_connection
from database.report_scope import report_condition
from ui.analytics import Analytics
from ui.theme import COLORS, FONTS, SIZES, apply_button_consistency, frame_style


class ModernDashboard(ctk.CTkFrame):

    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")
        self._last_activity_rows = []

        # Outer scrollable body prevents vertical overflow on 768p/800p screens
        self.scroll_body = ctk.CTkScrollableFrame(
            self,
            fg_color="transparent",
            corner_radius=0,
            scrollbar_button_color=COLORS["border"],
            scrollbar_button_hover_color=COLORS["text_muted"],
        )
        self.scroll_body.pack(fill="both", expand=True, padx=4, pady=4)

        # ==================================================
        # HEADER BAR
        # ==================================================
        self.title_frame = ctk.CTkFrame(self.scroll_body, fg_color="transparent")
        self.title_frame.pack(fill="x", padx=16, pady=(10, 4))

        title_box = ctk.CTkFrame(self.title_frame, fg_color="transparent")
        title_box.pack(side="left")

        ctk.CTkLabel(
            title_box,
            text="Society Command Center",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
            anchor="w",
        ).pack(anchor="w")

        ctk.CTkLabel(
            title_box,
            text="Live operational monitoring across residents, visitors, staff, and gate incidents",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).pack(anchor="w", pady=(2, 0))

        # Status badge & Last updated (Right)
        right_status = ctk.CTkFrame(self.title_frame, fg_color="transparent")
        right_status.pack(side="right")

        live_pill = ctk.CTkFrame(
            right_status,
            fg_color=COLORS["success_bg"],
            corner_radius=8,
            border_width=1,
            border_color=COLORS["success"],
        )
        live_pill.pack(side="right", padx=(8, 0))

        ctk.CTkLabel(
            live_pill,
            text=" ● SYSTEM ACTIVE ",
            font=FONTS["badge"],
            text_color=COLORS["success_soft"],
        ).pack(padx=8, pady=4)

        self.updated_label = ctk.CTkLabel(
            right_status,
            text="Last updated: --",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
        )
        self.updated_label.pack(side="right")

        # ==================================================
        # PRIMARY SUMMARY CARDS (4 UNIFORM KPI TILES)
        # ==================================================
        self.cards_frame = ctk.CTkFrame(self.scroll_body, fg_color="transparent")
        self.cards_frame.pack(fill="x", padx=16, pady=(8, 10))
        for col_idx in range(4):
            self.cards_frame.grid_columnconfigure(col_idx, weight=1, uniform="kpi")

        self.residents_label = self.create_card(
            self.cards_frame,
            "TOTAL RESIDENTS",
            0,
            COLORS["primary"],
            "Verified flats & members",
            column=0,
        )

        self.visitors_label = self.create_card(
            self.cards_frame,
            "VISITOR REGISTRY",
            0,
            COLORS["resident"],
            "Total recorded guests",
            column=1,
        )

        self.alerts_label = self.create_card(
            self.cards_frame,
            "SECURITY ALERTS",
            0,
            COLORS["danger"],
            "Active gate & SOS flags",
            column=2,
        )

        self.unknown_label = self.create_card(
            self.cards_frame,
            "UNKNOWN FACES",
            0,
            COLORS["warning"],
            "Unrecognized detections",
            column=3,
        )

        # ==================================================
        # MANAGER OPERATIONAL SUMMARY (ACTION CENTRE)
        # ==================================================
        self.operations_frame = ctk.CTkFrame(
            self.scroll_body,
            fg_color=COLORS["card"],
            corner_radius=SIZES["card_corner"],
            border_width=1,
            border_color=COLORS["border"],
        )
        self.operations_frame.pack(fill="x", padx=16, pady=(0, 12))

        op_header = ctk.CTkFrame(self.operations_frame, fg_color="transparent")
        op_header.pack(fill="x", padx=16, pady=(10, 6))

        ctk.CTkLabel(
            op_header,
            text="Operational Overview",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(side="left")

        ctk.CTkLabel(
            op_header,
            text="Real-time gate counts, patrol shifts & pending approvals",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
        ).pack(side="left", padx=(12, 0))

        operation_cards = ctk.CTkFrame(self.operations_frame, fg_color="transparent")
        operation_cards.pack(fill="x", padx=12, pady=(0, 12))
        for col_idx in range(5):
            operation_cards.grid_columnconfigure(col_idx, weight=1, uniform="op")

        self.operation_labels = {}

        operation_definitions = [
            ("VISITORS_INSIDE", "Visitors Inside", COLORS["success"]),
            ("VISITOR_REQUESTS", "Visitor Requests", COLORS["primary"]),
            ("PROFILE_REQUESTS", "Profile Updates", COLORS["info"]),
            ("STAFF_ON_DUTY", "Guards on Duty", COLORS["success"]),
            ("ACTIVE_INCIDENTS", "Active Incidents", COLORS["danger"]),
            ("ACTIVE_PATROLS", "Active Patrols", COLORS["warning"]),
            ("SOCIETY_STAFF_INSIDE", "Staff Inside", COLORS["resident"]),
            ("ACTIVE_WORK_ORDERS", "Work Orders", COLORS["primary_soft"]),
            ("WORK_AWAITING_RESIDENT", "Resident Review", COLORS["warning"]),
            ("WORK_AWAITING_APPROVAL", "Pending Approval", COLORS["info"]),
        ]

        for index, (key, title, dot_color) in enumerate(operation_definitions):
            grid_row = index // 5
            grid_column = index % 5

            item = ctk.CTkFrame(
                operation_cards,
                fg_color=COLORS["surface_alt"],
                corner_radius=8,
                border_width=1,
                border_color=COLORS["border_soft"],
                height=68,
            )
            item.grid(row=grid_row, column=grid_column, sticky="ew", padx=4, pady=4)
            item.pack_propagate(False)

            top_item = ctk.CTkFrame(item, fg_color="transparent")
            top_item.pack(fill="x", padx=10, pady=(6, 1))

            ctk.CTkLabel(
                top_item,
                text=title,
                font=FONTS["caption"],
                text_color=COLORS["text_secondary"],
            ).pack(side="left")

            dot = ctk.CTkFrame(
                top_item,
                width=6,
                height=6,
                corner_radius=3,
                fg_color=dot_color,
            )
            dot.pack(side="right")
            dot.pack_propagate(False)

            value_label = ctk.CTkLabel(
                item,
                text="0",
                font=("Segoe UI", 18, "bold"),
                text_color=COLORS["text"],
                anchor="w",
            )
            value_label.pack(fill="x", padx=10, pady=(0, 6))

            self.operation_labels[key] = value_label

        # ==================================================
        # ANALYTICS AND LIVE ACTIVITY (UNIFORM 50/50 GRID)
        # ==================================================
        self.middle_frame = ctk.CTkFrame(self.scroll_body, fg_color="transparent")
        self.middle_frame.pack(fill="x", padx=16, pady=(0, 14))
        self.middle_frame.grid_columnconfigure(0, weight=1, uniform="mid")
        self.middle_frame.grid_columnconfigure(1, weight=1, uniform="mid")

        self.analytics_frame = ctk.CTkFrame(
            self.middle_frame,
            fg_color=COLORS["card"],
            corner_radius=SIZES["card_corner"],
            border_width=1,
            border_color=COLORS["border"],
            height=370,
        )
        self.analytics_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.analytics_frame.pack_propagate(False)

        self.activity_frame = ctk.CTkFrame(
            self.middle_frame,
            fg_color=COLORS["card"],
            corner_radius=SIZES["card_corner"],
            border_width=1,
            border_color=COLORS["border"],
            height=370,
        )
        self.activity_frame.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        self.activity_frame.pack_propagate(False)

        # Analytics Card Header
        analytics_header = ctk.CTkFrame(self.analytics_frame, fg_color="transparent")
        analytics_header.pack(fill="x", padx=16, pady=(12, 6))

        ctk.CTkLabel(
            analytics_header,
            text="Security Analytics",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(side="left")

        self.analytics = Analytics(self.analytics_frame)
        self.analytics.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        # Activity Card Header
        activity_header = ctk.CTkFrame(self.activity_frame, fg_color="transparent")
        activity_header.pack(fill="x", padx=16, pady=(12, 6))

        ctk.CTkLabel(
            activity_header,
            text="Live Gate Activity",
            font=FONTS["section_title"],
            text_color=COLORS["text"],
        ).pack(side="left")

        self.activity_count_label = ctk.CTkLabel(
            activity_header,
            text="0 events",
            font=FONTS["caption_bold"],
            text_color=COLORS["primary_soft"],
        )
        self.activity_count_label.pack(side="right")

        self.activity_body = ctk.CTkScrollableFrame(
            self.activity_frame,
            fg_color="transparent",
            scrollbar_button_color=COLORS["border"],
            scrollbar_button_hover_color=COLORS["card_hover"],
        )
        self.activity_body.pack(fill="both", expand=True, padx=12, pady=(0, 12))

        apply_button_consistency(self)

    # ======================================================
    # KPI CARD CREATOR
    # ======================================================
    def create_card(self, parent, title, value, color, subtitle="", column=None):
        card = ctk.CTkFrame(
            parent,
            fg_color=COLORS["card"],
            corner_radius=SIZES["card_corner"],
            border_width=1,
            border_color=COLORS["border"],
            height=96,
        )
        if column is not None:
            card.grid(row=0, column=column, padx=5, pady=4, sticky="ew")
        else:
            card.pack(side="left", padx=5, pady=4, expand=True, fill="x")
        card.pack_propagate(False)

        top_row = ctk.CTkFrame(card, fg_color="transparent")
        top_row.pack(fill="x", padx=16, pady=(12, 2))

        ctk.CTkLabel(
            top_row,
            text=title,
            font=FONTS["card_title"],
            text_color=COLORS["text_secondary"],
            anchor="w",
        ).pack(side="left")

        dot = ctk.CTkFrame(
            top_row,
            width=8,
            height=8,
            corner_radius=4,
            fg_color=color,
        )
        dot.pack(side="right")
        dot.pack_propagate(False)

        value_lbl = ctk.CTkLabel(
            card,
            text=str(value),
            font=("Segoe UI", 24, "bold"),
            text_color=COLORS["text"],
            anchor="w",
        )
        value_lbl.pack(fill="x", padx=16, pady=(1, 2))

        if subtitle:
            ctk.CTkLabel(
                card,
                text=subtitle,
                font=FONTS["caption"],
                text_color=COLORS["text_muted"],
                anchor="w",
            ).pack(fill="x", padx=16, pady=(0, 8))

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
            (table_name,),
        )
        return cursor.fetchone() is not None

    @staticmethod
    def _table_columns(cursor, table_name):
        cursor.execute(f"PRAGMA table_info({table_name})")
        return {row[1] for row in cursor.fetchall()}

    def _safe_count(self, cursor, table_name, where_clause="", parameters=(), required_columns=()):
        if not self._table_exists(cursor, table_name):
            return 0

        columns = self._table_columns(cursor, table_name)
        if not set(required_columns).issubset(columns):
            return 0

        query = f"SELECT COUNT(*) FROM {table_name} WHERE {report_condition(cursor.connection, table_name)}"
        if where_clause:
            query += f" AND ({where_clause})"

        cursor.execute(query, parameters)
        row = cursor.fetchone()
        return int(row[0] or 0) if row else 0

    def get_manager_summary(self):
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
            "WORK_AWAITING_APPROVAL": 0,
        }

        conn = get_connection()
        cursor = conn.cursor()

        try:
            conn.execute("BEGIN")
            summary["VISITORS_INSIDE"] = self._safe_count(
                cursor,
                "visit_logs",
                "LOWER(status) IN ('in', 'inside') AND exit_time IS NULL",
                required_columns=("status", "exit_time"),
            )

            summary["VISITOR_REQUESTS"] = self._safe_count(
                cursor,
                "visitor_visit_requests",
                "UPPER(approval_status) = 'PENDING'",
                required_columns=("approval_status",),
            )

            summary["PROFILE_REQUESTS"] = self._safe_count(
                cursor,
                "resident_update_requests",
                "UPPER(request_status) = 'PENDING'",
                required_columns=("request_status",),
            )

            if self._table_exists(cursor, "security_staff_shifts"):
                shift_columns = self._table_columns(cursor, "security_staff_shifts")
                shift_status_column = None
                if "shift_status" in shift_columns:
                    shift_status_column = "shift_status"
                elif "status" in shift_columns:
                    shift_status_column = "status"

                if shift_status_column:
                    summary["STAFF_ON_DUTY"] = self._safe_count(
                        cursor,
                        "security_staff_shifts",
                        f"UPPER({shift_status_column}) IN ('ON_DUTY', 'CHECKED_IN', 'IN_PROGRESS')",
                        required_columns=(shift_status_column,),
                    )

            summary["ACTIVE_INCIDENTS"] = self._safe_count(
                cursor,
                "security_incidents",
                "UPPER(incident_status) IN ('OPEN', 'REPORTED', 'INVESTIGATING', 'IN_PROGRESS')",
                required_columns=("incident_status",),
            )

            patrol_table = "patrol_assignments" if self._table_exists(cursor, "patrol_assignments") else "security_patrol_logs"
            summary["ACTIVE_PATROLS"] = self._safe_count(
                cursor,
                patrol_table,
                "UPPER(patrol_status) IN ('ASSIGNED', 'IN_PROGRESS', 'STARTED', 'ACTIVE', 'PATROLLING')",
                required_columns=("patrol_status",),
            )

            if self._table_exists(cursor, "society_staff_attendance"):
                summary["SOCIETY_STAFF_INSIDE"] = self._safe_count(
                    cursor,
                    "society_staff_attendance",
                    "UPPER(entry_type) IN ('IN', 'CHECK_IN') AND (exit_time IS NULL OR exit_time = '')",
                    required_columns=("entry_type", "exit_time"),
                )
            elif self._table_exists(cursor, "service_work_orders"):
                work_status = "order_status" if "order_status" in self._table_columns(cursor, "service_work_orders") else "status"
                summary["SOCIETY_STAFF_INSIDE"] = self._safe_count(
                    cursor,
                    "service_work_orders",
                    f"UPPER(staff_group) = 'SERVICE_STAFF' AND UPPER({work_status}) IN ('ASSIGNED', 'IN_PROGRESS', 'PENDING', 'SUBMITTED', 'OPEN')",
                    required_columns=("staff_group", work_status),
                )

            work_status = "order_status" if "order_status" in self._table_columns(cursor, "service_work_orders") else "status"
            summary["ACTIVE_WORK_ORDERS"] = self._safe_count(
                cursor,
                "service_work_orders",
                f"UPPER({work_status}) IN ('ASSIGNED', 'IN_PROGRESS', 'PENDING', 'SUBMITTED', 'OPEN')",
                required_columns=(work_status,),
            )

            work_cols = self._table_columns(cursor, "service_work_orders")
            if "resident_confirmation" in work_cols:
                summary["WORK_AWAITING_RESIDENT"] = self._safe_count(
                    cursor,
                    "service_work_orders",
                    f"UPPER(resident_confirmation) IN ('PENDING', 'AWAITING')",
                    required_columns=("resident_confirmation",),
                )
            else:
                summary["WORK_AWAITING_RESIDENT"] = self._safe_count(
                    cursor,
                    "service_work_orders",
                    f"UPPER({work_status}) IN ('COMPLETED_BY_STAFF', 'AWAITING_RESIDENT_CONFIRMATION')",
                    required_columns=(work_status,),
                )

            summary["WORK_AWAITING_APPROVAL"] = self._safe_count(
                cursor,
                "service_work_orders",
                f"UPPER({work_status}) IN ('RESIDENT_CONFIRMED', 'AWAITING_ADMIN_APPROVAL')",
                required_columns=(work_status,),
            )
            conn.commit()
        except Exception as error:
            try:
                conn.rollback()
            except Exception:
                pass
            print("Manager summary query error:", error)
        finally:
            conn.close()

        return summary

    def update_manager_summary(self):
        summary = self.get_manager_summary()
        for key, value in summary.items():
            if key in self.operation_labels:
                self.operation_labels[key].configure(text=str(value))

    def refresh(
        self,
        residents_count,
        visitors_count,
        alerts_count,
        unknown_count,
        activity_rows,
    ):
        self.residents_label.configure(text=str(residents_count or 0))
        self.visitors_label.configure(text=str(visitors_count or 0))
        self.alerts_label.configure(text=str(alerts_count or 0))
        self.unknown_label.configure(text=str(unknown_count or 0))

        self.update_manager_summary()

        try:
            self.analytics.refresh()
        except Exception as error:
            print("Dashboard analytics refresh error:", error)

        self._last_activity_rows = list(activity_rows or [])
        self.updated_label.configure(
            text="Updated: " + datetime.now().strftime("%d %b, %I:%M %p")
        )
        self._render_activity(self._last_activity_rows)

    # ======================================================
    # LIVE ACTIVITY FEED
    # ======================================================
    def _render_activity(self, activity_rows):
        for widget in self.activity_body.winfo_children():
            widget.destroy()

        count = len(activity_rows)
        self.activity_count_label.configure(
            text=f"{count} event" if count == 1 else f"{count} events"
        )

        if count == 0:
            empty_frame = ctk.CTkFrame(self.activity_body, fg_color="transparent")
            empty_frame.pack(fill="x", pady=40)
            ctk.CTkLabel(
                empty_frame,
                text="📭\n\nNo Recent Activity Recorded",
                font=FONTS["body_bold"],
                text_color=COLORS["text_secondary"],
            ).pack()
            ctk.CTkLabel(
                empty_frame,
                text="New entry and exit detections will appear here in real time.",
                font=FONTS["caption"],
                text_color=COLORS["text_muted"],
            ).pack(pady=(4, 0))
            return

        for row in activity_rows:
            if len(row) < 6:
                continue

            person_name, person_type, status, flat_number, entry_time, exit_time = row[:6]

            normalised_status = str(status or "").upper()
            if normalised_status in ("IN", "INSIDE"):
                activity_time = entry_time
                badge_color = COLORS["success_bg"]
                badge_text_color = COLORS["success_soft"]
                direction = "ENTERED"
            else:
                activity_time = exit_time or entry_time
                badge_color = COLORS["danger_bg"]
                badge_text_color = COLORS["danger"]
                direction = "EXITED"

            card = ctk.CTkFrame(
                self.activity_body,
                fg_color=COLORS["surface_alt"],
                corner_radius=8,
                border_width=1,
                border_color=COLORS["border_soft"],
                height=48,
            )
            card.pack(fill="x", pady=3, padx=4)
            card.pack_propagate(False)

            # Left Badge
            badge = ctk.CTkFrame(card, fg_color=badge_color, corner_radius=6)
            badge.pack(side="left", padx=(10, 10), pady=10)
            ctk.CTkLabel(
                badge,
                text=f" {direction} ",
                font=FONTS["badge"],
                text_color=badge_text_color,
            ).pack(padx=4, pady=2)

            # Person & Role
            info = ctk.CTkFrame(card, fg_color="transparent")
            info.pack(side="left", fill="y", pady=6)

            ctk.CTkLabel(
                info,
                text=str(person_name or "Unknown Person"),
                font=FONTS["body_bold"],
                text_color=COLORS["text"],
                anchor="w",
            ).pack(anchor="w")

            ctk.CTkLabel(
                info,
                text=f"{person_type or 'Visitor'} • Flat {flat_number or '—'}",
                font=FONTS["caption"],
                text_color=COLORS["text_muted"],
                anchor="w",
            ).pack(anchor="w")

            # Right Timestamp
            ctk.CTkLabel(
                card,
                text=str(activity_time or "Just now"),
                font=FONTS["mono"],
                text_color=COLORS["text_secondary"],
            ).pack(side="right", padx=(0, 12))
