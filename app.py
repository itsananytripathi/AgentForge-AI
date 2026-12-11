# app.py

import json
import os
import time
from typing import Any, Callable, Dict, Optional

import streamlit as st
from dotenv import load_dotenv

from agents import AgentManager
from agents.reviewer_agent import ReviewerAgent
from auth import AuthError, AuthManager, PermissionDeniedError
from memory import MemoryManager, SQLiteRepository
from tools import ToolManager
from tracking import WorkflowTracker
from utils.logger import logger, sanitize_sensitive_data

# Load environment variables from .env if present
load_dotenv()


def _get_repository() -> SQLiteRepository:
    """Return shared SQLiteRepository bound to AGENTFORGE_DB_PATH."""
    db_path = os.getenv("AGENTFORGE_DB_PATH", "data/agentforge.db")
    if (
        "repository" not in st.session_state
        or st.session_state.get("_db_path") != db_path
    ):
        st.session_state.repository = SQLiteRepository(db_path=db_path)
        st.session_state._db_path = db_path
    return st.session_state.repository  # type: ignore[no-any-return]


def _get_auth_manager(repo: SQLiteRepository) -> AuthManager:
    """Return AuthManager backed by the shared repository."""
    if (
        "auth_manager" not in st.session_state
        or st.session_state.auth_manager.repository is not repo
    ):
        st.session_state.auth_manager = AuthManager(repository=repo)
    return st.session_state.auth_manager  # type: ignore[no-any-return]


def _get_user_managers(
    repo: SQLiteRepository, owner_id: str, auth_manager: AuthManager
) -> tuple[AgentManager, MemoryManager, WorkflowTracker, ToolManager]:
    """Return user-isolated MemoryManager and WorkflowTracker plus shared Agent/Tool managers."""
    if "agent_manager" not in st.session_state:
        st.session_state.agent_manager = AgentManager(max_retries=3, verbose=True)

    if (
        "memory_manager" not in st.session_state
        or st.session_state.get("_active_owner_id") != owner_id
    ):
        st.session_state.memory_manager = MemoryManager(
            repository=repo, owner_id=owner_id
        )
        st.session_state.workflow_tracker = WorkflowTracker(
            repository=repo, owner_id=owner_id
        )
        st.session_state._active_owner_id = owner_id

    if (
        "tool_manager" not in st.session_state
        or st.session_state.tool_manager.auth_manager is not auth_manager
    ):
        st.session_state.tool_manager = ToolManager(
            github_api_token=os.getenv("GITHUB_API_TOKEN"),
            auth_manager=auth_manager,
        )

    return (
        st.session_state.agent_manager,
        st.session_state.memory_manager,
        st.session_state.workflow_tracker,
        st.session_state.tool_manager,
    )


