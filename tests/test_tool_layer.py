# tests/test_tool_layer.py

import os
import sys
import unittest
from unittest.mock import Mock, patch

# Add parent directory to path for imports
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from tools.document_search_tool import DocumentSearchTool
from tools.github_analysis_tool import GitHubAnalysisTool
from tools.tool_manager import ToolManager
from tools.web_search_tool import WebSearchTool


class TestWebSearchTool(unittest.TestCase):
    """Test cases for WebSearchTool class."""

    def setUp(self):
        """Set up test fixtures."""
        self.tool = WebSearchTool()

    @patch("tools.web_search_tool.requests.get")
    def test_search_success(self, mock_get):
        """Test successful web search."""
        mock_response = Mock()
        mock_response.json.return_value = {
            "RelatedTopics": [
                {"Text": "Result 1 - Description", "FirstURL": "http://example.com/1"},
                {"Text": "Result 2 - Description", "FirstURL": "http://example.com/2"},
            ]
        }
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response

        result = self.tool.search("test query", max_results=2)

        self.assertTrue(result["success"])
        self.assertEqual(result["query"], "test query")
        self.assertEqual(len(result["results"]), 2)
        self.assertEqual(result["result_count"], 2)

    @patch("tools.web_search_tool.requests.get")
    def test_search_error(self, mock_get):
        """Test web search with error."""
        mock_get.side_effect = Exception("Network error")

        result = self.tool.search("test query")

        self.assertFalse(result["success"])
        self.assertIn("error", result)
        self.assertEqual(len(result["results"]), 0)

    def test_search_with_context(self):
        """Test search with additional context."""
        with patch("tools.web_search_tool.requests.get") as mock_get:
            mock_response = Mock()
            mock_response.json.return_value = {"RelatedTopics": []}
            mock_response.raise_for_status = Mock()
            mock_get.return_value = mock_response

            result = self.tool.search_with_context("test", "additional context")

            self.assertTrue(result["success"])


class TestDocumentSearchTool(unittest.TestCase):
    """Test cases for DocumentSearchTool class."""

    def setUp(self):
        """Set up test fixtures."""
        self.tool = DocumentSearchTool(search_directory=".")

    def test_search_files(self):
        """Test searching files."""
        result = self.tool.search_files("test", max_results=5)

        self.assertTrue(result["success"])
        self.assertEqual(result["query"], "test")
        self.assertIn("results", result)
        self.assertIn("result_count", result)

    def test_search_by_extension(self):
        """Test searching by file extension."""
        result = self.tool.search_by_extension("test", [".py"])

        self.assertTrue(result["success"])
        self.assertEqual(result["query"], "test")

    def test_get_file_content(self):
        """Test getting file content."""
        # Test with a file that exists
        result = self.tool.get_file_content(__file__)

        self.assertTrue(result["success"])
        self.assertIn("content", result)
        self.assertIn("size", result)

    def test_get_file_content_not_found(self):
        """Test getting content of non-existent file."""
        result = self.tool.get_file_content("nonexistent_file.txt")

        self.assertFalse(result["success"])
        self.assertIn("error", result)


class TestGitHubAnalysisTool(unittest.TestCase):
    """Test cases for GitHubAnalysisTool class."""

    def setUp(self):
        """Set up test fixtures."""
        self.tool = GitHubAnalysisTool()

    @patch("tools.github_analysis_tool.requests.get")
    def test_analyze_repository_success(self, mock_get):
        """Test successful repository analysis."""
        # Mock repo info response
        mock_repo_response = Mock()
        mock_repo_response.json.return_value = {
            "name": "test-repo",
            "description": "Test repository",
            "stargazers_count": 100,
            "forks_count": 50,
            "open_issues_count": 10,
            "created_at": "2024-01-01",
            "updated_at": "2024-01-02",
            "language": "Python",
            "size": 1000,
        }
        mock_repo_response.raise_for_status = Mock()

        # Mock languages response
        mock_languages_response = Mock()
        mock_languages_response.json.return_value = {"Python": 1000, "JavaScript": 500}
        mock_languages_response.raise_for_status = Mock()

        # Mock commits response
        mock_commits_response = Mock()
        mock_commits_response.json.return_value = [
            {
                "sha": "abc123",
                "commit": {
                    "message": "Initial commit",
                    "author": {"name": "Test User", "date": "2024-01-01"},
                },
            }
        ]
        mock_commits_response.raise_for_status = Mock()

        # Mock contributors response
        mock_contributors_response = Mock()
        mock_contributors_response.json.return_value = [
            {"login": "testuser", "contributions": 100}
        ]
        mock_contributors_response.raise_for_status = Mock()

        # Set up mock to return different responses for different calls
        mock_get.side_effect = [
            mock_repo_response,
            mock_languages_response,
            mock_commits_response,
            mock_contributors_response,
        ]

        result = self.tool.analyze_repository("https://github.com/test/test-repo")

        self.assertTrue(result["success"])
        self.assertEqual(result["name"], "test-repo")
        self.assertEqual(result["stars"], 100)
        self.assertEqual(result["forks"], 50)

    def test_analyze_repository_invalid_url(self):
        """Test repository analysis with invalid URL."""
        result = self.tool.analyze_repository("invalid-url")

        self.assertFalse(result["success"])
        self.assertIn("error", result)

    @patch("tools.github_analysis_tool.requests.get")
    def test_search_repositories(self, mock_get):
        """Test searching repositories."""
        mock_response = Mock()
        mock_response.json.return_value = {
            "items": [
                {
                    "name": "test-repo",
                    "full_name": "test/test-repo",
                    "description": "Test",
                    "stargazers_count": 100,
                    "forks_count": 50,
                    "language": "Python",
                    "html_url": "https://github.com/test/test-repo",
                }
            ],
            "total_count": 1,
        }
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response

        result = self.tool.search_repositories("test query")

        self.assertTrue(result["success"])
        self.assertEqual(len(result["repositories"]), 1)
        self.assertEqual(result["total_count"], 1)


class TestToolManager(unittest.TestCase):
    """Test cases for ToolManager class."""

    def setUp(self):
        """Set up test fixtures."""
        self.manager = ToolManager()

    def test_get_available_tools(self):
        """Test getting available tools."""
        tools = self.manager.get_available_tools()

        self.assertIn("web_search", tools)
        self.assertIn("document_search", tools)
        self.assertIn("github_analysis", tools)

    @patch("tools.tool_manager.WebSearchTool.search")
    def test_execute_tool_web_search(self, mock_search):
        """Test executing web search tool."""
        mock_search.return_value = {"success": True, "results": []}

        result = self.manager.execute_tool("web_search", query="test", max_results=5)

        self.assertTrue(result["success"])
        mock_search.assert_called_once()

    def test_execute_tool_not_found(self):
        """Test executing non-existent tool."""
        result = self.manager.execute_tool("nonexistent_tool")

        self.assertFalse(result["success"])
        self.assertIn("error", result)

    def test_register_tool(self):
        """Test registering a custom tool."""
        custom_tool = Mock()
        self.manager.register_tool("custom_tool", custom_tool)

        tools = self.manager.get_available_tools()
        self.assertIn("custom_tool", tools)


if __name__ == "__main__":
    unittest.main()
