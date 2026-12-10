# utils/logger.py
# Base logging configuration adapted from Multi-Agent-AI-App (MIT License, Copyright (c) 2025 Gurpreet Kaur).
# Secret redaction and compliance filtering Copyright (c) 2026 Anany Tripathi.
# See THIRD_PARTY_NOTICES.md for full third-party license notices.

import os
import re
import sys
from typing import TYPE_CHECKING, Any

from loguru import logger

if TYPE_CHECKING:
    from loguru import Record

_SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_-]{12,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._-]+"),
    re.compile(
        r"(?i)((?:OPENAI_API_KEY|GITHUB_API_TOKEN|API_KEY|TOKEN)\s*[=:]\s*)[^\s,;\"']+"
    ),
]


def sanitize_sensitive_data(text: Any) -> str:
    """Redact common API keys and secret token patterns from text before logging."""
    value = str(text)
    for pattern in _SECRET_PATTERNS:
        if pattern.groups >= 1:
            value = pattern.sub(r"\1[REDACTED]", value)
        else:
            value = pattern.sub("[REDACTED]", value)
    return value


def _sanitize_record(record: "Record") -> None:
    """Loguru patcher to redact secrets from log messages."""
    record["message"] = sanitize_sensitive_data(record["message"])


# Create logs directory if it doesn't exist
if not os.path.exists("logs"):
    os.makedirs("logs")

# Configure logger with automatic secret redaction
logger.remove()
logger.configure(patcher=_sanitize_record)
logger.add(
    sys.stdout,
    level="INFO",
    format="<green>{time}</green> <level>{message}</level>",
)
logger.add(
    "logs/multi_agent_system.log",
    rotation="1 MB",
    retention="10 days",
    level="DEBUG",
    format="{time} {level} {message}",
)
