# AgentForge-AI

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
       ├── AgentManager (agents/) -> Planner / Research / Coder / Reviewer / Refiner / Report
       ├── ToolManager (tools/) -> WebSearchTool / DocumentSearchTool / GitHubAnalysisTool
       ├── MemoryManager (memory/) -> ConversationMemory / TaskMemory / AgentContextStore
       ├── WorkflowTracker (tracking/) -> ExecutionTrace + JSON Audit Trail Export
       ├── SQLiteRepository (memory/storage.py) -> Versioned SQLite persistence (owner-isolated)
       └── Secret-Redacting Logger (utils/logger.py)
```

### Persistent Memory, Authentication & Tool Management
- **SQLite Persistent Memory (`memory/storage.py`, `memory/`)**: Versioned SQLite schema (`schema_migrations`, Schema v1) persisting conversations, tasks, agent contexts, workflows, users, and hashed sessions across restarts via configurable `AGENTFORGE_DB_PATH` (default `data/agentforge.db`). All records are owner-scoped (`owner_id`) with configurable retention and one-click user data deletion.
- **Authentication & RBAC (`auth/auth_manager.py`)**: Multi-user registration and login using `bcrypt` password hashing, SHA-256 hashed time-bounded session tokens, brute-force login lockout, no hardcoded default admin credentials (first-time UI Admin setup or `AGENTFORGE_ADMIN_USERNAME`/`AGENTFORGE_ADMIN_PASSWORD`), and `admin` vs. `user` RBAC enforced across UI views, Admin Console, and `ToolManager`.
- **Tool Management (`tools/tool_manager.py`)**: Dynamic `register_tool()` / `get_available_tools()`, custom tool dispatch, RBAC permission verification, `sensitive=True` human approval gating, `allowed_tools` allowlists, and deterministic result caching.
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
pytest tests/ -v --cov=agents --cov=auth --cov=memory --cov=tools --cov=tracking --cov=utils
black --check agents/ auth/ memory/ tools/ tracking/ utils/ tests/ app.py
isort --check-only agents/ auth/ memory/ tools/ tracking/ utils/ tests/ app.py
flake8 agents/ auth/ memory/ tools/ tracking/ utils/ tests/ app.py --count --select=E9,F63,F7,F82 --show-source --statistics
mypy app.py agents/ auth/ memory/ tools/ tracking/ utils/ --ignore-missing-imports
```

### Current Limitations
- Single-node SQLite persistence (`data/agentforge.db`) is suited for single-instance or small-team deployments; multi-replica horizontal scaling would require migrating `SQLiteRepository` to PostgreSQL and shared Redis sessions.
- External LLM calls require a valid `OPENAI_API_KEY`; automated unit and Playwright UI tests mock LLM (`AGENTFORGE_MOCK_LLM=1` for UI tests) and HTTP calls.
- No regulatory certification (SOC 2, HIPAA, GDPR legal attestation) is claimed; audit logs and deletion controls are engineering foundations only.

See [TESTING_REPORT.md](TESTING_REPORT.md), [TEST_COVERAGE_REPORT.md](TEST_COVERAGE_REPORT.md), and [PRODUCTION_READINESS_REPORT.md](PRODUCTION_READINESS_REPORT.md) for verified results.

## Documentation

- [System Design & Five-Pillar Architecture](SYSTEM_DESIGN.md)
- [Deployment Guide](DEPLOYMENT.md)
- [Project Roadmap](PROJECT_ROADMAP.md)
- [Contributing Guidelines](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)
- [Third-Party Notices](THIRD_PARTY_NOTICES.md)

## Project Ownership & Licensing

- **Project Owner, Creator, Lead Developer & Maintainer:** **Anany Tripathi**
  - GitHub: [https://github.com/itsananytripathi](https://github.com/itsananytripathi)
  - Email: [anany.tripathivns@gmail.com](mailto:anany.tripathivns@gmail.com)
  - Repository: [https://github.com/itsananytripathi/AgentForge-AI](https://github.com/itsananytripathi/AgentForge-AI)
- **License:** MIT License ([LICENSE](LICENSE)). Foundational inherited component notices are preserved in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
