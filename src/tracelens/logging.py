"""Centralised logging configuration for TraceLens.

We use the standard library :mod:`logging` with a :class:`rich.logging.RichHandler`
so CLI output stays readable. Library code never configures logging on import;
:func:`configure_logging` is called explicitly by the CLI / API entry points.
"""

from __future__ import annotations

import logging

from rich.logging import RichHandler

_CONFIGURED = False

LOGGER_NAME = "tracelens"


def get_logger(name: str | None = None) -> logging.Logger:
    """Return a logger namespaced under ``tracelens``."""
    if name is None or name == LOGGER_NAME:
        return logging.getLogger(LOGGER_NAME)
    return logging.getLogger(f"{LOGGER_NAME}.{name}")


def configure_logging(level: int | str = logging.INFO, *, quiet: bool = False) -> None:
    """Configure the ``tracelens`` logger.

    Idempotent: repeated calls only adjust the level. ``quiet`` raises the
    threshold to ``WARNING`` regardless of ``level`` so ``--quiet`` flags work.
    """
    global _CONFIGURED
    logger = logging.getLogger(LOGGER_NAME)
    effective = logging.WARNING if quiet else level
    logger.setLevel(effective)

    if not _CONFIGURED:
        handler = RichHandler(
            rich_tracebacks=True,
            show_time=False,
            show_path=False,
            markup=False,
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
        logger.propagate = False
        _CONFIGURED = True
