"""Non-blocking visual notification popup for Sentinel AI."""

import threading
import time

import customtkinter as ctk
from ui.theme import COLORS, FONTS, SIZES


# ==========================================================
# POPUP SETTINGS
# ==========================================================

DEFAULT_WIDTH = 380
DEFAULT_HEIGHT = 145
DEFAULT_DURATION_MS = 3000
SCREEN_MARGIN = 24
DUPLICATE_WINDOW_SECONDS = 1.0


# ==========================================================
# POPUP STATE
# ==========================================================

popup = None
_popup_after_id = None
_last_notification_key = None
_last_notification_time = 0.0
_popup_lock = threading.RLock()


# ==========================================================
# HELPERS
# ==========================================================

def _clean_text(value, default=""):
    if value is None:
        return default

    value = str(value).strip()
    return value if value else default


def _safe_color(color):
    """Return a usable CustomTkinter color."""

    if isinstance(color, (str, tuple, list)) and color:
        return color

    return COLORS["primary"]


def _notification_key(title, message):
    return (
        _clean_text(title).lower(),
        _clean_text(message).lower()
    )


def _popup_exists(target):
    if target is None:
        return False

    try:
        return bool(target.winfo_exists())
    except Exception:
        return False


def _position_popup(target, parent=None):
    """Place the popup at the upper-right of parent or current screen."""

    target.update_idletasks()

    if parent is not None and _popup_exists(parent):
        try:
            parent.update_idletasks()
            x = (
                parent.winfo_rootx()
                + parent.winfo_width()
                - DEFAULT_WIDTH
                - SCREEN_MARGIN
            )
            y = parent.winfo_rooty() + SCREEN_MARGIN
        except Exception:
            x = target.winfo_screenwidth() - DEFAULT_WIDTH - SCREEN_MARGIN
            y = SCREEN_MARGIN
    else:
        x = target.winfo_screenwidth() - DEFAULT_WIDTH - SCREEN_MARGIN
        y = SCREEN_MARGIN

    x = max(0, int(x))
    y = max(0, int(y))

    target.geometry(
        f"{DEFAULT_WIDTH}x{DEFAULT_HEIGHT}+{x}+{y}"
    )


# ==========================================================
# CLOSE NOTIFICATION
# ==========================================================

def close_notification(target=None):
    """Close the active popup or one explicitly supplied popup."""

    global popup
    global _popup_after_id

    with _popup_lock:
        closing = target if target is not None else popup

        if closing is None:
            return False

        if _popup_after_id is not None and closing == popup:
            try:
                closing.after_cancel(_popup_after_id)
            except Exception:
                pass

            _popup_after_id = None

        try:
            if closing.winfo_exists():
                closing.destroy()
        except Exception:
            pass

        if closing == popup:
            popup = None

        return True


# ==========================================================
# SHOW NOTIFICATION
# ==========================================================

def show_notification(
    title,
    message,
    color,
    parent=None,
    duration_ms=DEFAULT_DURATION_MS,
    allow_duplicate=False
):
    """
    Display a topmost visual notification and return its window.

    Compatibility:
        show_notification(title, message, color)

    This function should be called from the Tkinter UI thread, as it is in the
    Security Center camera callback.
    """

    global popup
    global _popup_after_id
    global _last_notification_key
    global _last_notification_time

    normalized_title = _clean_text(title, "Sentinel AI")
    normalized_message = _clean_text(message, "Security notification")
    normalized_color = _safe_color(color)
    key = _notification_key(normalized_title, normalized_message)
    now = time.monotonic()

    try:
        normalized_duration = max(500, int(duration_ms))
    except (TypeError, ValueError):
        normalized_duration = DEFAULT_DURATION_MS

    with _popup_lock:
        if (
            not allow_duplicate
            and key == _last_notification_key
            and 0 <= now - _last_notification_time
            < DUPLICATE_WINDOW_SECONDS
            and _popup_exists(popup)
        ):
            return popup

        close_notification()

        try:
            popup = (
                ctk.CTkToplevel(parent,
                    fg_color=COLORS["app_bg"],
                )
                if parent is not None
                else ctk.CTkToplevel(
                         fg_color=COLORS["app_bg"],
                     )
            )

            popup.title("Sentinel AI Notification")
            popup.overrideredirect(True)
            popup.attributes("-topmost", True)
            popup.resizable(False, False)

            _position_popup(popup, parent)

            frame = ctk.CTkFrame(
                popup,
                fg_color=normalized_color,
                corner_radius=15,
                border_width=1,
                border_color=(COLORS["border"], COLORS["border"])
            )
            frame.pack(fill="both", expand=True, padx=2, pady=2)

            heading_row = ctk.CTkFrame(frame, fg_color="transparent",
                              corner_radius=SIZES["corner"],
                          )
            heading_row.pack(fill="x", padx=16, pady=(13, 3))

            ctk.CTkLabel(
                heading_row,
                text=normalized_title,
                font=FONTS["card_title"],
                text_color=COLORS["text"],
                anchor="w"
            ).pack(side="left", fill="x", expand=True)

            ctk.CTkButton(
                heading_row,
                text="×",
                width=28,
                height=28,
                corner_radius=14,
                fg_color="transparent",
                hover_color=COLORS["card_hover"],
                text_color=COLORS["text"],
                font=FONTS["button"],
                command=lambda target=popup: close_notification(target)
            ).pack(side="right", padx=(8, 0))

            ctk.CTkLabel(
                frame,
                text=normalized_message,
                font=FONTS["body"],
                text_color=COLORS["text"],
                justify="left",
                anchor="w",
                wraplength=335
            ).pack(fill="x", padx=17, pady=(5, 15))

            current_popup = popup
            _popup_after_id = popup.after(
                normalized_duration,
                lambda target=current_popup: close_notification(target)
            )

            _last_notification_key = key
            _last_notification_time = now

            return popup

        except Exception as error:
            popup = None
            _popup_after_id = None
            print("Notification popup error:", error)
            return None


# ==========================================================
# STATUS
# ==========================================================

def notification_is_visible():
    with _popup_lock:
        return _popup_exists(popup)


def get_notification_status():
    """Return non-sensitive popup diagnostics."""

    with _popup_lock:
        return {
            "visible": _popup_exists(popup),
            "last_key": _last_notification_key,
            "last_time": _last_notification_time,
        }

