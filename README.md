# AgentForge-AI

![AgentForge-AI](assets/agentforge_logo.png)

**AgentForge-AI** is a modular multi-agent workflow platform built in Python with Streamlit and OpenAI (`gpt-4o`) without external agent orchestration frameworks. Created, owned, and maintained by **Anany Tripathi**, it combines specialized collaborative agents with SQLite persistent memory, bcrypt authentication and role-based access control (RBAC), headless Playwright UI testing, and practical engineering safeguards across **Safety**, **Security**, **Experience**, **Compliance**, and **Efficiency**.

## Core Agents & Workflows

### Specialized Agents (`agents/`)
- **Planner Agent (`agents/planner_agent.py`)**: Decomposes tasks into structured, dependency-aware execution plans
- **Research Agent (`agents/research_agent.py`)**: Synthesizes structured research notes, key findings, and open gaps
- **Coder Agent (`agents/coder_agent.py`)**: Produces multi-language code implementations, comments, and usage examples
- **Reviewer Agent (`agents/reviewer_agent.py`)**: Evaluates outputs, extracts clamped quantitative scores (`accuracy_score`, `completeness_score`, `confidence_score`), and computes five-pillar workflow indicators
- **Refiner Agent (`agents/refiner_agent.py`)**: Applies review feedback iteratively to improve deliverables
- **Report Agent (`agents/report_agent.py`)**: Compiles executive summaries, deliverables, and next steps into structured final reports

### Supported Workflows (`app.py`)
1. **Research Task**: `Planner -> Research -> Reviewer -> Refiner -> Report`
2. **Coding Task**: `Planner -> Coder -> Reviewer -> Refiner -> Report`
3. **Project Planning Task**: `Planner -> Research -> Reviewer -> Refiner -> Report`
4. **Review Task**: `Reviewer -> Refiner -> Report`

## Architecture

AgentForge-AI follows a layered architecture (see [architecture.mmd](architecture.mmd) and [SYSTEM_DESIGN.md](SYSTEM_DESIGN.md)):

```
User (Authenticated Session + Human-in-the-Loop Approval)
  -> Streamlit UI & Execution Dashboard (app.py)
       ├── AuthManager (auth/) -> bcrypt hashing, hashed session tokens, RBAC (Admin / User)
       ├── WorkflowRunner (tracking/orchestrator.py) -> bounded limits, cancellation, Reviewer-Refiner stop rules
       ├── Resilience Layer (resilience/) -> centralized retries/jitter, RetryBudget, CircuitBreakerRegistry, evaluation
       ├── AgentManager (agents/) -> Planner / Research / Coder / Reviewer / Refiner / Report
       ├── ToolManager (tools/) -> WebSearchTool / DocumentSearchTool / GitHubAnalysisTool + schema/idempotency gate
       ├── MemoryManager (memory/) -> ConversationMemory / TaskMemory / AgentContextStore
       ├── WorkflowTracker (tracking/) -> ExecutionTrace (step_id, attempt) + monotonic seq Audit Trail
       ├── SQLiteRepository (memory/storage.py) -> Schema v2 persistence (owner-isolated + idempotency ledger)
       └── Secret-Redacting Logger (utils/logger.py)
```

