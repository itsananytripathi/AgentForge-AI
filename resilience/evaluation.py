# resilience/evaluation.py

import json
import os
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional

from memory.storage import (
    SQLiteRepository,
    hash_operation_payload,
    make_idempotency_key,
)
from resilience.circuit_breaker import (
    CircuitBreakerConfig,
    CircuitBreakerOpenError,
    CircuitBreakerRegistry,
)
from resilience.retry import (
    RetryBudget,
    RetryBudgetExceededError,
    RetryCallTelemetry,
    RetryPolicy,
    execute_with_retry,
)

# Public gpt-4o reference estimate ($2.50 / 1M input, $10.00 / 1M output -> blended upper check)
_INPUT_USD_PER_1K = 0.0025
_OUTPUT_USD_PER_1K = 0.0100


@dataclass(frozen=True)
class EvaluationSuiteResult:
    """Structured results separated cleanly by execution mode."""

    generated_at: str
    mocked_benchmark: Dict[str, Any]
    simulated_fault_injection: Dict[str, Any]
    real_api_integration: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "generated_at": self.generated_at,
            "mocked_benchmark": self.mocked_benchmark,
            "simulated_fault_injection": self.simulated_fault_injection,
            "real_api_integration": self.real_api_integration,
        }


def _percentile(values: List[float], pct: float) -> float:
    """Compute linear-interpolated percentile cleanly without extra dependencies."""
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * (pct / 100.0)
    lo = int(idx)
    hi = min(lo + 1, len(ordered) - 1)
    frac = idx - lo
    return ordered[lo] * (1.0 - frac) + ordered[hi] * frac


def _summarize_metrics(
    *,
    mode: str,
    latencies_ms: List[float],
    successful_workflows: int,
    failed_workflows: int,
    timed_out_workflows: int,
    retry_attempts: int,
    breaker_activations: int,
    tool_calls_total: int,
    tool_failures: int,
    tool_cache_hits: int,
    duplicate_attempts: int,
    duplicates_prevented: int,
    token_samples: List[Dict[str, int]],
    notes: str = "",
) -> Dict[str, Any]:
    total_workflows = successful_workflows + failed_workflows + timed_out_workflows
    avg_ms = sum(latencies_ms) / len(latencies_ms) if latencies_ms else 0.0
    p50_ms = _percentile(latencies_ms, 50.0)
    p95_ms = _percentile(latencies_ms, 95.0)

    avg_tokens: Optional[float] = None
    est_cost_usd: Optional[float] = None
    if token_samples:
        totals = [int(t.get("total_tokens", 0)) for t in token_samples]
        avg_tokens = round(sum(totals) / len(totals), 2)
        costs = [
            (int(t.get("prompt_tokens", 0)) / 1000.0) * _INPUT_USD_PER_1K
            + (int(t.get("completion_tokens", 0)) / 1000.0) * _OUTPUT_USD_PER_1K
            for t in token_samples
        ]
        est_cost_usd = round(sum(costs) / len(costs), 6)

    return {
        "mode": mode,
        "status": "executed",
        "notes": notes,
        "total_workflows": total_workflows,
        "successful_workflows": successful_workflows,
        "failed_workflows": failed_workflows,
        "timed_out_workflows": timed_out_workflows,
        "task_completion_rate": round(
            successful_workflows / max(1, total_workflows), 4
        ),
        "workflow_timeout_frequency": round(
            timed_out_workflows / max(1, total_workflows), 4
        ),
        "latency_avg_ms": round(avg_ms, 3),
        "latency_p50_ms": round(p50_ms, 3),
        "latency_p95_ms": round(p95_ms, 3),
        "retry_count": retry_attempts,
        "retry_frequency": round(retry_attempts / max(1, total_workflows), 4),
        "circuit_breaker_activations": breaker_activations,
        "tool_calls_total": tool_calls_total,
        "tool_failure_rate": (
            round(tool_failures / max(1, tool_calls_total), 4)
            if tool_calls_total > 0
            else 0.0
        ),
        "tool_cache_hit_rate": (
            round(tool_cache_hits / max(1, tool_calls_total), 4)
            if tool_calls_total > 0
            else 0.0
        ),
        "duplicate_executions_attempted": duplicate_attempts,
        "duplicate_executions_prevented": duplicates_prevented,
        "duplicate_execution_prevention_rate": (
            round(duplicates_prevented / max(1, duplicate_attempts), 4)
            if duplicate_attempts > 0
            else 0.0
        ),
        "avg_token_consumption": avg_tokens,
        "estimated_token_cost_usd": est_cost_usd,
    }


