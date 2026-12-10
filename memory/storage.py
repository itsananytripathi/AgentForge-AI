# memory/storage.py

import json
import os
import sqlite3
import threading
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from utils.logger import logger, sanitize_sensitive_data

SCHEMA_VERSION = 1


class StorageError(RuntimeError):
    """Raised when persistent database operations fail safely."""


def _migrate_v1(conn: sqlite3.Connection) -> None:
    """Create initial AgentForge-AI persistent tables (Schema v1)."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL,
            created_at TEXT NOT NULL,
            is_active INTEGER NOT NULL DEFAULT 1
        )
        """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL,
            username TEXT NOT NULL,
            role TEXT NOT NULL,
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        )
        """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            agent_name TEXT,
            metadata_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_conversations_owner ON conversations(owner_id, id)"
    )
    conn.execute("""
        CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            description TEXT NOT NULL,
            task_type TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            metadata_json TEXT NOT NULL,
            results_json TEXT NOT NULL,
            context_json TEXT NOT NULL
        )
        """)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_tasks_owner ON tasks(owner_id, created_at)"
    )
    conn.execute("""
        CREATE TABLE IF NOT EXISTS agent_contexts (
            agent_name TEXT NOT NULL,
            owner_id TEXT NOT NULL,
            initialized_at TEXT NOT NULL,
            last_updated TEXT NOT NULL,
            context_json TEXT NOT NULL,
            execution_count INTEGER NOT NULL,
            success_count INTEGER NOT NULL,
            error_count INTEGER NOT NULL,
            PRIMARY KEY (agent_name, owner_id)
        )
        """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS workflows (
            workflow_id TEXT PRIMARY KEY,
            owner_id TEXT NOT NULL,
            workflow_name TEXT NOT NULL,
            task_description TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT,
            duration REAL,
            status TEXT NOT NULL,
            traces_json TEXT NOT NULL,
            audit_events_json TEXT NOT NULL,
            metadata_json TEXT NOT NULL
        )
        """)
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_workflows_owner ON workflows(owner_id, start_time)"
    )


MIGRATIONS: List[Tuple[int, str, Callable[[sqlite3.Connection], None]]] = [
    (
        1,
        "Initial schema for users, sessions, memory, and workflow tracking",
        _migrate_v1,
    ),
]


