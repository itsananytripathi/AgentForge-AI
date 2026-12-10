# tracking/workflow_tracker.py

import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from memory.storage import SQLiteRepository
from utils.logger import sanitize_sensitive_data

from .execution_trace import ExecutionTrace


class WorkflowTracker:
    """Tracks workflow execution, audit events, retention, and persistence."""

    def __init__(
        self,
        max_history: int = 100,
        db_path: Optional[str] = None,
        repository: Optional[SQLiteRepository] = None,
        owner_id: str = "default",
    ):
        self.max_history = max(1, max_history)
        self.owner_id = owner_id
        self.repository = repository or SQLiteRepository(db_path=db_path or ":memory:")
        active, history = self.repository.load_workflows(
            owner_id=self.owner_id, max_history=self.max_history
        )
        self.active_workflows: Dict[str, Dict[str, Any]] = active
        self.workflow_history: List[Dict[str, Any]] = history

    def start_workflow(
        self,
        workflow_name: str,
        task_description: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Start tracking a new workflow."""
        workflow_id = str(uuid.uuid4())
        now = datetime.now().isoformat()
        workflow: Dict[str, Any] = {
            "workflow_id": workflow_id,
            "owner_id": self.owner_id,
            "workflow_name": workflow_name,
            "task_description": sanitize_sensitive_data(task_description),
            "start_time": now,
            "_start_perf": time.perf_counter(),
            "end_time": None,
            "duration": None,
            "status": "in_progress",
            "execution_traces": [],
            "audit_events": [
                {
                    "timestamp": now,
                    "event_type": "workflow_started",
                    "details": f"Started {workflow_name}",
                }
            ],
            "metadata": metadata or {},
        }
        self.active_workflows[workflow_id] = workflow
        self.repository.save_workflow(self.owner_id, workflow)
        return workflow_id

    def record_audit_event(
        self,
        workflow_id: str,
        event_type: str,
        details: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Append a compliance audit event to an active or historical workflow."""
        workflow = self.get_workflow(workflow_id)
        if workflow is not None:
            workflow.setdefault("audit_events", []).append(
                {
                    "timestamp": datetime.now().isoformat(),
                    "event_type": event_type,
                    "details": sanitize_sensitive_data(details),
                    "metadata": metadata or {},
                }
            )
            self.repository.save_workflow(
                workflow.get("owner_id", self.owner_id), workflow
            )

    def end_workflow(self, workflow_id: str, status: str = "completed") -> None:
        """End workflow tracking and enforce history retention limit."""
        if workflow_id in self.active_workflows:
            workflow = self.active_workflows[workflow_id]
            workflow["end_time"] = datetime.now().isoformat()
            workflow["status"] = status

            start_perf = workflow.pop("_start_perf", None)
            if start_perf is not None:
                workflow["duration"] = time.perf_counter() - start_perf
            elif workflow.get("start_time"):
                start = datetime.fromisoformat(workflow["start_time"])
                end = datetime.fromisoformat(workflow["end_time"])
                workflow["duration"] = (end - start).total_seconds()

            workflow.setdefault("audit_events", []).append(
                {
                    "timestamp": workflow["end_time"],
                    "event_type": "workflow_ended",
                    "details": f"Workflow ended with status '{status}'",
                }
            )

            self.repository.save_workflow(
                workflow.get("owner_id", self.owner_id), workflow
            )
            self.workflow_history.append(workflow)
            del self.active_workflows[workflow_id]

            if len(self.workflow_history) > self.max_history:
                self.workflow_history = self.workflow_history[-self.max_history :]
                self.repository.enforce_workflow_retention(
                    self.owner_id, self.max_history
                )

    def add_agent_execution(
        self,
        workflow_id: str,
        agent_name: str,
        input_data: Any,
        output_data: Any = None,
        success: bool = True,
        error: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        duration_seconds: Optional[float] = None,
    ) -> ExecutionTrace:
        """Add an agent execution trace to the workflow."""
        trace = ExecutionTrace(agent_name, input_data)
        trace.start()
        trace.end(output_data, success, error)
        if duration_seconds is not None:
            trace.duration = duration_seconds
        trace.metadata = metadata or {}

        if workflow_id in self.active_workflows:
            self.active_workflows[workflow_id]["execution_traces"].append(
                trace.to_dict()
            )
            self.record_audit_event(
                workflow_id,
                "agent_executed" if success else "agent_failed",
                f"{agent_name} {'succeeded' if success else 'failed'}",
            )

        return trace

    def get_workflow(self, workflow_id: str) -> Optional[Dict[str, Any]]:
        """Get workflow by ID (scoped to current owner_id)."""
        if workflow_id in self.active_workflows:
            return self.active_workflows[workflow_id]

        for workflow in self.workflow_history:
            if workflow["workflow_id"] == workflow_id:
                return workflow

        return None

    def get_active_workflow(self) -> Optional[Dict[str, Any]]:
        """Get the currently active workflow."""
        if self.active_workflows:
            return list(self.active_workflows.values())[0]
        return None

    def get_workflow_summary(self, workflow_id: str) -> Dict[str, Any]:
        """Get a summary of workflow execution."""
        workflow = self.get_workflow(workflow_id)
        if not workflow:
            return {}

        traces = workflow["execution_traces"]
        trace_duration = sum(trace.get("duration") or 0.0 for trace in traces)
        successful_executions = sum(
            1 for trace in traces if trace.get("success", False)
        )
        failed_executions = len(traces) - successful_executions
        traces_with_timestamps = sum(
            1 for trace in traces if trace.get("start_time") and trace.get("end_time")
        )

        return {
            "workflow_id": workflow_id,
            "owner_id": workflow.get("owner_id", self.owner_id),
            "workflow_name": workflow["workflow_name"],
            "status": workflow["status"],
            "total_duration": (
                workflow["duration"]
                if workflow.get("duration") is not None
                else trace_duration
            ),
            "agent_count": len(traces),
            "successful_executions": successful_executions,
            "failed_executions": failed_executions,
            "traces_with_timestamps": traces_with_timestamps,
            "audit_event_count": len(workflow.get("audit_events", [])),
            "execution_order": [trace["agent_name"] for trace in traces],
        }

    def export_audit_trail(
        self, workflow_id: Optional[str] = None, *, include_all_owners: bool = False
    ) -> Dict[str, Any]:
        """Export a compliance audit trail for own workflows (or all if authorized)."""
        if workflow_id is not None:
            workflow = self.get_workflow(workflow_id)
            workflows = [workflow] if workflow else []
        elif include_all_owners:
            active, history = self.repository.load_workflows(
                owner_id=None, max_history=self.max_history
            )
            workflows = sorted(
                list(active.values()) + history,
                key=lambda x: x.get("start_time", ""),
                reverse=True,
            )
        else:
            workflows = self.get_all_workflows()

        sanitized_records: List[Dict[str, Any]] = []
        for wf in workflows:
            record = {
                "workflow_id": wf["workflow_id"],
                "owner_id": wf.get("owner_id", self.owner_id),
                "workflow_name": wf["workflow_name"],
                "task_description": sanitize_sensitive_data(wf["task_description"]),
                "status": wf["status"],
                "start_time": wf["start_time"],
                "end_time": wf.get("end_time"),
                "duration": wf.get("duration"),
                "audit_events": wf.get("audit_events", []),
                "execution_traces": [
                    {
                        "agent_name": t.get("agent_name"),
                        "start_time": t.get("start_time"),
                        "end_time": t.get("end_time"),
                        "duration": t.get("duration"),
                        "success": t.get("success"),
                        "error": t.get("error"),
                        "metadata": t.get("metadata", {}),
                    }
                    for t in wf.get("execution_traces", [])
                ],
                "metadata": wf.get("metadata", {}),
            }
            sanitized_records.append(record)

        return {
            "exported_at": datetime.now().isoformat(),
            "retention_limit": self.max_history,
            "workflow_count": len(sanitized_records),
            "workflows": sanitized_records,
        }

    def get_all_workflows(self) -> List[Dict[str, Any]]:
        """Get all workflows (active and historical) scoped to owner_id."""
        all_workflows = list(self.active_workflows.values()) + self.workflow_history
        return sorted(
            all_workflows, key=lambda x: x.get("start_time", ""), reverse=True
        )

    def clear_history(self) -> None:
        """Clear workflow history for the current owner."""
        self.workflow_history = []
        self.repository.clear_workflow_history(self.owner_id)