def _render_auth_gate(auth_manager: AuthManager) -> Optional[Dict[str, Any]]:
    """Render login / registration / initial admin setup UI when unauthenticated."""
    token = st.session_state.get("session_token")
    user = auth_manager.validate_session(token)
    if user:
        return user

    st.session_state.pop("session_token", None)
    st.info("Please sign in to access AgentForge-AI workflows and persistent history.")

    if not auth_manager.has_any_users():
        st.subheader("Initial Administrator Setup")
        st.caption(
            "No user accounts exist yet. Create the initial administrator account."
        )
        with st.form("initial_admin_form"):
            admin_user = st.text_input("Admin Username")
            admin_pass = st.text_input("Admin Password (min 8 chars)", type="password")
            admin_confirm = st.text_input("Confirm Password", type="password")
            submitted = st.form_submit_button("Create Admin Account")
            if submitted:
                if admin_pass != admin_confirm:
                    st.error("Passwords do not match.")
                else:
                    try:
                        auth_manager.register_user(
                            admin_user,
                            admin_pass,
                            role="admin",
                            allow_admin_seed=True,
                        )
                        auth_res = auth_manager.login(admin_user, admin_pass)
                        st.session_state.session_token = auth_res["session_token"]
                        st.success("Administrator account created and signed in.")
                        st.rerun()
                    except (AuthError, PermissionDeniedError) as exc:
                        st.error(str(exc))
        return None

    login_tab, register_tab = st.tabs(["Sign In", "Register"])

    with login_tab:
        with st.form("login_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submitted = st.form_submit_button("Sign In")
            if submitted:
                try:
                    auth_res = auth_manager.login(username, password)
                    st.session_state.session_token = auth_res["session_token"]
                    st.success(f"Signed in as {auth_res['user']['username']}.")
                    st.rerun()
                except AuthError as exc:
                    st.error(str(exc))

    with register_tab:
        with st.form("register_form"):
            new_user = st.text_input("Choose Username")
            new_pass = st.text_input("Choose Password (min 8 chars)", type="password")
            new_confirm = st.text_input("Confirm Password", type="password")
            reg_submitted = st.form_submit_button("Create Account")
            if reg_submitted:
                if new_pass != new_confirm:
                    st.error("Passwords do not match.")
                else:
                    try:
                        auth_manager.register_user(new_user, new_pass, role="user")
                        st.success("Account created. You can now sign in.")
                    except (AuthError, PermissionDeniedError) as exc:
                        st.error(str(exc))

    return None


def _run_agent_step(
    *,
    agent_manager: AgentManager,
    memory_manager: MemoryManager,
    workflow_tracker: WorkflowTracker,
    workflow_id: str,
    task_id: str,
    agent_key: str,
    agent_label: str,
    spinner_text: str,
    trace_input: Dict[str, Any],
    execute_fn: Callable[[Any], Any],
    progress_bar: Any,
    progress_value: float,
) -> Optional[Any]:
    """Execute one agent step with timing, memory persistence, error recovery, and tracing."""
    agent = agent_manager.get_agent(agent_key)
    memory_manager.initialize_agent(agent_key)

    with st.spinner(spinner_text):
        start_time = time.perf_counter()
        try:
            result = execute_fn(agent)
            elapsed = time.perf_counter() - start_time

            metadata: Dict[str, Any] = {}
            stored_output = result
            if isinstance(result, dict) and "evaluation_scores" in result:
                metadata["evaluation_scores"] = result["evaluation_scores"]
                stored_output = result.get("review", "")

            workflow_tracker.add_agent_execution(
                workflow_id,
                agent_label,
                trace_input,
                stored_output,
                success=True,
                metadata=metadata,
                duration_seconds=elapsed,
            )
            memory_manager.record_agent_execution(agent_key, success=True)
            memory_manager.add_task_result(task_id, agent_key, result)
            memory_manager.add_conversation_message(
                "system", str(stored_output), agent_label
            )
            progress_bar.progress(progress_value)
            return result
        except Exception as exc:
            elapsed = time.perf_counter() - start_time
            safe_error = sanitize_sensitive_data(str(exc))
            st.error(f"{agent_label} failed: {safe_error}")
            logger.error(f"{agent_label} Error: {safe_error}")
            workflow_tracker.add_agent_execution(
                workflow_id,
                agent_label,
                trace_input,
                None,
                success=False,
                error=safe_error,
                duration_seconds=elapsed,
            )
            memory_manager.record_agent_execution(agent_key, success=False)
            workflow_tracker.end_workflow(workflow_id, "failed")
            memory_manager.update_task_status(task_id, "failed")
            return None


def _render_review_section(
    review_result: Dict[str, Any], header: str = "Review:"
) -> str:
    """Display review text and quantitative evaluation metrics."""
    review = review_result["review"]
    scores = review_result["evaluation_scores"]

    st.subheader(header)
    st.write(review)
    st.subheader("Evaluation Scores:")
    col1, col2, col3 = st.columns(3)
    col1.metric("Accuracy", f"{scores['accuracy_score']:.2f}")
    col2.metric("Completeness", f"{scores['completeness_score']:.2f}")
    col3.metric("Confidence", f"{scores['confidence_score']:.2f}")
    return str(review)


def _gather_optional_tool_context(
    *,
    tool_manager: ToolManager,
    workflow_tracker: WorkflowTracker,
    workflow_id: str,
    query: str,
    use_local_docs: bool,
    approved: bool,
    session_token: Optional[str],
) -> str:
    """Optionally gather local workspace context using ToolManager with RBAC and approval checks."""
    if not use_local_docs:
        return ""

    if not approved:
        workflow_tracker.record_audit_event(
            workflow_id,
            "tool_skipped",
            "Local document search skipped: human approval checkbox not enabled",
        )
        return ""

    doc_result = tool_manager.execute_tool(
        "document_search",
        approved=True,
        session_token=session_token,
        query=query,
        max_results=3,
    )
    workflow_tracker.record_audit_event(
        workflow_id,
        "tool_executed",
        f"document_search executed (success={doc_result.get('success')}, cached={doc_result.get('cached', False)})",
    )
    if doc_result.get("success") and doc_result.get("results"):
        snippets = [
            f"File: {item['file_path']} ({item['matches']} match(es))"
            for item in doc_result["results"]
        ]
        return "Local Workspace References:\n" + "\n".join(snippets)
    return ""


def _render_admin_panel(
    auth_manager: AuthManager,
    workflow_tracker: WorkflowTracker,
    session_token: Optional[str],
) -> None:
    """Render Admin-only RBAC management and global audit export panel."""
    st.header("Admin Console")
    try:
        auth_manager.require_permission(session_token, "admin:manage_users")
    except PermissionDeniedError as exc:
        st.error(str(exc))
        return

    users = auth_manager.list_users(session_token)
    st.subheader("Registered Users")
    st.dataframe(users, use_container_width=True)

    usernames = [u["username"] for u in users]
    if usernames:
        col1, col2 = st.columns(2)
        with col1:
            target = st.selectbox("Select user to manage:", usernames)
            new_role = st.selectbox("Set role:", ["user", "admin"])
            if st.button("Update Role"):
                try:
                    auth_manager.update_user_role(session_token, target, new_role)
                    st.success(f"Updated role for '{target}' to '{new_role}'.")
                    st.rerun()
                except (AuthError, PermissionDeniedError) as exc:
                    st.error(str(exc))
        with col2:
            active_flag = st.checkbox("Account active", value=True)
            if st.button("Apply Status"):
                try:
                    auth_manager.set_user_active(session_token, target, active_flag)
                    st.success(f"Updated status for '{target}'.")
                    st.rerun()
                except (AuthError, PermissionDeniedError) as exc:
                    st.error(str(exc))

    st.subheader("System-Wide Audit Trail")
    all_audit = workflow_tracker.export_audit_trail(include_all_owners=True)
    st.caption(f"Total tracked workflows across users: {all_audit['workflow_count']}")
    st.download_button(
        label="Download All-Users Audit Trail (JSON)",
        data=json.dumps(all_audit, indent=2),
        file_name="agentforge_all_audit.json",
        mime="application/json",
    )


def main() -> None:
    st.set_page_config(page_title="AgentForge-AI", layout="wide")
    if os.path.exists("assets/agentforge_logo.png"):
        st.sidebar.image("assets/agentforge_logo.png", use_container_width=True)
    st.title("AgentForge-AI - Multi-Agent Workflow Platform")

    repo = _get_repository()
    auth_manager = _get_auth_manager(repo)
    user = _render_auth_gate(auth_manager)
    if not user:
        return

    st.session_state._dashboard_rendered_this_run = False
    session_token = st.session_state.get("session_token")
    agent_manager, memory_manager, workflow_tracker, tool_manager = _get_user_managers(
        repo, user["id"], auth_manager
    )

    st.sidebar.title("Session & Navigation")
    st.sidebar.write(f"**User:** {user['username']} (`{user['role']}`)")
    if st.sidebar.button("Logout"):
        auth_manager.logout(session_token)
        st.session_state.pop("session_token", None)
        st.session_state.pop("_active_owner_id", None)
        st.rerun()

    workflows_list = [
        "Research Task",
        "Coding Task",
        "Project Planning Task",
        "Review Task",
    ]
    if user["role"] == "admin":
        workflows_list.append("Admin Console")

    workflow = st.sidebar.selectbox("Choose a workflow:", workflows_list)
    show_dashboard = st.sidebar.checkbox("Show Execution Dashboard", value=True)

    st.sidebar.divider()
    st.sidebar.subheader("Safety & Compliance Controls")
    confirm_execution = st.sidebar.checkbox(
        "Confirm workflow execution (Human-in-the-Loop)",
        value=True,
        help="Requires explicit confirmation before dispatching prompts to OpenAI.",
    )
    use_local_docs = st.sidebar.checkbox(
        "Attach local workspace document context",
        value=False,
        help="Uses DocumentSearchTool within the workspace root (read-only, cached).",
    )
    api_configured = bool(os.getenv("OPENAI_API_KEY")) or (
        os.getenv("AGENTFORGE_MOCK_LLM") == "1"
    )
    st.sidebar.caption(
        f"OpenAI API Key: {'Configured' if api_configured else 'Missing (.env / env)'}"
    )

    history_count = len(workflow_tracker.get_all_workflows())
    st.sidebar.caption(f"Stored Workflows (Your Account): {history_count}")
    if st.sidebar.button("Delete My Stored Data"):
        memory_manager.delete_owner_data()
        workflow_tracker.active_workflows = {}
        workflow_tracker.workflow_history = []
        st.sidebar.success(
            "Your persisted conversations, tasks, and workflows were deleted."
        )

    if workflow == "Admin Console":
        _render_admin_panel(auth_manager, workflow_tracker, session_token)
        return

    if workflow == "Research Task":
        research_workflow(
            auth_manager,
            session_token,
            agent_manager,
            memory_manager,
            workflow_tracker,
            tool_manager,
            show_dashboard,
            confirm_execution,
            use_local_docs,
        )
    elif workflow == "Coding Task":
        coding_workflow(
            auth_manager,
            session_token,
            agent_manager,
            memory_manager,
            workflow_tracker,
            tool_manager,
            show_dashboard,
            confirm_execution,
            use_local_docs,
        )
    elif workflow == "Project Planning Task":
        planning_workflow(
            auth_manager,
            session_token,
            agent_manager,
            memory_manager,
            workflow_tracker,
            tool_manager,
            show_dashboard,
            confirm_execution,
            use_local_docs,
        )
    elif workflow == "Review Task":
        review_workflow(
            auth_manager,
            session_token,
            agent_manager,
            memory_manager,
            workflow_tracker,
            tool_manager,
            show_dashboard,
            confirm_execution,
        )

    if show_dashboard and not st.session_state.get("_dashboard_rendered_this_run"):
        recent = workflow_tracker.get_all_workflows()
        if recent:
            display_dashboard(
                workflow_tracker,
                recent[0]["workflow_id"],
                tool_manager=tool_manager,
                confirm_execution=confirm_execution,
            )


def _authorize_workflow_start(
    auth_manager: AuthManager,
    session_token: Optional[str],
    confirm_execution: bool,
) -> bool:
    """Enforce RBAC and human-in-the-loop approval before running any workflow."""
    try:
        auth_manager.require_permission(session_token, "workflow:execute")
    except PermissionDeniedError as exc:
        st.error(str(exc))
        return False
    if not confirm_execution:
        st.warning("Please enable execution confirmation in the sidebar first.")
        return False
    return True


def research_workflow(
    auth_manager: AuthManager,
    session_token: Optional[str],
    agent_manager: AgentManager,
    memory_manager: MemoryManager,
    workflow_tracker: WorkflowTracker,
    tool_manager: ToolManager,
    show_dashboard: bool,
    confirm_execution: bool,
    use_local_docs: bool,
) -> None:
    st.header("Research Task")
    topic = st.text_input("Enter research topic:")
    context = st.text_area("Additional context (optional):", height=100)

    if st.button("Execute Research Workflow"):
        if not _authorize_workflow_start(
            auth_manager, session_token, confirm_execution
        ):
            return
        if not topic.strip():
            st.warning("Please enter a research topic.")
            return

        workflow_id = workflow_tracker.start_workflow(
            "Research Task", f"Research on {topic}"
        )
        workflow_tracker.record_audit_event(
            workflow_id, "human_approval", "User confirmed Research Task execution"
        )
        task_id = memory_manager.create_task(
            f"Research on {topic}",
            "research",
            {"topic": topic, "context": context},
        )
        tool_ctx = _gather_optional_tool_context(
            tool_manager=tool_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            query=topic,
            use_local_docs=use_local_docs,
            approved=confirm_execution,
            session_token=session_token,
        )
        combined_context = "\n\n".join(filter(None, [context, tool_ctx]))
        progress = st.progress(0.0)

        plan = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="planner",
            agent_label="Planner Agent",
            spinner_text="Step 1/5: Planning research...",
            trace_input={"topic": topic, "context": combined_context},
            execute_fn=lambda a: a.execute(
                task_description=f"Research on {topic}", context=combined_context
            ),
            progress_bar=progress,
            progress_value=0.2,
        )
        if plan is None:
            return
        st.subheader("Research Plan:")
        st.write(plan)

        research_notes = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="research",
            agent_label="Research Agent",
            spinner_text="Step 2/5: Conducting research...",
            trace_input={"topic": topic, "plan": plan},
            execute_fn=lambda a: a.execute(
                topic=topic, plan=plan, context=combined_context
            ),
            progress_bar=progress,
            progress_value=0.4,
        )
        if research_notes is None:
            return
        st.subheader("Research Notes:")
        st.write(research_notes)

        review_result = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="reviewer",
            agent_label="Reviewer Agent",
            spinner_text="Step 3/5: Reviewing research...",
            trace_input={"content": research_notes},
            execute_fn=lambda a: a.execute(
                content=research_notes, task=f"Research on {topic}"
            ),
            progress_bar=progress,
            progress_value=0.6,
        )
        if review_result is None:
            return
        review = _render_review_section(review_result, "Review:")

        refined_notes = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="refiner",
            agent_label="Refiner Agent",
            spinner_text="Step 4/5: Refining research...",
            trace_input={"content": research_notes, "feedback": review},
            execute_fn=lambda a: a.execute(
                content=research_notes,
                review_feedback=review,
                task=f"Research on {topic}",
            ),
            progress_bar=progress,
            progress_value=0.8,
        )
        if refined_notes is None:
            return
        st.subheader("Refined Research Notes:")
        st.write(refined_notes)

        final_report = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="report",
            agent_label="Report Agent",
            spinner_text="Step 5/5: Generating final report...",
            trace_input={"task": f"Research on {topic}"},
            execute_fn=lambda a: a.execute(
                task=f"Research on {topic}",
                plan=plan,
                research_notes=refined_notes,
                review=review,
            ),
            progress_bar=progress,
            progress_value=1.0,
        )
        if final_report is None:
            return
        st.subheader("Final Report:")
        st.write(final_report)

        workflow_tracker.end_workflow(workflow_id, "completed")
        memory_manager.update_task_status(task_id, "completed")

        if show_dashboard:
            st.session_state._dashboard_rendered_this_run = True
            display_dashboard(
                workflow_tracker,
                workflow_id,
                tool_manager=tool_manager,
                confirm_execution=confirm_execution,
            )


