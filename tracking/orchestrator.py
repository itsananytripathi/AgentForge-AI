# tracking/orchestrator.py

import concurrent.futures
import contextvars
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from resilience.context import (
    ACTIVE_DEADLINE_MONOTONIC,
    ACTIVE_RETRY_BUDGET,
    ACTIVE_STEP_ID,
    ACTIVE_WORKFLOW_ID,
)
from resilience.retry import RetryBudget
from utils.logger import logger, sanitize_sensitive_data


@dataclass(frozen=True)
class WorkflowExecutionLimits:
    """Bounded execution limits protecting workflows from timeouts and infinite loops."""

    max_workflow_duration_seconds: float = 180.0
    per_agent_timeout_seconds: float = 45.0
    max_workflow_steps: int = 12
    workflow_retry_budget: int = 6

    def __post_init__(self) -> None:
        if self.max_workflow_duration_seconds <= 0:
            raise ValueError("max_workflow_duration_seconds must be > 0")
        if self.per_agent_timeout_seconds <= 0:
            raise ValueError("per_agent_timeout_seconds must be > 0")
        if self.max_workflow_steps < 1:
            raise ValueError("max_workflow_steps must be >= 1")
        if self.workflow_retry_budget < 0:
            raise ValueError("workflow_retry_budget must be >= 0")


@dataclass(frozen=True)
class RefinementLoopConfig:
    """Bounded configuration for Reviewer -> Refiner execution rounds."""

    max_rounds: int = 1
    min_quality_improvement: float = 0.02
    target_quality_score: float = 0.92

    def __post_init__(self) -> None:
        if self.max_rounds < 1:
            raise ValueError("max_rounds must be >= 1")
        if self.min_quality_improvement < 0.0:
            raise ValueError("min_quality_improvement must be >= 0.0")


@dataclass
class WorkflowRunContext:
    """Runtime execution state for an active bounded workflow."""

    workflow_id: str
    task_id: str
    limits: WorkflowExecutionLimits
    retry_budget: RetryBudget
    started_monotonic: float = field(default_factory=time.monotonic)
    cancel_event: threading.Event = field(default_factory=threading.Event)
    step_count: int = 0
    terminal_status: Optional[str] = None
    failure_reason: Optional[str] = None

    @property
    def deadline_monotonic(self) -> float:
        return self.started_monotonic + self.limits.max_workflow_duration_seconds

    def remaining_seconds(self) -> float:
        return max(0.0, self.deadline_monotonic - time.monotonic())


def _composite_review_score(review_result: Dict[str, Any]) -> float:
    """Compute average quality score from a ReviewerAgent result dictionary."""
    scores = review_result.get("evaluation_scores", {})
    if not isinstance(scores, dict) or not scores:
        return 0.0
    vals = [
        float(scores.get("accuracy_score", 0.0)),
        float(scores.get("completeness_score", 0.0)),
        float(scores.get("confidence_score", 0.0)),
    ]
    return sum(vals) / 3.0


