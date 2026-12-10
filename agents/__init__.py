# agents/__init__.py

from typing import Dict

from .agent_base import AgentBase
from .coder_agent import CoderAgent
from .planner_agent import PlannerAgent
from .refiner_agent import RefinerAgent
from .report_agent import ReportAgent
from .research_agent import ResearchAgent
from .reviewer_agent import ReviewerAgent


class AgentManager:
    """Registry and coordinator for specialized AgentForge-AI agents."""

    def __init__(self, max_retries: int = 3, verbose: bool = True):
        self.agents: Dict[str, AgentBase] = {
            "planner": PlannerAgent(max_retries=max_retries, verbose=verbose),
            "research": ResearchAgent(max_retries=max_retries, verbose=verbose),
            "coder": CoderAgent(max_retries=max_retries, verbose=verbose),
            "reviewer": ReviewerAgent(max_retries=max_retries, verbose=verbose),
            "refiner": RefinerAgent(max_retries=max_retries, verbose=verbose),
            "report": ReportAgent(max_retries=max_retries, verbose=verbose),
        }

    def get_agent(self, agent_name: str) -> AgentBase:
        """Retrieve a registered agent by key name."""
        agent = self.agents.get(agent_name)
        if not agent:
            raise ValueError(f"Agent '{agent_name}' not found.")
        return agent
