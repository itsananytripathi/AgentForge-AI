# tests/test_five_pillars.py

import os
import sys
import unittest
from unittest.mock import Mock, patch

# Add parent directory to path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from agents import AgentManager
from agents.reviewer_agent import ReviewerAgent
from memory import MemoryManager
from tools import DocumentSearchTool, GitHubAnalysisTool, ToolManager
from tracking import WorkflowTracker
from utils.logger import sanitize_sensitive_data


class TestSecurityAndSafety(unittest.TestCase):
    """Tests for Security and Safety engineering controls."""

    def test_secret_redaction_in_logs(self):
        """Sensitive API keys and tokens should be redacted."""
        raw = (
            "OPENAI_API_KEY=sk-proj-abc1234567890xyz "
            "Authorization: Bearer tok_secret_999999 "
            "ghp_abcdefghijklmnopqrstuvwxyz1234"
        )
        sanitized = sanitize_sensitive_data(raw)
        self.assertNotIn("sk-proj-abc1234567890xyz", sanitized)
        self.assertNotIn("tok_secret_999999", sanitized)
        self.assertNotIn("ghp_abcdefghijklmnopqrstuvwxyz1234", sanitized)
        self.assertIn("[REDACTED]", sanitized)

    def test_document_search_blocks_path_traversal_and_env(self):
        """DocumentSearchTool must block paths outside search_directory and .env files."""
        tool = DocumentSearchTool(search_directory=".")
        outside = tool.get_file_content("/etc/passwd")
        self.assertFalse(outside["success"])
        self.assertIn("Access denied", outside["error"])

        traversal = tool.get_file_content("../outside_secret.txt")
        self.assertFalse(traversal["success"])
        self.assertIn("Access denied", traversal["error"])

        dot_env = tool.get_file_content(".env")
        self.assertFalse(dot_env["success"])
        self.assertIn("Access denied", dot_env["error"])

    def test_github_url_validation_rejects_malformed_paths(self):
        """GitHubAnalysisTool must reject URLs with extra path traversal segments."""
        tool = GitHubAnalysisTool()
        result = tool.analyze_repository("https://github.com/owner/repo/../../evil")
        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "Invalid GitHub repository URL")

    def test_agent_input_validation_rejects_empty_and_oversized(self):
        """Agents must validate non-empty bounded inputs."""
        manager = AgentManager()
        planner = manager.get_agent("planner")
        with self.assertRaises(ValueError):
            planner.execute(task_description="   ")
        with self.assertRaises(ValueError):
            planner.execute(task_description="x" * (planner.max_input_chars + 1))

    @patch.dict(os.environ, {}, clear=True)
    def test_agent_call_fails_fast_when_api_key_missing(self):
        """AgentBase.call_openai must fail fast without retrying when OPENAI_API_KEY is missing."""
        manager = AgentManager(max_retries=3)
        planner = manager.get_agent("planner")
        with self.assertRaises(ValueError) as ctx:
            planner.execute(task_description="Create a test plan")
        self.assertIn("OPENAI_API_KEY", str(ctx.exception))


