"""Society-scoped Person Search modal for Sentinel AI."""

import customtkinter as ctk

from database.create_database import get_connection
from database.society_session import get_current_society
from ui.theme import COLORS, FONTS, apply_window_icon, button_style


class SearchPersonModal(ctk.CTkToplevel):
    """Clean white SaaS search dialog for residents and visitors."""

    def __init__(self, parent=None):
        super().__init__(parent, fg_color=COLORS["app_bg"])
        self.title("Sentinel AI — Search Person")
        self.geometry("680x520")
        self.minsize(560, 440)
        apply_window_icon(self)

        container = ctk.CTkFrame(
            self,
            fg_color=COLORS["surface"],
            corner_radius=16,
            border_width=1,
            border_color=COLORS["border"],
        )
        container.pack(fill="both", expand=True, padx=20, pady=20)

        ctk.CTkLabel(
            container,
            text="Search Society Directory",
            font=FONTS["page_title"],
            text_color=COLORS["text"],
        ).pack(anchor="w", padx=22, pady=(20, 4))

        ctk.CTkLabel(
            container,
            text="Search residents or visitors by name, phone, or flat number.",
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(anchor="w", padx=22, pady=(0, 14))

        bar = ctk.CTkFrame(container, fg_color="transparent")
        bar.pack(fill="x", padx=22, pady=(0, 12))

        self.query_entry = ctk.CTkEntry(
            bar,
            placeholder_text="Enter name, phone, or flat...",
            height=42,
            fg_color=COLORS["surface"],
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            font=FONTS["body"],
        )
        self.query_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.query_entry.bind("<Return>", lambda _e: self.run_search())

        ctk.CTkButton(
            bar,
            text="Search",
            width=100,
            command=self.run_search,
            **button_style("primary"),
        ).pack(side="right")

        self.results_box = ctk.CTkScrollableFrame(
            container,
            fg_color=COLORS["surface_alt"],
            corner_radius=10,
            border_width=1,
            border_color=COLORS["border_soft"],
        )
        self.results_box.pack(fill="both", expand=True, padx=22, pady=(0, 20))

        ctk.CTkLabel(
            self.results_box,
            text="Type a query above and press Search.",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
        ).pack(pady=40)

    def run_search(self):
        for w in self.results_box.winfo_children():
            w.destroy()

        term = self.query_entry.get().strip()
        if not term:
            ctk.CTkLabel(
                self.results_box,
                text="Please enter a name, phone, or flat number.",
                font=FONTS["body"],
                text_color=COLORS["text_muted"],
            ).pack(pady=30)
            return

        like_term = f"%{term}%"
        sid = get_current_society()
        conn = get_connection()
        try:
            res_sql = """
                SELECT r.name, r.flat_number, r.phone, r.status
                FROM residents r
                WHERE (LOWER(r.name) LIKE LOWER(?) OR r.phone LIKE ? OR LOWER(r.flat_number) LIKE LOWER(?))
            """
            res_params = [like_term, like_term, like_term]
            if sid is not None:
                res_sql += """ AND EXISTS (
                    SELECT 1 FROM sentinel_society_records s
                    WHERE s.table_name='residents' AND s.record_key=CAST(r.id AS TEXT) AND s.society_id=?
                )"""
                res_params.append(sid)
            residents = conn.execute(res_sql + " LIMIT 15", tuple(res_params)).fetchall()

            vis_sql = """
                SELECT v.name, v.phone, v.visitor_type, v.visiting_flat, v.status
                FROM visitors v
                WHERE (LOWER(v.name) LIKE LOWER(?) OR v.phone LIKE ? OR LOWER(v.visiting_flat) LIKE LOWER(?))
            """
            vis_params = [like_term, like_term, like_term]
            if sid is not None:
                vis_sql += """ AND EXISTS (
                    SELECT 1 FROM sentinel_society_records s
                    WHERE s.table_name='visitors' AND s.record_key=CAST(v.id AS TEXT) AND s.society_id=?
                )"""
                vis_params.append(sid)
            visitors = conn.execute(vis_sql + " LIMIT 15", tuple(vis_params)).fetchall()
        finally:
            conn.close()

        if not residents and not visitors:
            ctk.CTkLabel(
                self.results_box,
                text=f"No matching residents or visitors found for '{term}'.",
                font=FONTS["body"],
                text_color=COLORS["text_muted"],
            ).pack(pady=30)
            return

        for name, flat, phone, status in residents:
            self._add_card("RESIDENT", name, f"Flat: {flat or '-'} • Phone: {phone or '-'} • {status}")
        for name, phone, vtype, flat, status in visitors:
            self._add_card(vtype or "VISITOR", name, f"Visiting: {flat or '-'} • Phone: {phone or '-'} • {status}")

    def _add_card(self, badge_text, title, detail):
        card = ctk.CTkFrame(
            self.results_box,
            fg_color=COLORS["surface"],
            corner_radius=10,
            border_width=1,
            border_color=COLORS["border"],
        )
        card.pack(fill="x", padx=8, pady=5)
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(8, 2))
        ctk.CTkLabel(top, text=title, font=FONTS["body_bold"], text_color=COLORS["text"]).pack(side="left")
        ctk.CTkLabel(
            top,
            text=f" {badge_text.upper()} ",
            font=FONTS["badge"],
            fg_color=COLORS["surface_alt"],
            text_color=COLORS["primary_soft"],
            corner_radius=6,
        ).pack(side="right")
        ctk.CTkLabel(card, text=detail, font=FONTS["caption"], text_color=COLORS["text_secondary"]).pack(
            anchor="w", padx=12, pady=(0, 8)
        )


def search_person(parent=None):
    """Open the clean Sentinel AI directory search modal."""
    SearchPersonModal(parent)
