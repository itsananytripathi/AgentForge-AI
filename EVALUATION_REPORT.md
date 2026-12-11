# AgentForge-AI Reliability Evaluation Report

Generated at: `2026-12-11T07:34:15.041133`

## 1. Mocked Baseline Benchmark
- Status: `executed` — Deterministic mocked LLM baseline (AGENTFORGE_MOCK_LLM=1); token usage unavailable in mock mode.
- Completion Rate: `100.0%` (10/10)
- Latency (avg / p50 / p95): `1.872ms` / `1.765ms` / `2.557ms`
- Tool Cache Hit Rate: `90.0%` | Tool Failure Rate: `0.0%`

## 2. Simulated Fault-Injection Scenarios
- Status: `executed` — Deterministic fault-injection suite (503 recovery, circuit open, retry budget, timeout, duplicate prevention).
- Completion Rate (handled recoveries): `50.0%` | Timeout Frequency: `25.0%`
- Latency (avg / p50 / p95): `0.122ms` / `0.105ms` / `0.204ms`
- Retries Triggered: `2` (freq `0.5`) | Breaker Activations/Rejections: `2`
- Duplicate Side Effects Prevented: `1/1` (`100.0%`)

## 3. Real API Integration
- Status: `skipped_opt_in_not_enabled`
- Notes: Set AGENTFORGE_RUN_LIVE_EVAL=1 with a valid OPENAI_API_KEY to run opt-in live API evaluation.
- Avg Token Consumption: `None` | Est. Cost (USD): `None`
