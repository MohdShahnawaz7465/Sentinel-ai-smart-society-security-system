"""Manager-only Reports & Analytics page for Sentinel AI."""

from __future__ import annotations

import csv
from datetime import date, datetime
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk

from database.report_db import get_complete_manager_report, get_authorized_manager_report
from database.society_session import get_current_society
from database.society_admin_account_db import log_admin_activity
from ui.theme import COLORS, FONTS, apply_button_consistency, frame_style


CARD_DEFINITIONS = (
    ("ACTIVE_RESIDENTS", "🏠 Active Residents", "#3B82F6"),
    ("TOTAL_ENTRIES", "🚪 Total Entries", "#22C55E"),
    ("SECURITY_ALERTS", "🚨 Security Events", "#EF4444"),
    ("COMPLAINTS_RAISED", "🛠 Complaints", "#F59E0B"),
    ("MAINTENANCE_COLLECTED", "₹ Payments Collected", "#14B8A6"),
    ("SOS_RAISED", "🆘 SOS Requests", "#E11D48"),
)


def _manager_identity(admin_session):
    if isinstance(admin_session, dict):
        manager_id = admin_session.get("id") or admin_session.get("admin_id")
        manager_name = (
            admin_session.get("full_name")
            or admin_session.get("name")
            or admin_session.get("username")
            or "Society Manager"
        )
        return manager_id, str(manager_name)
    if isinstance(admin_session, (tuple, list)):
        manager_id = admin_session[0] if admin_session else None
        manager_name = admin_session[1] if len(admin_session) > 1 else "Society Manager"
        return manager_id, str(manager_name or "Society Manager")
    return None, "Society Manager"


def _money(value):
    return f"₹{float(value or 0):,.2f}"


