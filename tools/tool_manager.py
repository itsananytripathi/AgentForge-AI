# tools/tool_manager.py

import json
from typing import Any, Dict, Optional, Set, Tuple

from utils.logger import sanitize_sensitive_data

from .document_search_tool import DocumentSearchTool
from .github_analysis_tool import GitHubAnalysisTool
from .web_search_tool import WebSearchTool


class ToolManager:
    """Central manager for tools with dynamic registration, safety gating, access control, and caching."""

    def __init__(
        self,
        web_search_api_key: Optional[str] = None,
        github_api_token: Optional[str] = None,
        allowed_tools: Optional[Set[str]] = None,
        enable_cache: bool = True,
        auth_manager: Optional[Any] = None,
    ):
        self.web_search_tool = WebSearchTool(api_key=web_search_api_key)
        self.document_search_tool = DocumentSearchTool()
        self.github_analysis_tool = GitHubAnalysisTool(api_token=github_api_token)

        self.tool_registry: Dict[str, Any] = {}
        self.tool_metadata: Dict[str, Dict[str, Any]] = {}
        self.allowed_tools: Optional[Set[str]] = allowed_tools
        self.enable_cache = enable_cache
        self.auth_manager = auth_manager
        self._cache: Dict[Tuple[str, str], Dict[str, Any]] = {}
        self._metrics: Dict[str, int] = {
            "total_calls": 0,
            "cache_hits": 0,
            "blocked_calls": 0,
            "failed_calls": 0,
        }

        self.register_tool(
            "web_search",
            self.web_search_tool,
            description="Search the web for information",
            sensitive=False,
        )
        self.register_tool(
            "document_search",
            self.document_search_tool,
            description="Search local documents for content",
            sensitive=False,
        )
        self.register_tool(
            "github_analysis",
            self.github_analysis_tool,
            description="Analyze GitHub repositories",
            sensitive=False,
        )

    def register_tool(
        self,
        tool_name: str,
        tool_instance: Any,
        description: Optional[str] = None,
        sensitive: bool = False,
    ) -> None:
        """Register a built-in or custom tool with optional description and sensitivity flag."""
        if not tool_name or not tool_name.strip():
            raise ValueError("Tool name must not be empty.")
        clean_name = tool_name.strip()
        self.tool_registry[clean_name] = tool_instance
        self.tool_metadata[clean_name] = {
            "description": description or f"Custom tool: {clean_name}",
            "sensitive": sensitive,
        }
        # Invalidate cached results for this tool name if re-registered
        self._cache = {
            key: val for key, val in self._cache.items() if key[0] != clean_name
        }

    def get_available_tools(self) -> Dict[str, str]:
        """Return a mapping of all registered tool names to their descriptions."""
        return {
            name: self.tool_metadata.get(name, {}).get(
                "description", f"Custom tool: {name}"
            )
            for name in self.tool_registry
        }

    def is_sensitive_tool(self, tool_name: str) -> bool:
        """Return whether a registered tool requires explicit human approval."""
        return bool(self.tool_metadata.get(tool_name, {}).get("sensitive", False))

    def _make_cache_key(
        self, tool_name: str, kwargs: Dict[str, Any]
    ) -> Optional[Tuple[str, str]]:
        """Build a deterministic cache key when kwargs are JSON-serializable."""
        try:
            serialized = json.dumps(kwargs, sort_keys=True, default=str)
            return (tool_name, serialized)
        except TypeError:
            return None

    def execute_tool(
        self,
        tool_name: str,
        approved: bool = False,
        session_token: Optional[str] = None,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """
        Execute a registered tool by name with RBAC, access control, safety approval, and caching.

        Args:
            tool_name: Name of the tool to execute
            approved: Explicit human approval flag required for sensitive tools
            session_token: Optional auth session token enforced when auth_manager is set
            **kwargs: Arguments to pass to the tool

        Returns:
            Dictionary with tool execution result
        """
        self._metrics["total_calls"] += 1

        if self.auth_manager is not None:
            user = self.auth_manager.validate_session(session_token)
            if not user:
                self._metrics["blocked_calls"] += 1
                return {
                    "success": False,
                    "error": "Authentication required to execute tools",
                    "unauthorized": True,
                    "result": None,
                }
            required_perm = (
                "tool:sensitive"
                if self.is_sensitive_tool(tool_name)
                else f"tool:{tool_name}"
            )
            # Non-sensitive custom tools still require workflow:execute permission
            if not self.is_sensitive_tool(tool_name) and tool_name not in {
                "web_search",
                "document_search",
                "github_analysis",
            }:
                required_perm = "workflow:execute"
            if not self.auth_manager.has_permission(session_token, required_perm):
                self._metrics["blocked_calls"] += 1
                return {
                    "success": False,
                    "error": f"Permission denied: role '{user.get('role')}' lacks '{required_perm}'",
                    "unauthorized": True,
                    "result": None,
                }

        if self.allowed_tools is not None and tool_name not in self.allowed_tools:
            self._metrics["blocked_calls"] += 1
            return {
                "success": False,
                "error": f"Tool '{tool_name}' is not in the allowed tool list",
                "blocked": True,
                "result": None,
            }

        if tool_name not in self.tool_registry:
            self._metrics["failed_calls"] += 1
            return {
                "success": False,
                "error": f"Tool {tool_name} not found",
                "result": None,
            }

        if self.is_sensitive_tool(tool_name) and not approved:
            self._metrics["blocked_calls"] += 1
            return {
                "success": False,
                "error": f"Human approval required to execute sensitive tool '{tool_name}'",
                "approval_required": True,
                "result": None,
            }

        cache_key = (
            self._make_cache_key(tool_name, kwargs) if self.enable_cache else None
        )
        if cache_key is not None and cache_key in self._cache:
            self._metrics["cache_hits"] += 1
            cached = dict(self._cache[cache_key])
            cached["cached"] = True
            return cached

        tool = self.tool_registry[tool_name]

        try:
            if isinstance(tool, WebSearchTool):
                result = tool.search(
                    kwargs.get("query", ""), kwargs.get("max_results", 5)
                )
            elif isinstance(tool, DocumentSearchTool):
                result = tool.search_files(
                    kwargs.get("query", ""), kwargs.get("max_results", 10)
                )
            elif isinstance(tool, GitHubAnalysisTool):
                result = tool.analyze_repository(kwargs.get("repo_url", ""))
            elif hasattr(tool, "execute") and callable(tool.execute):
                raw = tool.execute(**kwargs)
                result = (
                    raw if isinstance(raw, dict) else {"success": True, "result": raw}
                )
            elif hasattr(tool, "run") and callable(tool.run):
                raw = tool.run(**kwargs)
                result = (
                    raw if isinstance(raw, dict) else {"success": True, "result": raw}
                )
            elif callable(tool):
                raw = tool(**kwargs)
                result = (
                    raw if isinstance(raw, dict) else {"success": True, "result": raw}
                )
            else:
                self._metrics["failed_calls"] += 1
                return {
                    "success": False,
                    "error": f"Registered tool '{tool_name}' is not executable",
                    "result": None,
                }

            if self.enable_cache and cache_key is not None and result.get("success"):
                self._cache[cache_key] = dict(result)

            return result

        except Exception as e:
            self._metrics["failed_calls"] += 1
            return {
                "success": False,
                "error": sanitize_sensitive_data(str(e)),
                "result": None,
            }

    def get_metrics(self) -> Dict[str, int]:
        """Return tool execution, cache-hit, and safety-block metrics."""
        return dict(self._metrics)

    def clear_cache(self) -> None:
        """Clear cached tool results."""
        self._cache.clear()
