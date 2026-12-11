# resilience/retry.py

import random
import re
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, TypeVar

from utils.logger import logger, sanitize_sensitive_data

from .circuit_breaker import CircuitBreaker, CircuitBreakerOpenError, CircuitState

T = TypeVar("T")

_STATUS_CODE_RE = re.compile(r"\b(400|401|403|404|408|422|429|500|502|503|504)\b")


class FailureCategory(str, Enum):
    """Normalized classification of execution failures."""

    TRANSIENT = "transient"
    RATE_LIMIT = "rate_limit"
    TIMEOUT = "timeout"
    SERVER_ERROR = "server_error"
    AUTH_ERROR = "auth_error"
    INVALID_REQUEST = "invalid_request"
    CIRCUIT_OPEN = "circuit_open"
    BUDGET_EXCEEDED = "budget_exceeded"
    NON_RETRYABLE = "non_retryable"


@dataclass(frozen=True)
class FailureClassification:
    """Result of classifying an exception for retry, breaker, and idempotency safety."""

    category: FailureCategory
    retryable: bool
    counts_toward_breaker: bool
    retry_after_seconds: Optional[float] = None
    uncertain_outcome: bool = False
    status_code: Optional[int] = None


@dataclass(frozen=True)
class RetryPolicy:
    """Configurable retry and backoff policy for a provider or tool."""

    max_attempts: int = 3
    base_delay_seconds: float = 0.5
    max_delay_seconds: float = 8.0
    exponential_base: float = 2.0
    jitter_ratio: float = 0.25
    timeout_seconds: float = 30.0
    max_retry_after_seconds: float = 30.0
    retry_non_idempotent: bool = False

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if self.base_delay_seconds < 0.0:
            raise ValueError("base_delay_seconds must be >= 0.0")
        if self.max_delay_seconds < 0.0:
            raise ValueError("max_delay_seconds must be >= 0.0")
        if self.exponential_base < 1.0:
            raise ValueError("exponential_base must be >= 1.0")
        if not 0.0 <= self.jitter_ratio <= 1.0:
            raise ValueError("jitter_ratio must be in [0.0, 1.0]")
        if self.timeout_seconds <= 0.0:
            raise ValueError("timeout_seconds must be > 0.0")


class RetryBudgetExceededError(RuntimeError):
    """Raised when a workflow's retry budget is exhausted before retrying."""


class NonRetryableError(RuntimeError):
    """Wrapper raised on permanent or policy-blocked execution failures."""

    def __init__(
        self,
        message: str,
        classification: FailureClassification,
        cause: Optional[BaseException] = None,
    ) -> None:
        super().__init__(sanitize_sensitive_data(message))
        self.classification = classification
        self.cause = cause


class RetryBudget:
    """Thread-safe workflow-wide retry budget preventing unbounded retry storms."""

    def __init__(self, max_retries: int = 6) -> None:
        self.max_retries = max(0, int(max_retries))
        self._lock = threading.Lock()
        self._consumed = 0

    @property
    def consumed(self) -> int:
        with self._lock:
            return self._consumed

    @property
    def remaining(self) -> int:
        with self._lock:
            return max(0, self.max_retries - self._consumed)

    def try_consume(self, count: int = 1) -> bool:
        """Consume retry quota atomically; return False when budget is exhausted."""
        if count <= 0:
            return True
        with self._lock:
            if self._consumed + count > self.max_retries:
                return False
            self._consumed += count
            return True

    def to_dict(self) -> Dict[str, int]:
        """Serialize current budget usage."""
        with self._lock:
            return {
                "max_retries": self.max_retries,
                "consumed": self._consumed,
                "remaining": max(0, self.max_retries - self._consumed),
            }


@dataclass
class RetryCallTelemetry:
    """Structured telemetry emitted for each managed execution."""

    attempts: int = 0
    retries_used: int = 0
    total_backoff_seconds: float = 0.0
    succeeded: bool = False
    failure_category: Optional[str] = None
    uncertain_outcome: bool = False
    circuit_rejected: bool = False
    budget_exhausted: bool = False
    errors: List[str] = field(default_factory=list)


def _extract_status_code(exc: BaseException) -> Optional[int]:
    direct = getattr(exc, "status_code", None)
    if isinstance(direct, int):
        return direct
    response = getattr(exc, "response", None)
    if response is not None:
        resp_code = getattr(response, "status_code", None)
        if isinstance(resp_code, int):
            return resp_code
    match = _STATUS_CODE_RE.search(str(exc))
    if match:
        return int(match.group(1))
    return None