def run_mocked_benchmark(iterations: int = 5) -> Dict[str, Any]:
    """Run deterministic end-to-end mocked workflows measuring baseline latency and cache rates."""
    from agents import AgentManager
    from memory import MemoryManager
    from tools import ToolManager
    from tracking import (
        RefinementLoopConfig,
        WorkflowExecutionLimits,
        WorkflowRunner,
        WorkflowTracker,
    )

    latencies_ms: List[float] = []
    token_samples: List[Dict[str, int]] = []
    successful = 0
    failed = 0
    timed_out = 0

    prev_mock = os.environ.get("AGENTFORGE_MOCK_LLM")
    os.environ["AGENTFORGE_MOCK_LLM"] = "1"
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo = SQLiteRepository(os.path.join(tmpdir, "bench_mocked.db"))
            mm = MemoryManager(repository=repo, owner_id="bench-user")
            wt = WorkflowTracker(repository=repo, owner_id="bench-user")
            am = AgentManager()
            tm = ToolManager(repository=repo, enable_cache=True)
            tm.register_tool(
                "local_kv",
                lambda key="k": {"success": True, "value": f"v:{key}"},
                idempotent=True,
            )
            runner = WorkflowRunner(
                limits=WorkflowExecutionLimits(
                    max_workflow_duration_seconds=30.0,
                    per_agent_timeout_seconds=10.0,
                    max_workflow_steps=10,
                    workflow_retry_budget=4,
                )
            )

            for i in range(max(1, iterations)):
                t0 = time.perf_counter()
                wf_id = wt.start_workflow("Benchmark Review", f"Item {i}")
                task_id = mm.create_task(f"Item {i}", "review")
                ctx = runner.create_context(workflow_id=wf_id, task_id=task_id)

                # Exercise cache hit vs miss across runs
                tm.execute_tool("local_kv", key="shared")
                bundle = runner.run_refinement_loop(
                    ctx=ctx,
                    agent_manager=am,
                    memory_manager=mm,
                    workflow_tracker=wt,
                    initial_content=f"def fn_{i}(): return {i}",
                    task_description="Benchmark review",
                    loop_config=RefinementLoopConfig(max_rounds=1),
                )
                if bundle is not None:
                    refined, review_res, _ = bundle
                    review_summary = review_res["review"]

                    def _exec_report(
                        agent: Any, out: str = refined, rev: str = review_summary
                    ) -> Any:
                        return agent.execute(task="Benchmark", output=out, review=rev)

                    rep = runner.run_agent_step(
                        ctx=ctx,
                        agent_manager=am,
                        memory_manager=mm,
                        workflow_tracker=wt,
                        agent_key="report",
                        agent_label="Report Agent",
                        trace_input={"task": f"Item {i}"},
                        execute_fn=_exec_report,
                    )
                    if rep is not None:
                        wt.end_workflow(wf_id, "completed")
                        mm.update_task_status(task_id, "completed")
                        successful += 1
                    else:
                        failed += 1
                elif ctx.terminal_status == "timed_out":
                    timed_out += 1
                else:
                    failed += 1
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)

            tool_metrics = tm.get_metrics()
            repo.close()
    finally:
        if prev_mock is None:
            os.environ.pop("AGENTFORGE_MOCK_LLM", None)
        else:
            os.environ["AGENTFORGE_MOCK_LLM"] = prev_mock

    return _summarize_metrics(
        mode="mocked_benchmark",
        latencies_ms=latencies_ms,
        successful_workflows=successful,
        failed_workflows=failed,
        timed_out_workflows=timed_out,
        retry_attempts=0,
        breaker_activations=0,
        tool_calls_total=tool_metrics["total_calls"],
        tool_failures=tool_metrics["failed_calls"],
        tool_cache_hits=tool_metrics["cache_hits"],
        duplicate_attempts=0,
        duplicates_prevented=tool_metrics["duplicate_prevented"],
        token_samples=token_samples,
        notes="Deterministic mocked LLM baseline (AGENTFORGE_MOCK_LLM=1); token usage unavailable in mock mode.",
    )


