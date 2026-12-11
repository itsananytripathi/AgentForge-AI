# System Design - AgentForge-AI

**Version:** 3.0.0  
**Last Updated:** December 11, 2026
**Project Owner & Lead Developer:** Anany Tripathi

## Table of Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [Five-Pillar Architecture](#five-pillar-architecture)
- [Components](#components)
- [Data Flow](#data-flow)
- [Memory Architecture](#memory-architecture)
- [Tool Architecture](#tool-architecture)
- [Evaluation Architecture](#evaluation-architecture)
- [Workflow Tracking](#workflow-tracking)
- [Scalability](#scalability)
- [Security](#security)
- [Performance](#performance)
- [Error Handling](#error-handling)
- [Deployment](#deployment)

---

## Overview

AgentForge AI is a general-purpose multi-agent workflow platform built with Python, Streamlit, and OpenAI's GPT-4o model. The system orchestrates specialized agents to perform complex tasks through collaborative workflows with memory persistence, tool integration, and comprehensive tracking.

### Design Principles

- **Modularity:** Clear separation between agents, memory, tools, and tracking
- **Extensibility:** Easy to add new agents, tools, and workflows
- **Observability:** Comprehensive logging, tracking, and dashboard
- **Reliability:** Error handling, retry logic, and graceful degradation
- **Performance:** Efficient memory management and caching strategies

---

## Architecture

### Layered Architecture

```
┌─────────────────────────────────────────────────────────┐
│                   Presentation Layer                    │
│              (Streamlit Web Interface)                   │
└─────────────────────┬───────────────────────────────────┘
                      │
┌─────────────────────┴───────────────────────────────────┐
│                   Orchestration Layer                   │
│              (Agent Manager + Dashboard)                 │
└─────────────────────┬───────────────────────────────────┘
                      │
┌─────────────────────┴───────────────────────────────────┐
│                    Agent Layer                           │
│  (Planner, Research, Coder, Reviewer, Refiner, Report)  │
└─────────────────────┬───────────────────────────────────┘
                      │
┌─────────────────────┴───────────────────────────────────┐
│                  Support Layers                         │
│  Memory │ Tools │ Evaluation │ Workflow Tracking        │
└─────────────────────┬───────────────────────────────────┘
                      │
┌─────────────────────┴───────────────────────────────────┐
│                Infrastructure Layer                       │
│         (Logging, Error Handling, Config)                │
└─────────────────────────────────────────────────────────┘
```

### Component Interactions

1. **User** interacts with **Streamlit App** (`app.py`) and confirms workflow execution via the sidebar human-in-the-loop safety control
2. **Streamlit App** coordinates **Agent Manager**, **Memory Manager**, **Tool Manager** (optional approved local context search), **Workflow Tracker**, and **Dashboard** (`display_dashboard()`)
3. **Agent Manager** provides specialized **Agents** (`PlannerAgent`, `ResearchAgent`, `CoderAgent`, `ReviewerAgent`, `RefinerAgent`, `ReportAgent`)
4. **Evaluation & Five-Pillar Engine** (`ReviewerAgent`) computes quality scores and measurable five-pillar workflow indicators
5. **Infrastructure Layer** (`utils/logger.py`) provides secret-redacting logging via `loguru`

---

## Five-Pillar Architecture

AgentForge-AI integrates five engineering pillars across its existing layers rather than isolating them into disconnected stubs:

1. **Safety**
   - *Human-in-the-loop confirmation:* Sidebar execution confirmation in `app.py` and `sensitive=True` / `approved=True` gating in `ToolManager.execute_tool()`.
   - *Bounded execution & refinement:* `WorkflowRunner` (`tracking/orchestrator.py`) enforces workflow duration caps, per-agent step timeouts, maximum step counts, cancellation checks, terminal state separation (`completed`, `failed`, `timed_out`, `cancelled`), and bounded `Reviewer -> Refiner` stop rules (`max_rounds`, insignificant improvement, unchanged outputs) preserving the best valid intermediate output.
   - *Input & boundary checks:* `AgentBase.validate_text_input()` and `ToolManager._validate_tool_inputs()` enforce strict schemas, strip control characters, reject prompt-injection override directives and shell metacharacters, and cap prompt/tool payload sizes.

2. **Security**
   - *Authentication & RBAC:* `AuthManager` (`auth/auth_manager.py`) hashes passwords with `bcrypt`, issues SHA-256 hashed time-bounded session tokens, enforces brute-force lockout, and validates `admin` vs. `user` RBAC across UI views, Admin Console, and `ToolManager`.
   - *User isolation:* All persisted conversations, tasks, agent contexts, workflows, `workflow_events`, and `operation_executions` are scoped by `owner_id` inside `SQLiteRepository`.
   - *Secret redaction:* `utils/logger.py` (`sanitize_sensitive_data()` + `loguru` patcher) redacts OpenAI keys, GitHub tokens, Bearer headers, and credential assignments from logs, traces, retry error messages, persisted messages, and UI errors.
   - *Untrusted tool boundary & URL safety:* `ToolManager.format_untrusted_context()` wraps retrieved data in explicit untrusted markers; `DocumentSearchTool._is_path_allowed()` prevents directory traversal (`../`) and blocks `.env`/private keys; `GitHubAnalysisTool` enforces strict owner/repo URL matching.

3. **Experience**
   - *Authenticated workspace:* Clean Initial Admin Setup, Sign-In, Registration, Logout, and Admin Console tabs in `app.py`.
   - *Progress & transparency:* `app.py` renders live `st.progress`, step labels, sidebar Execution Limit controls, refinement stop reasons, circuit-breaker telemetry expanders, and non-leaking termination reasons on timeouts/cancellations.
   - *Observability:* `display_dashboard()` surfaces status, duration, step IDs, retry attempt counts, execution order, evaluation scores, and five-pillar indicators.

4. **Compliance**
   - *Monotonic audit trails:* `SQLiteRepository.append_workflow_event()` atomically assigns strictly monotonically increasing per-workflow sequence numbers (`seq = 1, 2, 3, ...`) independent of wall-clock skew, linking `step_id` and `attempt` metadata and exporting sanitized JSON via `WorkflowTracker.export_audit_trail()`.
   - *Idempotency & data governance:* Schema v2 adds `operation_executions` (`pending`, `succeeded`, `failed`, `uncertain`) with crash recovery (`recover_interrupted_operations()`), bounded retention (`max_history`, `max_tasks`, `max_messages`), and `delete_user_data()` for user-requested erasure. No external regulatory certification is claimed.

5. **Efficiency**
   - *Centralized retry budgets & circuit breakers:* `resilience/retry.py` classifies transient vs. permanent errors (failing fast on 400/401/403/404), honors `Retry-After` headers with exponential backoff + jitter, enforces shared workflow `RetryBudget`, and opens in-process `CircuitBreaker` state (`CLOSED` / `OPEN` / `HALF_OPEN`) per provider/tool to avoid retry storms.
   - *Database & caching:* SQLite WAL mode (`PRAGMA busy_timeout = 10000`) with indexed queries plus deterministic caching limited strictly to idempotent read-only tools.

## Reliability & Resilience Architecture (v3.x)

1. **Centralized Retry Engine (`resilience/retry.py`, `resilience/policies.py`):**
   - Classifies exceptions into `FailureCategory` (`TRANSIENT`, `RATE_LIMIT`, `TIMEOUT`, `SERVER_ERROR`, `AUTH_ERROR`, `INVALID_REQUEST`, `CIRCUIT_OPEN`, `BUDGET_EXCEEDED`, `NON_RETRYABLE`).
   - Automatically retries only classified retryable failures on idempotent operations (`idempotent=True`); side-effecting (`side_effecting=True`) tools never auto-retry.
   - Workflow-wide `RetryBudget` propagated via `contextvars` (`resilience/context.py`) prevents nested multiplication across `AgentBase` and `ToolManager`.
2. **In-Process Circuit Breakers (`resilience/circuit_breaker.py`):**
   - `CircuitBreakerRegistry` isolates independent breakers (`openai`, `tool:web_search`, `tool:github_analysis`, custom tools).
   - Transitions `CLOSED -> OPEN` on consecutive availability failures (timeouts, 429, 5xx, transport errors) while ignoring permanent client validation/auth errors (`400`, `401`, `403`, `404`), and limits `HALF_OPEN` recovery probes via `half_open_max_calls`.
3. **Idempotent Execution Ledger & Schema v2 (`memory/storage.py`):**
   - `make_idempotency_key()` derives deterministic SHA-256 keys bound to `(owner_id, workflow_id, step_id, operation_name, payload)`.
   - `begin_operation()` / `complete_operation()` detect duplicate replays, concurrent `in_flight` collisions, mismatched payload conflicts (`IdempotencyConflictError`), and `uncertain` timeout outcomes (refusing unsafe auto-replay for external side effects).
4. **Reproducible Evaluation (`resilience/evaluation.py`):**
   - Benchmark reports ([reports/benchmark_results.json](reports/benchmark_results.json), [EVALUATION_REPORT.md](EVALUATION_REPORT.md)) explicitly separate `mocked_benchmark`, `simulated_fault_injection`, and opt-in `real_api_integration` results.

---

## Components

### Presentation Layer

#### Streamlit Application (`app.py`)
- **Responsibilities:**
  - User interface rendering
  - Workflow selection and parameter input
  - Real-time progress display
  - Dashboard visualization
  - Error presentation

- **Key Features:**
  - Session state management
  - Workflow orchestration
  - Memory and tracking integration
  - Evaluation score display

### Orchestration Layer

#### Agent Manager (`agents/__init__.py`)
- **Responsibilities:**
  - Agent registration and lifecycle
  - Workflow routing
  - Agent coordination
  - Error handling

- **Agent Registry:**
  ```python
  agents = {
      'planner': PlannerAgent,
      'research': ResearchAgent,
      'coder': CoderAgent,
      'reviewer': ReviewerAgent,
      'refiner': RefinerAgent,
      'report': ReportAgent
  }
  ```

#### Dashboard (`app.py`)
- **Responsibilities:**
  - Workflow status display
  - Agent execution order visualization
  - Evaluation score metrics
  - Execution trace details

### Agent Layer

#### Base Agent (`agents/agent_base.py`)
- **Responsibilities:**
  - OpenAI API integration
  - Retry logic
  - Error handling
  - Response processing

- **Key Methods:**
  - `call_openai()`: Execute OpenAI API calls
  - `execute()`: Abstract method for agent-specific logic

#### Specialized Agents

**Planner Agent** (`agents/planner_agent.py`)
- Task understanding and execution planning
- Generates structured plans with clear steps

**Research Agent** (`agents/research_agent.py`)
- Information collection and structured notes
- Research methodology and synthesis

**Coder Agent** (`agents/coder_agent.py`)
- Code generation and implementation
- Multi-language support

**Reviewer Agent** (`agents/reviewer_agent.py`)
- Output review and mistake detection
- Evaluation score generation (Accuracy, Completeness, Confidence)

**Refiner Agent** (`agents/refiner_agent.py`)
- Apply review feedback and improve output
- Iterative refinement

**Report Agent** (`agents/report_agent.py`)
- Final summary and structured reporting
- Professional documentation generation

---

## Data Flow

### Workflow Execution Flow

```
User Input
    ↓
Streamlit App
    ↓
Agent Manager (Start Workflow)
    ↓
Workflow Tracker (Initialize)
    ↓
Memory Manager (Create Task)
    ↓
┌─────────────────────────────────┐
│  Agent 1 (e.g., Planner)         │
│  ↓                                │
│  Memory (Store Result)            │
│  ↓                                │
│  Tracking (Record Execution)      │
└─────────────────────────────────┘
    ↓
┌─────────────────────────────────┐
│  Agent 2 (e.g., Research)        │
│  ↓                                │
│  Memory (Store Result)            │
│  ↓                                │
│  Tracking (Record Execution)      │
└─────────────────────────────────┘
    ↓
... (Continue through workflow)
    ↓
Workflow Tracker (End Workflow)
    ↓
Memory Manager (Update Task Status)
    ↓
Dashboard (Display Results)
```

### Memory Data Flow

```
Conversation Memory
    ↓ (Add Message)
Agent Execution
    ↓ (Store Result)
Task Memory
    ↓ (Update Context)
Agent Context Store
```

---

## Memory Architecture

### Memory Manager

**Central coordinator** for all memory components:
- Conversation Memory
- Task Memory
- Agent Context Store

### Conversation Memory

**Purpose:** Store conversation history across agent interactions

**Data Structure:**
```python
Message {
    role: str,
    content: str,
    timestamp: str,
    agent_name: str,
    metadata: dict
}
```

**Key Operations:**
- `add_message()`: Add message to history
- `get_recent_messages()`: Retrieve recent messages
- `get_messages_by_agent()`: Filter by agent
- `get_conversation_history()`: Get formatted history

### Task Memory

**Purpose:** Manage task lifecycle and results

**Data Structure:**
```python
Task {
    id: str,
    description: str,
    type: str,
    status: str,
    created_at: str,
    updated_at: str,
    metadata: dict,
    results: dict,
    context: dict
}
```

**Key Operations:**
- `create_task()`: Initialize new task
- `update_task_status()`: Update task status
- `add_task_result()`: Store agent results
- `update_task_context()`: Update task context

### Agent Context Store

**Purpose:** Maintain agent-specific context and statistics

**Data Structure:**
```python
AgentContext {
    initialized_at: str,
    last_updated: str,
    context: dict,
    execution_count: int,
    success_count: int,
    error_count: int
}
```

**Key Operations:**
- `initialize_agent()`: Initialize agent context
- `update_agent_context()`: Update agent context
- `record_agent_execution()`: Record execution statistics
- `get_agent_stats()`: Get performance metrics

---

## Tool Architecture

### Tool Manager

**Central coordinator** for all tools:
- Web Search Tool
- Document Search Tool
- GitHub Analysis Tool

### Tool Registry

```python
tools = {
    'web_search': WebSearchTool,
    'document_search': DocumentSearchTool,
    'github_analysis': GitHubAnalysisTool
}
```

### Tool Execution

**Designed Flow (Standalone Layer in v3.0.0; direct agent workflow integration planned in Phase 4.1):**
1. Caller invokes `ToolManager.execute_tool(tool_name, **kwargs)`
2. Tool Manager dispatches to the registered tool (`web_search`, `document_search`, or `github_analysis`)
3. Tool executes and returns a structured status/result dictionary
4. Results can be stored in `MemoryManager` and recorded in `WorkflowTracker`

### Tool Interfaces

**Web Search Tool**
- DuckDuckGo API integration
- Structured search results
- Context-enhanced searches

**Document Search Tool**
- Local file system search
- Multiple format support
- Context extraction

**GitHub Analysis Tool**
- Repository metadata extraction
- Language breakdown
- Contributor analysis
- Repository search

---

## Evaluation Architecture

### Reviewer Agent Enhancement

**Evaluation Metrics:**
- **Accuracy Score (0.0-1.0):** Measures correctness of output
- **Completeness Score (0.0-1.0):** Assesses thoroughness of output
- **Confidence Score (0.0-1.0):** Evaluates confidence in output quality

**Score Extraction:**
- Regex parsing from AI-generated reviews
- Structured return format
- Dashboard integration

**Return Format:**
```python
{
    'review': str,
    'evaluation_scores': {
        'accuracy_score': float,
        'completeness_score': float,
        'confidence_score': float
    }
}
```

---

## Workflow Tracking

### Workflow Tracker

**Purpose:** Comprehensive execution monitoring

**Data Structures:**

**Execution Trace:**
```python
ExecutionTrace {
    agent_name: str,
    input_data: any,
    output_data: any,
    start_time: str,
    end_time: str,
    duration: float,
    success: bool,
    error: str,
    metadata: dict
}
```

**Workflow:**
```python
Workflow {
    workflow_id: str,
    workflow_name: str,
    task_description: str,
    start_time: str,
    end_time: str,
    duration: float,
    status: str,
    execution_traces: list,
    metadata: dict
}
```

**Key Operations:**
- `start_workflow()`: Initialize workflow tracking
- `end_workflow()`: Finalize workflow
- `add_agent_execution()`: Record agent execution
- `get_workflow_summary()`: Get workflow statistics

### Dashboard Integration

**Display Components:**
- Workflow status metrics
- Agent execution order
- Execution trace details
- Evaluation scores
- Success/failure indicators

---

## Scalability

### Current Limitations

- Single-node SQLite persistence (`SQLiteRepository` with WAL mode) is designed for single-instance deployment
- Multi-replica horizontal scaling requires migrating to PostgreSQL and shared Redis session storage
- No automated cloud secret rotation (relies on environment variables / Docker secrets)

### Scalability Considerations

**Memory Layer:**
- Implement memory compression for long-running workflows
- Add memory cleanup policies
- Consider distributed memory for multi-instance deployments

**Tool Layer:**
- Add tool caching for frequently used resources
- Implement rate limiting for external APIs
- Consider tool load balancing

**Workflow Tracking:**
- Implement workflow persistence
- Add workflow export/import
- Consider distributed tracking

### Future Enhancements

- Database integration for persistent storage
- Redis for distributed caching
- Message queue for async processing
- Load balancing for multi-instance deployment

---

## Security

### Current Security Measures

- Environment variable for API keys
- No sensitive data in code
- Input validation in Streamlit
- Error message sanitization

### Security Considerations

**API Keys:**
- Store in environment variables
- Never commit to version control
- Rotate regularly
- Use key management services in production

**Data Privacy:**
- No PHI or sensitive data processing
- User data not persisted
- Logs may contain task information

**External APIs:**
- Rate limiting for tool calls
- Input sanitization
- Error handling for API failures

### Future Enhancements

- Authentication and authorization
- Encryption for sensitive data
- Audit logging
- Security scanning in CI/CD

---

## Performance

### Performance Characteristics

**Agent Execution:**
- Average agent execution time: 2-5 seconds
- Retry logic adds latency on failures
- OpenAI API rate limits affect throughput

**Memory Operations:**
- In-memory storage: < 1ms
- Conversation history: O(n) lookup
- Task retrieval: O(1) lookup

**Workflow Tracking:**
- Execution trace recording: < 1ms
- Workflow summary generation: O(n)

### Optimization Strategies

**Caching:**
- Agent responses caching
- Tool result caching
- Memory compression

**Async Processing:**
- Async agent execution
- Parallel tool calls
- Background workflow processing

**Resource Management:**
- Memory limit enforcement
- Connection pooling
- Request batching

---

## Error Handling

### Error Handling Strategy

**Agent Level:**
- Retry logic with exponential backoff
- Graceful degradation on failures
- Error context preservation

**Workflow Level:**
- Workflow failure handling
- Partial result preservation
- User notification

**System Level:**
- Global exception handling
- Logging for debugging
- User-friendly error messages

### Error Types

**API Errors:**
- Rate limiting
- Authentication failures
- Network timeouts
- Invalid responses

**System Errors:**
- Memory allocation failures
- File system errors
- Configuration errors

**User Errors:**
- Invalid input
- Missing required fields
- Format errors

---

## Deployment

### Deployment Options

**Local Development:**
```bash
streamlit run app.py
```

**Docker Deployment:**
```bash
docker build -t agentforge-ai .
docker run -p 8501:8501 agentforge-ai
```

**Docker Compose:**
```bash
docker-compose up
```

**Cloud Deployment:**
- AWS ECS/Fargate
- Google Cloud Run
- Azure Container Instances
- Heroku

### Infrastructure Requirements

**Minimum:**
- 1 CPU core
- 2GB RAM
- 10GB storage

**Recommended:**
- 2 CPU cores
- 4GB RAM
- 20GB storage

### Monitoring

**Application Metrics:**
- Workflow execution time
- Agent success rate
- API call latency
- Memory usage

**Logging:**
- Agent execution logs
- Error logs
- Performance logs
- User activity logs

---

## Conclusion

AgentForge AI implements a modular architecture for multi-agent workflows with SQLite Schema v2 persistent memory, centralized retry policies, per-provider/tool circuit breakers, bounded workflow limits, monotonic event sequencing, idempotent operation tracking, untrusted tool input gating, and quantitative evaluation scoring. Single-instance deployment assumptions apply to SQLite storage and in-process circuit breakers.

## Attribution & Ownership

- **Project Owner, Creator, Lead Developer & Maintainer:** Anany Tripathi ([https://github.com/itsananytripathi](https://github.com/itsananytripathi), [anany.tripathivns@gmail.com](mailto:anany.tripathivns@gmail.com))
- **Repository:** [https://github.com/itsananytripathi/AgentForge-AI](https://github.com/itsananytripathi/AgentForge-AI)
