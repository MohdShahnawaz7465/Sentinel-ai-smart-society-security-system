"""Secure portal-selection screen for Sentinel AI.

Project destination:
    pages/portal_selector.py

This page only selects a portal. Credentials continue to be verified by the
existing Society Manager, Resident, and unified Society Staff login modules.
"""

from datetime import datetime

import customtkinter as ctk
from tkinter import messagebox

from ui.theme import COLORS, FONTS, SIZES, get_brand_logo


class PortalSelector(ctk.CTkFrame):
    """Full-window role selector displayed when the application starts."""

    def __init__(
        self,
        parent,
        manager_callback,
        resident_callback,
        security_staff_callback,
        exit_callback=None,
        manager_setup_required=False,
        demo_manager_callback=None,
        demo_resident_callback=None,
        demo_staff_callback=None,
    ):
        super().__init__(parent, fg_color=COLORS["app_bg"])

        self.parent_frame = parent
        self.manager_callback = manager_callback
        self.resident_callback = resident_callback
        self.security_staff_callback = security_staff_callback
        self.exit_callback = exit_callback
        self.manager_setup_required = bool(manager_setup_required)
        self.demo_manager_callback = demo_manager_callback
        self.demo_resident_callback = demo_resident_callback
        self.demo_staff_callback = demo_staff_callback

        self._validate_callbacks()
        self._build_page()

    # =====================================================
    # VALIDATION
    # =====================================================

    def _validate_callbacks(self):
        required_callbacks = {
            "Manager": self.manager_callback,
            "Resident": self.resident_callback,
            "Society Staff": self.security_staff_callback,
        }

        for portal_name, callback in required_callbacks.items():
            if not callable(callback):
                raise ValueError(
                    f"{portal_name} portal callback must be callable."
                )

    # =====================================================
    # PAGE LAYOUT
    # =====================================================

    def _build_page(self):
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.scroll = ctk.CTkScrollableFrame(
            self,
            fg_color=COLORS["app_bg"],
            corner_radius=0,
            scrollbar_button_color=COLORS["border"],
            scrollbar_button_hover_color=COLORS["card_hover"],
        )
        self.scroll.grid(
            row=0,
            column=0,
            sticky="nsew",
        )
        self.scroll.grid_columnconfigure(0, weight=1)

        self.content = ctk.CTkFrame(
            self.scroll,
            fg_color="transparent",
        )
        self.content.grid(
            row=0,
            column=0,
            sticky="nsew",
            padx=30,
            pady=20,
        )
        self.content.grid_columnconfigure(0, weight=1)

        self._build_brand_header()
        self._build_welcome_section()
        self._build_portal_cards()
        self._build_security_notice()
        self._build_footer()

    def _build_brand_header(self):
        header = ctk.CTkFrame(
            self.content,
            fg_color="transparent",
        )
        header.grid(
            row=0,
            column=0,
            sticky="ew",
            pady=(0, 12),
        )
        header.grid_columnconfigure(1, weight=1)

        _portal_logo = get_brand_logo((46, 46))
        logo = ctk.CTkFrame(
            header,
            width=58,
            height=58,
            corner_radius=16,
            fg_color=COLORS["surface"] if _portal_logo else COLORS["primary_hover"],
        )
        logo.grid(row=0, column=0, rowspan=2, padx=(0, 13))
        logo.grid_propagate(False)

        ctk.CTkLabel(
            logo,
            text="" if _portal_logo else "",
            image=_portal_logo,
            font=("Segoe UI Emoji", 28),
        ).place(relx=0.5, rely=0.5, anchor="center")

        ctk.CTkLabel(
            header,
            text="Sentinel AI",
            font=FONTS["brand"],
            text_color=COLORS["text"],
            anchor="w",
        ).grid(row=0, column=1, sticky="sw")

        ctk.CTkLabel(
            header,
            text="Smart Society Security & Management System",
            font=FONTS["body"],
            text_color=COLORS["text_muted"],
            anchor="w",
        ).grid(row=1, column=1, sticky="nw")

        self.clock_label = ctk.CTkLabel(
            header,
            text="",
            font=("Segoe UI", 12, "bold"),
            text_color=COLORS["primary_soft"],
            justify="right",
        )
        self.clock_label.grid(
            row=0,
            column=2,
            rowspan=2,
            sticky="e",
        )

        self._update_clock()

    def _build_welcome_section(self):
        welcome = ctk.CTkFrame(
            self.content,
            fg_color=COLORS["surface_alt"],
            corner_radius=22,
            border_width=1,
            border_color=COLORS["border_soft"],
        )
        welcome.grid(
            row=1,
            column=0,
            sticky="ew",
            pady=(4, 20),
        )

        ctk.CTkLabel(
            welcome,
            text="Welcome to Your Smart Society",
            font=("Segoe UI", 30, "bold"),
            text_color=COLORS["text"],
        ).pack(pady=(24, 7))

        ctk.CTkLabel(
            welcome,
            text=(
                "Select your authorized portal to continue. Each portal "
                "has separate permissions and secure authentication."
            ),
            font=("Segoe UI", 14),
            text_color=COLORS["text_secondary"],
            wraplength=800,
            justify="center",
        ).pack(padx=25, pady=(0, 10))

        ctk.CTkLabel(
            welcome,
            text="Secure Access  •  👁 AI Monitoring  •  📋 Audited Actions",
            font=("Segoe UI", 12, "bold"),
            text_color=COLORS["info"],
        ).pack(pady=(0, 24))

    def _build_portal_cards(self):
        section = ctk.CTkFrame(
            self.content,
            fg_color="transparent",
        )
        section.grid(
            row=2,
            column=0,
            sticky="ew",
        )

        for column in range(3):
            section.grid_columnconfigure(column, weight=1, uniform="portal")

        manager_status = (
            "First-time setup required"
            if self.manager_setup_required
            else "Manager account ready"
        )
        manager_button = (
            "Create Manager Account"
            if self.manager_setup_required
            else "Open Manager Login"
        )

        self._create_portal_card(
            section,
            column=0,
            icon="🛡️",
            title="Society Manager",
            subtitle="Complete society administration",
            description=(
                "Manage residents, visitors, society staff, shifts, "
                "incidents, patrols, alerts and system activity."
            ),
            permission_text="Full administrative access",
            status_text=manager_status,
            button_text=manager_button,
            accent=COLORS["manager"],
            hover=COLORS["manager_hover"],
            command=self._open_manager,
            demo_command=self.demo_manager_callback,
        )

        self._create_portal_card(
            section,
            column=1,
            icon="🏠",
            title="Resident",
            subtitle="Your home and visitor services",
            description=(
                "Manage family members, guest passes, visitor approvals, "
                "profile requests and personal notifications."
            ),
            permission_text="Own flat and family access",
            status_text="Resident account required",
            button_text="Open Resident Login",
            accent=COLORS["resident"],
            hover=COLORS["resident_hover"],
            command=self._open_resident,
            demo_command=self.demo_resident_callback,
        )

        self._create_portal_card(
            section,
            column=2,
            icon="👥",
            title="Society Staff",
            subtitle="Security and service operations",
            description=(
                "Access assigned complaints and duties. Security staff can "
                "also handle gates, QR checks, patrols and incidents."
            ),
            permission_text="Role-based assigned access",
            status_text="Active staff account required",
            button_text="Open Society Staff Login",
            accent=COLORS["staff"],
            hover=COLORS["staff_hover"],
            command=self._open_security_staff,
            demo_command=self.demo_staff_callback,
        )

    def _create_portal_card(
        self,
        parent,
        column,
        icon,
        title,
        subtitle,
        description,
        permission_text,
        status_text,
        button_text,
        accent,
        hover,
        command,
        demo_command=None,
    ):
        card = ctk.CTkFrame(
            parent,
            height=425 if callable(demo_command) else 380,
            fg_color=COLORS["card"],
            corner_radius=20,
            border_width=1,
            border_color=COLORS["border"],
        )
        card.grid(
            row=0,
            column=column,
            sticky="nsew",
            padx=(0 if column == 0 else 8, 0 if column == 2 else 8),
            pady=3,
        )
        card.grid_propagate(False)
        card.grid_columnconfigure(0, weight=1)

        accent_bar = ctk.CTkFrame(
            card,
            height=7,
            fg_color=accent,
            corner_radius=5,
        )
        accent_bar.grid(row=0, column=0, sticky="ew", padx=15, pady=(14, 13))

        icon_box = ctk.CTkFrame(
            card,
            width=70,
            height=70,
            corner_radius=22,
            fg_color=accent,
        )
        icon_box.grid(row=1, column=0, pady=(0, 10))
        icon_box.grid_propagate(False)

        ctk.CTkLabel(
            icon_box,
            text=icon,
            font=("Segoe UI Emoji", 34),
        ).place(relx=0.5, rely=0.5, anchor="center")

        ctk.CTkLabel(
            card,
            text=title,
            font=("Segoe UI", 21, "bold"),
            text_color=COLORS["text"],
        ).grid(row=2, column=0, padx=18, pady=(0, 3))

        ctk.CTkLabel(
            card,
            text=subtitle,
            font=("Segoe UI", 12, "bold"),
            text_color=accent,
        ).grid(row=3, column=0, padx=18, pady=(0, 12))

        ctk.CTkLabel(
            card,
            text=description,
            font=("Segoe UI", 13),
            text_color=COLORS["text_secondary"],
            wraplength=310,
            justify="center",
        ).grid(row=4, column=0, padx=20, pady=(0, 12))

        ctk.CTkLabel(
            card,
            text=f"{permission_text}",
            font=("Segoe UI", 11, "bold"),
            text_color=COLORS["success_soft"],
        ).grid(row=5, column=0, padx=18, pady=(0, 5))

        ctk.CTkLabel(
            card,
            text=f"• {status_text}",
            font=("Segoe UI", 11),
            text_color=COLORS["text_muted"],
        ).grid(row=6, column=0, padx=18, pady=(0, 13))

        ctk.CTkButton(
            card,
            text=button_text,
            width=235,
            height=SIZES["button_height"],
            corner_radius=11,
            fg_color=accent,
            hover_color=hover,
            text_color="#FFFFFF",
            font=FONTS["button"],
            command=command,
        ).grid(row=7, column=0, padx=20, pady=(0, 8 if callable(demo_command) else 18))

        if callable(demo_command):
            ctk.CTkButton(
                card,
                text="Quick Demo Access",
                width=235,
                height=34,
                corner_radius=10,
                fg_color=COLORS["surface_alt"],
                hover_color=COLORS["border"],
                text_color=accent,
                border_width=1,
                border_color=COLORS["border"],
                font=("Segoe UI", 12, "bold"),
                command=demo_command,
            ).grid(row=8, column=0, padx=20, pady=(0, 14))

    def _build_security_notice(self):
        notice = ctk.CTkFrame(
            self.content,
            fg_color=COLORS["surface_alt"],
            corner_radius=14,
            border_width=1,
            border_color=COLORS["border_soft"],
        )
        notice.grid(
            row=3,
            column=0,
            sticky="ew",
            pady=(18, 10),
        )

        ctk.CTkLabel(
            notice,
            text="Security Notice",
            font=("Segoe UI", 13, "bold"),
            text_color=COLORS["primary_soft"],
        ).pack(side="left", padx=(16, 8), pady=12)

        ctk.CTkLabel(
            notice,
            text=(
                "Use only your assigned portal. Unauthorized access "
                "attempts and Manager actions may be recorded."
            ),
            font=("Segoe UI", 12),
            text_color=COLORS["text_secondary"],
            wraplength=780,
            justify="left",
        ).pack(side="left", fill="x", expand=True, padx=(0, 15), pady=12)

    def _build_footer(self):
        footer = ctk.CTkFrame(
            self.content,
            fg_color="transparent",
        )
        footer.grid(
            row=4,
            column=0,
            sticky="ew",
            pady=(5, 15),
        )
        footer.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(
            footer,
            text="Sentinel AI • Smart Society Management System",
            font=("Segoe UI", 11),
            text_color=COLORS["text_disabled"],
        ).grid(row=0, column=0)

        if callable(self.exit_callback):
            ctk.CTkButton(
                footer,
                text="Exit Application",
                width=135,
                height=32,
                fg_color=COLORS["danger_dark"],
                hover_color=COLORS["danger_hover"],
                command=self._exit_application,
            ).grid(row=0, column=1, sticky="e", padx=(10, 0))

    # =====================================================
    # PORTAL ACTIONS
    # =====================================================

    def _run_callback(self, callback, portal_name):
        try:
            callback()
        except Exception as error:
            messagebox.showerror(
                f"{portal_name} Portal Error",
                f"Unable to open the {portal_name} portal.\n\n{error}",
            )

    def _open_manager(self):
        self._run_callback(
            self.manager_callback,
            "Society Manager",
        )

    def _open_resident(self):
        self._run_callback(
            self.resident_callback,
            "Resident",
        )

    def _open_security_staff(self):
        # Legacy method name retained for compatibility with existing callers.
        self._run_callback(
            self.security_staff_callback,
            "Society Staff",
        )

    def _exit_application(self):
        confirmed = messagebox.askyesno(
            "Exit Sentinel AI",
            "Close the Smart Society Management System?",
        )

        if confirmed:
            self.exit_callback()

    # =====================================================
    # LIVE CLOCK
    # =====================================================

    def _update_clock(self):
        if not self.winfo_exists():
            return

        now = datetime.now()
        self.clock_label.configure(
            text=now.strftime(
                "%d %b %Y\n%I:%M:%S %p"
            )
        )

        self.after(
            1000,
            self._update_clock,
        )


def show_portal_selector(
    parent,
    manager_callback,
    resident_callback,
    security_staff_callback,
    exit_callback=None,
    manager_setup_required=False,
    demo_manager_callback=None,
    demo_resident_callback=None,
    demo_staff_callback=None,
):
    """Clear ``parent`` and display the secure role-selection page."""

    for widget in parent.winfo_children():
        widget.destroy()

    page = PortalSelector(
        parent=parent,
        manager_callback=manager_callback,
        resident_callback=resident_callback,
        security_staff_callback=security_staff_callback,
        exit_callback=exit_callback,
        manager_setup_required=manager_setup_required,
        demo_manager_callback=demo_manager_callback,
        demo_resident_callback=demo_resident_callback,
        demo_staff_callback=demo_staff_callback,
    )
    page.pack(
        fill="both",
        expand=True,
    )

    return page


# Compatibility names for future startup modules.
show_role_selector = show_portal_selector
show_login_portal_selector = show_portal_selector
PortalSelectionPage = PortalSelector
