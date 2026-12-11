# resilience/circuit_breaker.py

import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from utils.logger import logger, sanitize_sensitive_data


class CircuitState(str, Enum):
    """Supported circuit breaker lifecycle states."""

    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitBreakerOpenError(RuntimeError):
    """Raised when a circuit breaker rejects a call while OPEN or probe-saturated."""

    def __init__(
        self,
        breaker_name: str,
        retry_after_seconds: float = 0.0,
        last_error: Optional[str] = None,
    ) -> None:
        self.breaker_name = breaker_name
        self.retry_after_seconds = max(0.0, retry_after_seconds)
        self.last_error = sanitize_sensitive_data(last_error) if last_error else None
        msg = (
            f"Circuit breaker '{breaker_name}' is OPEN; retry after "
            f"{self.retry_after_seconds:.2f}s"
        )
        if self.last_error:
            msg += f" (last error: {self.last_error})"
        super().__init__(msg)


@dataclass(frozen=True)
class CircuitBreakerConfig:
    """Configuration controlling circuit breaker thresholds and recovery probes."""

    failure_threshold: int = 5
    recovery_timeout_seconds: float = 30.0
    half_open_max_calls: int = 1
    success_threshold: int = 1

    def __post_init__(self) -> None:
        if self.failure_threshold < 1:
            raise ValueError("failure_threshold must be >= 1")
        if self.recovery_timeout_seconds < 0.0:
            raise ValueError("recovery_timeout_seconds must be >= 0.0")
        if self.half_open_max_calls < 1:
            raise ValueError("half_open_max_calls must be >= 1")
        if self.success_threshold < 1:
            raise ValueError("success_threshold must be >= 1")