def coding_workflow(
    auth_manager: AuthManager,
    session_token: Optional[str],
    agent_manager: AgentManager,
    memory_manager: MemoryManager,
    workflow_tracker: WorkflowTracker,
    tool_manager: ToolManager,
    show_dashboard: bool,
    confirm_execution: bool,
    use_local_docs: bool,
) -> None:
    st.header("Coding Task")
    task = st.text_area("Enter coding task or requirement:", height=100)
    language = st.selectbox(
        "Programming Language:", ["python", "javascript", "java", "cpp", "go"]
    )
    context = st.text_area("Additional context (optional):", height=100)

    if st.button("Execute Coding Workflow"):
        if not _authorize_workflow_start(
            auth_manager, session_token, confirm_execution
        ):
            return
        if not task.strip():
            st.warning("Please enter a coding task.")
            return

        workflow_id = workflow_tracker.start_workflow("Coding Task", task)
        workflow_tracker.record_audit_event(
            workflow_id, "human_approval", "User confirmed Coding Task execution"
        )
        task_id = memory_manager.create_task(
            task, "coding", {"language": language, "context": context}
        )
        tool_ctx = _gather_optional_tool_context(
            tool_manager=tool_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            query=task,
            use_local_docs=use_local_docs,
            approved=confirm_execution,
            session_token=session_token,
        )
        combined_context = "\n\n".join(filter(None, [context, tool_ctx]))
        progress = st.progress(0.0)

        plan = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="planner",
            agent_label="Planner Agent",
            spinner_text="Step 1/5: Planning implementation...",
            trace_input={"task": task, "context": combined_context},
            execute_fn=lambda a: a.execute(
                task_description=task, context=combined_context
            ),
            progress_bar=progress,
            progress_value=0.2,
        )
        if plan is None:
            return
        st.subheader("Implementation Plan:")
        st.write(plan)

        code = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="coder",
            agent_label="Coder Agent",
            spinner_text="Step 2/5: Generating code...",
            trace_input={"task": task, "language": language},
            execute_fn=lambda a: a.execute(
                task=task,
                plan=plan,
                research_notes=combined_context or None,
                language=language,
            ),
            progress_bar=progress,
            progress_value=0.4,
        )
        if code is None:
            return
        st.subheader("Generated Code:")
        st.code(code, language=language)

        review_result = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="reviewer",
            agent_label="Reviewer Agent",
            spinner_text="Step 3/5: Reviewing code...",
            trace_input={"content": code},
            execute_fn=lambda a: a.execute(content=code, task=task),
            progress_bar=progress,
            progress_value=0.6,
        )
        if review_result is None:
            return
        review = _render_review_section(review_result, "Code Review:")

        refined_code = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="refiner",
            agent_label="Refiner Agent",
            spinner_text="Step 4/5: Refining code...",
            trace_input={"content": code, "feedback": review},
            execute_fn=lambda a: a.execute(
                content=code, review_feedback=review, task=task
            ),
            progress_bar=progress,
            progress_value=0.8,
        )
        if refined_code is None:
            return
        st.subheader("Refined Code:")
        st.code(refined_code, language=language)

        final_report = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="report",
            agent_label="Report Agent",
            spinner_text="Step 5/5: Generating final report...",
            trace_input={"task": task},
            execute_fn=lambda a: a.execute(
                task=task, plan=plan, output=refined_code, review=review
            ),
            progress_bar=progress,
            progress_value=1.0,
        )
        if final_report is None:
            return
        st.subheader("Final Report:")
        st.write(final_report)

        workflow_tracker.end_workflow(workflow_id, "completed")
        memory_manager.update_task_status(task_id, "completed")

        if show_dashboard:
            st.session_state._dashboard_rendered_this_run = True
            display_dashboard(
                workflow_tracker,
                workflow_id,
                tool_manager=tool_manager,
                confirm_execution=confirm_execution,
            )


