"""Professional Society Command Center Dashboard.

Synetica & Seto AI inspired: Deep obsidian foundations, modular KPI widgets,
crisp dark analytics charts, and a high-density live gate event stream.
"""

from __future__ import annotations

import customtkinter as ctk
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

from database.create_database import get_connection
from database.society_session import get_current_society
from ui.theme import COLORS, FONTS, SIZES
from ui.components import create_dashboard_card, create_badge
from ui.layout import create_page


# ======================================
# Dashboard Statistics
# ======================================

def get_dashboard_cards():
    """Retrieve key operational metrics scoped to the active society."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        sid = get_current_society()

        if sid is not None:
            # Scoped to active society
            cursor.execute("""
                SELECT COUNT(*) FROM residents
                JOIN sentinel_society_records map
                  ON map.table_name = 'residents'
                 AND map.record_id = CAST(residents.id AS TEXT)
                 AND map.society_id = ?
            """, (sid,))
            residents = cursor.fetchone()[0]

            cursor.execute("""
                SELECT COUNT(*) FROM visitors
                JOIN sentinel_society_records map
                  ON map.table_name = 'visitors'
                 AND map.record_id = CAST(visitors.id AS TEXT)
                 AND map.society_id = ?
            """, (sid,))
            visitors = cursor.fetchone()[0]

            cursor.execute("""
                SELECT COUNT(*) FROM face_logs
                JOIN sentinel_society_records map
                  ON map.table_name = 'face_logs'
                 AND map.record_id = CAST(face_logs.id AS TEXT)
                 AND map.society_id = ?
                WHERE face_logs.status = 'IN'
            """, (sid,))
            inside = cursor.fetchone()[0]

            cursor.execute("""
                SELECT COUNT(*) FROM face_logs
                JOIN sentinel_society_records map
                  ON map.table_name = 'face_logs'
                 AND map.record_id = CAST(face_logs.id AS TEXT)
                 AND map.society_id = ?
                WHERE face_logs.status = 'OUT'
            """, (sid,))
            outside = cursor.fetchone()[0]
        else:
            # Global fallback
            cursor.execute("SELECT COUNT(*) FROM residents")
            residents = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM visitors")
            visitors = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM face_logs WHERE status = 'IN'")
            inside = cursor.fetchone()[0]

            cursor.execute("SELECT COUNT(*) FROM face_logs WHERE status = 'OUT'")
            outside = cursor.fetchone()[0]

    except Exception:
        residents, visitors, inside, outside = 0, 0, 0, 0
    finally:
        conn.close()

    return residents, visitors, inside, outside


# ======================================
# Dark Mode Charts (Synetica / Seto Style)
# ======================================

def draw_pie_chart(parent):
    """Render a sleek distribution donut chart matching the dark theme."""
    residents, visitors, _, _ = get_dashboard_cards()

    fig = plt.Figure(figsize=(3.4, 2.3), dpi=100)
    ax = fig.add_subplot(111)

    # Seamless background matching card color exactly
    fig.patch.set_facecolor(COLORS["card"])
    ax.set_facecolor(COLORS["card"])

    if residents == 0 and visitors == 0:
        ax.text(
            0.5,
            0.5,
            "No Registered Members",
            ha="center",
            va="center",
            color=COLORS["text_muted"],
            fontsize=10,
            fontfamily="sans-serif",
        )
        ax.axis("off")
    else:
        wedges, texts, autotexts = ax.pie(
            [max(residents, 1), max(visitors, 1)],
            labels=["Residents", "Visitors"],
            autopct="%1.0f%%",
            startangle=90,
            colors=[COLORS["primary"], COLORS["resident"]],
            textprops={"color": COLORS["text_secondary"], "fontsize": 9},
            wedgeprops={"edgecolor": COLORS["card"], "linewidth": 2, "antialiased": True},
        )
        for autotext in autotexts:
            autotext.set_color(COLORS["text"])
            autotext.set_fontsize(9)
            autotext.set_weight("bold")

    ax.set_title(
        "Registry Breakdown",
        color=COLORS["text"],
        fontsize=11,
        fontweight="bold",
        pad=10,
    )

    canvas = FigureCanvasTkAgg(fig, parent)
    canvas.draw()
    canvas.get_tk_widget().pack(fill="both", expand=True, padx=8, pady=8)


def draw_visitors_graph(parent):
    """Render a sleek bar trend chart for weekly gate activity."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        sid = get_current_society()
        if sid is not None:
            cursor.execute("""
                SELECT DATE(entry_time), COUNT(*)
                FROM face_logs
                JOIN sentinel_society_records map
                  ON map.table_name = 'face_logs'
                 AND map.record_id = CAST(face_logs.id AS TEXT)
                 AND map.society_id = ?
                WHERE person_type = 'Visitor'
                GROUP BY DATE(entry_time)
                ORDER BY DATE(entry_time) DESC
                LIMIT 7
            """, (sid,))
        else:
            cursor.execute("""
                SELECT DATE(entry_time), COUNT(*)
                FROM face_logs
                WHERE person_type = 'Visitor'
                GROUP BY DATE(entry_time)
                ORDER BY DATE(entry_time) DESC
                LIMIT 7
            """)
        rows = cursor.fetchall()
        rows.reverse()
    except Exception:
        rows = []
    finally:
        conn.close()

    if rows:
        dates = [r[0][-5:] if len(r[0]) >= 5 else r[0] for r in rows]
        values = [r[1] for r in rows]
    else:
        dates = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        values = [0, 0, 0, 0, 0, 0, 0]

    fig = plt.Figure(figsize=(3.8, 2.3), dpi=100)
    ax = fig.add_subplot(111)

    fig.patch.set_facecolor(COLORS["card"])
    ax.set_facecolor(COLORS["card"])

    bars = ax.bar(
        dates,
        values,
        color=COLORS["primary"],
        width=0.45,
        edgecolor=COLORS["primary_hover"],
        linewidth=1,
    )

    # Clean styling
    ax.set_title(
        "Visitor Traffic (Last 7 Days)",
        color=COLORS["text"],
        fontsize=11,
        fontweight="bold",
        pad=10,
    )
    ax.tick_params(colors=COLORS["text_muted"], labelsize=8)
    for spine in ax.spines.values():
        spine.set_color(COLORS["border_soft"])
    ax.yaxis.grid(True, linestyle="--", alpha=0.15, color=COLORS["text_secondary"])
    ax.set_axisbelow(True)

    canvas = FigureCanvasTkAgg(fig, parent)
    canvas.draw()
    canvas.get_tk_widget().pack(fill="both", expand=True, padx=8, pady=8)


