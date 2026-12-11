# tracking/execution_trace.py

import time
import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from utils.logger import sanitize_sensitive_data


class ExecutionTrace:
    """Represents a single agent or tool execution trace with step ID, attempt, and secret safety."""

    def __init__(
        self,
        agent_name: str,
        input_data: Any,
        step_id: Optional[str] = None,
        attempt: int = 1,
        sequence_number: Optional[int] = None,
    ):
        self.agent_name = agent_name
        self.input_data = input_data
        self.step_id: str = step_id or str(uuid.uuid4())
        self.attempt: int = max(1, int(attempt))
        self.sequence_number: Optional[int] = sequence_number
        self.output_data: Optional[Any] = None
        self.start_time: Optional[str] = None
        self.end_time: Optional[str] = None
        self.duration: Optional[float] = None
        self.success: bool = False
        self.error: Optional[str] = None
        self.metadata: Dict[str, Any] = {}

    def start(self) -> None:
        """Mark the start of execution."""
        self.start_time = datetime.now().isoformat()
        self._start_timestamp = time.perf_counter()

    def end(
        self,
        output_data: Any = None,
        success: bool = True,
        error: Optional[str] = None,
    ) -> None:
        """Mark the end of execution."""
        self.end_time = datetime.now().isoformat()
        self.output_data = output_data
        self.success = success
        self.error = sanitize_sensitive_data(error) if error is not None else None

        if hasattr(self, "_start_timestamp"):
            self.duration = time.perf_counter() - self._start_timestamp

    def to_dict(self) -> Dict[str, Any]:
        """Convert trace to dictionary."""
        return {
            "step_id": self.step_id,
            "attempt": self.attempt,
            "sequence_number": self.sequence_number,
            "agent_name": self.agent_name,
            "input_data": self.input_data,
            "output_data": self.output_data,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "duration": self.duration,
            "success": self.success,
            "error": self.error,
            "metadata": self.metadata,
        }
