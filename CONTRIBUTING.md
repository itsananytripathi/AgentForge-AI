# Contributing to AgentForge-AI

Thank you for your interest in contributing to **AgentForge-AI**! This document provides guidelines and instructions for contributing to the project.

## Code of Conduct

By participating in this project, you agree to abide by our [Code of Conduct](CODE_OF_CONDUCT.md).

## How to Contribute

### Reporting Bugs

Before creating bug reports, please check existing issues to avoid duplicates. Include:
- A descriptive title
- Steps to reproduce the issue
- Expected vs. actual behavior
- Environment details (Python version, OS, package versions)
- Relevant sanitized error messages or logs (never include API keys)

### Pull Requests

1. **Fork & Clone**
   ```bash
   git clone https://github.com/your-username/AgentForge-AI.git
   cd AgentForge-AI
   ```

2. **Create a Branch**
   ```bash
   git checkout -b feature/your-feature-name
   ```

3. **Develop & Validate**
   - Follow PEP 8, `black`, `isort` (`profile = "black"`), `flake8`, and `mypy`
   - Ensure new code aligns with the five engineering pillars (**Safety**, **Security**, **Experience**, **Compliance**, **Efficiency**)
   - Run the test suite (including persistence, auth/RBAC, and Playwright UI tests): `pytest tests/ -v`

4. **Commit & Open a PR**
   Use conventional commits (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`) and submit a pull request against `main` at [https://github.com/itsananytripathi/AgentForge-AI](https://github.com/itsananytripathi/AgentForge-AI).

## Development Setup

```bash
git clone https://github.com/itsananytripathi/AgentForge-AI.git
cd AgentForge-AI
python3 -m venv venv
source venv/bin/activate
pip install -e ".[dev]"
cp env.example .env
streamlit run app.py
```

## Coding Standards

- Inherit new agents from `AgentBase` (`agents/agent_base.py`), validate inputs via `validate_text_input()`, and use `call_openai()`.
- Register new agents in `AgentManager` (`agents/__init__.py`) and new tools in `ToolManager` (`tools/tool_manager.py`) with `sensitive=True` if human approval is required.
- Never log raw secrets or bypass `sanitize_sensitive_data()`.

## License

By contributing, you agree that your contributions will be licensed under the MIT License ([LICENSE](LICENSE)).

## Maintainer

- **Anany Tripathi** (Project Owner, Creator & Maintainer) — [https://github.com/itsananytripathi](https://github.com/itsananytripathi) ([anany.tripathivns@gmail.com](mailto:anany.tripathivns@gmail.com))