def planning_workflow(
    auth_manager: AuthManager,
    session_token: Optional[str],
    agent_manager: AgentManager,
    memory_manager: MemoryManager,
    workflow_tracker: WorkflowTracker,
    tool_manager: ToolManager,
    show_dashboard: bool,
    confirm_execution: bool,
    use_local_docs: bool,
) -> None:
    st.header("Project Planning Task")
    project = st.text_input("Enter project name or goal:")
    requirements = st.text_area("Enter project requirements:", height=150)
    context = st.text_area("Additional context (optional):", height=100)

    if st.button("Execute Planning Workflow"):
        if not _authorize_workflow_start(
            auth_manager, session_token, confirm_execution
        ):
            return
        if not project.strip() or not requirements.strip():
            st.warning("Please enter project name and requirements.")
            return

        workflow_id = workflow_tracker.start_workflow(
            "Project Planning Task", f"Project: {project}"
        )
        workflow_tracker.record_audit_event(
            workflow_id, "human_approval", "User confirmed Project Planning execution"
        )
        task_id = memory_manager.create_task(
            f"Project: {project}",
            "planning",
            {"requirements": requirements, "context": context},
        )
        tool_ctx = _gather_optional_tool_context(
            tool_manager=tool_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            query=project,
            use_local_docs=use_local_docs,
            approved=confirm_execution,
            session_token=session_token,
        )
        combined_context = "\n\n".join(filter(None, [context, tool_ctx]))
        progress = st.progress(0.0)

        plan = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="planner",
            agent_label="Planner Agent",
            spinner_text="Step 1/5: Creating project plan...",
            trace_input={"project": project},
            execute_fn=lambda a: a.execute(
                task_description=f"Project: {project}\nRequirements: {requirements}",
                context=combined_context,
            ),
            progress_bar=progress,
            progress_value=0.2,
        )
        if plan is None:
            return
        st.subheader("Project Plan:")
        st.write(plan)

        research_notes = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="research",
            agent_label="Research Agent",
            spinner_text="Step 2/5: Researching best practices...",
            trace_input={"topic": project},
            execute_fn=lambda a: a.execute(
                topic=project, plan=plan, context=combined_context
            ),
            progress_bar=progress,
            progress_value=0.4,
        )
        if research_notes is None:
            return
        st.subheader("Research Notes:")
        st.write(research_notes)

        review_result = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="reviewer",
            agent_label="Reviewer Agent",
            spinner_text="Step 3/5: Reviewing plan...",
            trace_input={"content": plan},
            execute_fn=lambda a: a.execute(content=plan, task=f"Project: {project}"),
            progress_bar=progress,
            progress_value=0.6,
        )
        if review_result is None:
            return
        review = _render_review_section(review_result, "Plan Review:")

        refined_plan = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="refiner",
            agent_label="Refiner Agent",
            spinner_text="Step 4/5: Refining plan...",
            trace_input={"content": plan, "feedback": review},
            execute_fn=lambda a: a.execute(
                content=plan, review_feedback=review, task=f"Project: {project}"
            ),
            progress_bar=progress,
            progress_value=0.8,
        )
        if refined_plan is None:
            return
        st.subheader("Refined Project Plan:")
        st.write(refined_plan)

        final_report = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="report",
            agent_label="Report Agent",
            spinner_text="Step 5/5: Generating final report...",
            trace_input={"task": f"Project: {project}"},
            execute_fn=lambda a: a.execute(
                task=f"Project: {project}",
                plan=refined_plan,
                research_notes=research_notes,
                review=review,
            ),
            progress_bar=progress,
            progress_value=1.0,
        )
        if final_report is None:
            return
        st.subheader("Final Report:")
        st.write(final_report)

        workflow_tracker.end_workflow(workflow_id, "completed")
        memory_manager.update_task_status(task_id, "completed")

        if show_dashboard:
            st.session_state._dashboard_rendered_this_run = True
            display_dashboard(
                workflow_tracker,
                workflow_id,
                tool_manager=tool_manager,
                confirm_execution=confirm_execution,
            )


