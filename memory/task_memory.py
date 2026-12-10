# memory/task_memory.py

import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from memory.storage import SQLiteRepository
from utils.logger import sanitize_sensitive_data


class TaskMemory:
    """Stores task-specific lifecycle information with optional SQLite persistence."""

    def __init__(
        self,
        max_tasks: int = 200,
        repository: Optional[SQLiteRepository] = None,
        owner_id: str = "default",
    ):
        self.max_tasks = max(1, max_tasks)
        self.repository = repository
        self.owner_id = owner_id
        self.tasks: Dict[str, Dict[str, Any]] = (
            self.repository.load_tasks(owner_id) if self.repository else {}
        )
        self.current_task_id: Optional[str] = (
            list(self.tasks.keys())[-1] if self.tasks else None
        )

    def create_task(
        self,
        task_description: str,
        task_type: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Create a new task and return its ID."""
        task_id = str(uuid.uuid4())
        now = datetime.now().isoformat()
        task: Dict[str, Any] = {
            "id": task_id,
            "description": sanitize_sensitive_data(task_description),
            "type": task_type,
            "status": "created",
            "created_at": now,
            "updated_at": now,
            "metadata": metadata or {},
            "results": {},
            "context": {},
        }
        self.tasks[task_id] = task
        self.current_task_id = task_id
        if self.repository is not None:
            self.repository.save_task(self.owner_id, task)
        self.enforce_retention()
        return task_id

    def update_task_status(self, task_id: str, status: str) -> None:
        """Update the status of a task."""
        if task_id in self.tasks:
            self.tasks[task_id]["status"] = status
            self.tasks[task_id]["updated_at"] = datetime.now().isoformat()
            if self.repository is not None:
                self.repository.save_task(self.owner_id, self.tasks[task_id])

    def add_task_result(self, task_id: str, agent_name: str, result: Any) -> None:
        """Add a result from an agent to the task."""
        if task_id in self.tasks:
            if "results" not in self.tasks[task_id]:
                self.tasks[task_id]["results"] = {}
            self.tasks[task_id]["results"][agent_name] = result
            self.tasks[task_id]["updated_at"] = datetime.now().isoformat()
            if self.repository is not None:
                self.repository.save_task(self.owner_id, self.tasks[task_id])

    def update_task_context(self, task_id: str, context: Dict[str, Any]) -> None:
        """Update the context of a task."""
        if task_id in self.tasks:
            self.tasks[task_id]["context"].update(context)
            self.tasks[task_id]["updated_at"] = datetime.now().isoformat()
            if self.repository is not None:
                self.repository.save_task(self.owner_id, self.tasks[task_id])

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Get a task by ID."""
        return self.tasks.get(task_id)

    def get_current_task(self) -> Optional[Dict[str, Any]]:
        """Get the current active task."""
        if self.current_task_id:
            return self.tasks.get(self.current_task_id)
        return None

    def get_all_tasks(self) -> Dict[str, Dict[str, Any]]:
        """Get all tasks."""
        return self.tasks

    def set_current_task(self, task_id: str) -> None:
        """Set the current active task."""
        if task_id in self.tasks:
            self.current_task_id = task_id

    def clear_completed_tasks(self) -> None:
        """Remove all completed and failed tasks."""
        self.tasks = {
            task_id: task
            for task_id, task in self.tasks.items()
            if task["status"] not in ["completed", "failed"]
        }
        if self.current_task_id not in self.tasks:
            self.current_task_id = None
        if self.repository is not None:
            self.repository.clear_completed_tasks(self.owner_id)

    def enforce_retention(self) -> int:
        """Evict oldest tasks when stored task count exceeds max_tasks."""
        removed = 0
        while len(self.tasks) > self.max_tasks:
            keys = list(self.tasks.keys())
            oldest_id = keys[0]
            if oldest_id == self.current_task_id and len(keys) > 1:
                oldest_id = keys[1]
            del self.tasks[oldest_id]
            if self.repository is not None:
                self.repository.delete_task(self.owner_id, oldest_id)
            removed += 1
        return removed
