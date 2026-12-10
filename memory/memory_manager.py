# memory/memory_manager.py

from typing import Any, Dict, List, Optional

from .agent_context_store import AgentContextStore
from .conversation_memory import ConversationMemory
from .storage import SQLiteRepository
from .task_memory import TaskMemory


class MemoryManager:
    """Central manager for memory components backed by an isolated SQLite repository."""

    def __init__(
        self,
        max_conversation_messages: int = 100,
        max_tasks: int = 200,
        db_path: Optional[str] = None,
        repository: Optional[SQLiteRepository] = None,
        owner_id: str = "default",
    ):
        self.max_conversation_messages = max(1, max_conversation_messages)
        self.max_tasks = max(1, max_tasks)
        self.owner_id = owner_id
        self.repository = repository or SQLiteRepository(db_path=db_path or ":memory:")
        self.conversation_memory = ConversationMemory(
            max_messages=self.max_conversation_messages,
            repository=self.repository,
            owner_id=self.owner_id,
        )
        self.task_memory = TaskMemory(
            max_tasks=self.max_tasks,
            repository=self.repository,
            owner_id=self.owner_id,
        )
        self.agent_context_store = AgentContextStore(
            repository=self.repository,
            owner_id=self.owner_id,
        )

    def initialize_agent(
        self, agent_name: str, initial_context: Optional[Dict[str, Any]] = None
    ) -> None:
        """Initialize an agent in the context store."""
        self.agent_context_store.initialize_agent(agent_name, initial_context)

    def create_task(
        self,
        task_description: str,
        task_type: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Create a new task."""
        return self.task_memory.create_task(task_description, task_type, metadata)

    def update_task_status(self, task_id: str, status: str) -> None:
        """Update status of a tracked task."""
        self.task_memory.update_task_status(task_id, status)

    def add_conversation_message(
        self,
        role: str,
        content: str,
        agent_name: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Add a message to conversation memory."""
        self.conversation_memory.add_message(role, content, agent_name, metadata)

    def get_conversation_history(self) -> str:
        """Get formatted conversation history."""
        return self.conversation_memory.get_conversation_history()

    def get_recent_conversation(self, count: int = 10) -> List[Dict[str, Any]]:
        """Get recent conversation messages."""
        return self.conversation_memory.get_recent_messages(count)

    def update_task_context(self, task_id: str, context: Dict[str, Any]) -> None:
        """Update task context."""
        self.task_memory.update_task_context(task_id, context)

    def add_task_result(self, task_id: str, agent_name: str, result: Any) -> None:
        """Add result to task."""
        self.task_memory.add_task_result(task_id, agent_name, result)

    def update_agent_context(
        self, agent_name: str, context_update: Dict[str, Any]
    ) -> None:
        """Update agent context."""
        self.agent_context_store.update_agent_context(agent_name, context_update)

    def record_agent_execution(self, agent_name: str, success: bool = True) -> None:
        """Record agent execution."""
        self.agent_context_store.record_agent_execution(agent_name, success)

    def get_current_task(self) -> Optional[Dict[str, Any]]:
        """Get current task."""
        return self.task_memory.get_current_task()

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Get task by ID."""
        return self.task_memory.get_task(task_id)

    def get_agent_context(self, agent_name: str) -> Optional[Dict[str, Any]]:
        """Get agent context."""
        return self.agent_context_store.get_agent_context(agent_name)

    def get_agent_stats(self, agent_name: str) -> Optional[Dict[str, Any]]:
        """Get agent statistics."""
        return self.agent_context_store.get_agent_stats(agent_name)

    def enforce_retention(self) -> int:
        """Enforce configured task retention limits and return evicted task count."""
        return self.task_memory.enforce_retention()

    def delete_owner_data(self) -> Dict[str, int]:
        """Delete all stored memory and workflow records for the current owner."""
        counts = self.repository.delete_user_data(self.owner_id)
        self.conversation_memory.messages = []
        self.task_memory.tasks = {}
        self.task_memory.current_task_id = None
        self.agent_context_store.agent_contexts = {}
        return counts

    def get_full_state(self) -> Dict[str, Any]:
        """Get full memory state for the current owner."""
        return {
            "owner_id": self.owner_id,
            "conversation_memory": self.conversation_memory.to_dict(),
            "task_memory": {
                "current_task": self.task_memory.get_current_task(),
                "all_tasks": self.task_memory.get_all_tasks(),
            },
            "agent_contexts": self.agent_context_store.get_all_agent_contexts(),
        }

    def clear_all(self) -> None:
        """Clear all memory for the current owner."""
        self.conversation_memory.clear()
        self.repository.clear_all_tasks(self.owner_id)
        self.repository.clear_agent_contexts(self.owner_id)
        self.task_memory = TaskMemory(
            max_tasks=self.max_tasks,
            repository=self.repository,
            owner_id=self.owner_id,
        )
        self.agent_context_store = AgentContextStore(
            repository=self.repository,
            owner_id=self.owner_id,
        )