class CircuitBreaker:
    """Thread-safe in-process circuit breaker with CLOSED/OPEN/HALF_OPEN states.

    Note: State is held in process memory and suited for single-instance deployments;
    multi-worker deployments require an external shared coordinator.
    """

    def __init__(
        self,
        name: str,
        config: Optional[CircuitBreakerConfig] = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.name = name
        self.config = config or CircuitBreakerConfig()
        self._clock = clock
        self._lock = threading.Lock()

        self._state: CircuitState = CircuitState.CLOSED
        self._consecutive_failures: int = 0
        self._opened_at: Optional[float] = None
        self._half_open_in_flight: int = 0
        self._half_open_successes: int = 0

        self._total_calls: int = 0
        self._rejected_calls: int = 0
        self._failures_recorded: int = 0
        self._open_transitions: int = 0
        self._last_failure_category: Optional[str] = None
        self._last_error: Optional[str] = None
        self._transitions: List[Dict[str, Any]] = []

    @property
    def state(self) -> CircuitState:
        """Return effective current state, reflecting recovery cooldown expiry."""
        with self._lock:
            self._maybe_transition_to_half_open_locked()
            return self._state

    def _record_transition_locked(
        self, from_state: CircuitState, to_state: CircuitState, reason: str
    ) -> None:
        self._state = to_state
        if to_state == CircuitState.OPEN:
            self._open_transitions += 1
        entry = {
            "from": from_state.value,
            "to": to_state.value,
            "reason": reason,
            "timestamp": self._clock(),
        }
        self._transitions.append(entry)
        if len(self._transitions) > 50:
            self._transitions = self._transitions[-50:]
        logger.warning(
            f"[CircuitBreaker:{self.name}] {from_state.value} -> {to_state.value} ({reason})"
        )

    def _maybe_transition_to_half_open_locked(self) -> None:
        if self._state == CircuitState.OPEN and self._opened_at is not None:
            elapsed = self._clock() - self._opened_at
            if elapsed >= self.config.recovery_timeout_seconds:
                self._half_open_in_flight = 0
                self._half_open_successes = 0
                self._record_transition_locked(
                    CircuitState.OPEN,
                    CircuitState.HALF_OPEN,
                    "recovery cooldown elapsed",
                )

    def acquire_call_permit(self) -> CircuitState:
        """Check whether a request may proceed and reserve a HALF_OPEN probe slot if needed."""
        with self._lock:
            self._total_calls += 1
            self._maybe_transition_to_half_open_locked()

            if self._state == CircuitState.OPEN:
                self._rejected_calls += 1
                remaining = 0.0
                if self._opened_at is not None:
                    remaining = max(
                        0.0,
                        self.config.recovery_timeout_seconds
                        - (self._clock() - self._opened_at),
                    )
                raise CircuitBreakerOpenError(
                    self.name,
                    retry_after_seconds=remaining,
                    last_error=self._last_error,
                )

            if self._state == CircuitState.HALF_OPEN:
                if self._half_open_in_flight >= self.config.half_open_max_calls:
                    self._rejected_calls += 1
                    raise CircuitBreakerOpenError(
                        self.name,
                        retry_after_seconds=1.0,
                        last_error="Half-open probe capacity reached",
                    )
                self._half_open_in_flight += 1

            return self._state

    def record_success(self, permit_state: Optional[CircuitState] = None) -> None:
        """Record a successful provider/tool call and close HALF_OPEN after enough probes."""
        with self._lock:
            if (
                self._state == CircuitState.HALF_OPEN
                or permit_state == CircuitState.HALF_OPEN
            ):
                if self._half_open_in_flight > 0:
                    self._half_open_in_flight -= 1
                if self._state == CircuitState.HALF_OPEN:
                    self._half_open_successes += 1
                    if self._half_open_successes >= self.config.success_threshold:
                        self._consecutive_failures = 0
                        self._opened_at = None
                        self._half_open_in_flight = 0
                        self._half_open_successes = 0
                        self._record_transition_locked(
                            CircuitState.HALF_OPEN,
                            CircuitState.CLOSED,
                            "recovery probe succeeded",
                        )
            elif self._state == CircuitState.CLOSED:
                self._consecutive_failures = 0

    def record_failure(
        self,
        *,
        category: str,
        error: str,
        counts_toward_trip: bool = True,
        permit_state: Optional[CircuitState] = None,
    ) -> None:
        """Record a failed call; permanent client errors can avoid tripping provider breakers."""
        safe_error = sanitize_sensitive_data(error)
        with self._lock:
            if (
                permit_state == CircuitState.HALF_OPEN
                or self._state == CircuitState.HALF_OPEN
            ) and self._half_open_in_flight > 0:
                self._half_open_in_flight -= 1

            if not counts_toward_trip:
                return

            self._failures_recorded += 1
            self._last_failure_category = category
            self._last_error = safe_error

            if self._state == CircuitState.HALF_OPEN:
                self._opened_at = self._clock()
                self._half_open_in_flight = 0
                self._half_open_successes = 0
                self._record_transition_locked(
                    CircuitState.HALF_OPEN,
                    CircuitState.OPEN,
                    f"recovery probe failed ({category})",
                )
                return

            if self._state == CircuitState.CLOSED:
                self._consecutive_failures += 1
                if self._consecutive_failures >= self.config.failure_threshold:
                    self._opened_at = self._clock()
                    self._record_transition_locked(
                        CircuitState.CLOSED,
                        CircuitState.OPEN,
                        f"consecutive failures reached {self._consecutive_failures} ({category})",
                    )

    def release_abandoned_permit(
        self, permit_state: Optional[CircuitState] = None
    ) -> None:
        """Release a reserved HALF_OPEN permit if execution never started."""
        with self._lock:
            if permit_state == CircuitState.HALF_OPEN and self._half_open_in_flight > 0:
                self._half_open_in_flight -= 1

    def reset(self) -> None:
        """Reset breaker state cleanly to CLOSED."""
        with self._lock:
            prev = self._state
            self._consecutive_failures = 0
            self._opened_at = None
            self._half_open_in_flight = 0
            self._half_open_successes = 0
            if prev != CircuitState.CLOSED:
                self._record_transition_locked(
                    prev, CircuitState.CLOSED, "manual reset"
                )
            else:
                self._state = CircuitState.CLOSED

    def snapshot(self) -> Dict[str, Any]:
        """Return structured telemetry snapshot of this breaker."""
        with self._lock:
            self._maybe_transition_to_half_open_locked()
            return {
                "name": self.name,
                "state": self._state.value,
                "consecutive_failures": self._consecutive_failures,
                "failure_threshold": self.config.failure_threshold,
                "recovery_timeout_seconds": self.config.recovery_timeout_seconds,
                "total_calls": self._total_calls,
                "rejected_calls": self._rejected_calls,
                "failures_recorded": self._failures_recorded,
                "open_transitions": self._open_transitions,
                "half_open_in_flight": self._half_open_in_flight,
                "last_failure_category": self._last_failure_category,
                "last_error": self._last_error,
            }


class CircuitBreakerRegistry:
    """Thread-safe registry maintaining isolated breakers per provider or tool."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._breakers: Dict[str, CircuitBreaker] = {}

    def get_or_create(
        self,
        name: str,
        config: Optional[CircuitBreakerConfig] = None,
    ) -> CircuitBreaker:
        """Fetch an existing breaker or create one with the given configuration."""
        with self._lock:
            if name not in self._breakers:
                self._breakers[name] = CircuitBreaker(
                    name=name, config=config, clock=self._clock
                )
            return self._breakers[name]

    def get(self, name: str) -> Optional[CircuitBreaker]:
        """Return named breaker if registered."""
        with self._lock:
            return self._breakers.get(name)

    def reset(self, name: Optional[str] = None) -> None:
        """Reset a specific breaker or all breakers in the registry."""
        with self._lock:
            targets = (
                [self._breakers[name]]
                if name and name in self._breakers
                else list(self._breakers.values())
            )
        for breaker in targets:
            breaker.reset()

    def get_all_snapshots(self) -> Dict[str, Dict[str, Any]]:
        """Return telemetry snapshots for all registered breakers."""
        with self._lock:
            items = list(self._breakers.items())
        return {key: breaker.snapshot() for key, breaker in items}