def _extract_retry_after_seconds(exc: BaseException) -> Optional[float]:
    headers = getattr(exc, "headers", None)
    if headers is None:
        response = getattr(exc, "response", None)
        headers = getattr(response, "headers", None) if response is not None else None
    if not headers or not hasattr(headers, "get"):
        return None
    raw = headers.get("Retry-After") or headers.get("retry-after")
    if raw is None:
        return None
    try:
        val = float(str(raw).strip())
        return max(0.0, val)
    except (ValueError, TypeError):
        return None


def classify_exception(exc: BaseException) -> FailureClassification:
    """Classify an exception into transient vs. permanent, breaker-eligible, and uncertainty."""
    if isinstance(exc, CircuitBreakerOpenError):
        return FailureClassification(
            category=FailureCategory.CIRCUIT_OPEN,
            retryable=False,
            counts_toward_breaker=False,
        )
    if isinstance(exc, RetryBudgetExceededError):
        return FailureClassification(
            category=FailureCategory.BUDGET_EXCEEDED,
            retryable=False,
            counts_toward_breaker=False,
        )

    cls_name = type(exc).__name__
    status_code = _extract_status_code(exc)
    retry_after = _extract_retry_after_seconds(exc)

    # Permanent authentication / authorization errors -> fail fast, do not open provider breaker
    if (
        cls_name in {"AuthenticationError", "PermissionDeniedError"}
        or status_code in {401, 403}
        or isinstance(exc, PermissionError)
    ):
        return FailureClassification(
            category=FailureCategory.AUTH_ERROR,
            retryable=False,
            counts_toward_breaker=False,
            status_code=status_code,
        )

    # Permanent invalid client request / validation errors
    if (
        cls_name
        in {
            "BadRequestError",
            "NotFoundError",
            "UnprocessableEntityError",
            "AgentValidationError",
            "AgentConfigurationError",
        }
        or status_code in {400, 404, 422}
        or isinstance(exc, (ValueError, TypeError))
    ):
        return FailureClassification(
            category=FailureCategory.INVALID_REQUEST,
            retryable=False,
            counts_toward_breaker=False,
            status_code=status_code,
        )

    # Rate limits (HTTP 429)
    if cls_name == "RateLimitError" or status_code == 429:
        return FailureClassification(
            category=FailureCategory.RATE_LIMIT,
            retryable=True,
            counts_toward_breaker=True,
            retry_after_seconds=retry_after,
            status_code=status_code or 429,
        )

    # Timeouts -> request may have reached external server -> uncertain outcome
    if (
        cls_name in {"APITimeoutError", "Timeout", "ReadTimeout", "ConnectTimeout"}
        or status_code == 408
        or isinstance(exc, TimeoutError)
    ):
        return FailureClassification(
            category=FailureCategory.TIMEOUT,
            retryable=True,
            counts_toward_breaker=True,
            uncertain_outcome=True,
            status_code=status_code,
        )

    # 5xx Server errors
    if cls_name == "InternalServerError" or (
        status_code is not None and 500 <= status_code <= 599
    ):
        uncertain = status_code in {502, 504}
        return FailureClassification(
            category=FailureCategory.SERVER_ERROR,
            retryable=True,
            counts_toward_breaker=True,
            retry_after_seconds=retry_after,
            uncertain_outcome=uncertain,
            status_code=status_code,
        )

    # Transient transport / connection failures
    if cls_name in {
        "APIConnectionError",
        "ConnectionError",
        "ChunkedEncodingError",
    } or isinstance(exc, ConnectionError):
        return FailureClassification(
            category=FailureCategory.TRANSIENT,
            retryable=True,
            counts_toward_breaker=True,
        )

    return FailureClassification(
        category=FailureCategory.NON_RETRYABLE,
        retryable=False,
        counts_toward_breaker=False,
        status_code=status_code,
    )