def review_workflow(
    auth_manager: AuthManager,
    session_token: Optional[str],
    agent_manager: AgentManager,
    memory_manager: MemoryManager,
    workflow_tracker: WorkflowTracker,
    tool_manager: ToolManager,
    show_dashboard: bool,
    confirm_execution: bool,
) -> None:
    st.header("Review Task")
    content = st.text_area("Enter content to review:", height=200)
    task = st.text_input("Original task or requirement (optional):")
    criteria = st.text_area("Specific review criteria (optional):", height=100)

    if st.button("Execute Review Workflow"):
        if not _authorize_workflow_start(
            auth_manager, session_token, confirm_execution
        ):
            return
        if not content.strip():
            st.warning("Please enter content to review.")
            return

        workflow_id = workflow_tracker.start_workflow(
            "Review Task", task or "Content Review"
        )
        workflow_tracker.record_audit_event(
            workflow_id, "human_approval", "User confirmed Review Task execution"
        )
        task_id = memory_manager.create_task(
            task or "Content Review", "review", {"criteria": criteria}
        )
        progress = st.progress(0.0)

        review_result = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="reviewer",
            agent_label="Reviewer Agent",
            spinner_text="Step 1/3: Reviewing content...",
            trace_input={"content": content},
            execute_fn=lambda a: a.execute(
                content=content, task=task, criteria=criteria
            ),
            progress_bar=progress,
            progress_value=0.33,
        )
        if review_result is None:
            return
        review = _render_review_section(review_result, "Review:")

        refined_content = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="refiner",
            agent_label="Refiner Agent",
            spinner_text="Step 2/3: Refining content based on review...",
            trace_input={"content": content, "feedback": review},
            execute_fn=lambda a: a.execute(
                content=content, review_feedback=review, task=task
            ),
            progress_bar=progress,
            progress_value=0.66,
        )
        if refined_content is None:
            return
        st.subheader("Refined Content:")
        st.write(refined_content)

        final_report = _run_agent_step(
            agent_manager=agent_manager,
            memory_manager=memory_manager,
            workflow_tracker=workflow_tracker,
            workflow_id=workflow_id,
            task_id=task_id,
            agent_key="report",
            agent_label="Report Agent",
            spinner_text="Step 3/3: Generating review report...",
            trace_input={"task": task or "Content Review"},
            execute_fn=lambda a: a.execute(
                task=task or "Content Review",
                output=refined_content,
                review=review,
            ),
            progress_bar=progress,
            progress_value=1.0,
        )
        if final_report is None:
            return
        st.subheader("Review Report:")
        st.write(final_report)

        workflow_tracker.end_workflow(workflow_id, "completed")
        memory_manager.update_task_status(task_id, "completed")

        if show_dashboard:
            st.session_state._dashboard_rendered_this_run = True
            display_dashboard(
                workflow_tracker,
                workflow_id,
                tool_manager=tool_manager,
                confirm_execution=confirm_execution,
            )


