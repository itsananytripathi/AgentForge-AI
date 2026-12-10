# tests/test_ui_playwright.py

import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import requests

try:
    from playwright.sync_api import sync_playwright

    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@unittest.skipUnless(
    PLAYWRIGHT_AVAILABLE,
    "Playwright is not installed; install playwright and Chromium to run UI tests.",
)
class TestStreamlitUI(unittest.TestCase):
    """End-to-end headless Chromium UI tests against a live Streamlit server."""

    server_proc: subprocess.Popen[str]
    tmpdir: tempfile.TemporaryDirectory[str]
    base_url: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmpdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(cls.tmpdir.name, "ui_test.db")
        port = _find_free_port()
        cls.base_url = f"http://localhost:{port}"

        env = os.environ.copy()
        env["AGENTFORGE_DB_PATH"] = db_path
        env["AGENTFORGE_MOCK_LLM"] = "1"
        env["STREAMLIT_SERVER_HEADLESS"] = "true"
        env["STREAMLIT_BROWSER_GATHER_USAGE_STATS"] = "false"
        env["NO_PROXY"] = "localhost,127.0.0.1"
        env["no_proxy"] = "localhost,127.0.0.1"

        cls.server_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                "app.py",
                "--server.port",
                str(port),
                "--server.address",
                "localhost",
                "--server.headless",
                "true",
            ],
            cwd=str(Path(__file__).resolve().parent.parent),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        # Wait for Streamlit health endpoint directly (bypassing any HTTP_PROXY)
        session = requests.Session()
        session.trust_env = False
        deadline = time.time() + 30
        while time.time() < deadline:
            try:
                resp = session.get(f"{cls.base_url}/_stcore/health", timeout=1)
                if resp.status_code == 200:
                    return
            except requests.RequestException:
                pass
            time.sleep(0.5)

        cls.tearDownClass()
        raise RuntimeError("Streamlit server did not become healthy within 30 seconds.")

    @classmethod
    def tearDownClass(cls) -> None:
        if getattr(cls, "server_proc", None) is not None:
            cls.server_proc.terminate()
            try:
                cls.server_proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                cls.server_proc.kill()
        if getattr(cls, "tmpdir", None) is not None:
            cls.tmpdir.cleanup()

    def test_auth_workflow_dashboard_and_rbac_flow(self) -> None:
        """Verify admin setup, logout, standard user signup/login, safety gates, workflow run, and audit export."""
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-proxy-server"])
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()
            page.set_default_timeout(15000)

            page.goto(self.base_url, wait_until="networkidle")

            # 1. Initial Admin Setup
            page.get_by_text("Initial Administrator Setup").wait_for()
            page.get_by_label("Admin Username").fill("admin_ui")
            page.get_by_label("Admin Password (min 8 chars)").fill("AdminPass!123")
            page.get_by_label("Confirm Password").fill("AdminPass!123")
            page.get_by_role("button", name="Create Admin Account").click()

            # 2. Verify authenticated Admin session and Admin Console access
            page.get_by_text("Session & Navigation").wait_for()
            page.get_by_text("admin_ui").wait_for()

            # 3. Logout
            page.get_by_role("button", name="Logout").click()
            page.get_by_role("tab", name="Register").wait_for()

            # 4. Register a standard user
            page.get_by_role("tab", name="Register").click()
            page.get_by_label("Choose Username").fill("alice_ui")
            page.get_by_label("Choose Password (min 8 chars)").fill("AlicePass!123")
            page.locator('div[role="tabpanel"]').get_by_label("Confirm Password").fill(
                "AlicePass!123"
            )
            page.get_by_role("button", name="Create Account").click()
            page.get_by_text("Account created. You can now sign in.").wait_for()

            # 5. Sign in as standard user
            page.get_by_role("tab", name="Sign In").click()
            page.get_by_label("Username", exact=True).fill("alice_ui")
            page.get_by_label("Password", exact=True).fill("AlicePass!123")
            page.get_by_role("button", name="Sign In").click()

            page.get_by_text("alice_ui").wait_for()

            # 6. Verify RBAC restriction (Admin Console is not shown to standard user)
            sidebar = page.locator('[data-testid="stSidebar"]')
            self.assertEqual(sidebar.get_by_text("Admin Console").count(), 0)

            # 7. Select Review Task via sidebar selectbox
            sidebar.locator('[data-testid="stSelectbox"]').click()
            page.get_by_role("option", name="Review Task").click()
            page.get_by_role("heading", name="Review Task").wait_for()

            # 8. Test human-in-the-loop safety block when confirmation is unchecked
            confirm_cb = sidebar.get_by_role(
                "checkbox", name="Confirm workflow execution (Human-in-the-Loop)"
            )
            confirm_cb.uncheck(force=True)
            page.get_by_role("button", name="Execute Review Workflow").click()
            page.get_by_text(
                "Please enable execution confirmation in the sidebar first."
            ).wait_for()

            # 9. Re-enable confirmation, test empty input validation error
            confirm_cb.check(force=True)
            page.get_by_role("button", name="Execute Review Workflow").click()
            page.get_by_text("Please enter content to review.").wait_for()

            # 10. Execute full Review Task workflow with mocked LLM response
            page.get_by_label("Enter content to review:").fill(
                "def greet(name: str) -> str:\n    return f'Hello, {name}'"
            )
            page.get_by_role("button", name="Execute Review Workflow").click()

            # Verify dashboard, five-pillar metrics, traces, and audit export
            page.get_by_text("Execution Dashboard").wait_for(timeout=20000)
            page.get_by_text("Five-Pillar Engineering Indicators").wait_for()
            page.get_by_text("Execution Traces").wait_for()

            with page.expect_download() as download_info:
                page.get_by_role(
                    "button", name="Download Compliance Audit Trail (JSON)"
                ).click()
            download = download_info.value
            self.assertTrue(download.suggested_filename.endswith(".json"))

            context.close()
            browser.close()


if __name__ == "__main__":
    unittest.main()
