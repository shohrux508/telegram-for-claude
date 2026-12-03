"""Logging setup. Everything goes to stderr: stdout belongs to the MCP stdio transport."""

from __future__ import annotations

import logging
import sys

import structlog
from structlog.typing import EventDict, WrappedLogger

# Never logged, whoever passes them: login secrets typed into core's Mini App (T-16).
SECRET_FIELDS = frozenset({"phone", "code", "password", "phone_code_hash", "session"})


def redact_secrets(_: WrappedLogger, __: str, event_dict: EventDict) -> EventDict:
    for key in SECRET_FIELDS & event_dict.keys():
        value = event_dict[key]
        # A phone already masked by the worker (it has no run of digits) may stay.
        if not (key == "phone" and isinstance(value, str) and "**" in value):
            event_dict[key] = "[redacted]"
    return event_dict


def configure_logging(level: str = "INFO") -> None:
    numeric_level = logging.getLevelNamesMapping()[level]
    logging.basicConfig(stream=sys.stderr, level=numeric_level, format="%(message)s", force=True)
    # Telethon is chatty at INFO (every connect and reconnect).
    logging.getLogger("telethon").setLevel(max(numeric_level, logging.WARNING))
    structlog.configure(
        processors=[
            # The worker binds who is asking (X-TG-Person) for the length of a request.
            structlog.contextvars.merge_contextvars,
            redact_secrets,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.dev.ConsoleRenderer(colors=False),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(numeric_level),
        logger_factory=structlog.PrintLoggerFactory(file=sys.stderr),
        cache_logger_on_first_use=True,
    )
