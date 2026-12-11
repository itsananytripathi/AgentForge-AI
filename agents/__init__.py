# agents/__init__.py

from typing import Dict, Optional

from resilience import CircuitBreakerRegistry, ResilienceConfig

from .agent_base import AgentBase
from .coder_agent import CoderAgent
from .planner_agent import PlannerAgent
from .refiner_agent import RefinerAgent
from .report_agent import ReportAgent
from .research_agent import ResearchAgent
from .reviewer_agent import ReviewerAgent


class AgentManager:
    """Registry and coordinator for specialized AgentForge-AI agents with shared resilience."""

    def __init__(
        self,
        max_retries: int = 3,
        verbose: bool = True,
        circuit_registry: Optional[CircuitBreakerRegistry] = None,
        resilience_config: Optional[ResilienceConfig] = None,
    ):
        self.resilience_config = resilience_config or ResilienceConfig.from_env()
        self.circuit_registry = circuit_registry or CircuitBreakerRegistry()
        openai_breaker = self.circuit_registry.get_or_create(
            "openai", self.resilience_config.get_breaker_config("openai")
        )
        self.agents: Dict[str, AgentBase] = {
            "planner": PlannerAgent(max_retries=max_retries, verbose=verbose),
            "research": ResearchAgent(max_retries=max_retries, verbose=verbose),
            "coder": CoderAgent(max_retries=max_retries, verbose=verbose),
            "reviewer": ReviewerAgent(max_retries=max_retries, verbose=verbose),
            "refiner": RefinerAgent(max_retries=max_retries, verbose=verbose),
            "report": ReportAgent(max_retries=max_retries, verbose=verbose),
        }
        for agent in self.agents.values():
            agent.circuit_breaker = openai_breaker

    def get_agent(self, agent_name: str) -> AgentBase:
        """Retrieve a registered agent by key name."""
        agent = self.agents.get(agent_name)
        if not agent:
            raise ValueError(f"Agent '{agent_name}' not found.")
        return agent
