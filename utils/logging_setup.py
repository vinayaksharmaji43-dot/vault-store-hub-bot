"""Logging setup with automatic redaction of secrets (tokens, DB URLs)."""

import logging
import re
import sys


class SecretRedactingFilter(logging.Filter):
    """Redacts bot tokens and database credentials from log records."""

    TOKEN_PATTERN = re.compile(r"\b\d{8,12}:[A-Za-z0-9_-]{30,}\b")
    DSN_PATTERN = re.compile(r"(postgres(?:ql)?://[^:]+:)([^@]+)(@)")

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self._redact(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    self._redact(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: self._redact(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True

    def _redact(self, text: str) -> str:
        text = self.TOKEN_PATTERN.sub("[REDACTED_BOT_TOKEN]", text)
        text = self.DSN_PATTERN.sub(r"\1[REDACTED_PASSWORD]\3", text)
        return text


def setup_logging(level: str = "INFO") -> None:
    """Configure root logger with structured format and secret redaction."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(SecretRedactingFilter())
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers.clear()
    root.setLevel(numeric_level)
    root.addHandler(handler)

    # Quiet noisy third-party loggers slightly
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)
    logging.getLogger("aiohttp.access").setLevel(logging.WARNING)