class ManagerReportsPage(ctk.CTkFrame):
    def __init__(self, parent, admin_session=None, back_callback=None):
        super().__init__(parent, fg_color="transparent")
        self.admin_session = admin_session
        self.manager_id, self.manager_name = _manager_identity(admin_session)
        self.back_callback = back_callback
        self.report_data = None
        self.report_society_id = get_current_society()
        self.card_values = {}

        if self.manager_id is None:
            self._show_access_denied()
            return

        self._build_header()
        self._build_filters()
        self._build_cards()
        self._build_body()
        self.load_report()
        apply_button_consistency(self)

    def _show_access_denied(self):
        ctk.CTkLabel(
            self,
            text="🔒 Manager Access Required",
            font=("Segoe UI", 27, "bold"),
        ).pack(pady=(100, 12))
        ctk.CTkLabel(
            self,
            text="Reports and society-wide analytics are available only to the Society Manager.",
            text_color=COLORS["text_muted"],
        ).pack()

    def _build_header(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=24, pady=(18, 8))

        if callable(self.back_callback):
            ctk.CTkButton(
                header,
                text="← Back",
                width=90,
                command=self.back_callback,
            ).pack(side="left", padx=(0, 12))

        title_box = ctk.CTkFrame(header, fg_color="transparent")
        title_box.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            title_box,
            text="📊 Reports & Analytics",
            font=("Segoe UI", 28, "bold"),
        ).pack(anchor="w")
        ctk.CTkLabel(
            title_box,
            text="Society performance, security, finance and service insights",
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(2, 0))

        ctk.CTkButton(
            header,
            text="Export CSV",
            width=105,
            command=self.export_csv,
        ).pack(side="right", padx=(8, 0))
        ctk.CTkButton(
            header,
            text="Export PDF",
            width=105,
            fg_color="#DC2626",
            hover_color="#B91C1C",
            command=self.export_pdf,
        ).pack(side="right")

    def _build_filters(self):
        frame = ctk.CTkFrame(self, **frame_style("subtle"))
        frame.pack(fill="x", padx=24, pady=8)

        ctk.CTkLabel(frame, text="Period", font=("Segoe UI", 13, "bold")).pack(
            side="left", padx=(16, 6), pady=12
        )
        self.period_var = ctk.StringVar(value="30 Days")
        self.period_menu = ctk.CTkOptionMenu(
            frame,
            values=["Today", "7 Days", "30 Days", "This Month", "Custom"],
            variable=self.period_var,
            width=135,
            command=self._period_changed,
        )
        self.period_menu.pack(side="left", padx=(0, 14), pady=12)

        ctk.CTkLabel(frame, text="From").pack(side="left", padx=(0, 5))
        self.start_entry = ctk.CTkEntry(frame, width=115, placeholder_text="YYYY-MM-DD")
        self.start_entry.pack(side="left", padx=(0, 12))
        ctk.CTkLabel(frame, text="To").pack(side="left", padx=(0, 5))
        self.end_entry = ctk.CTkEntry(frame, width=115, placeholder_text="YYYY-MM-DD")
        self.end_entry.pack(side="left", padx=(0, 12))

        ctk.CTkButton(
            frame,
            text="Apply",
            width=85,
            command=self.load_report,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            frame,
            text="↻ Refresh",
            width=95,
            fg_color="#475569",
            hover_color="#334155",
            command=self.load_report,
        ).pack(side="left")

        self.range_label = ctk.CTkLabel(frame, text="", text_color=COLORS["primary_soft"])
        self.range_label.pack(side="right", padx=16)
        self._period_changed(self.period_var.get())

    def _period_changed(self, value):
        custom = value == "Custom"
        state = "normal" if custom else "disabled"
        self.start_entry.configure(state=state)
        self.end_entry.configure(state=state)
        if custom:
            today = date.today().isoformat()
            if not self.start_entry.get():
                self.start_entry.insert(0, today)
            if not self.end_entry.get():
                self.end_entry.insert(0, today)

    def _build_cards(self):
        cards = ctk.CTkFrame(self, fg_color="transparent")
        cards.pack(fill="x", padx=18, pady=(5, 8))
        for index, (key, title, color) in enumerate(CARD_DEFINITIONS):
            card = ctk.CTkFrame(cards, **frame_style("card"))
            card.grid(row=0, column=index, sticky="nsew", padx=5, pady=5)
            cards.grid_columnconfigure(index, weight=1)
            ctk.CTkLabel(card, text=title, font=("Segoe UI", 12, "bold"), wraplength=135).pack(
                pady=(12, 4), padx=8
            )
            value = ctk.CTkLabel(card, text="0", font=("Segoe UI", 22, "bold"), text_color=color)
            value.pack(pady=(0, 12), padx=8)
            self.card_values[key] = value

    def _build_body(self):
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=24, pady=(4, 20))

        left = ctk.CTkFrame(body, **frame_style("card"))
        left.pack(side="left", fill="both", expand=True, padx=(0, 6))
        right = ctk.CTkFrame(body, **frame_style("card"))
        right.pack(side="right", fill="both", expand=True, padx=(6, 0))

        ctk.CTkLabel(left, text="📅 Daily Entry Summary", font=("Segoe UI", 19, "bold")).pack(
            anchor="w", padx=16, pady=(14, 8)
        )
        self.daily_scroll = ctk.CTkScrollableFrame(left, fg_color="transparent")
        self.daily_scroll.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        ctk.CTkLabel(right, text="🕘 Recent Cross-Module Activity", font=("Segoe UI", 19, "bold")).pack(
            anchor="w", padx=16, pady=(14, 8)
        )
        self.activity_scroll = ctk.CTkScrollableFrame(right, fg_color="transparent")
        self.activity_scroll.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.finance_label = ctk.CTkLabel(
            left,
            text="",
            justify="left",
            font=("Segoe UI", 13, "bold"),
            text_color="#5EEAD4",
        )
        self.finance_label.pack(fill="x", padx=16, pady=(0, 12))

    def _period_code(self):
        return {
            "Today": "TODAY",
            "7 Days": "7_DAYS",
            "30 Days": "30_DAYS",
            "This Month": "THIS_MONTH",
            "Custom": "CUSTOM",
        }.get(self.period_var.get(), "30_DAYS")

    def load_report(self):
        try:
            if self.report_society_id != get_current_society():
                raise PermissionError("Reopen Reports from the selected society Manager portal.")
            self.report_data = get_authorized_manager_report(
                self.manager_id,
                self.start_entry.get().strip(),
                self.end_entry.get().strip(),
                self._period_code(),
            )
        except Exception as error:
            self.report_data = None
            for label in self.card_values.values():
                label.configure(text="—")
            self.range_label.configure(text="Report unavailable")
            self.finance_label.configure(text="")
            self._clear(self.daily_scroll)
            self._clear(self.activity_scroll)
            messagebox.showerror("Report Error", str(error))
            return

        summary = self.report_data["summary"]
        self.range_label.configure(text=f"{summary['START_DATE']}  →  {summary['END_DATE']}")

        for key, label in self.card_values.items():
            value = summary.get(key, 0)
            label.configure(text=_money(value) if key == "MAINTENANCE_COLLECTED" else f"{int(value or 0):,}")

        self.finance_label.configure(
            text=(
                f"Billed: {_money(summary['MAINTENANCE_BILLED'])}   |   "
                f"Collected: {_money(summary['MAINTENANCE_COLLECTED'])}   |   "
                f"Pending reviews: {summary['PENDING_PAYMENTS']}\n"
                f"Complaints resolved: {summary['COMPLAINTS_RESOLVED']}   |   "
                f"SOS resolved: {summary['SOS_RESOLVED']}   |   "
                f"Staff actions: {summary['STAFF_ACTIONS']}"
            )
        )
        self._render_daily_entries()
        self._render_activity()

    def _clear(self, container):
        for widget in container.winfo_children():
            widget.destroy()

    def _render_daily_entries(self):
        self._clear(self.daily_scroll)
        rows = self.report_data.get("daily_entries", []) if self.report_data else []
        if not rows:
            ctk.CTkLabel(self.daily_scroll, text="No entry data for this period.").pack(pady=30)
            return
        for row in reversed(rows):
            line = ctk.CTkFrame(self.daily_scroll, **frame_style("subtle"))
            line.pack(fill="x", pady=4, padx=3)
            ctk.CTkLabel(line, text=row["date"], font=("Segoe UI", 13, "bold")).pack(
                side="left", padx=10, pady=9
            )
            ctk.CTkLabel(
                line,
                text=(f"Residents: {row['resident_entries']}   "
                      f"Visitors: {row['visitor_entries']}   "
                      f"Total: {row['total_entries']}"),
                text_color="#BFDBFE",
            ).pack(side="right", padx=10)

    def _render_activity(self):
        self._clear(self.activity_scroll)
        rows = self.report_data.get("recent_activity", []) if self.report_data else []
        if not rows:
            ctk.CTkLabel(self.activity_scroll, text="No recent activity for this period.").pack(pady=30)
            return
        colors = {"SECURITY": "#F87171", "SOS": "#FB7185", "PAYMENT": "#2DD4BF", "STAFF": "#60A5FA", "MANAGER": "#C084FC"}
        for row in rows:
            card = ctk.CTkFrame(self.activity_scroll, **frame_style("subtle"))
            card.pack(fill="x", pady=4, padx=3)
            ctk.CTkLabel(
                card,
                text=f"{row['activity_type']}  •  {row['name']}",
                font=("Segoe UI", 13, "bold"),
                text_color=colors.get(row["activity_type"], "#E5E7EB"),
            ).pack(anchor="w", padx=10, pady=(8, 2))
            ctk.CTkLabel(
                card,
                text=f"{row['status']}   |   {row['event_time']}",
                text_color=COLORS["text_muted"],
            ).pack(anchor="w", padx=10, pady=(0, 8))

    def _default_filename(self, extension):
        summary = self.report_data["summary"]
        return f"sentinel_report_{summary['START_DATE']}_to_{summary['END_DATE']}.{extension}"

    def _fresh_export_report(self):
        if self.report_society_id != get_current_society():
            raise PermissionError("Reopen Reports from the selected society Manager portal.")
        if not self.report_data:
            raise ValueError("Load a report before exporting.")
        summary = self.report_data["summary"]
        self.report_data = get_authorized_manager_report(
            self.manager_id, summary["START_DATE"], summary["END_DATE"], "CUSTOM"
        )

    def export_csv(self):
        if not self.report_data:
            messagebox.showwarning("No Report", "Load a report before exporting.")
            return
        try:
            self._fresh_export_report()
        except Exception as error:
            messagebox.showerror("Export Failed", str(error))
            return
        path = filedialog.asksaveasfilename(
            title="Export Manager Report",
            defaultextension=".csv",
            initialfile=self._default_filename("csv"),
            filetypes=[("CSV file", "*.csv")],
        )
        if not path:
            return
        try:
            self._fresh_export_report()
            with open(path, "w", newline="", encoding="utf-8-sig") as file:
                writer = csv.writer(file)
                writer.writerow(["Sentinel AI Manager Report"])
                writer.writerow(["Generated", datetime.now().strftime("%Y-%m-%d %H:%M:%S")])
                writer.writerow([])
                writer.writerow(["Metric", "Value"])
                for key, value in self.report_data["summary"].items():
                    writer.writerow([key, value])
                writer.writerow([])
                writer.writerow(["Date", "Resident Entries", "Visitor Entries", "Total Entries"])
                for row in self.report_data["daily_entries"]:
                    writer.writerow([row["date"], row["resident_entries"], row["visitor_entries"], row["total_entries"]])
                writer.writerow([])
                writer.writerow(["Time", "Type", "Person/Reference", "Status"])
                for row in self.report_data["recent_activity"]:
                    writer.writerow([row["event_time"], row["activity_type"], row["name"], row["status"]])
            self._log_export("REPORT_EXPORTED_CSV", path)
            messagebox.showinfo("Export Complete", f"CSV report saved successfully.\n\n{path}")
        except Exception as error:
            messagebox.showerror("Export Failed", str(error))

    def export_pdf(self):
        if not self.report_data:
            messagebox.showwarning("No Report", "Load a report before exporting.")
            return
        try:
            self._fresh_export_report()
        except Exception as error:
            messagebox.showerror("Export Failed", str(error))
            return
        try:
            from reportlab.lib import colors
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.lib.units import mm
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
        except ImportError:
            messagebox.showerror("PDF Export Unavailable", "Install ReportLab first:\n\npip install reportlab")
            return

        path = filedialog.asksaveasfilename(
            title="Export Manager Report",
            defaultextension=".pdf",
            initialfile=self._default_filename("pdf"),
            filetypes=[("PDF file", "*.pdf")],
        )
        if not path:
            return
        try:
            self._fresh_export_report()
            summary = self.report_data["summary"]
            styles = getSampleStyleSheet()
            story = [
                Paragraph("Sentinel AI - Manager Report", styles["Title"]),
                Paragraph(f"Period: {summary['START_DATE']} to {summary['END_DATE']}", styles["Normal"]),
                Paragraph(f"Generated by: {self.manager_name}", styles["Normal"]),
                Spacer(1, 6 * mm),
            ]
            summary_rows = [["Metric", "Value"]] + [
                [key.replace("_", " ").title(), _money(value) if key in {"MAINTENANCE_BILLED", "MAINTENANCE_COLLECTED"} else str(value)]
                for key, value in summary.items() if key not in {"START_DATE", "END_DATE"}
            ]
            table = Table(summary_rows, colWidths=[115 * mm, 45 * mm], repeatRows=1)
            table.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#EFF6FF")]),
            ]))
            story.extend([table, Spacer(1, 7 * mm), Paragraph("Daily Entry Summary", styles["Heading2"])])
            daily_rows = [["Date", "Residents", "Visitors", "Total"]] + [
                [r["date"], r["resident_entries"], r["visitor_entries"], r["total_entries"]]
                for r in self.report_data["daily_entries"]
            ]
            daily = Table(daily_rows, repeatRows=1)
            daily.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F766E")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.grey),
                ("ALIGN", (1, 1), (-1, -1), "CENTER"),
            ]))
            story.append(daily)
            SimpleDocTemplate(path, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm).build(story)
            self._log_export("REPORT_EXPORTED_PDF", path)
            messagebox.showinfo("Export Complete", f"PDF report saved successfully.\n\n{path}")
        except Exception as error:
            messagebox.showerror("Export Failed", str(error))

    def _log_export(self, action_type, path):
        try:
            log_admin_activity(
                admin_id=self.manager_id,
                admin_name=self.manager_name,
                action_type=action_type,
                action_details=f"Exported manager report: {Path(path).name}",
                target_type="REPORT",
                target_id=None,
                result="SUCCESS",
            )
        except Exception as error:
            print("Manager report audit log error:", error)


def show_manager_reports(parent, admin_session=None, back_callback=None):
    for widget in parent.winfo_children():
        widget.destroy()
    page = ManagerReportsPage(parent, admin_session, back_callback)
    page.pack(fill="both", expand=True)
    return page
