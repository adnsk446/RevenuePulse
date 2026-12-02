"""Structured logging configuration with secret redaction and request context."""

import contextvars
import logging
import re
import sys
from typing import Any

from backend.app.config import get_settings

request_id_ctx: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

_SECRET_PATTERNS = [
    re.compile(r"(postgresql(?:\+\w+)?://[^:\s]+:)([^@\s]+)(@)", re.IGNORECASE),
    re.compile(r"(GEMINI_API_KEY\s*[=:]\s*)(\S+)", re.IGNORECASE),
    re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),
]


def sanitize_log_text(message: str) -> str:
    """Mask database passwords and API keys from log strings."""
    cleaned = message
    for idx, pattern in enumerate(_SECRET_PATTERNS):
        if idx == 2:
            cleaned = pattern.sub("***REDACTED_KEY***", cleaned)
        else:
            cleaned = pattern.sub(r"\1***\3" if idx == 0 else r"\1***", cleaned)
    return cleaned


class ContextSanitizingFilter(logging.Filter):
    """Inject request_id and redact sensitive credentials from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_ctx.get("-")
        if isinstance(record.msg, str):
            record.msg = sanitize_log_text(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    sanitize_log_text(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: sanitize_log_text(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


def setup_logging(level: str | None = None) -> logging.Logger:
    """Configure root logger for RevenuePulse."""
    settings = get_settings()
    log_level = getattr(logging, (level or settings.log_level).upper(), logging.INFO)

    root = logging.getLogger("revenuepulse")
    if not root.handlers:
        handler = logging.StreamHandler(sys.stdout)
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)-7s | req=%(request_id)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        handler.setFormatter(formatter)
        handler.addFilter(ContextSanitizingFilter())
        root.addHandler(handler)
    root.setLevel(log_level)
    root.propagate = False
    return root


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the `revenuepulse` namespace."""
    setup_logging()
    return logging.getLogger(f"revenuepulse.{name}")


def log_structured(logger: logging.Logger, level: int, event: str, **fields: Any) -> None:
    """Emit a concise structured key=value log entry."""
    serialized = " ".join(f"{k}={v!r}" for k, v in fields.items())
    logger.log(level, "%s | %s", event, serialized)
