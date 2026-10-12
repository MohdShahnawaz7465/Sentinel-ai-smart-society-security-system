import customtkinter as ctk
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from database.create_database import get_connection
from ui.theme import *
from ui.components import *
from ui.layout import create_page

# ======================================
# Dashboard Statistics
# ======================================

def get_dashboard_cards():

    conn = get_connection()
    cursor = conn.cursor()

    # Residents
    cursor.execute("SELECT COUNT(*) FROM residents")
    residents = cursor.fetchone()[0]

    # Visitors Registered
    cursor.execute("SELECT COUNT(*) FROM visitors")
    visitors = cursor.fetchone()[0]

    # People Currently Inside
    cursor.execute("""
        SELECT COUNT(*)
        FROM face_logs
        WHERE status='IN'
    """)
    inside = cursor.fetchone()[0]

    # People Currently Outside
    cursor.execute("""
        SELECT COUNT(*)
        FROM face_logs
        WHERE status='OUT'
    """)
    outside = cursor.fetchone()[0]

    conn.close()

    return residents, visitors, inside, outside


# ======================================
# Pie Chart
# ======================================

def draw_pie_chart(parent):

    residents, visitors, inside, outside = get_dashboard_cards()

    fig = plt.Figure(figsize=(3.2,2.5), dpi=100)
    ax = fig.add_subplot(111)

    fig.patch.set_facecolor("#2B2B2B")
    ax.set_facecolor("#2B2B2B")

    if residents == 0 and visitors == 0:
        ax.text(
            0.5,
            0.5,
            "No Data",
            ha="center",
            va="center"
        )
    else:
        ax.pie(
            [residents, visitors],
            labels=["Residents","Visitors"],
            autopct="%1.1f%%",
            startangle=90
        )

    ax.set_title("Residents vs Visitors")
    ax.title.set_color("white")

    canvas = FigureCanvasTkAgg(fig, parent)
    canvas.draw()
    canvas.get_tk_widget().pack(fill="both", expand=True)


# ======================================
# Visitors Graph
# ======================================

