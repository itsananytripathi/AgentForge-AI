# tracking/workflow_tracker.py

import threading
import time
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from memory.storage import SQLiteRepository
from utils.logger import sanitize_sensitive_data

from .execution_trace import ExecutionTrace


class WorkflowTracker:
    """Tracks workflow execution, monotonic audit events, step IDs, retention, and persistence."""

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
        self._lock = threading.RLock()
        active, history = self.repository.load_workflows(
            owner_id=self.owner_id, max_history=self.max_history
        )
        self.active_workflows: Dict[str, Dict[str, Any]] = active
        self.workflow_history: List[Dict[str, Any]] = history
        self._event_counters: Dict[str, int] = {}
        self._trace_counters: Dict[str, int] = {}
        for wf in list(active.values()) + history:
            wf_id = wf["workflow_id"]
            events = wf.get("audit_events", [])
            max_seq = max((int(e.get("seq", 0)) for e in events), default=len(events))
            self._event_counters[wf_id] = max_seq
            self._trace_counters[wf_id] = len(wf.get("execution_traces", []))

    def start_workflow(
        self,
        workflow_name: str,
        task_description: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Start tracking a new workflow with an initial monotonic audit event."""
        workflow_id = str(uuid.uuid4())
        now = datetime.now().isoformat()
        with self._lock:
            self._event_counters[workflow_id] = 0
            self._trace_counters[workflow_id] = 0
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
                "audit_events": [],
                "metadata": metadata or {},
            }
            self.active_workflows[workflow_id] = workflow
            self.repository.save_workflow(self.owner_id, workflow)
            self.record_audit_event(
                workflow_id,
                "workflow_started",
                f"Started {workflow_name}",
                timestamp=now,
            )
            return workflow_id

    def record_audit_event(
        self,
        workflow_id: str,
        event_type: str,
        details: str,
        metadata: Optional[Dict[str, Any]] = None,
        *,
        step_id: Optional[str] = None,
        attempt: Optional[int] = None,
        timestamp: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """Append a strictly monotonically sequenced audit event to an active or historical workflow."""
        with self._lock:
            workflow = self.get_workflow(workflow_id)
            if workflow is None:
                return None
            owner_id = workflow.get("owner_id", self.owner_id)
            event = self.repository.append_workflow_event(
                workflow_id=workflow_id,
                owner_id=owner_id,
                event_type=event_type,
                details=details,
                metadata=metadata,
                step_id=step_id,
                attempt=attempt,
                timestamp=timestamp,
            )
            self._event_counters[workflow_id] = max(
                self._event_counters.get(workflow_id, 0),
                int(event["seq"]),
            )
            workflow.setdefault("audit_events", []).append(event)
            self.repository.save_workflow(owner_id, workflow)
            return event

    def end_workflow(
        self,
        workflow_id: str,
        status: str = "completed",
        *,
        reason: Optional[str] = None,
    ) -> None:
        """End workflow tracking with a clear terminal state and monotonic end event."""
        with self._lock:
            if workflow_id in self.active_workflows:
                workflow = self.active_workflows[workflow_id]
                workflow["end_time"] = datetime.now().isoformat()
                workflow["status"] = status
                if reason:
                    workflow.setdefault("metadata", {})["termination_reason"] = (
                        sanitize_sensitive_data(reason)
                    )

                start_perf = workflow.pop("_start_perf", None)
                if start_perf is not None:
                    workflow["duration"] = time.perf_counter() - start_perf
                elif workflow.get("start_time"):
                    start = datetime.fromisoformat(workflow["start_time"])
                    end = datetime.fromisoformat(workflow["end_time"])
                    workflow["duration"] = (end - start).total_seconds()

                details = f"Workflow ended with status '{status}'"
                if reason:
                    details += f": {sanitize_sensitive_data(reason)}"

                self.record_audit_event(
                    workflow_id,
                    "workflow_ended",
                    details,
                    metadata=(
                        {"status": status, "reason": reason}
                        if reason
                        else {"status": status}
                    ),
                    timestamp=workflow["end_time"],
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
        step_id: Optional[str] = None,
        attempt: int = 1,
    ) -> ExecutionTrace:
        """Add a sequenced agent execution trace with step ID and attempt tracking."""
        with self._lock:
            next_trace_seq = self._trace_counters.get(workflow_id, 0) + 1
            trace = ExecutionTrace(
                agent_name,
                input_data,
                step_id=step_id,
                attempt=attempt,
                sequence_number=next_trace_seq,
            )
            trace.start()
            trace.end(output_data, success, error)
            if duration_seconds is not None:
                trace.duration = duration_seconds
            trace.metadata = metadata or {}

            if workflow_id in self.active_workflows:
                self._trace_counters[workflow_id] = next_trace_seq
                self.active_workflows[workflow_id]["execution_traces"].append(
                    trace.to_dict()
                )
                self.record_audit_event(
                    workflow_id,
                    "agent_executed" if success else "agent_failed",
                    f"{agent_name} {'succeeded' if success else 'failed'}",
                    metadata=metadata,
                    step_id=trace.step_id,
                    attempt=trace.attempt,
                )

            return trace

    def get_workflow(self, workflow_id: str) -> Optional[Dict[str, Any]]:
        """Get workflow by ID (scoped to current owner_id)."""
        with self._lock:
            if workflow_id in self.active_workflows:
                return self.active_workflows[workflow_id]

            for workflow in self.workflow_history:
                if workflow["workflow_id"] == workflow_id:
                    return workflow

            return None

    def get_active_workflow(self) -> Optional[Dict[str, Any]]:
        """Get the currently active workflow."""
        with self._lock:
            if self.active_workflows:
                return list(self.active_workflows.values())[0]
            return None

    def get_workflow_summary(self, workflow_id: str) -> Dict[str, Any]:
        """Get a summary of workflow execution."""
        with self._lock:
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
                1
                for trace in traces
                if trace.get("start_time") and trace.get("end_time")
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
        with self._lock:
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
                events = sorted(
                    wf.get("audit_events", []),
                    key=lambda e: int(e.get("seq", 0)),
                )
                record = {
                    "workflow_id": wf["workflow_id"],
                    "owner_id": wf.get("owner_id", self.owner_id),
                    "workflow_name": wf["workflow_name"],
                    "task_description": sanitize_sensitive_data(wf["task_description"]),
                    "status": wf["status"],
                    "start_time": wf["start_time"],
                    "end_time": wf.get("end_time"),
                    "duration": wf.get("duration"),
                    "audit_events": events,
                    "execution_traces": [
                        {
                            "step_id": t.get("step_id"),
                            "attempt": t.get("attempt", 1),
                            "sequence_number": t.get("sequence_number"),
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
        with self._lock:
            all_workflows = list(self.active_workflows.values()) + self.workflow_history
            return sorted(
                all_workflows, key=lambda x: x.get("start_time", ""), reverse=True
            )

    def clear_history(self) -> None:
        """Clear workflow history for the current owner."""
        with self._lock:
            self.workflow_history = []
            self.repository.clear_workflow_history(self.owner_id)
