# tests/test_integration.py

import os
import sys
import unittest

# Add parent directory to path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from agents import AgentManager
from memory import MemoryManager
from tracking import WorkflowTracker


class TestIntegration(unittest.TestCase):
    """Integration tests for AgentForge AI components."""

    def setUp(self):
        """Set up test fixtures."""
        self.agent_manager = AgentManager(max_retries=3, verbose=True)
        self.memory_manager = MemoryManager()
        self.workflow_tracker = WorkflowTracker()

    def test_memory_manager_integration(self):
        """Test integration between memory components."""
        # Initialize agent
        self.memory_manager.initialize_agent("TestAgent", {"key": "value"})

        # Create task
        task_id = self.memory_manager.create_task("Test task", "research")

        # Add conversation message
        self.memory_manager.add_conversation_message("user", "Hello", "TestAgent")

        # Add task result
        self.memory_manager.add_task_result(task_id, "planner", "Plan result")

        # Update task context
        self.memory_manager.update_task_context(
            task_id, {"context_key": "context_value"}
        )

        # Verify integration
        agent_context = self.memory_manager.get_agent_context("TestAgent")
        self.assertEqual(agent_context["key"], "value")

        task = self.memory_manager.get_task(task_id)
        self.assertEqual(task["results"]["planner"], "Plan result")
        self.assertEqual(task["context"]["context_key"], "context_value")

        history = self.memory_manager.get_conversation_history()
        self.assertIn("Hello", history)

    def test_workflow_tracker_with_memory(self):
        """Test integration between workflow tracker and memory manager."""
        # Start workflow
        workflow_id = self.workflow_tracker.start_workflow(
            "Test Workflow", "Test description"
        )

        # Create task in memory
        task_id = self.memory_manager.create_task("Test task", "research")

        # Add agent execution to workflow
        self.workflow_tracker.add_agent_execution(
            workflow_id, "TestAgent", {"input": "test"}, "output", success=True
        )

        # Add result to memory
        self.memory_manager.add_task_result(task_id, "TestAgent", "output")

        # End workflow
        self.workflow_tracker.end_workflow(workflow_id, "completed")
        self.memory_manager.update_task_status(task_id, "completed")

        # Verify integration
        workflow = self.workflow_tracker.get_workflow(workflow_id)
        self.assertEqual(workflow["status"], "completed")
        self.assertEqual(len(workflow["execution_traces"]), 1)

        task = self.memory_manager.get_task(task_id)
        self.assertEqual(task["status"], "completed")

    def test_agent_manager_with_memory(self):
        """Test integration between agent manager and memory manager."""
        # Initialize agent in memory
        self.memory_manager.initialize_agent("planner", {"key": "value"})

        # Get agent from agent manager
        planner = self.agent_manager.get_agent("planner")

        # Verify agent exists and has expected attributes
        self.assertIsNotNone(planner)
        self.assertEqual(planner.name, "PlannerAgent")

        # Verify memory integration
        agent_context = self.memory_manager.get_agent_context("planner")
        self.assertEqual(agent_context["key"], "value")

    def test_full_workflow_simulation(self):
        """Test full workflow simulation with all components."""
        # Start workflow
        workflow_id = self.workflow_tracker.start_workflow(
            "Research Workflow", "Test research"
        )

        # Create task
        task_id = self.memory_manager.create_task("Test research", "research")

        # Simulate planner execution
        planner = self.agent_manager.get_agent("planner")
        self.memory_manager.initialize_agent("planner")

        self.workflow_tracker.add_agent_execution(
            workflow_id,
            "planner",
            {"task": "Test research"},
            "Plan result",
            success=True,
        )

        self.memory_manager.add_task_result(task_id, "planner", "Plan result")
        self.memory_manager.add_conversation_message("system", "Plan result", "planner")

        # Simulate research execution
        researcher = self.agent_manager.get_agent("research")
        self.memory_manager.initialize_agent("research")

        self.workflow_tracker.add_agent_execution(
            workflow_id,
            "research",
            {"topic": "Test research"},
            "Research result",
            success=True,
        )

        self.memory_manager.add_task_result(task_id, "research", "Research result")
        self.memory_manager.add_conversation_message(
            "system", "Research result", "research"
        )

        # End workflow
        self.workflow_tracker.end_workflow(workflow_id, "completed")
        self.memory_manager.update_task_status(task_id, "completed")

        # Verify full integration
        workflow = self.workflow_tracker.get_workflow(workflow_id)
        self.assertEqual(workflow["status"], "completed")
        self.assertEqual(len(workflow["execution_traces"]), 2)

        task = self.memory_manager.get_task(task_id)
        self.assertEqual(task["status"], "completed")
        self.assertEqual(len(task["results"]), 2)

        state = self.memory_manager.get_full_state()
        self.assertEqual(len(state["conversation_memory"]["messages"]), 2)

    def test_memory_manager_full_state(self):
        """Test full state retrieval from memory manager."""
        # Initialize components
        self.memory_manager.initialize_agent("Agent1", {"key1": "value1"})
        self.memory_manager.initialize_agent("Agent2", {"key2": "value2"})

        # Create tasks
        task_id1 = self.memory_manager.create_task("Task 1", "research")
        task_id2 = self.memory_manager.create_task("Task 2", "coding")

        # Add conversation messages
        self.memory_manager.add_conversation_message("user", "Hello", "Agent1")
        self.memory_manager.add_conversation_message("assistant", "Hi", "Agent2")

        # Get full state
        state = self.memory_manager.get_full_state()

        # Verify state structure
        self.assertIn("conversation_memory", state)
        self.assertIn("task_memory", state)
        self.assertIn("agent_contexts", state)

        # Verify content
        self.assertEqual(len(state["agent_contexts"]), 2)
        self.assertEqual(len(state["task_memory"]["all_tasks"]), 2)
        self.assertEqual(len(state["conversation_memory"]["messages"]), 2)

    def test_workflow_tracker_multiple_workflows(self):
        """Test workflow tracker with multiple concurrent workflows."""
        # Start multiple workflows
        workflow_id1 = self.workflow_tracker.start_workflow(
            "Workflow 1", "Description 1"
        )
        workflow_id2 = self.workflow_tracker.start_workflow(
            "Workflow 2", "Description 2"
        )

        # Add executions to both workflows
        self.workflow_tracker.add_agent_execution(
            workflow_id1, "Agent1", {}, "output1", success=True
        )
        self.workflow_tracker.add_agent_execution(
            workflow_id2, "Agent2", {}, "output2", success=True
        )

        # End first workflow
        self.workflow_tracker.end_workflow(workflow_id1, "completed")

        # Verify state
        self.assertEqual(len(self.workflow_tracker.active_workflows), 1)
        self.assertEqual(len(self.workflow_tracker.workflow_history), 1)

        # End second workflow
        self.workflow_tracker.end_workflow(workflow_id2, "completed")

        # Verify final state
        self.assertEqual(len(self.workflow_tracker.active_workflows), 0)
        self.assertEqual(len(self.workflow_tracker.workflow_history), 2)


if __name__ == "__main__":
    unittest.main()
