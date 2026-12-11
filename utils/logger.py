# utils/logger.py

import json
import os
import re
import sys
from typing import TYPE_CHECKING, Any, Dict, Optional

from loguru import logger

if TYPE_CHECKING:
    from loguru import Record

_SENSITIVE_VALUE_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_-]{12,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9_]{16,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"(https?://[^/\s:@]+:)[^@\s/]+(@)"),
    re.compile(r"(?i)(Bearer\s+|Basic\s+)[A-Za-z0-9._+/=-]+"),
    re.compile(
        r"(?i)((?:OPENAI_API_KEY|GITHUB_API_TOKEN|AGENTFORGE_SESSION_SECRET|"
        r"AGENTFORGE_ADMIN_PASSWORD|API_KEY|PASSWORD|SECRET|TOKEN)\s*[=:]\s*)[^\s,;\"']+"
    ),
]

_SENSITIVE_KEY_TOKENS = ("password", "secret", "token", "api_key", "authorization")


def sanitize_sensitive_data(text: Any) -> str:
    """Redact API keys, tokens, passwords, and credential fragments from text."""
    value = "" if text is None else str(text)
    for pattern in _SENSITIVE_VALUE_PATTERNS:
        if pattern.groups == 2:
            value = pattern.sub(r"\1[REDACTED]\2", value)
        elif pattern.groups == 1:
            value = pattern.sub(r"\1[REDACTED]", value)
        else:
            value = pattern.sub("[REDACTED]", value)
    return value


def sanitize_mapping(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Recursively redact sensitive keys and credential patterns in dictionaries."""
    cleaned: Dict[str, Any] = {}
    for key, val in payload.items():
        key_lower = str(key).lower()
        if any(tok in key_lower for tok in _SENSITIVE_KEY_TOKENS):
            cleaned[key] = "[REDACTED]"
        elif isinstance(val, dict):
            cleaned[key] = sanitize_mapping(val)
        elif isinstance(val, list):
            cleaned[key] = [
                (
                    sanitize_mapping(item)
                    if isinstance(item, dict)
                    else sanitize_sensitive_data(item)
                )
                for item in val
            ]
        elif isinstance(val, str):
            cleaned[key] = sanitize_sensitive_data(val)
        else:
            cleaned[key] = val
    return cleaned


def _patch_redaction(record: "Record") -> None:
    """Apply automatic secret redaction to every Loguru record message."""
    record["message"] = sanitize_sensitive_data(record["message"])


def configure_logger(
    log_dir: Optional[str] = None,
    log_file: str = "agentforge.log",
    console_level: Optional[str] = None,
    file_level: str = "DEBUG",
) -> None:
    """Configure Loguru console and rotating-file sinks with secret redaction."""
    target_dir: str = log_dir or os.getenv("AGENTFORGE_LOG_DIR") or "logs"
    target_console_level: str = (
        console_level or os.getenv("AGENTFORGE_LOG_LEVEL") or "INFO"
    )

    logger.remove()
    logger.configure(patcher=_patch_redaction)
    logger.add(
        sys.stdout,
        level=target_console_level,
        format="<green>{time:YYYY-MM-DD HH:mm:ss}</green> | <level>{level}</level> | {message}",
    )

    try:
        os.makedirs(target_dir, exist_ok=True)
        log_path = os.path.join(target_dir, log_file)
        logger.add(
            log_path,
            rotation="5 MB",
            retention="14 days",
            level=file_level,
            format="{time:YYYY-MM-DD HH:mm:ss} | {level} | {message}",
        )
    except OSError as exc:
        logger.warning(
            f"[Logger] File logging disabled ({sanitize_sensitive_data(exc)}); using stdout only."
        )


def log_structured_event(event_type: str, details: str, **fields: Any) -> None:
    """Emit a secret-sanitized structured JSON log entry."""
    payload = {
        "event": event_type,
        "details": sanitize_sensitive_data(details),
        "fields": sanitize_mapping(fields),
    }
    logger.info(json.dumps(payload, default=str))


configure_logger()
