# Changelog

All notable changes to **AgentForge-AI** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Reliability & Resilience Architecture (`resilience/`)**:
  - `resilience/retry.py` & `resilience/policies.py`: Centralized `RetryPolicy`, `ResilienceConfig`, `FailureCategory` classification (failing fast on 400/401/403/404; retrying 429 with `Retry-After` respect, 5xx, timeouts, and transient connection errors), exponential backoff with random jitter, non-idempotent side-effect retry exclusion, and workflow-wide `RetryBudget` via `resilience/context.py`
  - `resilience/circuit_breaker.py`: In-process thread-safe `CircuitBreaker` (`CLOSED`, `OPEN`, `HALF_OPEN`) and `CircuitBreakerRegistry` isolating external OpenAI and per-tool breakers while capping concurrent `HALF_OPEN` recovery probes
  - `resilience/evaluation.py`: Reproducible evaluation benchmark (`evaluate_reliability_suite()`, `write_evaluation_reports()`) generating `reports/benchmark_results.json` and `EVALUATION_REPORT.md` with clear separation between mocked baseline, simulated fault-injection, and opt-in live API modes
- **Bounded Workflow Orchestration (`tracking/orchestrator.py`)**: `WorkflowRunner`, `WorkflowExecutionLimits`, `RefinementLoopConfig`, and `WorkflowRunContext` enforcing workflow timeouts, per-agent timeouts, maximum step caps, cooperative cancellation, terminal state accuracy (`completed`, `failed`, `timed_out`, `cancelled`), partial trace preservation, and bounded Reviewer–Refiner stop conditions
- **SQLite Schema v2 Idempotency & Monotonic Sequencing (`memory/storage.py`, `tracking/`)**: Added `workflow_events` table with atomic per-workflow monotonic `seq` numbering and `operation_executions` ledger (`pending`, `succeeded`, `failed`, `uncertain`) with crash recovery (`recover_interrupted_operations()`), plus `step_id`, `attempt`, and `sequence_number` on `ExecutionTrace`
- **Untrusted Tool Input/Output Gate (`tools/tool_manager.py`)**: Strict per-tool `ToolInputSchema` / `FieldRule` validation (type/range, shell metacharacters, path traversal, prompt-injection directives), output truncation caps (`max_output_chars`), `format_untrusted_context()` fencing, and idempotent replay / uncertain outcome safeguards
- **Reliability & Fault-Injection Test Suite (`tests/test_reliability_resilience.py`)**: Added 22 tests (+3 subtests) covering transient 429/500/503 retries, permanent 401/403/400 fail-fast, retry budgets, circuit breaker transitions & concurrent probes, workflow/agent timeouts, cancellation, bounded refinement stop reasons, SQLite Schema v2 migration/rollback/concurrency/idempotency, untrusted tool gating, and benchmark outputs

### Changed
- **Independent Component Rebuilds**:
  - `agents/agent_base.py`: Independently designed and implemented `AgentBase` with `AgentExecutionConfig`, isolated `OpenAI` client instantiation, explicit request timeouts, exponential backoff retries, response normalization, input/injection validation, and mock LLM support
  - `utils/logger.py`: Independently designed and implemented `configure_logger()` (`logs/agentforge.log`), `sanitize_sensitive_data()`, `sanitize_mapping()`, and `log_structured_event()` with rotating file fallback handling
  - `assets/agentforge_logo.png` & `assets/agentforge_logo.svg`: Replaced inherited `logo.png` with an original AgentForge-AI emblem and branding integrated into `README.md` and `app.py`
  - `.gitignore`: Replaced template `.gitignore` with concise project-specific ignore rules for runtime `logs/`, `data/`, and SQLite database artifacts
- Removed `THIRD_PARTY_NOTICES.md` and `Original-Repository` metadata after replacing all remaining inherited components with independent implementations