### Persistent Memory, Resilience, Authentication & Tool Management
- **SQLite Persistent Memory & Idempotency (`memory/storage.py`, `memory/`)**: Versioned SQLite schema (`schema_migrations`, Schema v2) persisting conversations, tasks, agent contexts, workflows, monotonically sequenced `workflow_events`, an idempotent `operation_executions` ledger (`pending` / `succeeded` / `failed` / `uncertain`), users, and hashed sessions via `AGENTFORGE_DB_PATH` (default `data/agentforge.db`). Includes interrupted operation recovery (`recover_interrupted_operations()`), owner scoping (`owner_id`), retention limits, and one-click user data deletion.
- **Centralized Retry & Circuit Breaker Resilience (`resilience/`)**: Failure classification (fail-fast 400/401/403/404 vs. retryable 429 with `Retry-After`, 5xx, timeouts, connection drops), exponential backoff + jitter, workflow-wide `RetryBudget` preventing retry storms, and per-provider/per-tool in-process `CircuitBreaker` (`CLOSED` / `OPEN` / `HALF_OPEN` with concurrent recovery-probe caps).
- **Bounded Workflow Execution (`tracking/orchestrator.py`)**: `WorkflowRunner` enforces configurable workflow duration caps, per-agent step timeouts, step limits, cancellation checks, clear terminal states (`completed`, `failed`, `timed_out`, `cancelled`), partial trace preservation, and bounded Reviewer–Refiner convergence (preserving single-pass default `max_rounds=1`, with stop reasons and best intermediate result retention when iterative rounds are enabled).
- **Authentication & RBAC (`auth/auth_manager.py`)**: Multi-user registration and login using `bcrypt` password hashing, SHA-256 hashed time-bounded session tokens, brute-force login lockout, no hardcoded default admin credentials (first-time UI Admin setup or `AGENTFORGE_ADMIN_USERNAME`/`AGENTFORGE_ADMIN_PASSWORD`), and `admin` vs. `user` RBAC enforced across UI views, Admin Console, and `ToolManager`.
- **Untrusted Tool Gate & Management (`tools/tool_manager.py`)**: Strict per-tool input schema validation (`ToolInputSchema`), dangerous shell/path/injection checks, output size clamping (`max_output_chars`), untrusted context fencing (`format_untrusted_context()`), non-idempotent side-effect retry/cache guards, `sensitive=True` human approval gating, `allowed_tools` allowlists, and circuit-breaker telemetry.
- **Evaluation & Benchmark Framework (`resilience/evaluation.py`)**: Reproducible JSON + Markdown reports ([EVALUATION_REPORT.md](EVALUATION_REPORT.md), [reports/benchmark_results.json](reports/benchmark_results.json)) separating deterministic mocked baselines, simulated fault-injection scenarios, and strictly opt-in live API probes.
- **Evaluation Engine (`agents/reviewer_agent.py`)**: Extracts `accuracy_score`, `completeness_score`, and `confidence_score` (clamped to `[0.0, 1.0]`) and computes five-pillar runtime telemetry via `evaluate_workflow_pillars()`.

## Five Engineering Pillars

| Pillar | Implemented Controls | Where Implemented |
|---|---|---|
| **Safety** | Human-in-the-loop workflow confirmation, `sensitive=True` tool approval gate (`approved=True`), strict non-empty & max-length input validation, fail-fast missing-key check, partial-trace error recovery | [app.py](app.py), [agents/agent_base.py](agents/agent_base.py), [tools/tool_manager.py](tools/tool_manager.py) |
| **Security** | `bcrypt` auth & RBAC (`admin`/`user`), hashed session tokens, login lockout, automatic `loguru` secret redaction, prompt-injection pattern checks, `DocumentSearchTool` root boundary & `.env`/key blocking, strict GitHub URL validation | [auth/auth_manager.py](auth/auth_manager.py), [utils/logger.py](utils/logger.py), [agents/agent_base.py](agents/agent_base.py), [tools/](tools/) |
| **Experience** | Clean sign-in / setup flow, step-by-step Streamlit progress bar (`st.progress`), clear step captions, Five-Pillar Health cards, expandable trace inspection, actionable non-leaking errors | [app.py](app.py) |
| **Compliance** | Persistent owner-scoped `audit_events`, per-step timestamps & durations, configurable retention (`max_history`, `max_tasks`), user data deletion (`delete_owner_data()`), JSON audit trail download | [tracking/workflow_tracker.py](tracking/workflow_tracker.py), [memory/storage.py](memory/storage.py), [app.py](app.py) |
| **Efficiency** | Shared `_run_agent_step` pipeline in `app.py`, SQLite WAL mode & indexed queries, deterministic in-memory tool caching (`cache_hits` metrics), bounded memory/history retention | [app.py](app.py), [memory/storage.py](memory/storage.py), [tools/tool_manager.py](tools/tool_manager.py) |

## Installation & Usage

### Prerequisites
- Python 3.8+ (3.11+ recommended)
- `pip` and a virtual environment
- OpenAI API key (`OPENAI_API_KEY`)

