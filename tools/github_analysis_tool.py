# tools/github_analysis_tool.py

import re
from typing import Any, Dict, List, Optional, Union

import requests

from resilience.retry import classify_exception
from utils.logger import sanitize_sensitive_data


class GitHubAnalysisTool:
    """Tool for analyzing public or token-authorized GitHub repositories safely."""

    _REPO_URL_PATTERN = re.compile(
        r"^https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$"
    )

    def __init__(self, api_token: Optional[str] = None):
        self.api_token = api_token
        self.api_base = "https://api.github.com"
        self.headers: Dict[str, str] = {}
        if api_token:
            self.headers["Authorization"] = f"token {api_token}"

    def analyze_repository(
        self, repo_url: str, timeout: float = 10.0
    ) -> Dict[str, Any]:
        """
        Analyze a GitHub repository.

        Args:
            repo_url: GitHub repository URL
            timeout: HTTP request timeout per API call in seconds

        Returns:
            Dictionary with repository analysis
        """
        try:
            match = self._REPO_URL_PATTERN.match(repo_url.strip())
            if not match:
                return {
                    "success": False,
                    "error": "Invalid GitHub repository URL",
                    "analysis": None,
                    "retryable": False,
                }

            owner, repo = match.groups()
            if ".." in owner or ".." in repo:
                return {
                    "success": False,
                    "error": "Invalid GitHub repository URL",
                    "analysis": None,
                    "retryable": False,
                }

            repo_info = self._get_repo_info(owner, repo, timeout=timeout)
            if not repo_info["success"]:
                return repo_info

            languages = self._get_repo_languages(owner, repo, timeout=timeout)
            commits = self._get_recent_commits(owner, repo, timeout=timeout)
            contributors = self._get_contributors(owner, repo, timeout=timeout)

            repo_data = repo_info["data"]
            return {
                "success": True,
                "repository": repo_url,
                "name": repo_data["name"],
                "description": repo_data.get("description", ""),
                "stars": repo_data["stargazers_count"],
                "forks": repo_data["forks_count"],
                "open_issues": repo_data["open_issues_count"],
                "created_at": repo_data["created_at"],
                "updated_at": repo_data["updated_at"],
                "language": repo_data["language"],
                "languages": languages,
                "recent_commits": commits,
                "contributors": contributors,
                "size": repo_data["size"],
            }

        except Exception as e:
            classification = classify_exception(e)
            return {
                "success": False,
                "error": sanitize_sensitive_data(str(e)),
                "analysis": None,
                "error_category": classification.category.value,
                "retryable": classification.retryable,
                "retry_after_seconds": classification.retry_after_seconds,
                "status_code": classification.status_code,
                "uncertain": classification.uncertain_outcome,
            }

    def _get_repo_info(
        self, owner: str, repo: str, timeout: float = 10.0
    ) -> Dict[str, Any]:
        """Get basic repository information."""
        try:
            url = f"{self.api_base}/repos/{owner}/{repo}"
            response = requests.get(url, headers=self.headers, timeout=timeout)
            response.raise_for_status()
            return {"success": True, "data": response.json()}
        except Exception as e:
            classification = classify_exception(e)
            return {
                "success": False,
                "error": sanitize_sensitive_data(str(e)),
                "data": None,
                "error_category": classification.category.value,
                "retryable": classification.retryable,
                "retry_after_seconds": classification.retry_after_seconds,
                "status_code": classification.status_code,
                "uncertain": classification.uncertain_outcome,
            }

    def _get_repo_languages(
        self, owner: str, repo: str, timeout: float = 10.0
    ) -> Dict[str, int]:
        """Get repository languages."""
        try:
            url = f"{self.api_base}/repos/{owner}/{repo}/languages"
            response = requests.get(url, headers=self.headers, timeout=timeout)
            response.raise_for_status()
            data: Dict[str, int] = response.json()
            return data
        except Exception:
            return {}

    def _get_recent_commits(
        self, owner: str, repo: str, count: int = 5, timeout: float = 10.0
    ) -> List[Dict[str, Any]]:
        """Get recent commits."""
        try:
            url = f"{self.api_base}/repos/{owner}/{repo}/commits?per_page={count}"
            response = requests.get(url, headers=self.headers, timeout=timeout)
            response.raise_for_status()
            commits = response.json()
            return [
                {
                    "sha": commit["sha"][:7],
                    "message": commit["commit"]["message"],
                    "author": commit["commit"]["author"]["name"],
                    "date": commit["commit"]["author"]["date"],
                }
                for commit in commits
            ]
        except Exception:
            return []

    def _get_contributors(
        self, owner: str, repo: str, count: int = 10, timeout: float = 10.0
    ) -> List[Dict[str, Any]]:
        """Get repository contributors."""
        try:
            url = f"{self.api_base}/repos/{owner}/{repo}/contributors?per_page={count}"
            response = requests.get(url, headers=self.headers, timeout=timeout)
            response.raise_for_status()
            contributors = response.json()
            return [
                {
                    "login": contributor["login"],
                    "contributions": contributor["contributions"],
                }
                for contributor in contributors
            ]
        except Exception:
            return []

    def search_repositories(
        self,
        query: str,
        sort: str = "stars",
        order: str = "desc",
        per_page: int = 10,
        timeout: float = 10.0,
    ) -> Dict[str, Any]:
        """
        Search for GitHub repositories.

        Args:
            query: Search query
            sort: Sort field (stars, forks, updated)
            order: Sort order (asc, desc)
            per_page: Number of results per page
            timeout: HTTP request timeout in seconds

        Returns:
            Dictionary with search results
        """
        if not query or not query.strip():
            return {
                "success": False,
                "error": "Query must not be empty",
                "repositories": [],
                "retryable": False,
            }

        try:
            url = f"{self.api_base}/search/repositories"
            params: Dict[str, Union[str, int]] = {
                "q": query.strip(),
                "sort": sort,
                "order": order,
                "per_page": max(1, min(int(per_page), 50)),
            }
            response = requests.get(
                url, headers=self.headers, params=params, timeout=timeout
            )
            response.raise_for_status()

            data = response.json()
            repositories = []

            for repo in data.get("items", []):
                repositories.append(
                    {
                        "name": repo["name"],
                        "full_name": repo["full_name"],
                        "description": repo.get("description", ""),
                        "stars": repo["stargazers_count"],
                        "forks": repo["forks_count"],
                        "language": repo.get("language", ""),
                        "url": repo["html_url"],
                    }
                )

            return {
                "success": True,
                "query": query,
                "repositories": repositories,
                "total_count": data.get("total_count", 0),
            }

        except Exception as e:
            classification = classify_exception(e)
            return {
                "success": False,
                "error": sanitize_sensitive_data(str(e)),
                "repositories": [],
                "error_category": classification.category.value,
                "retryable": classification.retryable,
                "retry_after_seconds": classification.retry_after_seconds,
                "status_code": classification.status_code,
                "uncertain": classification.uncertain_outcome,
            }
