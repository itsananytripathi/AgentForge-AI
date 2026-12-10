# tests/test_agent_manager.py

import os
import sys
import unittest

# Add parent directory to path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from agents import AgentManager


class TestAgentManager(unittest.TestCase):
    """Test cases for AgentManager class."""

    def setUp(self):
        """Set up test fixtures."""
        self.manager = AgentManager(max_retries=3, verbose=True)

    def test_initialization(self):
        """Test agent manager initialization."""
        self.assertIsNotNone(self.manager.agents)
        self.assertIn("planner", self.manager.agents)
        self.assertIn("research", self.manager.agents)
        self.assertIn("coder", self.manager.agents)
        self.assertIn("reviewer", self.manager.agents)
        self.assertIn("refiner", self.manager.agents)
        self.assertIn("report", self.manager.agents)

    def test_get_agent(self):
        """Test getting an agent by name."""
        planner = self.manager.get_agent("planner")
        self.assertIsNotNone(planner)
        self.assertEqual(planner.name, "PlannerAgent")

    def test_get_agent_not_found(self):
        """Test getting non-existent agent."""
        with self.assertRaises(ValueError) as context:
            self.manager.get_agent("nonexistent_agent")
        self.assertIn("not found", str(context.exception))

    def test_all_agents_registered(self):
        """Test that all expected agents are registered."""
        expected_agents = [
            "planner",
            "research",
            "coder",
            "reviewer",
            "refiner",
            "report",
        ]
        for agent_name in expected_agents:
            agent = self.manager.get_agent(agent_name)
            self.assertIsNotNone(agent)

    def test_agent_attributes(self):
        """Test that agents have expected attributes."""
        planner = self.manager.get_agent("planner")
        self.assertTrue(hasattr(planner, "name"))
        self.assertTrue(hasattr(planner, "execute"))
        self.assertTrue(hasattr(planner, "call_openai"))


if __name__ == "__main__":
    unittest.main()
