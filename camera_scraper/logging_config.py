"""Structured logging configuration for the Public Camera Scraper."""

import json
import logging
import sys
from datetime import datetime, timezone


class StructuredFormatter(logging.Formatter):
    """Formats log records as structured JSON."""

    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "component": getattr(record, "component", record.name),
            "message": record.getMessage(),
        }

        if hasattr(record, "operation"):
            log_entry["operation"] = record.operation

        if hasattr(record, "feed_url"):
            log_entry["feed_url"] = record.feed_url

        if hasattr(record, "duration_ms"):
            log_entry["duration_ms"] = record.duration_ms

        if hasattr(record, "context") and record.context:
            log_entry["context"] = record.context

        if record.exc_info and record.exc_info[1]:
            log_entry["error"] = str(record.exc_info[1])
            log_entry["error_type"] = type(record.exc_info[1]).__name__

        return json.dumps(log_entry)


class PlainFormatter(logging.Formatter):
    """Simple plain text formatter for development."""

    def __init__(self):
        super().__init__(
            fmt="%(asctime)s [%(levelname)-8s] %(name)s: %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )


def setup_logging(level: str = "INFO", log_format: str = "json") -> None:
    """Configure application logging.

    Args:
        level: Log level (DEBUG, INFO, WARN, ERROR).
        log_format: 'json' for structured logging, 'plain' for readable output.
    """
    root_logger = logging.getLogger("camera_scraper")
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    handler = logging.StreamHandler(sys.stdout)

    if log_format == "json":
        handler.setFormatter(StructuredFormatter())
    else:
        handler.setFormatter(PlainFormatter())

    root_logger.handlers.clear()
    root_logger.addHandler(handler)


def get_logger(component: str) -> logging.Logger:
    """Get a logger for a specific component.

    Args:
        component: Component name (e.g., 'scraper', 'validator').

    Returns:
        Configured logger instance.
    """
    return logging.getLogger(f"camera_scraper.{component}")
