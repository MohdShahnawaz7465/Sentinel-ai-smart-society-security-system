import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from database.create_database import get_connection
from database.report_scope import report_condition

def _style_axes(axes):
    """Apply shared chart colors without changing the plotted data."""

    axes.set_facecolor(COLORS["surface"])
    axes.tick_params(colors=COLORS["text_secondary"])
    axes.xaxis.label.set_color(COLORS["text_secondary"])
    axes.yaxis.label.set_color(COLORS["text_secondary"])

    for spine in axes.spines.values():
        spine.set_color(COLORS["border"])



class Analytics(ctk.CTkFrame):

    def __init__(self, parent):
        super().__init__(parent, fg_color=COLORS["app_bg"])

        self.configure(fg_color="transparent")

        # ---------------- Buttons ---------------- #

        button_frame = ctk.CTkFrame(self, fg_color="transparent",
                           corner_radius=SIZES["corner"],
                       )
        button_frame.pack(fill="x", pady=10)

        ctk.CTkButton(
            button_frame,
            text="📈 Visitor Trend",
            command=self.show_visitor_chart,
            width=170,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            button_frame,
            text="🏠 Resident vs Visitor",
            command=self.show_pie_chart,
            width=170,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            button_frame,
            text="📅 Entries",
            command=self.show_entries_chart,
            width=170,
            fg_color=COLORS["primary"],
            hover_color=COLORS["primary_hover"],
            text_color=COLORS["text"],
            font=FONTS["button"],
            corner_radius=10,
            height=SIZES["button_height"],
        ).pack(side="left", padx=5)

        # ---------------- Chart Area ---------------- #

        self.chart_frame = ctk.CTkFrame(self,
                               fg_color=COLORS["surface"],
                               corner_radius=SIZES["corner"],
                           )
        self.chart_frame.pack(fill="both", expand=True, padx=10, pady=10)

        self.show_visitor_chart()

    # ======================================================

    def clear_chart(self):
        for widget in self.chart_frame.winfo_children():
            widget.destroy()

    # ======================================================

    def show_visitor_chart(self):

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

        dates = [r[0] for r in rows]
        values = [r[1] for r in rows]

        fig = plt.Figure(figsize=(6,4), dpi=100, facecolor=COLORS["surface"])
        ax = fig.add_subplot(111)
        _style_axes(ax)

        if len(values) == 0:
            ax.text(
                0.5,
                0.5,
                "No Visitor Data",
                ha="center",
                va="center",
                fontsize=15,
                color=COLORS["text_secondary"]
            )
        else:
            ax.plot(
                dates,
                values,
                marker="o",
                linewidth=3,
                color=COLORS["primary"]
            )

        ax.set_title("Visitors Per Day", color=COLORS["text"])

        canvas = FigureCanvasTkAgg(fig, self.chart_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)

    # ======================================================

    def show_pie_chart(self):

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
            residents = cursor.fetchone()[0]

            cursor.execute(f"""SELECT COUNT(*) FROM visitors WHERE {report_condition(conn, 'visitors')}""")
            visitors = cursor.fetchone()[0]

        finally:
            conn.close()

        fig = plt.Figure(figsize=(6,4), dpi=100, facecolor=COLORS["surface"])
        ax = fig.add_subplot(111)
        _style_axes(ax)

        if residents == 0 and visitors == 0:
            ax.text(
                0.5,
                0.5,
                "No Data",
                ha="center",
                va="center",
                fontsize=15,
                color=COLORS["text_secondary"]
            )
        else:
            ax.pie(
                [residents, visitors],
                labels=["Society Members", "Visitors"],
                autopct="%1.1f%%",
                startangle=90,
                colors=[COLORS["primary"], COLORS["resident"]],
                textprops={"color": COLORS["text"]}
            )

        ax.set_title("Society Members vs Visitors", color=COLORS["text"])

        canvas = FigureCanvasTkAgg(fig, self.chart_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)

    # ======================================================

    def show_entries_chart(self):

        self.clear_chart()

        conn = get_connection()
        try:
            conn.execute("BEGIN")
            cursor = conn.cursor()

            cursor.execute(f"""
            SELECT entry_date, SUM(entry_count)
            FROM
            (
                SELECT
                    DATE(entry_time) AS entry_date,
                    COUNT(*) AS entry_count
                FROM face_logs
                WHERE {report_condition(conn, 'face_logs')} AND entry_time IS NOT NULL
                GROUP BY DATE(entry_time)
                UNION ALL
                SELECT
                    DATE(entry_time) AS entry_date,
                    COUNT(*) AS entry_count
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

        dates = [r[0] for r in rows]
        values = [r[1] for r in rows]

        fig = plt.Figure(figsize=(6,4), dpi=100, facecolor=COLORS["surface"])
        ax = fig.add_subplot(111)
        _style_axes(ax)

        if len(values) == 0:
            ax.text(
                0.5,
                0.5,
                "No Data",
                ha="center",
                va="center",
                fontsize=15,
                color=COLORS["text_secondary"]
            )
        else:
            ax.bar(
                dates,
                values,
                color=COLORS["primary"]
            )

        ax.set_title("Total Entries", color=COLORS["text"])

        canvas = FigureCanvasTkAgg(fig, self.chart_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both", expand=True)

    # ======================================================

    def refresh(self):
        self.show_visitor_chart()
