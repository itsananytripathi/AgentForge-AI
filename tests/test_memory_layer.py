# tests/test_memory_layer.py

import os
import sys
import unittest

# Add parent directory to path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from memory.agent_context_store import AgentContextStore
from memory.conversation_memory import ConversationMemory
from memory.memory_manager import MemoryManager
from memory.task_memory import TaskMemory


class TestConversationMemory(unittest.TestCase):
    """Test cases for ConversationMemory class."""

    def setUp(self):
        """Set up test fixtures."""
        self.memory = ConversationMemory(max_messages=10)

    def test_add_message(self):
        """Test adding a message to memory."""
        self.memory.add_message("user", "Hello", "TestAgent")
        self.assertEqual(len(self.memory.messages), 1)
        self.assertEqual(self.memory.messages[0]["role"], "user")
        self.assertEqual(self.memory.messages[0]["content"], "Hello")
        self.assertEqual(self.memory.messages[0]["agent_name"], "TestAgent")

    def test_max_messages_limit(self):
        """Test that memory respects max_messages limit."""
        for i in range(15):
            self.memory.add_message("user", f"Message {i}")
        self.assertEqual(len(self.memory.messages), 10)

    def test_get_recent_messages(self):
        """Test retrieving recent messages."""
        for i in range(5):
            self.memory.add_message("user", f"Message {i}")
        recent = self.memory.get_recent_messages(3)
        self.assertEqual(len(recent), 3)
        self.assertEqual(recent[0]["content"], "Message 2")

    def test_get_messages_by_agent(self):
        """Test retrieving messages by agent name."""
        self.memory.add_message("user", "Hello", "Agent1")
        self.memory.add_message("assistant", "Hi", "Agent1")
        self.memory.add_message("user", "Bye", "Agent2")
        agent1_messages = self.memory.get_messages_by_agent("Agent1")
        self.assertEqual(len(agent1_messages), 2)

    def test_get_conversation_history(self):
        """Test getting formatted conversation history."""
        self.memory.add_message("user", "Hello", "Agent1")
        self.memory.add_message("assistant", "Hi", "Agent1")
        history = self.memory.get_conversation_history()
        self.assertIn("user: Hello", history)
        self.assertIn("assistant: Hi", history)

    def test_clear(self):
        """Test clearing memory."""
        self.memory.add_message("user", "Hello")
        self.memory.clear()
        self.assertEqual(len(self.memory.messages), 0)

    def test_to_dict(self):
        """Test converting memory to dictionary."""
        self.memory.add_message("user", "Hello")
        data = self.memory.to_dict()
        self.assertIn("max_messages", data)
        self.assertIn("messages", data)
        self.assertIn("message_count", data)


class TestTaskMemory(unittest.TestCase):
    """Test cases for TaskMemory class."""

    def setUp(self):
        """Set up test fixtures."""
        self.memory = TaskMemory()

    def test_create_task(self):
        """Test creating a new task."""
        task_id = self.memory.create_task("Test task", "research")
        self.assertIsNotNone(task_id)
        self.assertIn(task_id, self.memory.tasks)
        self.assertEqual(self.memory.tasks[task_id]["description"], "Test task")
        self.assertEqual(self.memory.tasks[task_id]["type"], "research")

    def test_update_task_status(self):
        """Test updating task status."""
        task_id = self.memory.create_task("Test task", "research")
        self.memory.update_task_status(task_id, "completed")
        self.assertEqual(self.memory.tasks[task_id]["status"], "completed")

    def test_add_task_result(self):
        """Test adding result to task."""
        task_id = self.memory.create_task("Test task", "research")
        self.memory.add_task_result(task_id, "planner", "Plan result")
        self.assertIn("planner", self.memory.tasks[task_id]["results"])
        self.assertEqual(
            self.memory.tasks[task_id]["results"]["planner"], "Plan result"
        )

    def test_update_task_context(self):
        """Test updating task context."""
        task_id = self.memory.create_task("Test task", "research")
        self.memory.update_task_context(task_id, {"key": "value"})
        self.assertEqual(self.memory.tasks[task_id]["context"]["key"], "value")

    def test_get_task(self):
        """Test retrieving a task."""
        task_id = self.memory.create_task("Test task", "research")
        task = self.memory.get_task(task_id)
        self.assertIsNotNone(task)
        self.assertEqual(task["description"], "Test task")

    def test_get_current_task(self):
        """Test getting current task."""
        task_id = self.memory.create_task("Test task", "research")
        current = self.memory.get_current_task()
        self.assertIsNotNone(current)
        self.assertEqual(current["id"], task_id)

    def test_clear_completed_tasks(self):
        """Test clearing completed tasks."""
        task_id1 = self.memory.create_task("Task 1", "research")
        task_id2 = self.memory.create_task("Task 2", "research")
        self.memory.update_task_status(task_id1, "completed")
        self.memory.clear_completed_tasks()
        self.assertNotIn(task_id1, self.memory.tasks)
        self.assertIn(task_id2, self.memory.tasks)