def compute_backoff_delay(
    policy: RetryPolicy,
    attempt: int,
    retry_after_seconds: Optional[float] = None,
    rng: Optional[Callable[[float, float], float]] = None,
) -> float:
    """Compute bounded exponential backoff with random jitter and Retry-After respect."""
    exp_delay = policy.base_delay_seconds * (
        policy.exponential_base ** max(0, attempt - 1)
    )
    capped = min(policy.max_delay_seconds, exp_delay)
    random_uniform = rng or random.uniform
    jitter = capped * policy.jitter_ratio * random_uniform(0.0, 1.0)
    delay = min(policy.max_delay_seconds, capped + jitter)

    if retry_after_seconds is not None and retry_after_seconds > 0:
        honored = min(policy.max_retry_after_seconds, retry_after_seconds)
        delay = max(delay, honored)

    return max(0.0, delay)


def execute_with_retry(
    operation_name: str,
    fn: Callable[[int], T],
    *,
    policy: Optional[RetryPolicy] = None,
    is_idempotent: bool = True,
    retry_budget: Optional[RetryBudget] = None,
    circuit_breaker: Optional[CircuitBreaker] = None,
    deadline_monotonic: Optional[float] = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    rng: Optional[Callable[[float, float], float]] = None,
    telemetry: Optional[RetryCallTelemetry] = None,
) -> T:
    """Execute fn(attempt) with centralized classification, jittered backoff, budget, and breaker."""
    active_policy = policy or RetryPolicy()
    stats = telemetry if telemetry is not None else RetryCallTelemetry()

    effective_max_attempts = active_policy.max_attempts
    if not is_idempotent and not active_policy.retry_non_idempotent:
        effective_max_attempts = 1

    last_exc: Optional[BaseException] = None
    last_classification: Optional[FailureClassification] = None

    for attempt in range(1, effective_max_attempts + 1):
        if deadline_monotonic is not None and clock() >= deadline_monotonic:
            stats.failure_category = FailureCategory.TIMEOUT.value
            raise TimeoutError(
                f"[{operation_name}] Execution deadline exceeded before attempt {attempt}"
            )

        permit_state: Optional[CircuitState] = None
        if circuit_breaker is not None:
            try:
                permit_state = circuit_breaker.acquire_call_permit()
            except CircuitBreakerOpenError as open_exc:
                stats.circuit_rejected = True
                stats.failure_category = FailureCategory.CIRCUIT_OPEN.value
                stats.errors.append(str(open_exc))
                raise

        stats.attempts += 1
        try:
            result = fn(attempt)
            if circuit_breaker is not None:
                circuit_breaker.record_success(permit_state)
            stats.succeeded = True
            return result
        except BaseException as exc:
            classification = classify_exception(exc)
            last_exc = exc
            last_classification = classification
            stats.failure_category = classification.category.value
            if classification.uncertain_outcome:
                stats.uncertain_outcome = True

            safe_msg = sanitize_sensitive_data(str(exc))
            stats.errors.append(safe_msg)

            if circuit_breaker is not None:
                circuit_breaker.record_failure(
                    category=classification.category.value,
                    error=safe_msg,
                    counts_toward_trip=classification.counts_toward_breaker,
                    permit_state=permit_state,
                )

            logger.error(
                f"[{operation_name}] Attempt {attempt}/{effective_max_attempts} failed "
                f"({classification.category.value}, retryable={classification.retryable}): {safe_msg}"
            )

            can_retry = (
                classification.retryable
                and attempt < effective_max_attempts
                and (is_idempotent or active_policy.retry_non_idempotent)
            )
            if not can_retry:
                break

            if retry_budget is not None and not retry_budget.try_consume(1):
                stats.budget_exhausted = True
                stats.failure_category = FailureCategory.BUDGET_EXCEEDED.value
                raise RetryBudgetExceededError(
                    f"[{operation_name}] Workflow retry budget exhausted after "
                    f"{attempt} attempt(s): {safe_msg}"
                ) from exc

            stats.retries_used += 1
            delay = compute_backoff_delay(
                active_policy,
                attempt,
                retry_after_seconds=classification.retry_after_seconds,
                rng=rng,
            )
            if deadline_monotonic is not None:
                remaining = deadline_monotonic - clock()
                if remaining <= 0 or delay >= remaining:
                    stats.failure_category = FailureCategory.TIMEOUT.value
                    raise TimeoutError(
                        f"[{operation_name}] Remaining deadline ({max(0.0, remaining):.2f}s) "
                        f"insufficient for retry backoff ({delay:.2f}s)"
                    ) from exc

            if delay > 0:
                stats.total_backoff_seconds += delay
                sleep_fn(delay)

    assert last_exc is not None
    if last_classification is not None and not last_classification.retryable:
        raise last_exc
    raise last_exc