# ======================================
# Main Command Center Page
# ======================================

def show_dashboard_page(main_frame, refresh_dashboard, get_recent_activity):
    """Render the master command center dashboard."""
    body = create_page(main_frame, "🛡️ Society Command Center")

    if callable(refresh_dashboard):
        try:
            refresh_dashboard()
        except Exception:
            pass

    residents, visitors, inside, outside = get_dashboard_cards()

    # ---------------- Scrollable Dashboard Canvas ----------------
    canvas = ctk.CTkScrollableFrame(
        body,
        fg_color="transparent",
        scrollbar_button_color=COLORS["border"],
        scrollbar_button_hover_color=COLORS["card_hover"],
    )
    canvas.pack(fill="both", expand=True)
    canvas.grid_columnconfigure((0, 1, 2, 3), weight=1)

    # ---------------- Row 1: KPI Metric Widgets ----------------
    kpi_frame = ctk.CTkFrame(canvas, fg_color="transparent")
    kpi_frame.pack(fill="x", pady=(0, 16))
    kpi_frame.grid_columnconfigure((0, 1, 2, 3), weight=1)

    c1 = create_dashboard_card(kpi_frame, "🏢 Registered Residents", residents, COLORS["primary"], "Verified flats & families")
    c1.grid(row=0, column=0, padx=(0, 8), sticky="ew")

    c2 = create_dashboard_card(kpi_frame, "🚶 Visitor Registry", visitors, COLORS["resident"], "Total recorded guests")
    c2.grid(row=0, column=1, padx=4, sticky="ew")

    c3 = create_dashboard_card(kpi_frame, "🟢 Currently Inside", inside, COLORS["success"], "Active inside perimeter")
    c3.grid(row=0, column=2, padx=4, sticky="ew")

    c4 = create_dashboard_card(kpi_frame, "🔴 Currently Outside", outside, COLORS["danger"], "Departed through gate")
    c4.grid(row=0, column=3, padx=(8, 0), sticky="ew")

    # ---------------- Row 2: Analytics Charts ----------------
    charts_frame = ctk.CTkFrame(canvas, fg_color="transparent")
    charts_frame.pack(fill="x", pady=(0, 18))
    charts_frame.grid_columnconfigure(0, weight=4)
    charts_frame.grid_columnconfigure(1, weight=5)

    pie_box = ctk.CTkFrame(
        charts_frame,
        fg_color=COLORS["card"],
        corner_radius=SIZES["card_corner"],
        border_width=1,
        border_color=COLORS["border"],
    )
    pie_box.grid(row=0, column=0, padx=(0, 8), sticky="nsew")

    bar_box = ctk.CTkFrame(
        charts_frame,
        fg_color=COLORS["card"],
        corner_radius=SIZES["card_corner"],
        border_width=1,
        border_color=COLORS["border"],
    )
    bar_box.grid(row=0, column=1, padx=(8, 0), sticky="nsew")

    draw_pie_chart(pie_box)
    draw_visitors_graph(bar_box)

    # ---------------- Row 3: Live Gate Event Stream ----------------
    stream_header = ctk.CTkFrame(canvas, fg_color="transparent")
    stream_header.pack(fill="x", pady=(4, 8))

    ctk.CTkLabel(
        stream_header,
        text="Real-time Gate Activity Stream",
        font=FONTS["section_title"],
        text_color=COLORS["text"],
    ).pack(side="left")

    create_badge(stream_header, "LIVE FEED", "info").pack(side="right")

    stream_container = ctk.CTkFrame(
        canvas,
        fg_color=COLORS["card"],
        corner_radius=SIZES["card_corner"],
        border_width=1,
        border_color=COLORS["border"],
    )
    stream_container.pack(fill="x", pady=(0, 20))

    rows = []
    if callable(get_recent_activity):
        try:
            rows = get_recent_activity()
        except Exception:
            rows = []

    if not rows:
        empty_box = ctk.CTkFrame(stream_container, fg_color="transparent")
        empty_box.pack(fill="x", pady=28)
        ctk.CTkLabel(
            empty_box,
            text="No Recent Gate Activity Recorded",
            font=FONTS["body_bold"],
            text_color=COLORS["text_secondary"],
        ).pack()
        ctk.CTkLabel(
            empty_box,
            text="Gate detections and manual check-ins will appear here in real-time.",
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
        ).pack(pady=(4, 0))
    else:
        for idx, item in enumerate(rows[:10]):
            # Unpack safely
            try:
                person_name, person_type, status, flat_no, entry_time, exit_time = item[:6]
            except Exception:
                continue

            is_inside = str(status or "").upper() in {"IN", "INSIDE"}
            badge_kind = "success" if is_inside else "danger"
            badge_label = "ENTERED" if is_inside else "EXITED"
            time_display = entry_time if is_inside else (exit_time or entry_time or "—")

            row_frame = ctk.CTkFrame(
                stream_container,
                fg_color=COLORS["surface_alt"] if idx % 2 == 0 else "transparent",
                corner_radius=8,
                height=44,
            )
            row_frame.pack(fill="x", padx=10, pady=3)
            row_frame.pack_propagate(False)

            # Left: Badge
            create_badge(row_frame, badge_label, badge_kind).pack(side="left", padx=(12, 12), pady=8)

            # Name & Role
            name_box = ctk.CTkFrame(row_frame, fg_color="transparent")
            name_box.pack(side="left", fill="y", pady=4)
            ctk.CTkLabel(
                name_box,
                text=str(person_name or "Unknown"),
                font=FONTS["body_bold"],
                text_color=COLORS["text"],
                anchor="w",
            ).pack(anchor="w")

            ctk.CTkLabel(
                name_box,
                text=str(person_type or "Visitor"),
                font=FONTS["caption"],
                text_color=COLORS["text_muted"],
                anchor="w",
            ).pack(anchor="w")

            # Center: Flat Badge
            if flat_no and str(flat_no).strip():
                create_badge(row_frame, f"Flat {flat_no}", "neutral").pack(side="left", padx=20)

            # Right: Timestamp
            ctk.CTkLabel(
                row_frame,
                text=f"{time_display}",
                font=FONTS["mono"],
                text_color=COLORS["text_secondary"],
            ).pack(side="right", padx=(0, 16))