class TestAgentContextStore(unittest.TestCase):
    """Test cases for AgentContextStore class."""

    def setUp(self):
        """Set up test fixtures."""
        self.store = AgentContextStore()

    def test_initialize_agent(self):
        """Test initializing an agent."""
        self.store.initialize_agent("TestAgent", {"key": "value"})
        self.assertIn("TestAgent", self.store.agent_contexts)
        self.assertEqual(
            self.store.agent_contexts["TestAgent"]["context"]["key"], "value"
        )

    def test_update_agent_context(self):
        """Test updating agent context."""
        self.store.initialize_agent("TestAgent")
        self.store.update_agent_context("TestAgent", {"new_key": "new_value"})
        self.assertEqual(
            self.store.agent_contexts["TestAgent"]["context"]["new_key"], "new_value"
        )

    def test_get_agent_context(self):
        """Test getting agent context."""
        self.store.initialize_agent("TestAgent", {"key": "value"})
        context = self.store.get_agent_context("TestAgent")
        self.assertEqual(context["key"], "value")

    def test_record_agent_execution(self):
        """Test recording agent execution."""
        self.store.initialize_agent("TestAgent")
        self.store.record_agent_execution("TestAgent", success=True)
        stats = self.store.get_agent_stats("TestAgent")
        self.assertEqual(stats["execution_count"], 1)
        self.assertEqual(stats["success_count"], 1)

    def test_get_agent_stats(self):
        """Test getting agent statistics."""
        self.store.initialize_agent("TestAgent")
        self.store.record_agent_execution("TestAgent", success=True)
        self.store.record_agent_execution("TestAgent", success=False)
        stats = self.store.get_agent_stats("TestAgent")
        self.assertEqual(stats["execution_count"], 2)
        self.assertEqual(stats["success_count"], 1)
        self.assertEqual(stats["error_count"], 1)
        self.assertEqual(stats["success_rate"], 0.5)

    def test_clear_agent_context(self):
        """Test clearing agent context."""
        self.store.initialize_agent("TestAgent", {"key": "value"})
        self.store.clear_agent_context("TestAgent")
        self.assertEqual(self.store.agent_contexts["TestAgent"]["context"], {})


class TestMemoryManager(unittest.TestCase):
    """Test cases for MemoryManager class."""

    def setUp(self):
        """Set up test fixtures."""
        self.manager = MemoryManager(max_conversation_messages=10)

    def test_initialize_agent(self):
        """Test initializing an agent."""
        self.manager.initialize_agent("TestAgent", {"key": "value"})
        context = self.manager.get_agent_context("TestAgent")
        self.assertEqual(context["key"], "value")

    def test_create_task(self):
        """Test creating a task."""
        task_id = self.manager.create_task("Test task", "research")
        task = self.manager.get_task(task_id)
        self.assertIsNotNone(task)
        self.assertEqual(task["description"], "Test task")

    def test_add_conversation_message(self):
        """Test adding conversation message."""
        self.manager.add_conversation_message("user", "Hello", "TestAgent")
        history = self.manager.get_conversation_history()
        self.assertIn("Hello", history)

    def test_update_task_context(self):
        """Test updating task context."""
        task_id = self.manager.create_task("Test task", "research")
        self.manager.update_task_context(task_id, {"key": "value"})
        task = self.manager.get_task(task_id)
        self.assertEqual(task["context"]["key"], "value")

    def test_add_task_result(self):
        """Test adding task result."""
        task_id = self.manager.create_task("Test task", "research")
        self.manager.add_task_result(task_id, "planner", "Plan result")
        task = self.manager.get_task(task_id)
        self.assertEqual(task["results"]["planner"], "Plan result")

    def test_get_full_state(self):
        """Test getting full memory state."""
        self.manager.initialize_agent("TestAgent")
        task_id = self.manager.create_task("Test task", "research")
        state = self.manager.get_full_state()
        self.assertIn("conversation_memory", state)
        self.assertIn("task_memory", state)
        self.assertIn("agent_contexts", state)

    def test_clear_all(self):
        """Test clearing all memory."""
        self.manager.initialize_agent("TestAgent")
        self.manager.create_task("Test task", "research")
        self.manager.clear_all()
        state = self.manager.get_full_state()
        self.assertEqual(len(state["conversation_memory"]["messages"]), 0)
        self.assertEqual(len(state["task_memory"]["all_tasks"]), 0)


if __name__ == "__main__":
    unittest.main()
