"""Dark mode analytics visualizer for Sentinel AI Command Center.

Synetica & Seto AI inspired: Seamless obsidian card integration,
high-contrast data points, and precision typography.
"""

from __future__ import annotations

import customtkinter as ctk
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from database.create_database import get_connection
from database.report_scope import report_condition
from ui.theme import COLORS, FONTS, SIZES


def _style_axes(axes):
    """Apply seamless dark card palette to matplotlib axes."""
    card_color = COLORS.get("card", COLORS.get("surface", "#FFFFFF"))
    axes.set_facecolor(card_color)
    axes.tick_params(colors=COLORS.get("text_secondary", "#475569"), labelsize=8)
    axes.xaxis.label.set_color(COLORS.get("text_secondary", "#475569"))
    axes.yaxis.label.set_color(COLORS.get("text_secondary", "#475569"))

    for spine in axes.spines.values():
        spine.set_color(COLORS.get("border_soft", "#EEF2F6"))
        spine.set_linewidth(1)

    axes.yaxis.grid(True, linestyle="--", alpha=0.15, color=COLORS.get("text_secondary", "#475569"))
    axes.set_axisbelow(True)


class Analytics(ctk.CTkFrame):

    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")

        # ---------------- Tab Buttons ---------------- #
        self.button_frame = ctk.CTkFrame(self, fg_color="transparent")
        self.button_frame.pack(fill="x", padx=4, pady=(2, 8))

        self.btn_trend = ctk.CTkButton(
            self.button_frame,
            text="Visitor Trend",
            command=self.show_visitor_chart,
            height=32,
            font=FONTS["caption_bold"],
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color="#FFFFFF",
            corner_radius=6,
        )
        self.btn_trend.pack(side="left", padx=(0, 4))

        self.btn_pie = ctk.CTkButton(
            self.button_frame,
            text="Members vs Visitors",
            command=self.show_pie_chart,
            height=32,
            font=FONTS["caption_bold"],
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["card_hover"],
            text_color=COLORS["text_secondary"],
            border_width=1,
            border_color=COLORS["border_soft"],
            corner_radius=6,
        )
        self.btn_pie.pack(side="left", padx=4)

        self.btn_entries = ctk.CTkButton(
            self.button_frame,
            text="Daily Gate Volume",
            command=self.show_entries_chart,
            height=32,
            font=FONTS["caption_bold"],
            fg_color=COLORS["surface_alt"],
            hover_color=COLORS["card_hover"],
            text_color=COLORS["text_secondary"],
            border_width=1,
            border_color=COLORS["border_soft"],
            corner_radius=6,
        )
        self.btn_entries.pack(side="left", padx=4)

        # ---------------- Chart Area ---------------- #
        self.chart_frame = ctk.CTkFrame(
            self,
            fg_color=COLORS["card"],
            corner_radius=SIZES["corner"],
        )
        self.chart_frame.pack(fill="both", expand=True, padx=2, pady=2)

        self.show_visitor_chart()

    def _set_active_tab(self, active_button):
        for btn in (self.btn_trend, self.btn_pie, self.btn_entries):
            if btn == active_button:
                btn.configure(
                    fg_color=COLORS["primary"],
                    text_color="#FFFFFF",
                    border_width=0,
                )
            else:
                btn.configure(
                    fg_color=COLORS["surface"],
                    text_color=COLORS["text_secondary"],
                    border_width=1,
                    border_color=COLORS["border"],
                )

    def clear_chart(self):
        for widget in self.chart_frame.winfo_children():
            widget.destroy()

    def show_visitor_chart(self):
        if hasattr(self, "_set_active_tab") and hasattr(self, "btn_trend"):
            self._set_active_tab(self.btn_trend)
        self.clear_chart()

        conn = get_connection()
        try:
            conn.execute("BEGIN")
            cursor = conn.cursor()
            cursor.execute(f"""
                SELECT DATE(entry_time), COUNT(*)
                FROM visit_logs
                WHERE {report_condition(conn, 'visit_logs')} AND entry_time IS NOT NULL
                GROUP BY DATE(entry_time)
                ORDER BY DATE(entry_time) DESC
                LIMIT 7
            """)
            rows = cursor.fetchall()
            rows.reverse()
        finally:
            conn.close()

        dates = [r[0][-5:] if len(r[0]) >= 5 else r[0] for r in rows]
        values = [r[1] for r in rows]

        fig = plt.Figure(figsize=(5.0, 2.55), dpi=100, facecolor=COLORS.get("card", COLORS.get("surface", "#FFFFFF")))
        ax = fig.add_subplot(111)
        _style_axes(ax)

        if not values:
            ax.text(
                0.5, 0.5, "No Recent Visitor Traffic",
                ha="center", va="center", fontsize=11, color=COLORS["text_muted"],
            )
            ax.axis("off")
        else:
            ax.plot(
                dates, values,
                marker="o", linewidth=2.5,
                color=COLORS.get("primary", "#0F172A"),
                markerfacecolor=COLORS.get("primary_soft", COLORS.get("primary", "#4F46E5")),
                markeredgecolor=COLORS.get("card", COLORS.get("surface", "#FFFFFF")),
                markersize=6,
            )

        ax.set_title("Daily Visitors (Last 7 Days)", color=COLORS["text"], fontsize=11, fontweight="bold", pad=8)
        fig.tight_layout()

        canvas = FigureCanvasTkAgg(fig, self.chart_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)

    def show_pie_chart(self):
        if hasattr(self, "_set_active_tab") and hasattr(self, "btn_pie"):
            self._set_active_tab(self.btn_pie)
        self.clear_chart()

        conn = get_connection()
        try:
            conn.execute("BEGIN")
            cursor = conn.cursor()
            cursor.execute(f"""
                SELECT
                    (SELECT COUNT(*) FROM residents WHERE {report_condition(conn, 'residents')} AND status='Active')
                    +
                    (SELECT COUNT(*) FROM family_members WHERE {report_condition(conn, 'family_members')} AND status='Active')
            """)
            residents = cursor.fetchone()[0] or 0

            cursor.execute(f"SELECT COUNT(*) FROM visitors WHERE {report_condition(conn, 'visitors')}")
            visitors = cursor.fetchone()[0] or 0
        finally:
            conn.close()

        fig = plt.Figure(figsize=(5.0, 2.55), dpi=100, facecolor=COLORS.get("card", COLORS.get("surface", "#FFFFFF")))
        ax = fig.add_subplot(111)
        _style_axes(ax)

        if residents == 0 and visitors == 0:
            ax.text(
                0.5, 0.5, "No Registered Profiles",
                ha="center", va="center", fontsize=11, color=COLORS.get("text_muted", COLORS.get("text_secondary", "#64748B")),
            )
            ax.axis("off")
        else:
            pie_result = ax.pie(
                [max(residents, 1), max(visitors, 1)],
                labels=["Society Members", "Visitors"],
                autopct="%1.0f%%",
                startangle=90,
                colors=[COLORS.get("primary", "#0F172A"), COLORS.get("resident", "#0284C7")],
                textprops={"color": COLORS.get("text_secondary", "#475569"), "fontsize": 9},
                wedgeprops={"edgecolor": COLORS.get("card", COLORS.get("surface", "#FFFFFF")), "linewidth": 2},
            )
            if isinstance(pie_result, (list, tuple)) and len(pie_result) >= 3:
                for at in pie_result[2]:
                    at.set_color(COLORS.get("text", "#0F172A"))
                    at.set_weight("bold")
                    at.set_fontsize(9)

        ax.set_title("Members vs Registered Visitors", color=COLORS["text"], fontsize=11, fontweight="bold", pad=8)
        fig.tight_layout()

        canvas = FigureCanvasTkAgg(fig, self.chart_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)

    def show_entries_chart(self):
        if hasattr(self, "_set_active_tab") and hasattr(self, "btn_entries"):
            self._set_active_tab(self.btn_entries)
        self.clear_chart()

        conn = get_connection()
        try:
            conn.execute("BEGIN")
            cursor = conn.cursor()
            cursor.execute(f"""
                SELECT entry_date, SUM(entry_count)
                FROM (
                    SELECT DATE(entry_time) AS entry_date, COUNT(*) AS entry_count
                    FROM face_logs
                    WHERE {report_condition(conn, 'face_logs')} AND entry_time IS NOT NULL
                    GROUP BY DATE(entry_time)
                    UNION ALL
                    SELECT DATE(entry_time) AS entry_date, COUNT(*) AS entry_count
                    FROM visit_logs
                    WHERE {report_condition(conn, 'visit_logs')} AND entry_time IS NOT NULL
                    GROUP BY DATE(entry_time)
                )
                GROUP BY entry_date
                ORDER BY entry_date DESC
                LIMIT 7
            """)
            rows = cursor.fetchall()
            rows.reverse()
        finally:
            conn.close()

        dates = [r[0][-5:] if len(r[0]) >= 5 else r[0] for r in rows]
        values = [r[1] for r in rows]

        fig = plt.Figure(figsize=(5.0, 2.55), dpi=100, facecolor=COLORS.get("card", COLORS.get("surface", "#FFFFFF")))
        ax = fig.add_subplot(111)
        _style_axes(ax)

        if not values:
            ax.text(
                0.5, 0.5, "No Gate Logs",
                ha="center", va="center", fontsize=11, color=COLORS.get("text_muted", COLORS.get("text_secondary", "#64748B")),
            )
            ax.axis("off")
        else:
            ax.bar(dates, values, color=COLORS.get("primary", "#0F172A"), width=0.45, edgecolor=COLORS.get("primary_hover", COLORS.get("primary", "#1E293B")))

        ax.set_title("Total Gate Volume (Last 7 Days)", color=COLORS["text"], fontsize=11, fontweight="bold", pad=8)
        fig.tight_layout()

        canvas = FigureCanvasTkAgg(fig, self.chart_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)

    def refresh(self):
        self.show_visitor_chart()