class SQLiteRepository:
    """Thread-safe SQLite repository with schema migrations, isolation, and safe error handling."""

    def __init__(self, db_path: str = ":memory:"):
        self.db_path = db_path
        self._lock = threading.RLock()
        if db_path != ":memory:":
            parent = os.path.dirname(os.path.abspath(db_path))
            if parent:
                os.makedirs(parent, exist_ok=True)
        try:
            self._conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10.0)
            self._conn.row_factory = sqlite3.Row
            with self._lock:
                self._conn.execute("PRAGMA foreign_keys = ON")
                if db_path != ":memory:":
                    self._conn.execute("PRAGMA journal_mode = WAL")
                self._run_migrations()
        except sqlite3.Error as exc:
            safe_err = sanitize_sensitive_data(str(exc))
            logger.error(
                f"[SQLiteRepository] Database initialization failed: {safe_err}"
            )
            raise StorageError(f"Database initialization failed: {safe_err}") from exc

    def _run_migrations(self) -> None:
        """Apply pending schema migrations idempotently."""
        with self._conn:
            self._conn.execute("""
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL,
                    description TEXT NOT NULL
                )
                """)
            cur = self._conn.execute("SELECT version FROM schema_migrations")
            applied = {int(row["version"]) for row in cur.fetchall()}

            for version, description, migrate_fn in MIGRATIONS:
                if version not in applied:
                    migrate_fn(self._conn)
                    self._conn.execute(
                        "INSERT INTO schema_migrations (version, applied_at, description) VALUES (?, ?, ?)",
                        (version, datetime.now().isoformat(), description),
                    )

    def get_schema_version(self) -> int:
        """Return highest applied schema migration version."""
        with self._lock:
            try:
                cur = self._conn.execute(
                    "SELECT COALESCE(MAX(version), 0) AS ver FROM schema_migrations"
                )
                row = cur.fetchone()
                return int(row["ver"]) if row else 0
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to query schema version: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def close(self) -> None:
        """Close the SQLite connection."""
        with self._lock:
            self._conn.close()

    # --- Conversation operations ---

    def add_conversation_message(
        self,
        owner_id: str,
        role: str,
        content: str,
        agent_name: Optional[str],
        metadata: Dict[str, Any],
        created_at: str,
        max_messages: int,
    ) -> None:
        """Persist a conversation message and enforce owner retention limit."""
        safe_content = sanitize_sensitive_data(content)
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        """
                        INSERT INTO conversations (owner_id, role, content, agent_name, metadata_json, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            owner_id,
                            role,
                            safe_content,
                            agent_name,
                            json.dumps(metadata, default=str),
                            created_at,
                        ),
                    )
                    self._conn.execute(
                        """
                        DELETE FROM conversations
                        WHERE owner_id = ?
                          AND id NOT IN (
                              SELECT id FROM conversations
                              WHERE owner_id = ?
                              ORDER BY id DESC
                              LIMIT ?
                          )
                        """,
                        (owner_id, owner_id, max(1, max_messages)),
                    )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to store conversation message: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def load_conversations(
        self, owner_id: str, max_messages: int = 100
    ) -> List[Dict[str, Any]]:
        """Load bounded conversation history for a specific owner."""
        with self._lock:
            try:
                cur = self._conn.execute(
                    """
                    SELECT role, content, agent_name, metadata_json, created_at
                    FROM conversations
                    WHERE owner_id = ?
                    ORDER BY id DESC
                    LIMIT ?
                    """,
                    (owner_id, max(1, max_messages)),
                )
                rows = cur.fetchall()
                messages = []
                for row in reversed(rows):
                    messages.append(
                        {
                            "role": row["role"],
                            "content": row["content"],
                            "timestamp": row["created_at"],
                            "agent_name": row["agent_name"],
                            "metadata": json.loads(row["metadata_json"]),
                        }
                    )
                return messages
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to load conversations: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def clear_conversations(self, owner_id: str) -> None:
        """Delete all conversation messages for an owner."""
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        "DELETE FROM conversations WHERE owner_id = ?", (owner_id,)
                    )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to clear conversations: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    # --- Task operations ---

    def save_task(self, owner_id: str, task: Dict[str, Any]) -> None:
        """Insert or update a task record for a specific owner."""
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        """
                        INSERT INTO tasks (
                            id, owner_id, description, task_type, status,
                            created_at, updated_at, metadata_json, results_json, context_json
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(id) DO UPDATE SET
                            status = excluded.status,
                            updated_at = excluded.updated_at,
                            metadata_json = excluded.metadata_json,
                            results_json = excluded.results_json,
                            context_json = excluded.context_json
                        """,
                        (
                            task["id"],
                            owner_id,
                            sanitize_sensitive_data(task["description"]),
                            task["type"],
                            task["status"],
                            task["created_at"],
                            task["updated_at"],
                            json.dumps(task.get("metadata", {}), default=str),
                            json.dumps(task.get("results", {}), default=str),
                            json.dumps(task.get("context", {}), default=str),
                        ),
                    )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to save task: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def load_tasks(self, owner_id: str) -> Dict[str, Dict[str, Any]]:
        """Load all persisted tasks for an owner ordered oldest-to-newest."""
        with self._lock:
            try:
                cur = self._conn.execute(
                    """
                    SELECT id, description, task_type, status, created_at, updated_at,
                           metadata_json, results_json, context_json
                    FROM tasks
                    WHERE owner_id = ?
                    ORDER BY created_at ASC
                    """,
                    (owner_id,),
                )
                tasks: Dict[str, Dict[str, Any]] = {}
                for row in cur.fetchall():
                    tasks[row["id"]] = {
                        "id": row["id"],
                        "description": row["description"],
                        "type": row["task_type"],
                        "status": row["status"],
                        "created_at": row["created_at"],
                        "updated_at": row["updated_at"],
                        "metadata": json.loads(row["metadata_json"]),
                        "results": json.loads(row["results_json"]),
                        "context": json.loads(row["context_json"]),
                    }
                return tasks
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to load tasks: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def delete_task(self, owner_id: str, task_id: str) -> None:
        """Delete a single task owned by owner_id."""
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        "DELETE FROM tasks WHERE id = ? AND owner_id = ?",
                        (task_id, owner_id),
                    )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to delete task: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def clear_completed_tasks(self, owner_id: str) -> None:
        """Delete completed and failed tasks for an owner."""
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        "DELETE FROM tasks WHERE owner_id = ? AND status IN ('completed', 'failed')",
                        (owner_id,),
                    )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to clear completed tasks: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def clear_all_tasks(self, owner_id: str) -> None:
        """Delete all tasks for an owner."""
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        "DELETE FROM tasks WHERE owner_id = ?", (owner_id,)
                    )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to clear tasks: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    # --- Agent context operations ---

    def save_agent_context(
        self, owner_id: str, agent_name: str, data: Dict[str, Any]
    ) -> None:
        """Persist per-agent context and execution metrics for an owner."""
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        """
                        INSERT INTO agent_contexts (
                            agent_name, owner_id, initialized_at, last_updated,
                            context_json, execution_count, success_count, error_count
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(agent_name, owner_id) DO UPDATE SET
                            last_updated = excluded.last_updated,
                            context_json = excluded.context_json,
                            execution_count = excluded.execution_count,
                            success_count = excluded.success_count,
                            error_count = excluded.error_count
                        """,
                        (
                            agent_name,
                            owner_id,
                            data["initialized_at"],
                            data["last_updated"],
                            json.dumps(data.get("context", {}), default=str),
                            int(data.get("execution_count", 0)),
                            int(data.get("success_count", 0)),
                            int(data.get("error_count", 0)),
                        ),
                    )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to save agent context: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def load_agent_contexts(self, owner_id: str) -> Dict[str, Dict[str, Any]]:
        """Load all persisted agent contexts for an owner."""
        with self._lock:
            try:
                cur = self._conn.execute(
                    """
                    SELECT agent_name, initialized_at, last_updated, context_json,
                           execution_count, success_count, error_count
                    FROM agent_contexts
                    WHERE owner_id = ?
                    """,
                    (owner_id,),
                )
                result: Dict[str, Dict[str, Any]] = {}
                for row in cur.fetchall():
                    result[row["agent_name"]] = {
                        "initialized_at": row["initialized_at"],
                        "last_updated": row["last_updated"],
                        "context": json.loads(row["context_json"]),
                        "execution_count": int(row["execution_count"]),
                        "success_count": int(row["success_count"]),
                        "error_count": int(row["error_count"]),
                    }
                return result
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to load agent contexts: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def clear_agent_contexts(self, owner_id: str) -> None:
        """Delete all agent contexts for an owner."""
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        "DELETE FROM agent_contexts WHERE owner_id = ?", (owner_id,)
                    )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to clear agent contexts: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    # --- Workflow operations ---

    def save_workflow(self, owner_id: str, workflow: Dict[str, Any]) -> None:
        """Insert or update a workflow record."""
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        """
                        INSERT INTO workflows (
                            workflow_id, owner_id, workflow_name, task_description,
                            start_time, end_time, duration, status,
                            traces_json, audit_events_json, metadata_json
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(workflow_id) DO UPDATE SET
                            end_time = excluded.end_time,
                            duration = excluded.duration,
                            status = excluded.status,
                            traces_json = excluded.traces_json,
                            audit_events_json = excluded.audit_events_json,
                            metadata_json = excluded.metadata_json
                        """,
                        (
                            workflow["workflow_id"],
                            owner_id,
                            workflow["workflow_name"],
                            sanitize_sensitive_data(workflow["task_description"]),
                            workflow["start_time"],
                            workflow.get("end_time"),
                            workflow.get("duration"),
                            workflow["status"],
                            json.dumps(
                                workflow.get("execution_traces", []), default=str
                            ),
                            json.dumps(workflow.get("audit_events", []), default=str),
                            json.dumps(workflow.get("metadata", {}), default=str),
                        ),
                    )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to save workflow: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def load_workflows(
        self, owner_id: Optional[str] = None, max_history: int = 100
    ) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
        """Load active and historical workflows, optionally scoped to owner_id."""
        with self._lock:
            try:
                if owner_id is not None:
                    cur = self._conn.execute(
                        """
                        SELECT workflow_id, owner_id, workflow_name, task_description,
                               start_time, end_time, duration, status,
                               traces_json, audit_events_json, metadata_json
                        FROM workflows
                        WHERE owner_id = ?
                        ORDER BY start_time ASC
                        """,
                        (owner_id,),
                    )
                else:
                    cur = self._conn.execute("""
                        SELECT workflow_id, owner_id, workflow_name, task_description,
                               start_time, end_time, duration, status,
                               traces_json, audit_events_json, metadata_json
                        FROM workflows
                        ORDER BY start_time ASC
                        """)

                active: Dict[str, Dict[str, Any]] = {}
                history: List[Dict[str, Any]] = []
                for row in cur.fetchall():
                    wf: Dict[str, Any] = {
                        "workflow_id": row["workflow_id"],
                        "owner_id": row["owner_id"],
                        "workflow_name": row["workflow_name"],
                        "task_description": row["task_description"],
                        "start_time": row["start_time"],
                        "end_time": row["end_time"],
                        "duration": row["duration"],
                        "status": row["status"],
                        "execution_traces": json.loads(row["traces_json"]),
                        "audit_events": json.loads(row["audit_events_json"]),
                        "metadata": json.loads(row["metadata_json"]),
                    }
                    if row["status"] == "in_progress":
                        active[row["workflow_id"]] = wf
                    else:
                        history.append(wf)

                if len(history) > max_history:
                    history = history[-max_history:]
                return active, history
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to load workflows: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def clear_workflow_history(self, owner_id: Optional[str] = None) -> None:
        """Delete completed/failed workflow history for an owner (or all if owner_id is None)."""
        with self._lock:
            try:
                with self._conn:
                    if owner_id is not None:
                        self._conn.execute(
                            "DELETE FROM workflows WHERE owner_id = ? AND status != 'in_progress'",
                            (owner_id,),
                        )
                    else:
                        self._conn.execute(
                            "DELETE FROM workflows WHERE status != 'in_progress'"
                        )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to clear workflow history: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def enforce_workflow_retention(self, owner_id: str, max_history: int) -> None:
        """Keep at most max_history historical workflows for an owner."""
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        """
                        DELETE FROM workflows
                        WHERE owner_id = ?
                          AND status != 'in_progress'
                          AND workflow_id NOT IN (
                              SELECT workflow_id FROM workflows
                              WHERE owner_id = ? AND status != 'in_progress'
                              ORDER BY start_time DESC
                              LIMIT ?
                          )
                        """,
                        (owner_id, owner_id, max(1, max_history)),
                    )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to enforce workflow retention: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def delete_user_data(self, owner_id: str) -> Dict[str, int]:
        """Delete all persisted conversations, tasks, agent contexts, and workflows for an owner."""
        counts: Dict[str, int] = {}
        with self._lock:
            try:
                with self._conn:
                    for table in (
                        "conversations",
                        "tasks",
                        "agent_contexts",
                        "workflows",
                    ):
                        cur = self._conn.execute(
                            f"DELETE FROM {table} WHERE owner_id = ?", (owner_id,)
                        )
                        counts[table] = cur.rowcount
                return counts
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to delete user data: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    # --- User & Session operations ---

    def count_users(self) -> int:
        """Return total number of registered users."""
        with self._lock:
            try:
                cur = self._conn.execute("SELECT COUNT(*) AS cnt FROM users")
                row = cur.fetchone()
                return int(row["cnt"]) if row else 0
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to count users: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def create_user(
        self,
        user_id: str,
        username: str,
        password_hash: str,
        role: str,
        created_at: str,
    ) -> None:
        """Create a new user account."""
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        """
                        INSERT INTO users (id, username, password_hash, role, created_at, is_active)
                        VALUES (?, ?, ?, ?, ?, 1)
                        """,
                        (user_id, username, password_hash, role, created_at),
                    )
            except sqlite3.IntegrityError as exc:
                raise StorageError("Username already exists.") from exc
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to create user: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def get_user_by_username(self, username: str) -> Optional[Dict[str, Any]]:
        """Fetch user record by username."""
        with self._lock:
            try:
                cur = self._conn.execute(
                    """
                    SELECT id, username, password_hash, role, created_at, is_active
                    FROM users
                    WHERE username = ?
                    """,
                    (username,),
                )
                row = cur.fetchone()
                return dict(row) if row else None
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to query user: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def list_users(self) -> List[Dict[str, Any]]:
        """List all users without exposing password hashes."""
        with self._lock:
            try:
                cur = self._conn.execute("""
                    SELECT id, username, role, created_at, is_active
                    FROM users
                    ORDER BY created_at ASC
                    """)
                return [dict(row) for row in cur.fetchall()]
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to list users: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def update_user_role_or_status(
        self,
        username: str,
        *,
        role: Optional[str] = None,
        is_active: Optional[bool] = None,
    ) -> bool:
        """Update a user's role or active status."""
        with self._lock:
            try:
                with self._conn:
                    if role is not None and is_active is not None:
                        cur = self._conn.execute(
                            "UPDATE users SET role = ?, is_active = ? WHERE username = ?",
                            (role, 1 if is_active else 0, username),
                        )
                    elif role is not None:
                        cur = self._conn.execute(
                            "UPDATE users SET role = ? WHERE username = ?",
                            (role, username),
                        )
                    elif is_active is not None:
                        cur = self._conn.execute(
                            "UPDATE users SET is_active = ? WHERE username = ?",
                            (1 if is_active else 0, username),
                        )
                    else:
                        return False
                    return cur.rowcount > 0
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to update user: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def save_session(
        self,
        token_hash: str,
        user_id: str,
        username: str,
        role: str,
        created_at: str,
        expires_at: str,
    ) -> None:
        """Persist a hashed session token."""
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        """
                        INSERT INTO sessions (token_hash, user_id, username, role, created_at, expires_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (token_hash, user_id, username, role, created_at, expires_at),
                    )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to save session: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def get_session(self, token_hash: str) -> Optional[Dict[str, Any]]:
        """Retrieve a session record joined with active user status."""
        with self._lock:
            try:
                cur = self._conn.execute(
                    """
                    SELECT s.token_hash, s.user_id, u.username, u.role, s.created_at, s.expires_at, u.is_active
                    FROM sessions s
                    JOIN users u ON u.id = s.user_id
                    WHERE s.token_hash = ?
                    """,
                    (token_hash,),
                )
                row = cur.fetchone()
                return dict(row) if row else None
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to load session: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def delete_session(self, token_hash: str) -> None:
        """Delete a single session token."""
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        "DELETE FROM sessions WHERE token_hash = ?", (token_hash,)
                    )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to delete session: {sanitize_sensitive_data(str(exc))}"
                ) from exc

    def delete_user_sessions(self, user_id: str) -> None:
        """Revoke all sessions belonging to a user."""
        with self._lock:
            try:
                with self._conn:
                    self._conn.execute(
                        "DELETE FROM sessions WHERE user_id = ?", (user_id,)
                    )
            except sqlite3.Error as exc:
                raise StorageError(
                    f"Failed to revoke user sessions: {sanitize_sensitive_data(str(exc))}"
                ) from exc