class TestToolManagerControls(unittest.TestCase):
    """Tests for ToolManager dynamic dispatch, safety gating, access control, and caching."""

    def test_custom_tool_registration_and_execution(self):
        """Registered custom tools should appear in get_available_tools and execute cleanly."""
        manager = ToolManager()
        custom = Mock()
        custom.execute.return_value = {"success": True, "value": 42}

        manager.register_tool("calculator", custom, description="Compute numbers")
        tools = manager.get_available_tools()
        self.assertIn("calculator", tools)
        self.assertEqual(tools["calculator"], "Compute numbers")

        result = manager.execute_tool("calculator", x=6, y=7)
        self.assertTrue(result["success"])
        self.assertEqual(result["value"], 42)
        custom.execute.assert_called_once_with(x=6, y=7)

    def test_sensitive_tool_requires_human_approval(self):
        """Sensitive tools must be blocked unless approved=True."""
        manager = ToolManager()
        deployer = Mock(
            return_value={"success": True, "deployed": True}, spec=lambda **kw: {}
        )
        manager.register_tool("deploy", deployer, sensitive=True)

        blocked = manager.execute_tool("deploy", env="prod")
        self.assertFalse(blocked["success"])
        self.assertTrue(blocked.get("approval_required"))
        deployer.assert_not_called()

        allowed = manager.execute_tool("deploy", approved=True, env="prod")
        self.assertTrue(allowed["success"])
        deployer.assert_called_once_with(env="prod")

        metrics = manager.get_metrics()
        self.assertEqual(metrics["blocked_calls"], 1)

    def test_allowed_tools_restricts_unlisted_tools(self):
        """ToolManager allowlist must block tools not in allowed_tools."""
        manager = ToolManager(allowed_tools={"document_search"})
        blocked = manager.execute_tool("web_search", query="python")
        self.assertFalse(blocked["success"])
        self.assertTrue(blocked.get("blocked"))

    def test_tool_caching_prevents_duplicate_execution(self):
        """Identical successful tool calls should return cached result without re-invoking tool."""
        manager = ToolManager(enable_cache=True)
        counter = Mock(
            return_value={"success": True, "data": "cached-ok"}, spec=lambda **kw: {}
        )
        manager.register_tool("fast_lookup", counter)

        first = manager.execute_tool("fast_lookup", key="abc")
        second = manager.execute_tool("fast_lookup", key="abc")

        self.assertTrue(first["success"])
        self.assertTrue(second["success"])
        self.assertTrue(second.get("cached"))
        counter.assert_called_once_with(key="abc")
        self.assertEqual(manager.get_metrics()["cache_hits"], 1)


