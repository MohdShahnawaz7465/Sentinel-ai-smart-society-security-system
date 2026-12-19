"""Universal page layout manager for Sentinel AI portals.

Synetica & Seto AI inspired: Sleek top header bar, live system badge,
clean hairline border separation, and responsive body container.
"""

from __future__ import annotations

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES


def create_page(parent, title):
    """Clear the parent container and initialize a standardized page layout."""

    # Clear Previous Page
    for widget in parent.winfo_children():
        try:
            widget.destroy()
        except Exception:
            pass

    # Main Page Container
    page = ctk.CTkFrame(
        parent,
        fg_color=COLORS["app_bg"],
        corner_radius=0,
    )
    page.pack(fill="both", expand=True)

    # Global Top Header Bar
    header = ctk.CTkFrame(
        page,
        height=64,
        fg_color=COLORS["surface"],
        corner_radius=0,
        border_width=1,
        border_color=COLORS["border_soft"],
    )
    header.pack(fill="x")
    header.pack_propagate(False)

    # Title Box (Left)
    title_box = ctk.CTkFrame(header, fg_color="transparent")
    title_box.pack(side="left", padx=24, fill="y")

    ctk.CTkLabel(
        title_box,
        text=title,
        font=FONTS["page_title"],
        text_color=COLORS["text"],
        anchor="w",
    ).pack(side="left", fill="y")

    # Status Pill (Right)
    status_box = ctk.CTkFrame(header, fg_color="transparent")
    status_box.pack(side="right", padx=24)

    live_badge = ctk.CTkFrame(
        status_box,
        fg_color=COLORS["success_bg"],
        corner_radius=8,
        border_width=1,
        border_color=COLORS["success"],
    )
    live_badge.pack(side="right")

    ctk.CTkLabel(
        live_badge,
        text=" ● LIVE GATE MONITOR ",
        font=FONTS["badge"],
        text_color=COLORS["success_soft"],
    ).pack(padx=10, pady=4)

    # Main Body Container
    body = ctk.CTkFrame(
        page,
        fg_color=COLORS["app_bg"],
        corner_radius=0,
    )
    body.pack(fill="both", expand=True, padx=20, pady=16)

    return body