def run_fault_injection_benchmark() -> Dict[str, Any]:
    """Execute controlled deterministic fault-injection scenarios across all resilience layers."""
    from tools import ToolManager

    latencies_ms: List[float] = []
    successful = 0
    failed = 0
    timed_out = 0
    total_retries = 0
    duplicate_attempts = 0
    duplicates_prevented = 0

    registry = CircuitBreakerRegistry()
    policy = RetryPolicy(
        max_attempts=3,
        base_delay_seconds=0.0,
        max_delay_seconds=0.0,
        jitter_ratio=0.0,
    )

    with tempfile.TemporaryDirectory() as tmpdir:
        repo = SQLiteRepository(os.path.join(tmpdir, "bench_faults.db"))
        tm = ToolManager(
            repository=repo,
            circuit_registry=registry,
            enable_cache=False,
            sleep_fn=lambda _s: None,
        )

        # Scenario 1: Transient 503 recovery succeeds on attempt 2
        t0 = time.perf_counter()
        attempts_1 = {"n": 0}
        tel1 = RetryCallTelemetry()

        def _transient_then_ok(_a: int) -> str:
            attempts_1["n"] += 1
            if attempts_1["n"] == 1:
                raise ConnectionError("503 transient failure")
            return "recovered"

        try:
            execute_with_retry(
                "fault.transient",
                _transient_then_ok,
                policy=policy,
                circuit_breaker=registry.get_or_create(
                    "fault_svc", CircuitBreakerConfig(failure_threshold=2)
                ),
                sleep_fn=lambda _s: None,
                telemetry=tel1,
            )
            successful += 1
        except Exception:
            failed += 1
        total_retries += tel1.retries_used
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        # Scenario 2: Circuit breaker trips OPEN after repeated server failures, blocking flood
        t0 = time.perf_counter()
        svc_breaker = registry.get_or_create(
            "fault_trip_svc",
            CircuitBreakerConfig(failure_threshold=2, recovery_timeout_seconds=60.0),
        )
        for _ in range(3):
            tel_b = RetryCallTelemetry()
            try:
                execute_with_retry(
                    "fault.trip",
                    lambda _a: (_ for _ in ()).throw(
                        ConnectionError("500 upstream down")
                    ),
                    policy=RetryPolicy(
                        max_attempts=1,
                        base_delay_seconds=0.0,
                        max_delay_seconds=0.0,
                        jitter_ratio=0.0,
                    ),
                    circuit_breaker=svc_breaker,
                    sleep_fn=lambda _s: None,
                    telemetry=tel_b,
                )
            except CircuitBreakerOpenError:
                pass
            except Exception:
                pass
            total_retries += tel_b.retries_used
        failed += 1
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        # Scenario 3: Shared workflow RetryBudget bounds retry storm
        t0 = time.perf_counter()
        budget = RetryBudget(max_retries=1)
        tel_budget = RetryCallTelemetry()
        try:
            execute_with_retry(
                "fault.budget",
                lambda _a: (_ for _ in ()).throw(TimeoutError("request timed out")),
                policy=policy,
                retry_budget=budget,
                sleep_fn=lambda _s: None,
                telemetry=tel_budget,
            )
            successful += 1
        except (RetryBudgetExceededError, TimeoutError):
            timed_out += 1
        total_retries += tel_budget.retries_used
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        # Scenario 4: Side-effecting idempotent operation prevents duplicate replay
        t0 = time.perf_counter()
        side_effect_calls = {"count": 0}

        def _charge_once(amount: int = 10) -> Dict[str, Any]:
            side_effect_calls["count"] += 1
            return {"success": True, "charged": amount}

        tm.register_tool(
            "side_effect_op",
            _charge_once,
            side_effecting=True,
            idempotent=False,
        )
        idem_key = make_idempotency_key(
            "bench", "wf-1", "step-1", "side_effect_op", {"amount": 10}
        )
        tm.execute_tool(
            "side_effect_op", idempotency_key=idem_key, owner_id="bench", amount=10
        )
        duplicate_attempts += 1
        res_dup = tm.execute_tool(
            "side_effect_op", idempotency_key=idem_key, owner_id="bench", amount=10
        )
        if res_dup.get("idempotent_replay") and side_effect_calls["count"] == 1:
            duplicates_prevented += 1
            successful += 1
        else:
            failed += 1
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        snapshots = registry.get_all_snapshots()
        breaker_activations = sum(
            int(s.get("open_transitions", 0)) + int(s.get("rejected_calls", 0))
            for s in snapshots.values()
        )
        tool_metrics = tm.get_metrics()
        # Keep hash helper directly exercised in benchmark telemetry check
        _ = hash_operation_payload({"ok": True})
        repo.close()

    return _summarize_metrics(
        mode="simulated_fault_injection",
        latencies_ms=latencies_ms,
        successful_workflows=successful,
        failed_workflows=failed,
        timed_out_workflows=timed_out,
        retry_attempts=total_retries,
        breaker_activations=breaker_activations,
        tool_calls_total=tool_metrics["total_calls"],
        tool_failures=tool_metrics["failed_calls"],
        tool_cache_hits=tool_metrics["cache_hits"],
        duplicate_attempts=duplicate_attempts,
        duplicates_prevented=duplicates_prevented,
        token_samples=[],
        notes="Deterministic fault-injection suite (503 recovery, circuit open, retry budget, timeout, duplicate prevention).",
    )


