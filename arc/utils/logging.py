"""Logging utilities for Arc Browser."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from arc.utils.config import get_settings


def get_logger(name: str) -> logging.Logger:
    """Return a configured logger writing to logs/arc.log."""
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger

    settings = get_settings()
    level = getattr(logging, settings.arc_log_level.upper(), logging.INFO)
    logger.setLevel(level)

    try:
        settings.logs_dir.mkdir(parents=True, exist_ok=True)
        log_file: Path = settings.logs_dir / "arc.log"
        handler = RotatingFileHandler(
            log_file, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    except OSError:
        # Fallback to NullHandler if logs dir is not writable
        logger.addHandler(logging.NullHandler())

    logger.propagate = False
    return logger
