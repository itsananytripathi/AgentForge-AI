# resilience/policies.py

import os
from dataclasses import dataclass, field
from typing import Dict

from .circuit_breaker import CircuitBreakerConfig
from .retry import RetryPolicy


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class ResilienceConfig:
    """Centralized configuration for retry policies, circuit breakers, and workflow limits."""

    openai_retry_policy: RetryPolicy = field(
        default_factory=lambda: RetryPolicy(
            max_attempts=3,
            base_delay_seconds=0.5,
            max_delay_seconds=8.0,
            jitter_ratio=0.25,
            timeout_seconds=30.0,
        )
    )
    tool_retry_policies: Dict[str, RetryPolicy] = field(
        default_factory=lambda: {
            "web_search": RetryPolicy(
                max_attempts=2,
                base_delay_seconds=0.3,
                max_delay_seconds=4.0,
                jitter_ratio=0.25,
                timeout_seconds=10.0,
            ),
            "github_analysis": RetryPolicy(
                max_attempts=2,
                base_delay_seconds=0.3,
                max_delay_seconds=5.0,
                jitter_ratio=0.25,
                timeout_seconds=10.0,
            ),
            "document_search": RetryPolicy(
                max_attempts=1,
                base_delay_seconds=0.0,
                max_delay_seconds=0.0,
                jitter_ratio=0.0,
                timeout_seconds=5.0,
            ),
            "default": RetryPolicy(
                max_attempts=1,
                base_delay_seconds=0.2,
                max_delay_seconds=2.0,
                jitter_ratio=0.2,
                timeout_seconds=10.0,
                retry_non_idempotent=False,
            ),
        }
    )
    breaker_configs: Dict[str, CircuitBreakerConfig] = field(
        default_factory=lambda: {
            "openai": CircuitBreakerConfig(
                failure_threshold=4,
                recovery_timeout_seconds=30.0,
                half_open_max_calls=1,
                success_threshold=1,
            ),
            "tool:web_search": CircuitBreakerConfig(
                failure_threshold=3,
                recovery_timeout_seconds=20.0,
                half_open_max_calls=1,
                success_threshold=1,
            ),
            "tool:github_analysis": CircuitBreakerConfig(
                failure_threshold=3,
                recovery_timeout_seconds=25.0,
                half_open_max_calls=1,
                success_threshold=1,
            ),
            "tool:default": CircuitBreakerConfig(
                failure_threshold=3,
                recovery_timeout_seconds=20.0,
                half_open_max_calls=1,
                success_threshold=1,
            ),
        }
    )
    max_workflow_duration_seconds: float = 180.0
    per_agent_timeout_seconds: float = 45.0
    max_workflow_steps: int = 12
    workflow_retry_budget: int = 6
    max_refinement_rounds: int = 1
    min_quality_improvement: float = 0.02
    max_tool_output_chars: int = 12000

    @classmethod
    def from_env(cls) -> "ResilienceConfig":
        """Build ResilienceConfig honoring optional environment variable overrides."""
        max_attempts = max(1, _env_int("AGENTFORGE_OPENAI_MAX_ATTEMPTS", 3))
        agent_timeout = max(1.0, _env_float("AGENTFORGE_AGENT_TIMEOUT_SECONDS", 45.0))
        wf_timeout = max(
            agent_timeout, _env_float("AGENTFORGE_WORKFLOW_TIMEOUT_SECONDS", 180.0)
        )
        openai_policy = RetryPolicy(
            max_attempts=max_attempts,
            base_delay_seconds=max(
                0.0, _env_float("AGENTFORGE_RETRY_BASE_DELAY_SECONDS", 0.5)
            ),
            max_delay_seconds=max(
                0.5, _env_float("AGENTFORGE_RETRY_MAX_DELAY_SECONDS", 8.0)
            ),
            jitter_ratio=min(
                1.0, max(0.0, _env_float("AGENTFORGE_RETRY_JITTER", 0.25))
            ),
            timeout_seconds=max(
                1.0, _env_float("AGENTFORGE_OPENAI_TIMEOUT_SECONDS", 30.0)
            ),
        )
        return cls(
            openai_retry_policy=openai_policy,
            max_workflow_duration_seconds=wf_timeout,
            per_agent_timeout_seconds=agent_timeout,
            max_workflow_steps=max(1, _env_int("AGENTFORGE_MAX_WORKFLOW_STEPS", 12)),
            workflow_retry_budget=max(
                0, _env_int("AGENTFORGE_WORKFLOW_RETRY_BUDGET", 6)
            ),
            max_refinement_rounds=max(
                1, _env_int("AGENTFORGE_MAX_REFINEMENT_ROUNDS", 1)
            ),
            min_quality_improvement=max(
                0.0, _env_float("AGENTFORGE_MIN_QUALITY_IMPROVEMENT", 0.02)
            ),
            max_tool_output_chars=max(
                256, _env_int("AGENTFORGE_MAX_TOOL_OUTPUT_CHARS", 12000)
            ),
        )

    def get_tool_retry_policy(self, tool_name: str) -> RetryPolicy:
        return self.tool_retry_policies.get(
            tool_name, self.tool_retry_policies["default"]
        )

    def get_breaker_config(self, key: str) -> CircuitBreakerConfig:
        if key in self.breaker_configs:
            return self.breaker_configs[key]
        if key.startswith("tool:"):
            return self.breaker_configs["tool:default"]
        return self.breaker_configs["openai"]
