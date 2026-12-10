# tools/document_search_tool.py

from pathlib import Path
from typing import Any, Dict, List

from utils.logger import sanitize_sensitive_data


class DocumentSearchTool:
    """Tool for searching and analyzing local documents within a bounded directory."""

    _EXCLUDED_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules"}
    _RESTRICTED_FILENAMES = {".env", ".pypirc", "id_rsa", "id_ed25519"}
    _RESTRICTED_EXTENSIONS = {".pem", ".key", ".p12", ".pfx"}

    def __init__(self, search_directory: str = "."):
        self.search_directory = Path(search_directory).resolve()
        self.supported_extensions = {
            ".txt",
            ".md",
            ".py",
            ".js",
            ".html",
            ".css",
            ".json",
            ".yaml",
            ".yml",
        }

    def _is_path_allowed(self, target_path: Path) -> bool:
        """Verify target path stays within search_directory and is not a sensitive file."""
        try:
            resolved = target_path.resolve()
        except OSError:
            return False

        if not resolved.is_relative_to(self.search_directory):
            return False

        rel_parts = set(resolved.relative_to(self.search_directory).parts)
        if rel_parts & self._EXCLUDED_DIRS:
            return False

        name_lower = resolved.name.lower()
        if name_lower in self._RESTRICTED_FILENAMES or name_lower.startswith(".env."):
            return False

        if resolved.suffix.lower() in self._RESTRICTED_EXTENSIONS:
            return False

        return True

    def search_files(self, query: str, max_results: int = 10) -> Dict[str, Any]:
        """
        Search for files containing the query string.

        Args:
            query: Search query string
            max_results: Maximum number of results to return

        Returns:
            Dictionary with search results
        """
        results: List[Dict[str, Any]] = []
        if not query or not query.strip():
            return {
                "success": False,
                "error": "Query must not be empty",
                "query": query,
                "results": [],
            }

        query_lower = query.lower()
        bounded_max = max(1, min(int(max_results), 50))

        try:
            for file_path in self.search_directory.rglob("*"):
                if not file_path.is_file():
                    continue
                if file_path.suffix not in self.supported_extensions:
                    continue
                if not self._is_path_allowed(file_path):
                    continue

                try:
                    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                        content = f.read()

                    if query_lower in content.lower():
                        matches = self._find_context(content, query_lower)
                        results.append(
                            {
                                "file_path": str(
                                    file_path.resolve().relative_to(
                                        self.search_directory
                                    )
                                ),
                                "file_name": file_path.name,
                                "matches": len(matches),
                                "context": matches[:3],
                            }
                        )

                        if len(results) >= bounded_max:
                            break
                except OSError:
                    continue

            return {
                "success": True,
                "query": query,
                "results": results,
                "result_count": len(results),
            }

        except Exception as e:
            return {
                "success": False,
                "error": sanitize_sensitive_data(str(e)),
                "query": query,
                "results": [],
            }

    def _find_context(
        self, content: str, query: str, context_size: int = 100
    ) -> List[str]:
        """Find context around query matches."""
        matches: List[str] = []
        index = 0
        content_lower = content.lower()

        while index < len(content_lower):
            found_index = content_lower.find(query, index)
            if found_index == -1:
                break

            start = max(0, found_index - context_size)
            end = min(len(content), found_index + len(query) + context_size)
            context = content[start:end]

            matches.append(f"...{context}...")
            index = found_index + len(query)

        return matches

    def search_by_extension(self, query: str, extensions: List[str]) -> Dict[str, Any]:
        """
        Search for files with specific extensions.

        Args:
            query: Search query string
            extensions: List of file extensions to search

        Returns:
            Dictionary with search results
        """
        original_extensions = self.supported_extensions
        self.supported_extensions = set(extensions) - self._RESTRICTED_EXTENSIONS
        try:
            return self.search_files(query)
        finally:
            self.supported_extensions = original_extensions

    def get_file_content(self, file_path: str) -> Dict[str, Any]:
        """
        Get the content of a specific file within the allowed search directory.

        Args:
            file_path: Path to the file

        Returns:
            Dictionary with file content
        """
        try:
            candidate = Path(file_path)
            if not candidate.is_absolute():
                candidate = self.search_directory / candidate

            if not self._is_path_allowed(candidate):
                return {
                    "success": False,
                    "error": "Access denied: path is outside allowed directory or restricted",
                    "content": None,
                }

            resolved = candidate.resolve()
            if not resolved.exists() or not resolved.is_file():
                return {
                    "success": False,
                    "error": "File not found",
                    "content": None,
                }

            with open(resolved, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()

            return {
                "success": True,
                "file_path": file_path,
                "content": content,
                "size": len(content),
            }

        except Exception as e:
            return {
                "success": False,
                "error": sanitize_sensitive_data(str(e)),
                "content": None,
            }
