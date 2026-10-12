"""Central visual design system for all Sentinel AI desktop portals."""

from __future__ import annotations

import customtkinter as ctk


COLORS = {
    "app_bg": "#0B1120",
    "surface": "#111827",
    "surface_alt": "#172033",
    "card": "#1F2937",
    "card_hover": "#263449",
    "border": "#374151",
    "border_soft": "#263449",
    "text": "#F9FAFB",
    "text_secondary": "#D1D5DB",
    "text_muted": "#9CA3AF",
    "text_disabled": "#6B7280",
    "primary": "#2563EB",
    "primary_hover": "#1D4ED8",
    "primary_soft": "#93C5FD",
    "manager": "#7C3AED",
    "manager_hover": "#6D28D9",
    "resident": "#2563EB",
    "resident_hover": "#1D4ED8",
    "staff": "#0F766E",
    "staff_hover": "#115E59",
    "success": "#22C55E",
    "success_soft": "#A7F3D0",
    "warning": "#D97706",
    "warning_hover": "#B45309",
    "danger": "#DC2626",
    "danger_hover": "#B91C1C",
    "danger_dark": "#7F1D1D",
    "info": "#60A5FA",
}

FONTS = {
    "brand": ("Segoe UI", 23, "bold"),
    "page_title": ("Segoe UI", 28, "bold"),
    "section_title": ("Segoe UI", 20, "bold"),
    "card_title": ("Segoe UI", 16, "bold"),
    "button": ("Segoe UI", 13, "bold"),
    "body": ("Segoe UI", 13),
    "body_bold": ("Segoe UI", 13, "bold"),
    "caption": ("Segoe UI", 11),
    "emoji": ("Segoe UI Emoji", 28),
}

SPACING = {
    "page_x": 24,
    "page_y": 18,
    "section": 12,
    "card": 10,
    "control": 8,
}

SIZES = {
    "sidebar_width": 280,
    "sidebar_button_width": 250,
    "button_height": 44,
    "small_button_height": 34,
    "corner": 12,
    "card_corner": 16,
}


def initialize_theme():
    """Apply the global CustomTkinter appearance configuration."""
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("blue")


def configure_root(root):
    """Apply the Sentinel background and scaling to the root window."""
    root.configure(fg_color=COLORS["app_bg"])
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
    }


def button_style(variant="primary"):
    variants = {
        "primary": (COLORS["primary"], COLORS["primary_hover"]),
        "manager": (COLORS["manager"], COLORS["manager_hover"]),
        "resident": (COLORS["resident"], COLORS["resident_hover"]),
        "staff": (COLORS["staff"], COLORS["staff_hover"]),
        "warning": (COLORS["warning"], COLORS["warning_hover"]),
        "danger": (COLORS["danger"], COLORS["danger_hover"]),
        "neutral": ("#475569", "#334155"),
    }
    color, hover = variants.get(variant, variants["primary"])
    return {
        "height": SIZES["button_height"],
        "corner_radius": 10,
        "fg_color": color,
        "hover_color": hover,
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
    """Standardize geometry/fonts recursively while preserving semantic colors."""
    for widget in container.winfo_children():
        if isinstance(widget, ctk.CTkButton):
            try:
                current_height = float(widget.cget("height") or 0)
                widget.configure(
                    height=max(current_height, SIZES["button_height"]),
                    corner_radius=10,
                    font=FONTS["button"],
                )
            except Exception:
                pass
        try:
            apply_button_consistency(widget)
        except Exception:
            continue


def page_header(parent, title, subtitle="", back_callback=None, icon=""):
    """Create a consistent page header and return its frame."""
    header = ctk.CTkFrame(parent, fg_color="transparent")
    header.pack(fill="x", padx=SPACING["page_x"], pady=(SPACING["page_y"], 12))
    if callable(back_callback):
        ctk.CTkButton(
            header,
            text="← Back",
            width=90,
            command=back_callback,
            **button_style("neutral"),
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
            text_color=COLORS["text_muted"],
        ).pack(anchor="w", pady=(2, 0))
    return header
