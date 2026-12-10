# Third-Party License Notices

**AgentForge-AI** is created, owned, and maintained by **Anany Tripathi**.

All core platform modules—including the specialized agents (`agents/planner_agent.py`, `agents/research_agent.py`, `agents/coder_agent.py`, `agents/reviewer_agent.py`, `agents/refiner_agent.py`, `agents/report_agent.py`), `agents/__init__.py`, `app.py`, `auth/`, `memory/` (including SQLite persistence and migrations), `tools/`, `tracking/`, `tests/`, `examples/`, Docker/CI configurations, and five-pillar engineering controls—were independently developed or independently rewritten by **Anany Tripathi**.

The third-party notices below apply solely to the specific components that retain adapted or inherited portions of upstream MIT-licensed material.

## Components Subject to Upstream MIT Notice

- `agents/agent_base.py` — Core `AgentBase` class structure and retry loop adapted from `Multi-Agent-AI-App` (extended by Anany Tripathi with input validation, prompt-injection screening, secret-safe logging, and response normalization).
- `utils/logger.py` — Base `loguru` stream and rotating-file configuration adapted from `Multi-Agent-AI-App` (extended by Anany Tripathi with automatic secret redaction).
- `logo.png` — Static image asset retained from the initial repository.

## Original MIT License Notice

Source: https://github.com/GURPREETKAURJETHRA/Multi-Agent-AI-App

```text
MIT License

Copyright (c) 2025 Gurpreet Kaur

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