def run_real_api_evaluation(opt_in: bool = False) -> Dict[str, Any]:
    """Execute opt-in live OpenAI check only when explicitly enabled with API key."""
    if not opt_in and os.getenv("AGENTFORGE_RUN_LIVE_EVAL") != "1":
        return {
            "mode": "real_api_integration",
            "status": "skipped_opt_in_not_enabled",
            "notes": "Set AGENTFORGE_RUN_LIVE_EVAL=1 with a valid OPENAI_API_KEY to run opt-in live API evaluation.",
            "total_workflows": 0,
            "avg_token_consumption": None,
            "estimated_token_cost_usd": None,
        }

    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return {
            "mode": "real_api_integration",
            "status": "skipped_no_api_key",
            "notes": "OPENAI_API_KEY is missing; live evaluation skipped without fabricating data.",
            "total_workflows": 0,
            "avg_token_consumption": None,
            "estimated_token_cost_usd": None,
        }

    from agents import AgentManager

    am = AgentManager()
    planner = am.get_agent("planner")
    t0 = time.perf_counter()
    successful = 0
    failed = 0
    token_samples: List[Dict[str, int]] = []
    latencies_ms: List[float] = []
    prev_mock = os.environ.pop("AGENTFORGE_MOCK_LLM", None)
    try:
        planner.execute("Create a 3-bullet Python testing checklist.")
        successful = 1
        tel = planner.last_call_telemetry or {}
        if isinstance(tel.get("token_usage"), dict):
            token_samples.append(tel["token_usage"])
    except Exception:
        failed = 1
    finally:
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        if prev_mock is not None:
            os.environ["AGENTFORGE_MOCK_LLM"] = prev_mock

    return _summarize_metrics(
        mode="real_api_integration",
        latencies_ms=latencies_ms,
        successful_workflows=successful,
        failed_workflows=failed,
        timed_out_workflows=0,
        retry_attempts=int((planner.last_call_telemetry or {}).get("retries_used", 0)),
        breaker_activations=0,
        tool_calls_total=0,
        tool_failures=0,
        tool_cache_hits=0,
        duplicate_attempts=0,
        duplicates_prevented=0,
        token_samples=token_samples,
        notes="Live single-call OpenAI API probe.",
    )


