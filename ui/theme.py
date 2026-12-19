"""Central visual design system for all Sentinel AI desktop portals.

Inspired by premium light-mode enterprise SaaS design systems (Upstream by Ramotion & Linear Light):
Crisp pure white surfaces, soft light-slate canvas (#F8FAFC), precision hairline borders (#E2E8F0),
deep ink charcoal typography (#0F172A), and clean subtle semantic badges.
"""

from __future__ import annotations

import os
from pathlib import Path
import customtkinter as ctk

PROJECT_ROOT = Path(__file__).resolve().parents[1]
ASSETS_DIR = PROJECT_ROOT / "assets"
LOGO_PNG_PATH = ASSETS_DIR / "sentinel_logo.png"
LOGO_ICO_PATH = ASSETS_DIR / "sentinel.ico"
_LOGO_CACHE = {}


COLORS = {
    # Canvas & Foundations (Clean White & Soft Light Slate)
    "app_bg": "#F8FAFC",           # Clean Soft Slate Canvas
    "surface": "#FFFFFF",          # Crisp Pure White Surface
    "surface_alt": "#F1F5F9",      # Light Slate for Inputs & Nested Tiles
    "card": "#FFFFFF",             # Crisp White Card Surface
    "card_hover": "#F8FAFC",       # Subtle card hover state
    "sidebar_bg": "#FFFFFF",       # Navigation rail background (Pure White)

    # Hairline Borders (Precision borders, like Linear/Stripe/Upstream)
    "border": "#E2E8F0",           # 1px structural hairline border
    "border_soft": "#EEF2F6",      # Subtle separator border
    "border_focus": "#0F172A",     # Active / focused element border (Deep Ink)

    # High-contrast Typography (Deep Ink Charcoal & Slate)
    "text": "#0F172A",             # Deep Ink Charcoal (Headings & Main Text)
    "text_secondary": "#475569",   # Slate 600 (Subtitles, Secondary Labels)
    "text_muted": "#64748B",       # Slate 500 (Hints, Timestamps, Captions)
    "text_disabled": "#94A3B8",    # Inactive / Disabled Text

    # Purposeful Brand & Role Accents (Clean Deep Ink & Indigo)
    "primary": "#0F172A",          # Deep Ink Charcoal (Upstream / Vercel style)
    "primary_hover": "#1E293B",
    "primary_soft": "#4F46E5",     # Refined Indigo
    "primary_glow": "#EEF2FF",

    # Manager, Resident & Staff identities
    "manager": "#4F46E5",          # Refined Indigo
    "manager_hover": "#4338CA",
    "resident": "#0284C7",         # Sky Slate
    "resident_hover": "#0369A1",
    "staff": "#059669",            # Clean Emerald
    "staff_hover": "#047857",

    # Status Indicators (Soft Pastel Badges + Deep Semantic Text)
    "success": "#059669",          # Clean Emerald
    "success_soft": "#10B981",
    "success_bg": "#ECFDF5",       # Soft Light Green Tint
    "warning": "#D97706",          # Warm Amber
    "warning_hover": "#B45309",
    "warning_bg": "#FFFBEB",       # Soft Light Amber Tint
    "danger": "#DC2626",           # Sharp Crimson
    "danger_hover": "#B91C1C",
    "danger_dark": "#991B1B",
    "danger_bg": "#FEF2F2",        # Soft Light Red Tint
    "info": "#0284C7",             # Sky Slate Information
    "info_bg": "#F0F9FF",
}

FONTS = {
    "brand": ("Segoe UI", 18, "bold"),
    "page_title": ("Segoe UI", 22, "bold"),
    "section_title": ("Segoe UI", 15, "bold"),
    "card_title": ("Segoe UI", 12, "bold"),
    "kpi_value": ("Segoe UI", 26, "bold"),
    "button": ("Segoe UI", 12, "bold"),
    "body": ("Segoe UI", 12),
    "body_bold": ("Segoe UI", 12, "bold"),
    "caption": ("Segoe UI", 10),
    "caption_bold": ("Segoe UI", 10, "bold"),
    "badge": ("Segoe UI", 9, "bold"),
    "mono": ("Consolas", 11),
    "emoji": ("Segoe UI Emoji", 24),
}