### Added
- `tests/test_logger.py` covering secret redaction, dictionary sanitization, rotating-file logging, structured events, and unwritable-directory error handling
- **SQLite Persistent Memory (`memory/storage.py`)**: Versioned SQLite schema (`schema_migrations`, v1) persisting conversations, tasks, agent contexts, workflows, users, and hashed sessions across restarts with `owner_id` isolation, WAL mode, retention enforcement, and `delete_owner_data()`
- **Authentication & RBAC (`auth/auth_manager.py`)**: Multi-user registration/login with `bcrypt` password hashing, SHA-256 hashed time-bounded sessions, login lockout, no hardcoded default admin credentials, `admin`/`user` RBAC enforcement, Admin Console in `app.py`, and RBAC gating in `ToolManager`
- **Prompt-Injection Screening (`agents/agent_base.py`)**: Input screening against instruction-override / secret-exfiltration patterns and optional `AGENTFORGE_MOCK_LLM=1` deterministic test mode
- **Headless UI Testing (`tests/test_ui_playwright.py`)**: Playwright Chromium tests verifying Initial Admin Setup, Logout, User registration/login, RBAC UI restrictions, human-in-the-loop gate, Review Task workflow execution, dashboard metrics, and JSON audit export
- **Persistence & Auth Test Suites**: `tests/test_persistence.py` and `tests/test_auth_rbac.py`
- **Hardened CI/CD & Docker**: Fixed Black/isort formatting across all 37 Python files; upgraded `.github/workflows/ci.yml` (`actions/checkout@v4`, `setup-python@v5`, `upload-sarif@v3`, explicit `security-events: write` permissions, `pip-audit` dependency scan, Playwright UI execution in `test`, and `build` gated on `[test, security]`); hardened `Dockerfile` (`appuser` non-root user) and `docker-compose.yml` (`no-new-privileges:true`, persistent `./data` volume)
- Five-pillar engineering controls across the runtime architecture (**Safety**, **Security**, **Experience**, **Compliance**, **Efficiency**):
  - `utils/logger.py`: Automatic `loguru` secret redaction via `sanitize_sensitive_data()`
  - `agents/agent_base.py`: `validate_text_input()`, missing `OPENAI_API_KEY` fail-fast check, sanitized exception logging, and string content normalization
  - `agents/reviewer_agent.py`: Score clamping (`[0.0, 1.0]`) and `evaluate_workflow_pillars()` telemetry evaluator
  - `tools/tool_manager.py`: Sensitive-tool human approval gate (`sensitive=True` / `approved=True`), `allowed_tools` access control, deterministic in-memory caching, and execution metrics (`get_metrics()`)
  - `tools/document_search_tool.py`: Root-directory boundary enforcement blocking path traversal and `.env` / key files
  - `tools/github_analysis_tool.py`: Strict GitHub repository URL validation
  - `tracking/workflow_tracker.py`: Workflow `audit_events`, configurable `max_history` retention, and `export_audit_trail()`
  - `memory/task_memory.py` & `memory/memory_manager.py`: Configurable `max_tasks` retention (`enforce_retention()`)
  - `app.py`: Sidebar human-in-the-loop confirmation, optional local document context via `ToolManager`, shared `_run_agent_step` pipeline, progress bar, Five-Pillar dashboard indicators, and JSON audit trail export
- `tests/test_five_pillars.py` covering safety, security, compliance, efficiency, and mocked agent execution
### Changed
- Updated `README.md`, `SYSTEM_DESIGN.md`, `DEPLOYMENT.md`, `PROJECT_ROADMAP.md`, and audit/test reports to reflect independent AgentForge-AI ownership and architecture

### Fixed
- Fixed `ToolManager.register_tool()` / `get_available_tools()` dynamic registration and custom tool dispatch in `tools/tool_manager.py`
- Fixed missing `MemoryManager.update_task_status()` method causing `AttributeError` in `app.py` and `tests/test_integration.py`
- Added `requests>=2.31.0` to `requirements.txt` and `[project.optional-dependencies] dev` to `pyproject.toml`
- Resolved all 16 `mypy` type errors across `agents/`, `memory/`, `tools/`, `tracking/`, `utils/`, and `app.py`

## [3.0.0] - 2026-06-13

### Added
- **Memory Layer (`memory/`)**: `ConversationMemory`, `TaskMemory`, `AgentContextStore`, and `MemoryManager`
- **Tool Layer (`tools/`)**: `WebSearchTool`, `DocumentSearchTool`, `GitHubAnalysisTool`, and `ToolManager`
- **Evaluation Layer (`agents/reviewer_agent.py`)**: Quantitative evaluation scores (`accuracy_score`, `completeness_score`, `confidence_score`)
- **Workflow Tracking (`tracking/`)**: `ExecutionTrace` and `WorkflowTracker`
- **Execution Dashboard (`app.py`)**: Workflow status, agent execution order, trace details, and evaluation metrics
- **Testing & DevOps**: Initial `tests/` suite, `Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml`, `architecture.mmd`, `examples/`, and system documentation

### Changed
- Integrated `MemoryManager`, `WorkflowTracker`, and `ReviewerAgent` evaluation metrics into `app.py` workflows

## [2.0.0] - 2026-06-13

### Major Changes - AgentForge-AI Transformation
- Rebranded and redesigned the codebase into the general-purpose **AgentForge-AI** platform
- Added `PlannerAgent`, `ResearchAgent`, `CoderAgent`, `ReviewerAgent`, `ReportAgent`, and redesigned `RefinerAgent`
- Rewrote `AgentManager` routing and Streamlit UI for Research, Coding, Project Planning, and Review workflows
- Removed all legacy medical-specific agents, validators, and PHI references

## [1.0.0] - 2025

### Added
- Initial v1.0.0 prototype baseline (subsequently replaced and rewritten across v2.0.0–v3.1.0 into independent AgentForge-AI modules)