class WorkflowRunner:
    """Orchestrates bounded agent steps and optional iterative Reviewer-Refiner loops."""

    def __init__(self, limits: Optional[WorkflowExecutionLimits] = None) -> None:
        self.limits = limits or WorkflowExecutionLimits()

    def create_context(
        self,
        workflow_id: str,
        task_id: str,
        cancel_event: Optional[threading.Event] = None,
    ) -> WorkflowRunContext:
        """Create a bounded WorkflowRunContext with a shared workflow retry budget."""
        return WorkflowRunContext(
            workflow_id=workflow_id,
            task_id=task_id,
            limits=self.limits,
            retry_budget=RetryBudget(max_retries=self.limits.workflow_retry_budget),
            started_monotonic=time.monotonic(),
            cancel_event=cancel_event or threading.Event(),
        )

    def _halt_workflow(
        self,
        *,
        ctx: WorkflowRunContext,
        workflow_tracker: Any,
        memory_manager: Any,
        status: str,
        reason: str,
        event_type: str,
        on_error: Optional[Callable[[str], Any]] = None,
    ) -> None:
        safe_reason = sanitize_sensitive_data(reason)
        ctx.terminal_status = status
        ctx.failure_reason = safe_reason
        workflow_tracker.record_audit_event(
            ctx.workflow_id,
            event_type,
            safe_reason,
            metadata={"retry_budget": ctx.retry_budget.to_dict()},
        )
        workflow_tracker.end_workflow(ctx.workflow_id, status, reason=safe_reason)
        memory_manager.update_task_status(ctx.task_id, status)
        if on_error is not None:
            on_error(safe_reason)

    def run_agent_step(
        self,
        *,
        ctx: WorkflowRunContext,
        agent_manager: Any,
        memory_manager: Any,
        workflow_tracker: Any,
        agent_key: str,
        agent_label: str,
        trace_input: Dict[str, Any],
        execute_fn: Callable[[Any], Any],
        on_error: Optional[Callable[[str], Any]] = None,
        step_id: Optional[str] = None,
    ) -> Optional[Any]:
        """Execute a single agent step enforcing cancellation, step caps, and timeouts."""
        resolved_step_id = step_id or str(uuid.uuid4())

        if ctx.cancel_event.is_set():
            self._halt_workflow(
                ctx=ctx,
                workflow_tracker=workflow_tracker,
                memory_manager=memory_manager,
                status="cancelled",
                reason=f"Workflow cancelled before {agent_label} (step {resolved_step_id}).",
                event_type="workflow_cancelled",
                on_error=on_error,
            )
            return None

        if ctx.step_count >= ctx.limits.max_workflow_steps:
            self._halt_workflow(
                ctx=ctx,
                workflow_tracker=workflow_tracker,
                memory_manager=memory_manager,
                status="failed",
                reason=(
                    f"Maximum workflow step limit ({ctx.limits.max_workflow_steps}) "
                    f"reached before {agent_label}."
                ),
                event_type="step_limit_exceeded",
                on_error=on_error,
            )
            return None

        remaining_wf = ctx.remaining_seconds()
        if remaining_wf <= 0.0:
            self._halt_workflow(
                ctx=ctx,
                workflow_tracker=workflow_tracker,
                memory_manager=memory_manager,
                status="timed_out",
                reason=(
                    f"Maximum workflow duration ({ctx.limits.max_workflow_duration_seconds:.1f}s) "
                    f"exceeded before {agent_label}."
                ),
                event_type="workflow_timed_out",
                on_error=on_error,
            )
            return None

        ctx.step_count += 1
        step_timeout = min(ctx.limits.per_agent_timeout_seconds, remaining_wf)
        agent = agent_manager.get_agent(agent_key)
        memory_manager.initialize_agent(agent_key)

        start_time = time.perf_counter()
        t_budget = ACTIVE_RETRY_BUDGET.set(ctx.retry_budget)
        t_deadline = ACTIVE_DEADLINE_MONOTONIC.set(
            min(ctx.deadline_monotonic, time.monotonic() + step_timeout)
        )
        t_wf = ACTIVE_WORKFLOW_ID.set(ctx.workflow_id)
        t_step = ACTIVE_STEP_ID.set(resolved_step_id)

        executor: Optional[concurrent.futures.ThreadPoolExecutor] = None
        try:
            copied_ctx = contextvars.copy_context()
            executor = concurrent.futures.ThreadPoolExecutor(
                max_workers=1, thread_name_prefix=f"af_{agent_key}"
            )
            future = executor.submit(copied_ctx.run, execute_fn, agent)
            try:
                result = future.result(timeout=step_timeout)
            except concurrent.futures.TimeoutError as exc:
                raise TimeoutError(
                    f"{agent_label} exceeded step timeout ({step_timeout:.2f}s)"
                ) from exc

            if ctx.cancel_event.is_set():
                elapsed = time.perf_counter() - start_time
                workflow_tracker.add_agent_execution(
                    ctx.workflow_id,
                    agent_label,
                    trace_input,
                    result,
                    success=True,
                    duration_seconds=elapsed,
                    step_id=resolved_step_id,
                    metadata={"cancelled_after_step": True},
                )
                self._halt_workflow(
                    ctx=ctx,
                    workflow_tracker=workflow_tracker,
                    memory_manager=memory_manager,
                    status="cancelled",
                    reason=f"Workflow cancelled after {agent_label}.",
                    event_type="workflow_cancelled",
                    on_error=on_error,
                )
                return None

            elapsed = time.perf_counter() - start_time
            metadata: Dict[str, Any] = {}
            stored_output = result
            if isinstance(result, dict) and "evaluation_scores" in result:
                metadata["evaluation_scores"] = result["evaluation_scores"]
                stored_output = result.get("review", "")

            call_telemetry = getattr(agent, "last_call_telemetry", None)
            attempt_count = 1
            if isinstance(call_telemetry, dict):
                attempt_count = int(call_telemetry.get("attempts", 1))
                metadata["call_telemetry"] = call_telemetry

            workflow_tracker.add_agent_execution(
                ctx.workflow_id,
                agent_label,
                trace_input,
                stored_output,
                success=True,
                metadata=metadata,
                duration_seconds=elapsed,
                step_id=resolved_step_id,
                attempt=attempt_count,
            )
            memory_manager.record_agent_execution(agent_key, success=True)
            memory_manager.add_task_result(ctx.task_id, agent_key, result)
            memory_manager.add_conversation_message(
                "system", str(stored_output), agent_label
            )
            return result

        except TimeoutError as exc:
            elapsed = time.perf_counter() - start_time
            safe_error = sanitize_sensitive_data(str(exc))
            logger.error(f"{agent_label} Timeout: {safe_error}")
            workflow_tracker.add_agent_execution(
                ctx.workflow_id,
                agent_label,
                trace_input,
                None,
                success=False,
                error=safe_error,
                duration_seconds=elapsed,
                step_id=resolved_step_id,
            )
            memory_manager.record_agent_execution(agent_key, success=False)
            self._halt_workflow(
                ctx=ctx,
                workflow_tracker=workflow_tracker,
                memory_manager=memory_manager,
                status="timed_out",
                reason=safe_error,
                event_type="workflow_timed_out",
                on_error=on_error,
            )
            return None

        except Exception as exc:
            elapsed = time.perf_counter() - start_time
            safe_error = sanitize_sensitive_data(str(exc))
            logger.error(f"{agent_label} Error: {safe_error}")
            call_telemetry = getattr(agent, "last_call_telemetry", None)
            attempt_count = (
                int(call_telemetry.get("attempts", 1))
                if isinstance(call_telemetry, dict)
                else 1
            )
            meta = (
                {"call_telemetry": call_telemetry}
                if isinstance(call_telemetry, dict)
                else {}
            )
            workflow_tracker.add_agent_execution(
                ctx.workflow_id,
                agent_label,
                trace_input,
                None,
                success=False,
                error=safe_error,
                metadata=meta,
                duration_seconds=elapsed,
                step_id=resolved_step_id,
                attempt=attempt_count,
            )
            memory_manager.record_agent_execution(agent_key, success=False)
            self._halt_workflow(
                ctx=ctx,
                workflow_tracker=workflow_tracker,
                memory_manager=memory_manager,
                status="failed",
                reason=f"{agent_label} failed: {safe_error}",
                event_type="workflow_failed",
                on_error=on_error,
            )
            return None

        finally:
            if executor is not None:
                executor.shutdown(wait=False, cancel_futures=True)
            ACTIVE_RETRY_BUDGET.reset(t_budget)
            ACTIVE_DEADLINE_MONOTONIC.reset(t_deadline)
            ACTIVE_WORKFLOW_ID.reset(t_wf)
            ACTIVE_STEP_ID.reset(t_step)

    def run_refinement_loop(
        self,
        *,
        ctx: WorkflowRunContext,
        agent_manager: Any,
        memory_manager: Any,
        workflow_tracker: Any,
        initial_content: str,
        task_description: str,
        criteria: Optional[str] = None,
        loop_config: Optional[RefinementLoopConfig] = None,
        on_error: Optional[Callable[[str], Any]] = None,
    ) -> Optional[Tuple[str, Dict[str, Any], Dict[str, Any]]]:
        """Run single-pass or bounded iterative Reviewer -> Refiner execution.

        Returns (best_output, best_review_result, loop_metadata) or None if the first
        review or first single-pass step fails. When multi-round refinement stops on
        timeout, error, unchanged output, or insignificant gain, preserves the best
        valid intermediate result and records why refinement stopped.
        """
        cfg = loop_config or RefinementLoopConfig()
        current_content = initial_content
        best_content = initial_content
        best_review: Optional[Dict[str, Any]] = None
        best_score = -1.0
        previous_score: Optional[float] = None
        previous_refined: Optional[str] = None
        rounds_completed = 0
        stop_reason = (
            "single_pass_completed" if cfg.max_rounds == 1 else "max_rounds_reached"
        )
        halted_early = False

        for round_idx in range(1, cfg.max_rounds + 1):
            content_for_round = current_content

            def _call_reviewer(agent: Any, c: str = content_for_round) -> Any:
                return agent.execute(
                    content=c, task=task_description, criteria=criteria
                )

            review_result = self.run_agent_step(
                ctx=ctx,
                agent_manager=agent_manager,
                memory_manager=memory_manager,
                workflow_tracker=workflow_tracker,
                agent_key="reviewer",
                agent_label="Reviewer Agent",
                trace_input={"content": content_for_round, "round": round_idx},
                execute_fn=_call_reviewer,
                on_error=on_error,
            )
            if review_result is None:
                if best_review is not None and rounds_completed > 0:
                    halted_early = True
                    stop_reason = "halted_during_review"
                    break
                return None

            round_score = _composite_review_score(review_result)
            if best_review is None or round_score >= best_score:
                best_review = review_result
                best_score = round_score
                best_content = current_content

            if (
                cfg.max_rounds > 1
                and previous_score is not None
                and (round_score - previous_score) < cfg.min_quality_improvement
            ):
                stop_reason = "insignificant_improvement"
                break

            if cfg.max_rounds > 1 and round_score >= cfg.target_quality_score:
                stop_reason = "target_quality_reached"
                break

            review_text = str(review_result.get("review", ""))

            def _call_refiner(
                agent: Any, c: str = content_for_round, fb: str = review_text
            ) -> Any:
                return agent.execute(
                    content=c, review_feedback=fb, task=task_description
                )

            refined_output = self.run_agent_step(
                ctx=ctx,
                agent_manager=agent_manager,
                memory_manager=memory_manager,
                workflow_tracker=workflow_tracker,
                agent_key="refiner",
                agent_label="Refiner Agent",
                trace_input={
                    "content": content_for_round,
                    "feedback": review_text,
                    "round": round_idx,
                },
                execute_fn=_call_refiner,
                on_error=on_error,
            )
            if refined_output is None:
                if best_review is not None and rounds_completed > 0:
                    halted_early = True
                    stop_reason = "halted_during_refinement"
                    break
                return None

            rounds_completed = round_idx
            refined_str = str(refined_output).strip()
            if not refined_str:
                stop_reason = "empty_refinement_output"
                break

            if cfg.max_rounds == 1:
                best_content = refined_str
                best_review = review_result
                stop_reason = "single_pass_completed"
                break

            if previous_refined is not None and refined_str == previous_refined:
                stop_reason = "unchanged_output"
                break
            if refined_str == current_content.strip():
                stop_reason = "unchanged_output"
                break

            previous_score = round_score
            previous_refined = refined_str
            current_content = refined_str
            best_content = refined_str

        assert best_review is not None
        loop_meta: Dict[str, Any] = {
            "rounds_completed": rounds_completed,
            "max_rounds": cfg.max_rounds,
            "stop_reason": stop_reason,
            "best_score": round(max(0.0, best_score), 4),
            "halted_early": halted_early,
        }
        workflow_tracker.record_audit_event(
            ctx.workflow_id,
            "refinement_completed",
            f"Refinement finished ({stop_reason}, rounds={rounds_completed}, best_score={loop_meta['best_score']})",
            metadata=loop_meta,
        )
        return best_content, best_review, loop_meta