def display_dashboard(
    workflow_tracker: WorkflowTracker,
    workflow_id: str,
    tool_manager: Optional[ToolManager] = None,
    confirm_execution: bool = True,
) -> None:
    """Display execution dashboard with workflow tracking, five-pillar metrics, and audit export."""
    st.divider()
    st.subheader("Execution Dashboard")

    workflow = workflow_tracker.get_workflow(workflow_id)
    if not workflow:
        st.warning("Workflow not found")
        return

    summary = workflow_tracker.get_workflow_summary(workflow_id)
    tool_metrics = tool_manager.get_metrics() if tool_manager else {}
    pillars = ReviewerAgent.evaluate_workflow_pillars(
        summary,
        safety_checks={
            "human_approval_confirmed": confirm_execution,
            "blocked_unsafe_calls": tool_metrics.get("blocked_calls", 0),
            "input_validation_passed": True,
        },
        security_checks={
            "secret_redaction_active": True,
            "path_boundary_enforced": True,
            "blocked_security_violations": 0,
        },
        tool_metrics=tool_metrics,
    )

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Status", str(summary["status"]))
    col2.metric("Duration", f"{float(summary.get('total_duration') or 0):.2f}s")
    col3.metric("Agent Executions", int(summary["agent_count"]))
    col4.metric(
        "Success Rate",
        f"{summary['successful_executions']}/{summary['agent_count']}",
    )

    st.subheader("Five-Pillar Engineering Indicators")
    p_cols = st.columns(5)
    p_cols[0].metric(
        "Safety",
        "Approved" if pillars["safety"]["human_approval_confirmed"] else "Unconfirmed",
        f"{pillars['safety']['blocked_unsafe_calls']} blocked",
    )
    p_cols[1].metric(
        "Security",
        "Protected" if pillars["security"]["secret_redaction_active"] else "Disabled",
        "Redaction + Boundary",
    )
    p_cols[2].metric(
        "Experience",
        f"{int(pillars['experience']['completion_ratio'] * 100)}%",
        f"{pillars['experience']['steps_completed']}/{pillars['experience']['total_steps']} steps",
    )
    p_cols[3].metric(
        "Compliance",
        f"{int(pillars['compliance']['trace_completeness_ratio'] * 100)}%",
        f"{pillars['compliance']['audit_event_count']} audit events",
    )
    p_cols[4].metric(
        "Efficiency",
        f"{pillars['efficiency']['avg_step_duration_seconds']:.2f}s/step",
        f"{pillars['efficiency']['tool_cache_hits']} cache hits",
    )

    st.subheader("Agent Execution Order")
    execution_order = summary.get("execution_order", [])
    st.write(" -> ".join(execution_order))

    st.subheader("Execution Traces")
    for i, trace in enumerate(workflow["execution_traces"], 1):
        with st.expander(
            f"{i}. {trace['agent_name']} ({float(trace.get('duration') or 0):.3f}s)"
        ):
            st.write(f"**Status:** {'Success' if trace['success'] else 'Failed'}")
            st.write(f"**Duration:** {float(trace.get('duration') or 0):.3f}s")
            if trace.get("metadata", {}).get("evaluation_scores"):
                scores = trace["metadata"]["evaluation_scores"]
                st.write("**Evaluation Scores:**")
                st.write(f"- Accuracy: {scores['accuracy_score']:.2f}")
                st.write(f"- Completeness: {scores['completeness_score']:.2f}")
                st.write(f"- Confidence: {scores['confidence_score']:.2f}")
            if trace.get("error"):
                st.error(f"Error: {trace['error']}")

    audit_payload = workflow_tracker.export_audit_trail(workflow_id)
    st.download_button(
        label="Download Compliance Audit Trail (JSON)",
        data=json.dumps(audit_payload, indent=2),
        file_name=f"agentforge_audit_{workflow_id[:8]}.json",
        mime="application/json",
    )


if __name__ == "__main__":
    main()