SPACING = {
    "page_x": 24,
    "page_y": 18,
    "section": 14,
    "card": 12,
    "control": 8,
}

SIZES = {
    "sidebar_width": 270,
    "sidebar_button_width": 246,
    "button_height": 40,
    "small_button_height": 32,
    "corner": 10,
    "card_corner": 14,
}

# Backward compatibility aliases for legacy modules
BG_COLOR = COLORS["app_bg"]
CARD_COLOR = COLORS["card"]
CARD_RADIUS = SIZES["card_corner"]
TEXT_COLOR = COLORS["text"]
SECONDARY_TEXT = COLORS["text_secondary"]
PRIMARY_COLOR = COLORS["primary"]
PRIMARY_HOVER = COLORS["primary_hover"]
SUCCESS_COLOR = COLORS["success"]
DANGER_COLOR = COLORS["danger"]
WARNING_COLOR = COLORS["warning"]
BUTTON_RADIUS = SIZES["corner"]
BUTTON_HEIGHT = SIZES["button_height"]
BUTTON_FONT = FONTS["button"]
CARD_TITLE_FONT = FONTS["card_title"]
CARD_NUMBER_FONT = FONTS["kpi_value"]
NORMAL_FONT = FONTS["body"]
SUBTITLE_FONT = FONTS["section_title"]


