"""Centralised logging with automatic masking of sensitive values."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path

_SENSITIVE_KEYS = ("password", "passwd", "secret", "token", "authorization", "api_key", "apikey")
_SENSITIVE_PATTERN = re.compile(
    r"(?P<key>[\"']?(?:" + "|".join(_SENSITIVE_KEYS) + r")[\"']?\s*[:=]\s*)"
    r"(?P<quote>[\"']?)(?P<value>[^\"',\s}]+)",
    re.IGNORECASE,
)
_BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
MASK = "***"

_configured = False


def mask_sensitive(text: str) -> str:
    """Replace values of sensitive keys and bearer tokens with a mask."""
    # Bearer first: the key pattern would otherwise mask only the word "Bearer".
    text = _BEARER_PATTERN.sub(rf"\1{MASK}", text)
    return _SENSITIVE_PATTERN.sub(lambda m: f"{m['key']}{m['quote']}{MASK}", text)


def mask_mapping(data: object) -> object:
    """Recursively mask sensitive keys inside dicts/lists (for evidence attachments)."""
    if isinstance(data, dict):
        return {
            k: MASK if any(s in str(k).lower() for s in _SENSITIVE_KEYS) else mask_mapping(v)
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [mask_mapping(item) for item in data]
    return data


class SensitiveDataFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = mask_sensitive(record.getMessage())
        record.args = None
        return True


def configure_logging(level: str = "INFO", directory: Path | str = "logs") -> None:
    """Configure root logging once per process (each xdist worker gets its own file)."""
    global _configured
    if _configured:
        return

    log_dir = Path(directory)
    log_dir.mkdir(parents=True, exist_ok=True)
    worker = os.getenv("PYTEST_XDIST_WORKER", "main")

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s", "%Y-%m-%d %H:%M:%S"
    )
    file_handler = logging.FileHandler(log_dir / f"execution_{worker}.log", encoding="utf-8")
    file_handler.setFormatter(formatter)
    file_handler.addFilter(SensitiveDataFilter())

    root = logging.getLogger()
    root.setLevel(level.upper())
    root.addHandler(file_handler)
    for noisy in ("urllib3", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    _configured = True


def get_logger(name: str) -> logging.Logger:
    logger = logging.getLogger(name)
    if not any(isinstance(f, SensitiveDataFilter) for f in logger.filters):
        logger.addFilter(SensitiveDataFilter())
    return logger
