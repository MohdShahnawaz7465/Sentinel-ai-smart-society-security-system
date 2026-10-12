import customtkinter as ctk
from ui.theme import COLORS, FONTS

from ui.cards import DashboardCards
from ui.charts import DashboardCharts
from ui.activity import LiveActivity

from database.blacklist_db import total_blacklisted
from database.security_event_db import (
    total_residents_detected,
    total_family_members_detected,
    total_visitors_detected,
)


class Dashboard(ctk.CTkFrame):

    def __init__(self, parent):

        super().__init__(parent, fg_color=COLORS["app_bg"])

        # ---------- Title ----------

        title = ctk.CTkLabel(
            self,
            text="🏠 Smart Society Dashboard",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        )

        title.pack(pady=15)

        # ---------- Cards ----------

        self.cards = DashboardCards(self)
        self.cards.pack(fill="x", padx=20)

        # ---------- Charts ----------

        self.charts = DashboardCharts(self)
        self.charts.pack(fill="x", padx=20, pady=15)

        # ---------- Activity ----------

        self.activity = LiveActivity(self)
        self.activity.pack(
            fill="both",
            expand=True,
            padx=20,
            pady=10
        )

    # ---------------------------------------

    def refresh(
        self,
        residents,
        visitors,
        alerts,
        unknown,
        recent_activity
    ):

        # The six dashboard cards require two additional totals.
        # Reuse the existing database helpers rather than changing callers.
        recognized = (
            total_residents_detected()
            + total_family_members_detected()
            + total_visitors_detected()
        )

        blacklisted = total_blacklisted(
            active_only=True
        )

        self.cards.update_cards(
            residents,
            visitors,
            alerts,
            recognized,
            unknown,
            blacklisted
        )

        self.charts.refresh()

        self.activity.load_data(
            recent_activity
        )