def evaluate_reliability_suite(
    mocked_iterations: int = 5,
    include_real_api: bool = False,
) -> EvaluationSuiteResult:
    """Run all benchmark suites and return structured EvaluationSuiteResult."""
    return EvaluationSuiteResult(
        generated_at=datetime.now().isoformat(),
        mocked_benchmark=run_mocked_benchmark(iterations=mocked_iterations),
        simulated_fault_injection=run_fault_injection_benchmark(),
        real_api_integration=run_real_api_evaluation(opt_in=include_real_api),
    )


def format_markdown_report(result: EvaluationSuiteResult) -> str:
    """Render concise Markdown benchmark summary distinguishing mocked, fault-injection, and live modes."""
    mb = result.mocked_benchmark
    fi = result.simulated_fault_injection
    ra = result.real_api_integration
    lines = [
        "# AgentForge-AI Reliability Evaluation Report",
        "",
        f"Generated at: `{result.generated_at}`",
        "",
        "## 1. Mocked Baseline Benchmark",
        f"- Status: `{mb['status']}` — {mb['notes']}",
        f"- Completion Rate: `{mb['task_completion_rate'] * 100:.1f}%` ({mb['successful_workflows']}/{mb['total_workflows']})",
        f"- Latency (avg / p50 / p95): `{mb['latency_avg_ms']}ms` / `{mb['latency_p50_ms']}ms` / `{mb['latency_p95_ms']}ms`",
        f"- Tool Cache Hit Rate: `{mb['tool_cache_hit_rate'] * 100:.1f}%` | Tool Failure Rate: `{mb['tool_failure_rate'] * 100:.1f}%`",
        "",
        "## 2. Simulated Fault-Injection Scenarios",
        f"- Status: `{fi['status']}` — {fi['notes']}",
        f"- Completion Rate (handled recoveries): `{fi['task_completion_rate'] * 100:.1f}%` | Timeout Frequency: `{fi['workflow_timeout_frequency'] * 100:.1f}%`",
        f"- Latency (avg / p50 / p95): `{fi['latency_avg_ms']}ms` / `{fi['latency_p50_ms']}ms` / `{fi['latency_p95_ms']}ms`",
        f"- Retries Triggered: `{fi['retry_count']}` (freq `{fi['retry_frequency']}`) | Breaker Activations/Rejections: `{fi['circuit_breaker_activations']}`",
        f"- Duplicate Side Effects Prevented: `{fi['duplicate_executions_prevented']}/{fi['duplicate_executions_attempted']}` (`{fi['duplicate_execution_prevention_rate'] * 100:.1f}%`)",
        "",
        "## 3. Real API Integration",
        f"- Status: `{ra['status']}`",
        f"- Notes: {ra['notes']}",
        f"- Avg Token Consumption: `{ra.get('avg_token_consumption')}` | Est. Cost (USD): `{ra.get('estimated_token_cost_usd')}`",
    ]
    return "\n".join(lines) + "\n"


def write_evaluation_reports(
    json_path: str,
    markdown_path: str,
    *,
    mocked_iterations: int = 5,
    include_real_api: bool = False,
) -> EvaluationSuiteResult:
    """Execute evaluation suite and persist machine-readable JSON and Markdown reports."""
    res = evaluate_reliability_suite(
        mocked_iterations=mocked_iterations,
        include_real_api=include_real_api,
    )
    for target in (json_path, markdown_path):
        parent = os.path.dirname(os.path.abspath(target))
        if parent:
            os.makedirs(parent, exist_ok=True)
    with open(json_path, "w", encoding="utf-8") as jf:
        json.dump(res.to_dict(), jf, indent=2)
    with open(markdown_path, "w", encoding="utf-8") as mf:
        mf.write(format_markdown_report(res))
    return res