def initialize_theme():
    """Apply the global Upstream light-mode enterprise appearance across all widgets."""
    ctk.set_appearance_mode("light")
    ctk.set_default_color_theme("blue")

    try:
        from customtkinter import ThemeManager
        tm = ThemeManager.theme

        # Base canvases and windows (Soft Clean Slate)
        tm["CTk"]["fg_color"] = [COLORS["app_bg"], COLORS["app_bg"]]
        tm["CTkToplevel"]["fg_color"] = [COLORS["app_bg"], COLORS["app_bg"]]

        # Pure White Elevated Surfaces with 1px border
        tm["CTkFrame"]["fg_color"] = [COLORS["surface"], COLORS["surface"]]
        tm["CTkFrame"]["border_color"] = [COLORS["border"], COLORS["border"]]
        tm["CTkFrame"]["corner_radius"] = SIZES["corner"]

        # Clean White Buttons with hairline border and dark ink text
        tm["CTkButton"]["fg_color"] = [COLORS["surface"], COLORS["surface"]]
        tm["CTkButton"]["hover_color"] = [COLORS["surface_alt"], COLORS["surface_alt"]]
        tm["CTkButton"]["border_color"] = [COLORS["border"], COLORS["border"]]
        tm["CTkButton"]["border_width"] = 1
        tm["CTkButton"]["text_color"] = [COLORS["text"], COLORS["text"]]
        tm["CTkButton"]["corner_radius"] = 8

        # Inputs & Search Bars
        tm["CTkEntry"]["fg_color"] = [COLORS["surface"], COLORS["surface"]]
        tm["CTkEntry"]["border_color"] = [COLORS["border"], COLORS["border"]]
        tm["CTkEntry"]["text_color"] = [COLORS["text"], COLORS["text"]]
        tm["CTkEntry"]["placeholder_text_color"] = [COLORS["text_muted"], COLORS["text_muted"]]
        tm["CTkEntry"]["corner_radius"] = 8

        # Text Labels
        tm["CTkLabel"]["text_color"] = [COLORS["text"], COLORS["text"]]

        # Dropdowns & Option Menus
        tm["CTkOptionMenu"]["fg_color"] = [COLORS["surface"], COLORS["surface"]]
        tm["CTkOptionMenu"]["button_color"] = [COLORS["surface_alt"], COLORS["surface_alt"]]
        tm["CTkOptionMenu"]["button_hover_color"] = [COLORS["border"], COLORS["border"]]
        tm["CTkOptionMenu"]["text_color"] = [COLORS["text"], COLORS["text"]]
        tm["CTkOptionMenu"]["corner_radius"] = 8

        tm["CTkComboBox"]["fg_color"] = [COLORS["surface"], COLORS["surface"]]
        tm["CTkComboBox"]["border_color"] = [COLORS["border"], COLORS["border"]]
        tm["CTkComboBox"]["button_color"] = [COLORS["surface_alt"], COLORS["surface_alt"]]
        tm["CTkComboBox"]["button_hover_color"] = [COLORS["border"], COLORS["border"]]
        tm["CTkComboBox"]["corner_radius"] = 8

        # Scrollbars
        tm["CTkScrollbar"]["button_color"] = [COLORS["border"], COLORS["border"]]
        tm["CTkScrollbar"]["button_hover_color"] = [COLORS["text_muted"], COLORS["text_muted"]]

        # Dropdown popup menu
        tm["DropdownMenu"]["fg_color"] = [COLORS["surface"], COLORS["surface"]]
        tm["DropdownMenu"]["hover_color"] = [COLORS["surface_alt"], COLORS["surface_alt"]]
        tm["DropdownMenu"]["text_color"] = [COLORS["text"], COLORS["text"]]

        # Checkboxes & Progress
        tm["CTkCheckBox"]["fg_color"] = [COLORS["primary"], COLORS["primary"]]
        tm["CTkCheckBox"]["hover_color"] = [COLORS["primary_hover"], COLORS["primary_hover"]]
        tm["CTkCheckBox"]["border_color"] = [COLORS["border"], COLORS["border"]]
        tm["CTkProgressBar"]["fg_color"] = [COLORS["surface_alt"], COLORS["surface_alt"]]
        tm["CTkProgressBar"]["progress_color"] = [COLORS["primary"], COLORS["primary"]]

        # Ensure all CTkToplevel popups inherit light background and Sentinel icon
        if not getattr(ctk.CTkToplevel, "_sentinel_patched", False):
            _orig_toplevel_init = ctk.CTkToplevel.__init__

            def _sentinel_toplevel_init(self_win, *args, **kwargs):
                kwargs.setdefault("fg_color", COLORS["app_bg"])
                _orig_toplevel_init(self_win, *args, **kwargs)
                apply_window_icon(self_win)

            ctk.CTkToplevel.__init__ = _sentinel_toplevel_init
            ctk.CTkToplevel._sentinel_patched = True
    except Exception as e:
        print("ThemeManager initialization notice:", e)


def apply_window_icon(window):
    """Apply the custom Sentinel AI .ico icon to a root or Toplevel window."""
    if not LOGO_ICO_PATH.is_file():
        return
    ico_str = str(LOGO_ICO_PATH)
    def _set():
        try:
            window.iconbitmap(ico_str)
        except Exception:
            pass
    _set()
    try:
        # CustomTkinter schedules its default icon after 200ms on Windows
        window.after(250, _set)
    except Exception:
        pass


def get_brand_logo(size=(44, 44)):
    """Return a cached CTkImage for the Sentinel AI shield logo, or None."""
    key = tuple(size)
    if key in _LOGO_CACHE:
        return _LOGO_CACHE[key]
    if not LOGO_PNG_PATH.is_file():
        return None
    try:
        from PIL import Image
        img = Image.open(LOGO_PNG_PATH)
        ctk_img = ctk.CTkImage(light_image=img, dark_image=img, size=key)
        _LOGO_CACHE[key] = ctk_img
        return ctk_img
    except Exception:
        return None


