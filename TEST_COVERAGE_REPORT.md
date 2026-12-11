# Test Coverage Report - AgentForge-AI

**Version:** 3.2.0-dev (`feature/reliability-resilience-v3x`)  
**Last Validated:** December 11, 2026  
**Command:** `pytest tests/ -v --cov=agents --cov=auth --cov=memory --cov=resilience --cov=tools --cov=tracking --cov=utils`

---

## Executive Summary

Measured statement coverage across the core Python packages (`agents/`, `auth/`, `memory/`, `resilience/`, `tools/`, `tracking/`, `utils/`) is **85%** (`2715` statements, `394` missed) with **114/114 tests (+3 subtests) passing**.

---

## Measured Coverage Breakdown

| Module | Statements | Missed | Coverage |
|--------|------------|--------|----------|
| `agents/__init__.py` | 22 | 0 | 100% |
| `agents/agent_base.py` | 136 | 17 | 88% |
| `agents/coder_agent.py` | 20 | 0 | 100% |
| `agents/planner_agent.py` | 15 | 1 | 93% |
| `agents/refiner_agent.py` | 18 | 0 | 100% |
| `agents/report_agent.py` | 24 | 1 | 96% |
| `agents/research_agent.py` | 18 | 1 | 94% |
| `agents/reviewer_agent.py` | 43 | 1 | 98% |
| `auth/__init__.py` | 2 | 0 | 100% |
| `auth/auth_manager.py` | 158 | 25 | 84% |
| `memory/__init__.py` | 6 | 0 | 100% |
| `memory/agent_context_store.py` | 51 | 7 | 86% |
| `memory/conversation_memory.py` | 41 | 3 | 93% |
| `memory/memory_manager.py` | 59 | 4 | 93% |
| `memory/storage.py` | 416 | 94 | 77% |
| `memory/task_memory.py` | 71 | 6 | 92% |
| `resilience/__init__.py` | 6 | 0 | 100% |
| `resilience/circuit_breaker.py` | 165 | 23 | 86% |
| `resilience/context.py` | 7 | 0 | 100% |
| `resilience/evaluation.py` | 210 | 38 | 82% |
| `resilience/policies.py` | 48 | 9 | 81% |
| `resilience/retry.py` | 214 | 24 | 89% |
| `tools/__init__.py` | 5 | 0 | 100% |
| `tools/document_search_tool.py` | 88 | 12 | 86% |
| `tools/github_analysis_tool.py` | 84 | 19 | 77% |
| `tools/tool_manager.py` | 322 | 54 | 83% |
| `tools/web_search_tool.py` | 36 | 1 | 97% |
| `tracking/__init__.py` | 4 | 0 | 100% |
| `tracking/execution_trace.py` | 31 | 0 | 100% |
| `tracking/orchestrator.py` | 214 | 41 | 81% |
| `tracking/workflow_tracker.py` | 132 | 11 | 92% |
| `utils/__init__.py` | 0 | 0 | 100% |
| `utils/logger.py` | 49 | 2 | 96% |
| **TOTAL** | **2715** | **394** | **85%** |

---

## Remaining Coverage Gaps

- Edge SQLite exception branches (`storage.py`, `77%`).
- Optional opt-in live OpenAI evaluation paths (`evaluation.py`, `82%`) and live DuckDuckGo/GitHub HTTP paths (`github_analysis_tool.py`, `77%`).
- Edge UI/session branches in `app.py` beyond Playwright smoke coverage.

---

## Ownership & Contact

- **Project Owner, Lead Developer & Maintainer:** Anany Tripathi ([https://github.com/itsananytripathi](https://github.com/itsananytripathi), [anany.tripathivns@gmail.com](mailto:anany.tripathivns@gmail.com))
- **Repository:** [https://github.com/itsananytripathi/AgentForge-AI](https://github.com/itsananytripathi/AgentForge-AI)
