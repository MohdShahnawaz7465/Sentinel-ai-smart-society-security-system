"""Reusable modern UI components for Sentinel AI desktop portals.

Synetica & Seto AI inspired: Hairline borders, high data density,
clean typography, and modular card structure.
"""

from __future__ import annotations

import customtkinter as ctk
from ui.theme import (
    COLORS,
    FONTS,
    SIZES,
    CARD_COLOR,
    CARD_RADIUS,
    CARD_TITLE_FONT,
    CARD_NUMBER_FONT,
    TEXT_COLOR,
    SECONDARY_TEXT,
    PRIMARY_COLOR,
    PRIMARY_HOVER,
    BUTTON_RADIUS,
    BUTTON_HEIGHT,
    BUTTON_FONT,
    button_style,
)


# ==========================================
# Dashboard KPI Metric Card
# ==========================================

def create_dashboard_card(parent, title, value, color=None, subtitle=""):
    """Create an elevated SaaS KPI metric widget with hairline borders."""
    accent_color = color or COLORS["primary"]

    card = ctk.CTkFrame(
        parent,
        fg_color=COLORS["card"],
        corner_radius=SIZES["card_corner"],
        border_width=1,
        border_color=COLORS["border"],
        height=130,
    )
    card.pack_propagate(False)

    # Top row: Title + small indicator dot
    top_row = ctk.CTkFrame(card, fg_color="transparent")
    top_row.pack(fill="x", padx=16, pady=(14, 4))

    ctk.CTkLabel(
        top_row,
        text=title,
        font=FONTS["card_title"],
        text_color=COLORS["text_secondary"],
        anchor="w",
    ).pack(side="left")

    dot = ctk.CTkFrame(
        top_row,
        width=8,
        height=8,
        corner_radius=4,
        fg_color=accent_color,
    )
    dot.pack(side="right")
    dot.pack_propagate(False)

    # Center: Value
    ctk.CTkLabel(
        card,
        text=str(value),
        font=FONTS["kpi_value"],
        text_color=COLORS["text"],
        anchor="w",
    ).pack(fill="x", padx=16, pady=(2, 2))

    # Bottom: Subtitle / status
    if subtitle:
        ctk.CTkLabel(
            card,
            text=subtitle,
            font=FONTS["caption"],
            text_color=COLORS["text_muted"],
            anchor="w",
        ).pack(fill="x", padx=16, pady=(0, 10))

    return card


# ==========================================
# Sidebar Button
# ==========================================

def create_sidebar_button(parent, text, command):
    """Create a sleek navigation button with subtle hover states."""
    button = ctk.CTkButton(
        parent,
        text=text,
        command=command,
        fg_color=COLORS["surface"],
        hover_color=COLORS["surface_alt"],
        border_width=1,
        border_color=COLORS["border"],
        text_color=COLORS["text"],
        corner_radius=SIZES["corner"],
        height=SIZES["button_height"],
        font=FONTS["button"],
        anchor="w",
    )
    return button


# ==========================================
# Status Badge / Pill
# ==========================================

def create_badge(parent, text, variant="success"):
    """Create a compact modern status tag."""
    palette = {
        "success": (COLORS["success_bg"], COLORS["success_soft"]),
        "danger": (COLORS["danger_bg"], COLORS["danger"]),
        "warning": (COLORS["warning_bg"], COLORS["warning"]),
        "info": (COLORS["surface_alt"], COLORS["info"]),
        "neutral": (COLORS["surface_alt"], COLORS["text_secondary"]),
    }
    bg, fg = palette.get(variant, palette["neutral"])

    badge = ctk.CTkFrame(parent, fg_color=bg, corner_radius=6)
    ctk.CTkLabel(
        badge,
        text=f" {text} ",
        font=FONTS["badge"],
        text_color=fg,
    ).pack(padx=6, pady=2)
    return badge
