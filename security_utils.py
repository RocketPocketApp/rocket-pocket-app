"""Security helpers shared by the backend and the Telegram worker.

The main job of this module is to make sure secrets never reach logs.
Telegram Bot API URLs contain the bot token, and HTTP client libraries log
full request URLs at INFO level by default.  A single polling loop is enough
to write the token thousands of times into a log file, a Docker log or an
AI-agent transcript.
"""

from __future__ import annotations

import logging
import re

# Telegram Bot API token: 123456789:AA... (also matches tokens inside URLs).
_TELEGRAM_TOKEN_RE = re.compile(r"(?<![0-9])\d{8,10}:[A-Za-z0-9_-]{30,}")
# GitHub tokens (classic + fine-grained + OAuth/App tokens).
_GITHUB_TOKEN_RE = re.compile(r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")
# Generic bearer/api-key style values that are commonly copied into logs.
_BEARER_RE = re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s,;]+")


def redact_text(message: str) -> str:
    """Return a copy of *message* with known secret formats replaced."""

    redacted = _TELEGRAM_TOKEN_RE.sub("<redacted-telegram-token>", message)
    redacted = _GITHUB_TOKEN_RE.sub("<redacted-github-token>", redacted)
    return _BEARER_RE.sub(r"\1<redacted>", redacted)


class RedactSecretsFilter(logging.Filter):
    """Replace secret-looking substrings in log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True

        redacted = redact_text(message)
        if redacted != message:
            record.msg = redacted
            record.args = ()
        return True


def install_secret_redaction() -> None:
    """Attach the redaction filter to the root logger and noisy HTTP loggers.

    Idempotent: it is safe to call this from every entry point.
    """

    redactor = RedactSecretsFilter()

    # Records emitted directly to these loggers are filtered before they are
    # handed to their handlers.
    for name in (
        "",
        "httpx",
        "httpx2",
        "httpcore",
        "httpcore2",
        "aiogram",
        "aiohttp",
        "uvicorn",
        "uvicorn.error",
        "uvicorn.access",
        "secure_backend",
        "tg_bot",
        "entrypoint",
        "database",
    ):
        logger = logging.getLogger(name)
        if not any(isinstance(f, RedactSecretsFilter) for f in logger.filters):
            logger.addFilter(redactor)

    # Records propagated from child loggers are filtered by the handlers.
    for handler in logging.getLogger().handlers:
        if not any(isinstance(f, RedactSecretsFilter) for f in handler.filters):
            handler.addFilter(redactor)

    # HTTP client libraries log every request URL, including the token, at
    # INFO level.  Keep their warnings/errors, but suppress the request spam.
    for name in ("httpx", "httpx2", "httpcore", "httpcore2"):
        logging.getLogger(name).setLevel(logging.WARNING)
