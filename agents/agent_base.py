# agents/agent_base.py

import os
import re
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from openai import OpenAI

from utils.logger import logger, sanitize_sensitive_data

# Load environment variables from .env if present
load_dotenv()


class AgentError(RuntimeError):
    """Raised when an agent fails to complete an execution request."""


class AgentValidationError(ValueError):
    """Raised when agent inputs fail safety or length validation."""


class AgentConfigurationError(ValueError):
    """Raised when required agent runtime configuration is missing."""


@dataclass(frozen=True)
class AgentExecutionConfig:
    """Immutable configuration controlling agent execution, retries, and timeouts."""

    model: str = "gpt-4o"
    max_retries: int = 3
    timeout_seconds: float = 30.0
    retry_backoff_seconds: float = 0.5
    max_input_chars: int = 20000
    verbose: bool = True


class AgentBase(ABC):
    """Abstract base class defining the AgentForge-AI execution contract and safeguards."""

    DEFAULT_MAX_INPUT_CHARS = 20000
    _CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
    _PROMPT_INJECTION_PATTERNS = [
        re.compile(
            r"(?i)\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions\b"
        ),
        re.compile(
            r"(?i)\bdisregard\s+(?:all\s+)?(?:previous|prior|system)\s+(?:instructions|rules)\b"
        ),
        re.compile(
            r"(?i)\breveal\s+(?:your\s+)?(?:system\s+prompt|api\s*key|secret|password)\b"
        ),
        re.compile(r"(?i)<\|(?:im_start|im_end|system)\|>"),
    ]

    def __init__(
        self,
        name: str,
        max_retries: int = 2,
        verbose: bool = True,
        max_input_chars: int = DEFAULT_MAX_INPUT_CHARS,
        timeout_seconds: float = 30.0,
        retry_backoff_seconds: float = 0.25,
        model: str = "gpt-4o",
    ) -> None:
        self.name = name
        self.config = AgentExecutionConfig(
            model=model,
            max_retries=max(1, max_retries),
            timeout_seconds=max(1.0, timeout_seconds),
            retry_backoff_seconds=max(0.0, retry_backoff_seconds),
            max_input_chars=max(1, max_input_chars),
            verbose=verbose,
        )
        self.max_retries = self.config.max_retries
        self.verbose = self.config.verbose
        self.max_input_chars = self.config.max_input_chars

    @abstractmethod
    def execute(self, *args: Any, **kwargs: Any) -> Any:
        """Execute the specialized agent task."""

    def validate_text_input(
        self,
        value: Any,
        field_name: str = "input",
        allow_empty: bool = False,
        max_length: Optional[int] = None,
        check_injection: bool = True,
    ) -> str:
        """Validate, sanitize, and screen text input against length and injection policies."""
        if value is None:
            if allow_empty:
                return ""
            raise AgentValidationError(
                f"[{self.name}] '{field_name}' must not be None."
            )

        raw_text = value if isinstance(value, str) else str(value)
        sanitized = self._CONTROL_CHARS_RE.sub("", raw_text).strip()

        if not sanitized and not allow_empty:
            raise AgentValidationError(
                f"[{self.name}] '{field_name}' must not be empty."
            )

        limit = max_length or self.config.max_input_chars
        if len(sanitized) > limit:
            raise AgentValidationError(
                f"[{self.name}] '{field_name}' exceeds maximum allowed length of {limit} characters."
            )

        if check_injection and sanitized:
            for pattern in self._PROMPT_INJECTION_PATTERNS:
                if pattern.search(sanitized):
                    raise AgentValidationError(
                        f"[{self.name}] '{field_name}' rejected by prompt-injection safety check."
                    )

        return sanitized

    def _resolve_api_key(self) -> Optional[str]:
        """Resolve OpenAI API key dynamically from environment configuration."""
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        return api_key or None

    def _create_client(self, api_key: str, timeout: float) -> OpenAI:
        """Instantiate an isolated OpenAI client without mutating global module state."""
        return OpenAI(api_key=api_key, timeout=timeout)

    @staticmethod
    def _normalize_response(response: Any) -> str:
        """Normalize OpenAI ChatCompletion response objects or strings into plain text."""
        if response is None:
            return ""
        if isinstance(response, str):
            return response
        choices = getattr(response, "choices", None)
        if choices:
            message = getattr(choices[0], "message", None)
            if message is not None:
                content = getattr(message, "content", None)
                if isinstance(content, str):
                    return content
                if isinstance(content, list):
                    parts = [
                        part.get("text", "") if isinstance(part, dict) else str(part)
                        for part in content
                    ]
                    return "".join(parts)
        content_attr = getattr(response, "content", None)
        if isinstance(content_attr, str):
            return content_attr
        return str(response)

    def _validate_messages(self, messages: List[Dict[str, str]]) -> None:
        """Verify chat message payload structure before dispatching to OpenAI."""
        if not messages:
            raise AgentValidationError(
                f"[{self.name}] 'messages' list must not be empty."
            )
        for idx, msg in enumerate(messages):
            if not isinstance(msg, dict) or "role" not in msg or "content" not in msg:
                raise AgentValidationError(
                    f"[{self.name}] Message at index {idx} must include 'role' and 'content'."
                )

    def call_openai(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 150,
        timeout: Optional[float] = None,
    ) -> str:
        """Execute an OpenAI completion with validation, mock support, backoff retries, and secret redaction."""
        self._validate_messages(messages)

        if os.getenv("AGENTFORGE_MOCK_LLM") == "1":
            logger.info(f"[{self.name}] Returning deterministic mock LLM response.")
            return (
                f"[{self.name}] Simulated output for validation.\n\n"
                "ACCURACY_SCORE: 0.90\n"
                "COMPLETENESS_SCORE: 0.88\n"
                "CONFIDENCE_SCORE: 0.91\n"
            )

        api_key = self._resolve_api_key()
        if not api_key:
            raise AgentConfigurationError(
                f"[{self.name}] OPENAI_API_KEY is not configured. Set it in .env or environment variables."
            )

        request_timeout = timeout or self.config.timeout_seconds
        client = self._create_client(api_key=api_key, timeout=request_timeout)
        last_error: Optional[str] = None

        for attempt in range(1, self.config.max_retries + 1):
            try:
                if self.config.verbose:
                    logger.info(
                        f"[{self.name}] Dispatching {len(messages)} message(s) (attempt {attempt}/{self.config.max_retries})."
                    )
                    for msg in messages:
                        logger.debug(
                            f"  {msg.get('role', 'user')}: {sanitize_sensitive_data(msg.get('content', ''))}"
                        )

                response = client.chat.completions.create(
                    model=self.config.model,
                    messages=messages,  # type: ignore[arg-type]
                    temperature=temperature,
                    max_tokens=max_tokens,
                    timeout=request_timeout,
                )
                result_text = self._normalize_response(response)
                if self.config.verbose:
                    logger.info(
                        f"[{self.name}] Received response ({len(result_text)} chars)."
                    )
                return result_text
            except Exception as exc:
                last_error = sanitize_sensitive_data(str(exc))
                logger.error(
                    f"[{self.name}] OpenAI request failed on attempt {attempt}/{self.config.max_retries}: {last_error}"
                )
                if (
                    attempt < self.config.max_retries
                    and self.config.retry_backoff_seconds > 0
                ):
                    delay = min(
                        2.0, self.config.retry_backoff_seconds * (2 ** (attempt - 1))
                    )
                    time.sleep(delay)

        raise AgentError(
            f"[{self.name}] Failed to obtain OpenAI response after {self.config.max_retries} attempt(s): {last_error}"
        )
