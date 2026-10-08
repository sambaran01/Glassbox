"""Structured JSON logging without configuring process-global state."""

import logging
import sys
from typing import TextIO, cast

import structlog


def configure_logging(
    level: str = "INFO", *, stream: TextIO | None = None
) -> structlog.stdlib.BoundLogger:
    """Build a JSON-rendering logger with an explicit level and output stream."""
    numeric_level = logging.getLevelName(level.upper())
    if not isinstance(numeric_level, int):
        raise ValueError(f"Unknown logging level: {level}")
    return cast(
        structlog.stdlib.BoundLogger,
        structlog.wrap_logger(
            structlog.PrintLoggerFactory(file=stream or sys.stderr)(),
            processors=[
                structlog.processors.TimeStamper(fmt="iso"),
                structlog.processors.add_log_level,
                structlog.processors.JSONRenderer(),
            ],
            wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        ),
    )
