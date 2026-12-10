# memory/agent_context_store.py

from datetime import datetime
from typing import Any, Dict, Optional

from memory.storage import SQLiteRepository


class AgentContextStore:
    """Stores context and execution metrics for individual agents with optional persistence."""

    def __init__(
        self,
        repository: Optional[SQLiteRepository] = None,
        owner_id: str = "default",
    ) -> None:
        self.repository = repository
        self.owner_id = owner_id
        self.agent_contexts: Dict[str, Dict[str, Any]] = (
            self.repository.load_agent_contexts(owner_id) if self.repository else {}
        )

    def _sync(self, agent_name: str) -> None:
        if self.repository is not None and agent_name in self.agent_contexts:
            self.repository.save_agent_context(
                self.owner_id, agent_name, self.agent_contexts[agent_name]
            )

    def initialize_agent(
        self, agent_name: str, initial_context: Optional[Dict[str, Any]] = None
    ) -> None:
        """Initialize context for an agent."""
        if agent_name not in self.agent_contexts:
            now = datetime.now().isoformat()
            self.agent_contexts[agent_name] = {
                "initialized_at": now,
                "last_updated": now,
                "context": initial_context or {},
                "execution_count": 0,
                "success_count": 0,
                "error_count": 0,
            }
            self._sync(agent_name)

    def update_agent_context(
        self, agent_name: str, context_update: Dict[str, Any]
    ) -> None:
        """Update context for an agent."""
        if agent_name in self.agent_contexts:
            self.agent_contexts[agent_name]["context"].update(context_update)
            self.agent_contexts[agent_name]["last_updated"] = datetime.now().isoformat()
            self._sync(agent_name)

    def get_agent_context(self, agent_name: str) -> Optional[Dict[str, Any]]:
        """Get context for a specific agent."""
        if agent_name in self.agent_contexts:
            return self.agent_contexts[agent_name]["context"]
        return None

    def record_agent_execution(self, agent_name: str, success: bool = True) -> None:
        """Record an agent execution."""
        if agent_name not in self.agent_contexts:
            self.initialize_agent(agent_name)
        self.agent_contexts[agent_name]["execution_count"] += 1
        if success:
            self.agent_contexts[agent_name]["success_count"] += 1
        else:
            self.agent_contexts[agent_name]["error_count"] += 1
        self.agent_contexts[agent_name]["last_updated"] = datetime.now().isoformat()
        self._sync(agent_name)

    def get_agent_stats(self, agent_name: str) -> Optional[Dict[str, Any]]:
        """Get execution statistics for an agent."""
        if agent_name in self.agent_contexts:
            agent_data = self.agent_contexts[agent_name]
            return {
                "execution_count": agent_data["execution_count"],
                "success_count": agent_data["success_count"],
                "error_count": agent_data["error_count"],
                "success_rate": agent_data["success_count"]
                / max(agent_data["execution_count"], 1),
                "last_updated": agent_data["last_updated"],
            }
        return None

    def get_all_agent_contexts(self) -> Dict[str, Dict[str, Any]]:
        """Get all agent contexts."""
        return self.agent_contexts

    def clear_agent_context(self, agent_name: str) -> None:
        """Clear context for a specific agent."""
        if agent_name in self.agent_contexts:
            self.agent_contexts[agent_name]["context"] = {}
            self.agent_contexts[agent_name]["last_updated"] = datetime.now().isoformat()
            self._sync(agent_name)

    def clear_all_contexts(self) -> None:
        """Clear all agent contexts."""
        for agent_name in self.agent_contexts:
            self.agent_contexts[agent_name]["context"] = {}
            self.agent_contexts[agent_name]["last_updated"] = datetime.now().isoformat()
            self._sync(agent_name)
