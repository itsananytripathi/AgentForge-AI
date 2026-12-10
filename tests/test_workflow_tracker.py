# tests/test_workflow_tracker.py

import os
import sys
import unittest

# Add parent directory to path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tracking.execution_trace import ExecutionTrace
from tracking.workflow_tracker import WorkflowTracker


class TestExecutionTrace(unittest.TestCase):
    """Test cases for ExecutionTrace class."""

    def setUp(self):
        """Set up test fixtures."""
        self.trace = ExecutionTrace("TestAgent", {"input": "test"})

    def test_initialization(self):
        """Test trace initialization."""
        self.assertEqual(self.trace.agent_name, "TestAgent")
        self.assertEqual(self.trace.input_data, {"input": "test"})
        self.assertIsNone(self.trace.output_data)
        self.assertIsNone(self.trace.start_time)
        self.assertIsNone(self.trace.end_time)
        self.assertIsNone(self.trace.duration)
        self.assertFalse(self.trace.success)

    def test_start_and_end(self):
        """Test starting and ending trace."""
        self.trace.start()
        self.assertIsNotNone(self.trace.start_time)

        self.trace.end(output_data="result", success=True)
        self.assertIsNotNone(self.trace.end_time)
        self.assertEqual(self.trace.output_data, "result")
        self.assertTrue(self.trace.success)
        self.assertIsNotNone(self.trace.duration)

    def test_to_dict(self):
        """Test converting trace to dictionary."""
        self.trace.start()
        self.trace.end(output_data="result", success=True)
        data = self.trace.to_dict()

        self.assertIn("agent_name", data)
        self.assertIn("input_data", data)
        self.assertIn("output_data", data)
        self.assertIn("start_time", data)
        self.assertIn("end_time", data)
        self.assertIn("duration", data)
        self.assertIn("success", data)


class TestWorkflowTracker(unittest.TestCase):
    """Test cases for WorkflowTracker class."""

    def setUp(self):
        """Set up test fixtures."""
        self.tracker = WorkflowTracker()

    def test_start_workflow(self):
        """Test starting a new workflow."""
        workflow_id = self.tracker.start_workflow("Test Workflow", "Test description")

        self.assertIsNotNone(workflow_id)
        self.assertIn(workflow_id, self.tracker.active_workflows)
        self.assertEqual(
            self.tracker.active_workflows[workflow_id]["workflow_name"], "Test Workflow"
        )
        self.assertEqual(
            self.tracker.active_workflows[workflow_id]["status"], "in_progress"
        )

    def test_end_workflow(self):
        """Test ending a workflow."""
        workflow_id = self.tracker.start_workflow("Test Workflow", "Test description")
        self.tracker.end_workflow(workflow_id, "completed")

        self.assertNotIn(workflow_id, self.tracker.active_workflows)
        self.assertEqual(len(self.tracker.workflow_history), 1)
        self.assertEqual(self.tracker.workflow_history[0]["status"], "completed")

    def test_add_agent_execution(self):
        """Test adding agent execution to workflow."""
        workflow_id = self.tracker.start_workflow("Test Workflow", "Test description")
        trace = self.tracker.add_agent_execution(
            workflow_id, "TestAgent", {"input": "test"}, "output", success=True
        )

        self.assertIsInstance(trace, ExecutionTrace)
        self.assertEqual(
            len(self.tracker.active_workflows[workflow_id]["execution_traces"]), 1
        )

    def test_get_workflow(self):
        """Test getting a workflow by ID."""
        workflow_id = self.tracker.start_workflow("Test Workflow", "Test description")
        workflow = self.tracker.get_workflow(workflow_id)

        self.assertIsNotNone(workflow)
        self.assertEqual(workflow["workflow_id"], workflow_id)

    def test_get_workflow_not_found(self):
        """Test getting non-existent workflow."""
        workflow = self.tracker.get_workflow("nonexistent-id")
        self.assertIsNone(workflow)

    def test_get_active_workflow(self):
        """Test getting active workflow."""
        self.tracker.start_workflow("Test Workflow", "Test description")
        active = self.tracker.get_active_workflow()

        self.assertIsNotNone(active)
        self.assertEqual(active["status"], "in_progress")

    def test_get_workflow_summary(self):
        """Test getting workflow summary."""
        workflow_id = self.tracker.start_workflow("Test Workflow", "Test description")
        self.tracker.add_agent_execution(
            workflow_id, "Agent1", {"input": "test"}, "output", success=True
        )
        self.tracker.add_agent_execution(
            workflow_id, "Agent2", {"input": "test"}, "output", success=False
        )
        self.tracker.end_workflow(workflow_id, "completed")

        summary = self.tracker.get_workflow_summary(workflow_id)

        self.assertEqual(summary["workflow_id"], workflow_id)
        self.assertEqual(summary["status"], "completed")
        self.assertEqual(summary["agent_count"], 2)
        self.assertEqual(summary["successful_executions"], 1)
        self.assertEqual(summary["failed_executions"], 1)
        self.assertEqual(len(summary["execution_order"]), 2)

    def test_get_all_workflows(self):
        """Test getting all workflows."""
        self.tracker.start_workflow("Workflow 1", "Description 1")
        self.tracker.start_workflow("Workflow 2", "Description 2")

        all_workflows = self.tracker.get_all_workflows()

        self.assertEqual(len(all_workflows), 2)

    def test_clear_history(self):
        """Test clearing workflow history."""
        workflow_id = self.tracker.start_workflow("Test Workflow", "Test description")
        self.tracker.end_workflow(workflow_id, "completed")

        self.tracker.clear_history()

        self.assertEqual(len(self.tracker.workflow_history), 0)


if __name__ == "__main__":
    unittest.main()