def configure_root(root):
    """Apply the Sentinel background, brand icon, and scaling to the root window."""
    root.configure(fg_color=COLORS["app_bg"])
    apply_window_icon(root)
    try:
        ctk.set_widget_scaling(1.0)
        ctk.set_window_scaling(1.0)
    except (AttributeError, ValueError):
        pass
    return root


def frame_style(kind="surface"):
    if kind == "card":
        return {
            "fg_color": COLORS["card"],
            "corner_radius": SIZES["card_corner"],
            "border_width": 1,
            "border_color": COLORS["border"],
        }
    if kind == "subtle":
        return {
            "fg_color": COLORS["surface_alt"],
            "corner_radius": SIZES["corner"],
            "border_width": 1,
            "border_color": COLORS["border_soft"],
        }
    return {
        "fg_color": COLORS["surface"],
        "corner_radius": SIZES["corner"],
        "border_width": 1,
        "border_color": COLORS["border"],
    }


def button_style(variant="primary"):
    variants = {
        "primary": (COLORS["primary"], COLORS["primary_hover"], "#FFFFFF"),
        "manager": (COLORS["manager"], COLORS["manager_hover"], "#FFFFFF"),
        "resident": (COLORS["resident"], COLORS["resident_hover"], "#FFFFFF"),
        "staff": (COLORS["staff"], COLORS["staff_hover"], "#FFFFFF"),
        "success": (COLORS["success"], COLORS["staff_hover"], "#FFFFFF"),
        "warning": (COLORS["warning_bg"], COLORS["warning_hover"], COLORS["warning"]),
        "danger": (COLORS["danger"], COLORS["danger_hover"], "#FFFFFF"),
        "neutral": (COLORS["surface"], COLORS["surface_alt"], COLORS["text"]),
        "subtle": ("transparent", COLORS["surface_alt"], COLORS["text_secondary"]),
    }
    color, hover, text_col = variants.get(variant, variants["primary"])
    return {
        "height": SIZES["button_height"],
        "corner_radius": 8,
        "fg_color": color,
        "hover_color": hover,
        "text_color": text_col,
        "font": FONTS["button"],
    }


def status_color(status):
    normalized = str(status or "").strip().upper()
    if normalized in {"ACTIVE", "APPROVED", "COMPLETED", "PAID", "RESOLVED", "SUCCESS", "IN", "INSIDE"}:
        return COLORS["success"]
    if normalized in {"PENDING", "OPEN", "ASSIGNED", "IN_PROGRESS", "DRAFT", "WARNING"}:
        return COLORS["warning"]
    if normalized in {"REJECTED", "FAILED", "CANCELLED", "OVERDUE", "DENIED", "BLACKLISTED"}:
        return COLORS["danger"]
    return COLORS["text_muted"]


def apply_button_consistency(container):
    """Standardize geometry/fonts and upgrade buttons to the clean white SaaS design system."""
    for widget in container.winfo_children():
        if isinstance(widget, ctk.CTkButton):
            try:
                current_height = float(widget.cget("height") or 0)
                current_fg = str(widget.cget("fg_color") or "").strip().lower()

                # Upgrade generic rainbow buttons to sleek white buttons with 1px border
                if current_fg in {
                    "#7c3aed", "#0f766e", "#2563eb", "#1f2937", "#111827", "#1e3a8a",
                    "#374151", "#182030", "#121824", "#151c28", "#1f6aa5", "#3b8ed0"
                }:
                    widget.configure(
                        height=max(current_height, SIZES["button_height"]),
                        corner_radius=8,
                        fg_color=COLORS["surface"],
                        hover_color=COLORS["surface_alt"],
                        border_width=1,
                        border_color=COLORS["border"],
                        text_color=COLORS["text"],
                        font=FONTS["button"],
                        anchor="w",
                    )
                else:
                    widget.configure(
                        height=max(current_height, SIZES["button_height"]),
                        corner_radius=8,
                        font=FONTS["button"],
                    )
            except Exception:
                pass
        try:
            apply_button_consistency(widget)
        except Exception:
            continue


