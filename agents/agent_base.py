# agents/agent_base.py
# Portions adapted from Multi-Agent-AI-App (MIT License, Copyright (c) 2025 Gurpreet Kaur).
# Five-pillar safety, security, and validation enhancements Copyright (c) 2026 Anany Tripathi.
# See THIRD_PARTY_NOTICES.md for full third-party license notices.

import os
import re
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional

import openai
from dotenv import load_dotenv

from utils.logger import logger, sanitize_sensitive_data

# Load environment variables from .env if present
load_dotenv()


class AgentBase(ABC):
    """Base class for all AgentForge-AI agents with safety, security, and retry controls."""

    DEFAULT_MAX_INPUT_CHARS = 20000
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
    ):
        self.name = name
        self.max_retries = max(1, max_retries)
        self.verbose = verbose
        self.max_input_chars = max_input_chars

    @abstractmethod
    def execute(self, *args: Any, **kwargs: Any) -> Any:
        pass

    def validate_text_input(
        self,
        value: Any,
        field_name: str = "input",
        allow_empty: bool = False,
        max_length: Optional[int] = None,
        check_injection: bool = True,
    ) -> str:
        """Validate, sanitize, and screen text input against prompt-injection patterns."""
        if value is None:
            if allow_empty:
                return ""
            raise ValueError(f"[{self.name}] '{field_name}' must not be None.")

        if not isinstance(value, str):
            value = str(value)

        # Strip null bytes and non-printable control chars (preserve newline/tab)
        sanitized = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value).strip()

        if not sanitized and not allow_empty:
            raise ValueError(f"[{self.name}] '{field_name}' must not be empty.")

        limit = max_length or self.max_input_chars
        if len(sanitized) > limit:
            raise ValueError(
                f"[{self.name}] '{field_name}' exceeds maximum allowed length of {limit} characters."
            )

        if check_injection and sanitized:
            for pattern in self._PROMPT_INJECTION_PATTERNS:
                if pattern.search(sanitized):
                    raise ValueError(
                        f"[{self.name}] '{field_name}' rejected by prompt-injection safety check."
                    )

        return sanitized

    def _get_api_key(self) -> Optional[str]:
        """Resolve configured OpenAI API key without hardcoding credentials."""
        return os.getenv("OPENAI_API_KEY") or getattr(openai, "api_key", None)

    def call_openai(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 150,
    ) -> str:
        """Execute an OpenAI chat completion with input checks, secret-safe logging, and retries."""
        if os.getenv("AGENTFORGE_MOCK_LLM") == "1":
            logger.info(f"[{self.name}] Returning deterministic mock LLM response.")
            return (
                f"[{self.name}] Simulated output for validation.\n\n"
                "ACCURACY_SCORE: 0.90\n"
                "COMPLETENESS_SCORE: 0.88\n"
                "CONFIDENCE_SCORE: 0.91\n"
            )

        api_key = self._get_api_key()
        if not api_key:
            raise ValueError(
                f"[{self.name}] OPENAI_API_KEY is not configured. Set it in .env or environment variables."
            )

        openai.api_key = api_key
        retries = 0
        last_error: Optional[str] = None

        while retries < self.max_retries:
            try:
                if self.verbose:
                    logger.info(
                        f"[{self.name}] Sending {len(messages)} message(s) to OpenAI."
                    )
                    for msg in messages:
                        logger.debug(
                            f"  {msg.get('role', 'user')}: {sanitize_sensitive_data(msg.get('content', ''))}"
                        )

                response = openai.chat.completions.create(
                    model="gpt-4o",
                    messages=messages,  # type: ignore[arg-type]
                    temperature=temperature,
                    max_tokens=max_tokens,
                )
                reply = response.choices[0].message
                content = reply.content if hasattr(reply, "content") else str(reply)
                result_text = content or ""

                if self.verbose:
                    logger.info(
                        f"[{self.name}] Received response ({len(result_text)} chars)."
                    )
                return result_text
            except Exception as e:
                retries += 1
                last_error = sanitize_sensitive_data(str(e))
                logger.error(
                    f"[{self.name}] Error during OpenAI call: {last_error}. Retry {retries}/{self.max_retries}"
                )

        raise RuntimeError(
            f"[{self.name}] Failed to get response from OpenAI after {self.max_retries} retries: {last_error}"
        )
