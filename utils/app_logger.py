"""Centralized rotating application logging for Sentinel AI."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOG_DIRECTORY = PROJECT_ROOT / "logs"
LOG_FILE = LOG_DIRECTORY / "sentinel_ai.log"


def get_app_logger(name="sentinel_ai"):
    logger = logging.getLogger(name)
    if getattr(logger, "_sentinel_configured", False):
        return logger

    LOG_DIRECTORY.mkdir(parents=True, exist_ok=True)
    logger.setLevel(logging.INFO)
    logger.propagate = False

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = RotatingFileHandler(
        LOG_FILE,
        maxBytes=2 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.setLevel(logging.WARNING)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    logger._sentinel_configured = True
    return logger


def log_exception(message, error=None, logger_name="sentinel_ai"):
    logger = get_app_logger(logger_name)
    if error is None:
        logger.exception(message)
    else:
        logger.error("%s | %s", message, error, exc_info=True)


def install_global_exception_handler():
    """Record otherwise-unhandled exceptions before Python terminates."""
    logger = get_app_logger()
    original_hook = sys.excepthook

    def handle_exception(exc_type, exc_value, exc_traceback):
        if issubclass(exc_type, KeyboardInterrupt):
            original_hook(exc_type, exc_value, exc_traceback)
            return
        logger.critical(
            "Unhandled application exception",
            exc_info=(exc_type, exc_value, exc_traceback),
        )
        original_hook(exc_type, exc_value, exc_traceback)

    sys.excepthook = handle_exception
    return logger