### Quick Start

```bash
git clone https://github.com/itsananytripathi/AgentForge-AI.git
cd AgentForge-AI

python3 -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

pip install -r requirements.txt
cp env.example .env
# Edit .env and set OPENAI_API_KEY (and optional AGENTFORGE_SESSION_SECRET / AGENTFORGE_DB_PATH)

streamlit run app.py
```

On first launch, create an administrator account in the **Initial Administrator Setup** form (or set `AGENTFORGE_ADMIN_USERNAME` and `AGENTFORGE_ADMIN_PASSWORD` in `.env` for headless initialization).

For development, Playwright UI tests, and security auditing tools:

```bash
pip install -e ".[dev]"
playwright install chromium
```

### Docker Quick Start

```bash
cp env.example .env
# Set OPENAI_API_KEY in .env
docker-compose up -d
```

The container runs as a non-root user (`appuser`) with persistent volumes mounted at `./data:/app/data` and `./logs:/app/logs`. See [DEPLOYMENT.md](DEPLOYMENT.md) for details.

## Testing & Limitations

Run unit, integration, persistence, auth/RBAC, Playwright UI, and static validation checks:

```bash
pytest tests/ -v --cov=agents --cov=auth --cov=memory --cov=resilience --cov=tools --cov=tracking --cov=utils
black --check agents/ auth/ memory/ resilience/ tools/ tracking/ utils/ tests/ app.py
isort --check-only agents/ auth/ memory/ resilience/ tools/ tracking/ utils/ tests/ app.py
flake8 agents/ auth/ memory/ resilience/ tools/ tracking/ utils/ tests/ app.py --count --select=E9,F63,F7,F82 --show-source --statistics
mypy app.py agents/ auth/ memory/ resilience/ tools/ tracking/ utils/ --ignore-missing-imports
```

### Current Limitations
- Single-node SQLite persistence (`data/agentforge.db`) and in-process `CircuitBreakerRegistry` are suited for single-instance deployments; multi-replica horizontal scaling would require migrating `SQLiteRepository` to PostgreSQL and shared Redis/DB circuit-breaker + session state.
- `WebSearchTool` and `GitHubAnalysisTool` remain standalone/API-capable modules registered in `ToolManager`; only `DocumentSearchTool` is wired into the Streamlit workflow UI sidebar toggle.
- Synchronous `ThreadPoolExecutor` step timeouts stop waiting on runaway steps when deadlines expire, but underlying blocked I/O threads depend on socket/request timeouts to exit cleanly.
- External LLM calls require a valid `OPENAI_API_KEY`; automated unit, fault-injection, and Playwright UI tests mock LLM (`AGENTFORGE_MOCK_LLM=1` for UI tests) and HTTP calls unless `AGENTFORGE_RUN_LIVE_EVAL=1` is explicitly opted in.
- No regulatory certification (SOC 2, HIPAA, GDPR legal attestation) is claimed; audit logs and deletion controls are engineering foundations only.

See [TESTING_REPORT.md](TESTING_REPORT.md), [TEST_COVERAGE_REPORT.md](TEST_COVERAGE_REPORT.md), [EVALUATION_REPORT.md](EVALUATION_REPORT.md), and [PRODUCTION_READINESS_REPORT.md](PRODUCTION_READINESS_REPORT.md) for verified results.

## Documentation

- [System Design & Five-Pillar Architecture](SYSTEM_DESIGN.md)
- [Deployment Guide](DEPLOYMENT.md)
- [Project Roadmap](PROJECT_ROADMAP.md)
- [Contributing Guidelines](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)

## Project Ownership & Licensing

- **Project Owner, Creator, Lead Developer & Maintainer:** **Anany Tripathi**
  - GitHub: [https://github.com/itsananytripathi](https://github.com/itsananytripathi)
  - Email: [anany.tripathivns@gmail.com](mailto:anany.tripathivns@gmail.com)
  - Repository: [https://github.com/itsananytripathi/AgentForge-AI](https://github.com/itsananytripathi/AgentForge-AI)
- **License:** Distributed under the MIT License ([LICENSE](LICENSE)).