def install_sidebar_active_state(sidebar, exclude_widgets=(), default_active=None):
    """Wrap sidebar CTkButtons to highlight the currently selected route."""
    excluded = set(exclude_widgets or ())
    nav_buttons = []

    def _collect(container):
        for w in container.winfo_children():
            if isinstance(w, ctk.CTkButton):
                if w not in excluded:
                    nav_buttons.append(w)
            else:
                try:
                    _collect(w)
                except Exception:
                    pass

    _collect(sidebar)

    def _activate(active_btn):
        for btn in nav_buttons:
            try:
                if btn is active_btn:
                    btn.configure(
                        fg_color=COLORS["primary"],
                        hover_color=COLORS["primary_hover"],
                        text_color="#FFFFFF",
                        border_width=1,
                        border_color=COLORS["primary"],
                    )
                else:
                    btn.configure(
                        fg_color=COLORS["surface"],
                        hover_color=COLORS["surface_alt"],
                        text_color=COLORS["text"],
                        border_width=1,
                        border_color=COLORS["border"],
                    )
            except Exception:
                pass

    for btn in nav_buttons:
        try:
            orig_cmd = btn.cget("command")
            if callable(orig_cmd):
                def _wrapped(b=btn, c=orig_cmd):
                    _activate(b)
                    return c()
                btn.configure(command=_wrapped)
        except Exception:
            pass

    if default_active is not None and default_active in nav_buttons:
        _activate(default_active)

    return _activate


def configure_treeview_style(style=None):
    """Configure modern light enterprise SaaS styling for ttk.Treeview tables."""
    import tkinter.ttk as ttk
    if style is None:
        style = ttk.Style()
    style.theme_use("default")

    # Generic & Custom Treeviews
    for base in ["Treeview", "Sentinel.Family.Treeview", "Sentinel.Visitors.Treeview"]:
        style.configure(
            base,
            background=COLORS["surface"],
            foreground=COLORS["text"],
            fieldbackground=COLORS["surface"],
            rowheight=36,
            font=FONTS["body"],
            borderwidth=0,
        )
        style.configure(
            f"{base}.Heading",
            background=COLORS["surface_alt"],
            foreground=COLORS["text"],
            font=FONTS["body_bold"],
            padding=8,
            borderwidth=1,
            relief="flat",
        )
        style.map(
            base,
            background=[("selected", COLORS["surface_alt"])],
            foreground=[("selected", COLORS["text"])],
        )
        style.map(
            f"{base}.Heading",
            background=[("active", COLORS["border_soft"])],
            foreground=[("active", COLORS["text"])],
        )
    return style


def page_header(parent, title, subtitle="", back_callback=None, icon=""):
    """Create a consistent page header and return its frame."""
    header = ctk.CTkFrame(parent, fg_color="transparent")
    header.pack(fill="x", padx=SPACING["page_x"], pady=(SPACING["page_y"], 12))
    if callable(back_callback):
        ctk.CTkButton(
            header,
            text="← Back",
            width=80,
            height=32,
            command=back_callback,
            fg_color=COLORS["surface"],
            hover_color=COLORS["surface_alt"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            corner_radius=8,
            font=FONTS["button"],
        ).pack(side="left", padx=(0, 12))
    title_box = ctk.CTkFrame(header, fg_color="transparent")
    title_box.pack(side="left", fill="x", expand=True)
    ctk.CTkLabel(
        title_box,
        text=f"{icon} {title}".strip(),
        font=FONTS["page_title"],
        text_color=COLORS["text"],
    ).pack(anchor="w")
    if subtitle:
        ctk.CTkLabel(
            title_box,
            text=subtitle,
            font=FONTS["body"],
            text_color=COLORS["text_secondary"],
        ).pack(anchor="w", pady=(2, 0))
    return header