def draw_visitors_graph(parent):

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT DATE(entry_time), COUNT(*)
        FROM face_logs
        WHERE person_type='Visitor'
        GROUP BY DATE(entry_time)
        ORDER BY DATE(entry_time)
        LIMIT 7
    """)

    rows = cursor.fetchall()
    conn.close()

    if rows:
        dates = [r[0] for r in rows]
        values = [r[1] for r in rows]
    else:
        dates = ["No Data"]
        values = [0]

    fig = plt.Figure(figsize=(3.8,2.5), dpi=100)
    ax = fig.add_subplot(111)

    ax.bar(dates, values)

    ax.set_title("Visitors Per Day")

    canvas = FigureCanvasTkAgg(fig, parent)
    canvas.draw()
    canvas.get_tk_widget().pack(fill="both", expand=True)


# ======================================
# Dashboard Page
# ======================================
def show_dashboard_page(main_frame, refresh_dashboard, get_recent_activity):

    body = create_page(
        main_frame,
        "🏠 Smart Society Dashboard"
    )

    refresh_dashboard()

    residents, visitors, inside, outside = get_dashboard_cards()

    # ---------------- Subtitle ----------------

    subtitle = ctk.CTkLabel(
        body,
        text="Live Monitoring System",
        font=NORMAL_FONT,
        text_color=SECONDARY_TEXT
    )
    subtitle.pack(pady=(0, 15))

    # ---------------- Cards ----------------

    cards_frame = ctk.CTkFrame(body, fg_color=BG_COLOR)
    cards_frame.pack(fill="x", padx=20, pady=10)
    cards_frame.grid_columnconfigure((0, 1, 2, 3), weight=1)

    resident_card = create_dashboard_card(
        cards_frame,
        "🏠 Residents",
        residents,
        SUCCESS_COLOR
    )
    resident_card.grid(row=0, column=0, padx=15, pady=15)

    visitor_card = create_dashboard_card(
        cards_frame,
        "🚶 Visitors",
        visitors,
        PRIMARY_COLOR
    )
    visitor_card.grid(row=0, column=1, padx=15, pady=15)

    inside_card = create_dashboard_card(
        cards_frame,
        "🟢 Inside",
        inside,
        SUCCESS_COLOR
    )
    inside_card.grid(row=0, column=2, padx=15, pady=15)

    outside_card = create_dashboard_card(
        cards_frame,
        "🔴 Outside",
        outside,
        DANGER_COLOR
    )
    outside_card.grid(row=0, column=3, padx=15, pady=15)

    # ---------------- Charts ----------------

    charts = ctk.CTkFrame(body, fg_color=BG_COLOR)
    charts.pack(fill="both", expand=True, padx=20, pady=15)

    charts.grid_columnconfigure((0, 1), weight=1)

    pie_frame = ctk.CTkFrame(charts, width=330, height=250, fg_color=CARD_COLOR, corner_radius=CARD_RADIUS)
    pie_frame.grid_propagate(False)
    pie_frame.grid(row=0, column=0, padx=15, pady=15, sticky="nsew")

    bar_frame = ctk.CTkFrame(charts, width=400, height=250, fg_color=CARD_COLOR, corner_radius=CARD_RADIUS)
    bar_frame.grid_propagate(False)
    bar_frame.grid(row=0, column=1, padx=15, pady=15, sticky="nsew")

    draw_pie_chart(pie_frame)
    draw_visitors_graph(bar_frame)

    # ---------------- Recent Activity ----------------

    activity_title = ctk.CTkLabel(
        body,
        text="📢 Recent Activity",
        font=SUBTITLE_FONT,
        text_color=TEXT_COLOR
    )
    activity_title.pack(pady=(15, 5))

    activity_frame = ctk.CTkScrollableFrame(
        body,
        width=900,
        height=260,
        fg_color=BG_COLOR
    )
    activity_frame.pack(fill="x", padx=20, pady=10)

    rows = get_recent_activity()

    if not rows:

        ctk.CTkLabel(
            activity_frame,
            text="No Recent Activity",
            font=NORMAL_FONT,
            text_color=SECONDARY_TEXT
        ).pack(pady=20)

    else:

        for person_name, person_type, status, flat_no, entry_time, exit_time in rows:

            if status in ("IN", "INSIDE"):
                color = SUCCESS_COLOR
                icon = "🟢"
                time = entry_time
                action = "Entered Society"

            else:
                color = DANGER_COLOR
                icon = "🔴"
                time = exit_time
                action = "Exited Society"

            card = ctk.CTkFrame(
                activity_frame,
                fg_color=CARD_COLOR,
                corner_radius=CARD_RADIUS
            )
            card.pack(fill="x", padx=10, pady=5)

            left = ctk.CTkFrame(
                card,
                width=6,
                corner_radius=10,
                fg_color=color
            )
            left.pack(side="left", fill="y")

            info = ctk.CTkFrame(card, fg_color="transparent")
            info.pack(anchor="w", padx=15, pady=10)

            ctk.CTkLabel(
                info,
                text=f"{icon} {person_name}",
                justify="left",
                font=SUBTITLE_FONT,
                text_color=TEXT_COLOR
            ).pack(anchor="w")

            ctk.CTkLabel(
                info,
                text=f"👤 {person_type}",
                justify="left",
                font=NORMAL_FONT,
                text_color=SECONDARY_TEXT
            ).pack(anchor="w")

            ctk.CTkLabel(
                info,
                text=f"🏠 Flat : {flat_no}",
                justify="left",
                font=NORMAL_FONT,
                text_color=SECONDARY_TEXT
            ).pack(anchor="w")

            ctk.CTkLabel(
                info,
                text=f"📌 {action}",
                justify="left",
                font=NORMAL_FONT,
                text_color=SECONDARY_TEXT
            ).pack(anchor="w")

            ctk.CTkLabel(
                info,
                text=f"🕒 {time}",
                justify="left",
                font=NORMAL_FONT,
                text_color=SECONDARY_TEXT
            ).pack(anchor="w")

    # ---------------- Footer ----------------

    footer = ctk.CTkLabel(
        body,
        text="Sentinel AI Security System v1.0",
        font=NORMAL_FONT,
        text_color=SECONDARY_TEXT
    )
    footer.pack(pady=15)