class TestComplianceAndEfficiency(unittest.TestCase):
    """Tests for Compliance audit trails, retention policies, and Five-Pillar evaluation."""

    def test_workflow_audit_trail_and_retention(self):
        """WorkflowTracker must record audit events, export trails, and enforce retention."""
        tracker = WorkflowTracker(max_history=2)
        ids = []
        for idx in range(3):
            wf_id = tracker.start_workflow("Test", f"Task {idx}")
            tracker.record_audit_event(wf_id, "human_approval", "Approved by user")
            tracker.add_agent_execution(
                wf_id, "Planner Agent", {"i": idx}, "plan", True
            )
            tracker.end_workflow(wf_id, "completed")
            ids.append(wf_id)

        self.assertEqual(len(tracker.workflow_history), 2)
        self.assertIsNone(tracker.get_workflow(ids[0]))

        trail = tracker.export_audit_trail(ids[2])
        self.assertEqual(trail["workflow_count"], 1)
        self.assertGreaterEqual(len(trail["workflows"][0]["audit_events"]), 3)

    def test_memory_retention_and_task_status(self):
        """MemoryManager must update task status and enforce max_tasks retention."""
        mm = MemoryManager(max_conversation_messages=5, max_tasks=2)
        t1 = mm.create_task("Task 1", "research")
        t2 = mm.create_task("Task 2", "coding")
        mm.update_task_status(t1, "completed")
        self.assertEqual(mm.get_task(t1)["status"], "completed")

        t3 = mm.create_task("Task 3", "review")
        self.assertEqual(len(mm.task_memory.get_all_tasks()), 2)
        self.assertIsNone(mm.get_task(t1))
        self.assertIsNotNone(mm.get_task(t2))
        self.assertIsNotNone(mm.get_task(t3))

    @patch("agents.agent_base.OpenAI")
    def test_reviewer_agent_scores_and_pillar_evaluation(self, mock_openai_cls):
        """ReviewerAgent should parse clamped scores and compute five-pillar indicators."""
        mock_msg = Mock()
        mock_msg.content = (
            "Good work.\n"
            "ACCURACY_SCORE: 0.92\n"
            "COMPLETENESS_SCORE: 1.5\n"
            "CONFIDENCE_SCORE: 0.85\n"
        )
        mock_choice = Mock()
        mock_choice.message = mock_msg
        mock_resp = Mock()
        mock_resp.choices = [mock_choice]
        mock_client = Mock()
        mock_client.chat.completions.create.return_value = mock_resp
        mock_openai_cls.return_value = mock_client

        with patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-fake-key-12345"}):
            reviewer = ReviewerAgent()
            result = reviewer.execute(content="def add(a, b): return a + b", task="Add")

        self.assertEqual(result["evaluation_scores"]["accuracy_score"], 0.92)
        self.assertEqual(result["evaluation_scores"]["completeness_score"], 1.0)
        self.assertEqual(result["evaluation_scores"]["confidence_score"], 0.85)

        pillars = ReviewerAgent.evaluate_workflow_pillars(
            workflow_summary={
                "workflow_id": "wf-1",
                "agent_count": 5,
                "successful_executions": 5,
                "total_duration": 2.5,
                "traces_with_timestamps": 5,
                "audit_event_count": 7,
            },
            safety_checks={"human_approval_confirmed": True, "blocked_unsafe_calls": 1},
            tool_metrics={"total_calls": 4, "cache_hits": 2},
        )
        self.assertTrue(pillars["safety"]["human_approval_confirmed"])
        self.assertEqual(pillars["safety"]["blocked_unsafe_calls"], 1)
        self.assertEqual(pillars["experience"]["completion_ratio"], 1.0)
        self.assertEqual(pillars["compliance"]["trace_completeness_ratio"], 1.0)
        self.assertEqual(pillars["efficiency"]["tool_cache_hit_rate"], 0.5)

    @patch("agents.agent_base.OpenAI")
    def test_specialized_agents_mocked_execution(self, mock_openai_cls):
        """Planner, Research, Coder, Refiner, and Report agents should execute cleanly with mocked API."""
        mock_msg = Mock()
        mock_msg.content = "Mocked agent response"
        mock_choice = Mock()
        mock_choice.message = mock_msg
        mock_resp = Mock()
        mock_resp.choices = [mock_choice]
        mock_client = Mock()
        mock_client.chat.completions.create.return_value = mock_resp
        mock_openai_cls.return_value = mock_client

        manager = AgentManager()
        with patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-fake-key-12345"}):
            plan = manager.get_agent("planner").execute("Build CLI")
            notes = manager.get_agent("research").execute("CLI patterns", plan=plan)
            code = manager.get_agent("coder").execute(
                "Build CLI", plan=plan, research_notes=notes
            )
            refined = manager.get_agent("refiner").execute(
                code, review_feedback="Add docstrings", task="Build CLI"
            )
            report = manager.get_agent("report").execute(
                "Build CLI", plan=plan, output=refined
            )

        self.assertEqual(plan, "Mocked agent response")
        self.assertEqual(notes, "Mocked agent response")
        self.assertEqual(code, "Mocked agent response")
        self.assertEqual(refined, "Mocked agent response")
        self.assertEqual(report, "Mocked agent response")
        self.assertEqual(mock_client.chat.completions.create.call_count, 5)

    @patch("agents.agent_base.OpenAI")
    def test_agent_base_retries_and_redacts_error_on_exhaustion(self, mock_openai_cls):
        """AgentBase must retry configured transient errors with timeout and redact secrets on failure."""
        mock_client = Mock()
        mock_client.chat.completions.create.side_effect = ConnectionError(
            "Upstream error using sk-secret-9999999999999"
        )
        mock_openai_cls.return_value = mock_client

        manager = AgentManager(max_retries=2)
        planner = manager.get_agent("planner")
        with patch.dict(os.environ, {"OPENAI_API_KEY": "sk-test-fake-key-12345"}):
            with self.assertRaises(RuntimeError) as ctx:
                planner.call_openai([{"role": "user", "content": "hello"}], timeout=5.0)

        self.assertEqual(mock_client.chat.completions.create.call_count, 2)
        self.assertNotIn("sk-secret-9999999999999", str(ctx.exception))
        self.assertIn("[REDACTED]", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
