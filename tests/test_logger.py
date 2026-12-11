# tests/test_logger.py

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from utils.logger import (
    configure_logger,
    log_structured_event,
    logger,
    sanitize_mapping,
    sanitize_sensitive_data,
)


class TestLoggerInfrastructure(unittest.TestCase):
    """Tests for independent Loguru logging, secret redaction, and error handling."""

    def test_sanitize_sensitive_data_redacts_tokens_passwords_and_urls(self):
        """API keys, GitHub tokens, passwords, and URL credentials must be redacted."""
        sample = (
            "OPENAI_API_KEY=sk-proj-1234567890abcdef "
            "password=SuperSecretPass "
            "https://user:topsecret@example.com/repo "
            "Bearer abc.def.ghi "
            "github_pat_1234567890abcdefghijkl"
        )
        cleaned = sanitize_sensitive_data(sample)
        self.assertNotIn("sk-proj-1234567890abcdef", cleaned)
        self.assertNotIn("SuperSecretPass", cleaned)
        self.assertNotIn("topsecret", cleaned)
        self.assertNotIn("abc.def.ghi", cleaned)
        self.assertNotIn("github_pat_1234567890abcdefghijkl", cleaned)
        self.assertIn("[REDACTED]", cleaned)

    def test_sanitize_mapping_redacts_nested_secret_keys(self):
        """Nested dictionaries containing sensitive keys or values must be sanitized."""
        payload = {
            "username": "alice",
            "password": "my-password",
            "nested": {"api_key": "12345", "note": "Bearer secret_tok_999"},
        }
        cleaned = sanitize_mapping(payload)
        self.assertEqual(cleaned["username"], "alice")
        self.assertEqual(cleaned["password"], "[REDACTED]")
        self.assertEqual(cleaned["nested"]["api_key"], "[REDACTED]")
        self.assertNotIn("secret_tok_999", cleaned["nested"]["note"])

    def test_rotating_file_sink_and_structured_logging_redact_secrets(self):
        """Log messages written to rotating file sink must be automatically redacted."""
        with tempfile.TemporaryDirectory() as tmpdir:
            configure_logger(log_dir=tmpdir, log_file="test_agentforge.log")
            logger.info("Connecting with sk-live-secret-token-123456")
            log_structured_event(
                "auth_attempt",
                "User login with PASSWORD=hidden_pw",
                username="alice",
                token="raw-token",
            )
            log_path = os.path.join(tmpdir, "test_agentforge.log")
            self.assertTrue(os.path.exists(log_path))
            content = open(log_path, encoding="utf-8").read()
            self.assertNotIn("sk-live-secret-token-123456", content)
            self.assertNotIn("hidden_pw", content)
            self.assertNotIn("raw-token", content)
            self.assertIn("auth_attempt", content)

        configure_logger()

    def test_configure_logger_handles_unwritable_directory_gracefully(self):
        """Unwritable log directories must fall back to stdout without raising."""
        with patch(
            "utils.logger.os.makedirs", side_effect=OSError("Permission denied")
        ):
            configure_logger(log_dir="/nonexistent_readonly_dir")
        configure_logger()


if __name__ == "__main__":
    unittest.main()
