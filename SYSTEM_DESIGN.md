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
   - *Input & boundary checks:* `AgentBase.validate_text_input()` enforces non-empty strings, strips control characters, rejects prompt-injection override patterns, and caps prompt inputs (`max_input_chars = 20000`).
   - *Controlled failure recovery:* `_run_agent_step()` in `app.py` records failed traces and marks both workflow and task statuses as `"failed"` without losing partial execution history.

2. **Security**
   - *Authentication & RBAC:* `AuthManager` (`auth/auth_manager.py`) hashes passwords with `bcrypt`, issues SHA-256 hashed time-bounded session tokens, enforces brute-force lockout, and validates `admin` vs. `user` RBAC across UI views, Admin Console, and `ToolManager`.
   - *User isolation:* All persisted conversations, tasks, agent contexts, and workflows are scoped by `owner_id` inside `SQLiteRepository`.
   - *Secret redaction:* `utils/logger.py` (`sanitize_sensitive_data()` + `loguru` patcher) redacts OpenAI keys, GitHub tokens, Bearer headers, and credential assignments from logs, traces, persisted messages, and UI errors.
   - *Path & URL safety:* `DocumentSearchTool._is_path_allowed()` prevents directory traversal (`../`) outside `search_directory` and blocks `.env`, `.git`, and private key extensions; `GitHubAnalysisTool` enforces strict owner/repo URL matching.

3. **Experience**
   - *Authenticated workspace:* Clean Initial Admin Setup, Sign-In, Registration, Logout, and Admin Console tabs in `app.py`.
   - *Progress & transparency:* `app.py` renders a live `st.progress` bar, step-by-step spinner labels (`Step 1/5`, etc.), API-key configuration status, and readable error alerts.
   - *Observability:* `display_dashboard()` surfaces status, duration, execution order, evaluation scores, five-pillar metrics, and expandable per-agent traces.

4. **Compliance**
   - *Audit trails:* `WorkflowTracker` persists timestamped `audit_events` (`workflow_started`, `human_approval`, `tool_executed`, `agent_executed`, `workflow_ended`) to SQLite and exports sanitized JSON records via `export_audit_trail()`.
   - *Retention & deletion:* `SQLiteRepository` uses schema versioning (`schema_migrations`, Schema v1), bounded retention (`max_history`, `max_tasks`, `max_messages`), and `delete_user_data()` for user-requested data erasure. No external regulatory certification is claimed.

5. **Efficiency**
   - *DRY workflow orchestration:* `_run_agent_step()` eliminates duplicated orchestration logic across all four workflows in `app.py`.
   - *Database & caching:* SQLite WAL mode with indexed `owner_id` queries plus `ToolManager(enable_cache=True)` caching deterministic successful tool responses (`cache_hits` telemetry).
   - *Fail-fast checks:* `AgentBase.call_openai()` validates `OPENAI_API_KEY` presence before entering retry loops; `AgentContextStore` persists execution counts and success rates.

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

AgentForge AI implements a robust, modular architecture for multi-agent workflows with memory, standalone tool modules, quantitative evaluation scoring, and execution tracking capabilities. The system is designed for extensibility, observability, and maintainability.

## Attribution & Ownership

- **Project Owner, Creator, Lead Developer & Maintainer:** Anany Tripathi ([https://github.com/itsananytripathi](https://github.com/itsananytripathi), [anany.tripathivns@gmail.com](mailto:anany.tripathivns@gmail.com))
- **Repository:** [https://github.com/itsananytripathi/AgentForge-AI](https://github.com/itsananytripathi/AgentForge-AI)
- **Inherited Component Provenance:** Select foundational elements (`agents/agent_base.py`, `utils/logger.py`, and initial template structure) originated from the MIT-licensed `Multi-Agent-AI-App` project. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for full notices.
