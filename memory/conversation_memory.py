# memory/conversation_memory.py

from datetime import datetime
from typing import Any, Dict, List, Optional

from memory.storage import SQLiteRepository
from utils.logger import sanitize_sensitive_data


class ConversationMemory:
    """Stores bounded conversation history with optional SQLite persistence."""

    def __init__(
        self,
        max_messages: int = 100,
        repository: Optional[SQLiteRepository] = None,
        owner_id: str = "default",
    ):
        self.max_messages = max(1, max_messages)
        self.repository = repository
        self.owner_id = owner_id
        self.messages: List[Dict[str, Any]] = (
            self.repository.load_conversations(owner_id, self.max_messages)
            if self.repository
            else []
        )

    def add_message(
        self,
        role: str,
        content: str,
        agent_name: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Add a sanitized message to conversation memory and persist it."""
        safe_content = sanitize_sensitive_data(content)
        timestamp = datetime.now().isoformat()
        meta = metadata or {}
        message = {
            "role": role,
            "content": safe_content,
            "timestamp": timestamp,
            "agent_name": agent_name,
            "metadata": meta,
        }
        self.messages.append(message)

        if len(self.messages) > self.max_messages:
            self.messages = self.messages[-self.max_messages :]

        if self.repository is not None:
            self.repository.add_conversation_message(
                owner_id=self.owner_id,
                role=role,
                content=safe_content,
                agent_name=agent_name,
                metadata=meta,
                created_at=timestamp,
                max_messages=self.max_messages,
            )

    def get_recent_messages(self, count: int = 10) -> List[Dict[str, Any]]:
        """Get the most recent messages."""
        if count <= 0:
            return []
        return self.messages[-count:]

    def get_messages_by_agent(self, agent_name: str) -> List[Dict[str, Any]]:
        """Get all messages from a specific agent."""
        return [msg for msg in self.messages if msg.get("agent_name") == agent_name]

    def get_conversation_history(self) -> str:
        """Get formatted conversation history."""
        history = []
        for msg in self.messages:
            agent_info = f"[{msg['agent_name']}]" if msg.get("agent_name") else ""
            history.append(f"{agent_info} {msg['role']}: {msg['content']}")
        return "\n".join(history)

    def clear(self) -> None:
        """Clear all messages from memory and persistent store."""
        self.messages = []
        if self.repository is not None:
            self.repository.clear_conversations(self.owner_id)

    def to_dict(self) -> Dict[str, Any]:
        """Convert memory to dictionary for serialization."""
        return {
            "max_messages": self.max_messages,
            "messages": self.messages,
            "message_count": len(self.messages),
        }

    def from_dict(self, data: Dict[str, Any]) -> None:
        """Load memory from dictionary."""
        self.max_messages = max(1, int(data.get("max_messages", 100)))
        self.messages = list(data.get("messages", []))[-self.max_messages :]
