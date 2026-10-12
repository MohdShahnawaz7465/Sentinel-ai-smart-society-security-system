import customtkinter as ctk
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from database.create_database import get_connection
from database.report_scope import report_condition


class DashboardCharts(ctk.CTkFrame):

    def __init__(self, parent):
        super().__init__(parent, fg_color="transparent")

        self.pie_frame = ctk.CTkFrame(self, width=380, height=300)
        self.pie_frame.grid(row=0, column=0, padx=10, pady=10)

        self.bar_frame = ctk.CTkFrame(self, width=500, height=300)
        self.bar_frame.grid(row=0, column=1, padx=10, pady=10)

        self.refresh()

    def refresh(self):

        for w in self.pie_frame.winfo_children():
            w.destroy()

        for w in self.bar_frame.winfo_children():
            w.destroy()

        conn = get_connection()
        try:
            conn.execute("BEGIN")
            cur = conn.cursor()

            cur.execute(f"""SELECT COUNT(*) FROM residents WHERE {report_condition(conn, 'residents')}""")
            residents = cur.fetchone()[0]

            cur.execute(f"""SELECT COUNT(*) FROM visitors WHERE {report_condition(conn, 'visitors')}""")
            visitors = cur.fetchone()[0]

            cur.execute(f"""
                SELECT DATE(entry_time),COUNT(*)
                FROM face_logs
                WHERE {report_condition(conn, 'face_logs')} AND person_type='Visitor'
                GROUP BY DATE(entry_time)
                ORDER BY DATE(entry_time) DESC
                LIMIT 7
            """)

            rows = cur.fetchall()

        finally:
            conn.close()

        # ---------------- Pie Chart ----------------

        fig = Figure(figsize=(4,3), dpi=100)
        ax = fig.add_subplot(111)

        if residents==0 and visitors==0:

            ax.text(
                0.5,
                0.5,
                "No Data",
                ha="center",
                va="center",
                fontsize=16
            )

        else:

            ax.pie(
                [residents, visitors],
                labels=["Residents","Visitors"],
                autopct="%1.1f%%",
                startangle=90
            )

        ax.set_title("Residents vs Visitors")

        canvas = FigureCanvasTkAgg(fig,self.pie_frame)
        canvas.draw()
        canvas.get_tk_widget().pack(fill="both",expand=True)

        # ---------------- Bar Graph ----------------

        fig2 = Figure(figsize=(5,3), dpi=100)
        ax2 = fig2.add_subplot(111)

        if rows:

            dates=[r[0] for r in rows][::-1]
            values=[r[1] for r in rows][::-1]

            ax2.bar(dates,values)

        else:

            ax2.text(
                0.5,
                0.5,
                "No Visitor Data",
                ha="center",
                va="center"
            )

        ax2.set_title("Visitors Per Day")

        canvas2=FigureCanvasTkAgg(fig2,self.bar_frame)
        canvas2.draw()
        canvas2.get_tk_widget().pack(fill="both",expand=True)
