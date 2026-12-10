# Third-Party Notices and Inherited Component Provenance

AgentForge-AI is created, owned, and maintained by **Anany Tripathi**. While the specialized general-purpose agents (`planner_agent.py`, `research_agent.py`, `coder_agent.py`, `reviewer_agent.py`, `report_agent.py`), `memory/`, `tools/`, `tracking/`, `tests/`, `examples/`, containerization, CI/CD, and five-pillar engineering controls were independently developed by Anany Tripathi, select foundational files originated from or were adapted from the MIT-licensed project **Multi-Agent-AI-App**.

## Inherited / Adapted Components

- `agents/agent_base.py` — Base class structure and OpenAI retry pattern inherited from `Multi-Agent-AI-App`, enhanced with input validation, secret-safe logging, and response normalization.
- `utils/logger.py` — Base `loguru` configuration inherited from `Multi-Agent-AI-App`, enhanced with secret redaction filtering.
- `agents/__init__.py`, `agents/refiner_agent.py`, `app.py` — Substantially rewritten and redesigned for AgentForge-AI from the initial v1.0.0 structural pattern.
- `.gitignore`, `env.example`, `logo.png`, `CODE_OF_CONDUCT.md` — Initial repository configuration/template files (with `CODE_OF_CONDUCT.md` adapted from Contributor Covenant v2.0).

## Verbatim MIT License Notice (Multi-Agent-AI-App)

Original repository: https://github.com/GURPREETKAURJETHRA/Multi-Agent-AI-App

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
