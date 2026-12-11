# resilience/context.py

import contextvars
from typing import Optional

from .retry import RetryBudget

ACTIVE_RETRY_BUDGET: contextvars.ContextVar[Optional[RetryBudget]] = (
    contextvars.ContextVar("active_retry_budget", default=None)
)
ACTIVE_DEADLINE_MONOTONIC: contextvars.ContextVar[Optional[float]] = (
    contextvars.ContextVar("active_deadline_monotonic", default=None)
)
ACTIVE_WORKFLOW_ID: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "active_workflow_id", default=None
)
ACTIVE_STEP_ID: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar(
    "active_step_id", default=None
)
