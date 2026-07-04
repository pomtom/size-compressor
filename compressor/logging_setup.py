"""Central logging configuration for CLI and GUI entry points."""

from __future__ import annotations

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

PACKAGE_LOGGER = "compressor"


def setup_logging(verbose: bool = False, log_file: str | Path | None = None) -> None:
    """Configure the package logger.

    Console gets INFO (DEBUG with ``verbose``); the optional rotating log
    file always captures DEBUG for post-mortem inspection.
    """
    logger = logging.getLogger(PACKAGE_LOGGER)
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()

    console = logging.StreamHandler()
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
    logger.addHandler(console)

    if log_file:
        file_handler = RotatingFileHandler(
            log_file, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s"
        ))
        logger.addHandler(file_handler)


def get_logger(name: str) -> logging.Logger:
    """Child logger under the package namespace, e.g. ``compressor.pdf``."""
    return logging.getLogger(f"{PACKAGE_LOGGER}.{name}")
