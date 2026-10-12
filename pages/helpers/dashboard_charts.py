import matplotlib.pyplot as plt
from ui.theme import COLORS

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



def visitors_chart():

    conn = get_connection()
    cursor = conn.cursor()

    try:
        # Visitor activity is stored in visit_logs
        cursor.execute(f"""
            SELECT DATE(entry_time), COUNT(*)
            FROM visit_logs
            WHERE {report_condition(conn, 'visit_logs')} AND entry_time IS NOT NULL
            GROUP BY DATE(entry_time)
            ORDER BY DATE(entry_time) DESC
            LIMIT 7
        """)

        rows = cursor.fetchall()

    finally:
        conn.close()

    # Query uses DESC to get the latest 7 days.
    # Reverse for chronological chart display.
    rows.reverse()

    if not rows:
        dates = ["No Data"]
        values = [0]
    else:
        dates = [row[0] for row in rows]
        values = [row[1] for row in rows]

    plt.figure(figsize=(7, 4), facecolor=COLORS["surface"])
    _style_axes(plt.gca())

    plt.bar(
        dates,
        values,
        color=COLORS["primary"]
    )

    plt.title("Visitors Per Day", color=COLORS["text"])
    plt.xlabel("Date")
    plt.ylabel("Visitor Entries")

    plt.xticks(rotation=45)

    plt.tight_layout()
    plt.show()
