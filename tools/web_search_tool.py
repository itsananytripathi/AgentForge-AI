# tools/web_search_tool.py

import re
from typing import Any, Dict, Optional

import requests

from resilience.retry import classify_exception
from utils.logger import sanitize_sensitive_data


class WebSearchTool:
    """Tool for performing web searches using DuckDuckGo Instant Answer API."""

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key
        self.search_url = "https://api.duckduckgo.com/"

    @staticmethod
    def _sanitize_query(query: str) -> str:
        """Strip control characters and normalize whitespace in search queries."""
        return re.sub(r"[\x00-\x1f\x7f]", "", query).strip()

    def search(
        self, query: str, max_results: int = 5, timeout: float = 10.0
    ) -> Dict[str, Any]:
        """
        Perform a web search.

        Args:
            query: Search query string
            max_results: Maximum number of results to return (clamped to 1..20)
            timeout: HTTP request timeout in seconds

        Returns:
            Dictionary with search results
        """
        clean_query = self._sanitize_query(query)
        if not clean_query:
            return {
                "success": False,
                "error": "Search query must not be empty",
                "query": query,
                "results": [],
                "retryable": False,
            }

        bounded_max = max(1, min(int(max_results), 20))

        try:
            params = {
                "q": clean_query,
                "format": "json",
            }

            response = requests.get(self.search_url, params=params, timeout=timeout)
            response.raise_for_status()

            data = response.json()

            results = []
            if "RelatedTopics" in data:
                for topic in data["RelatedTopics"][:bounded_max]:
                    if "Text" in topic and "FirstURL" in topic:
                        text = topic.get("Text", "")
                        results.append(
                            {
                                "title": (
                                    text.split(" - ")[0] if " - " in text else text
                                ),
                                "snippet": text,
                                "url": topic.get("FirstURL", ""),
                            }
                        )

            return {
                "success": True,
                "query": clean_query,
                "results": results,
                "result_count": len(results),
            }

        except Exception as e:
            classification = classify_exception(e)
            return {
                "success": False,
                "error": sanitize_sensitive_data(str(e)),
                "query": clean_query,
                "results": [],
                "error_category": classification.category.value,
                "retryable": classification.retryable,
                "retry_after_seconds": classification.retry_after_seconds,
                "status_code": classification.status_code,
                "uncertain": classification.uncertain_outcome,
            }

    def search_with_context(self, query: str, context: str = "") -> Dict[str, Any]:
        """
        Perform a web search with additional context.

        Args:
            query: Search query string
            context: Additional context to guide the search

        Returns:
            Dictionary with search results
        """
        clean_context = self._sanitize_query(context)
        enhanced_query = f"{query} {clean_context}".strip() if clean_context else query
        return self.search(enhanced_query)
