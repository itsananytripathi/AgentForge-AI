# agents/research_agent.py

from typing import Optional

from .agent_base import AgentBase


class ResearchAgent(AgentBase):
    """Agent responsible for collecting and synthesizing structured research notes."""

    def __init__(self, max_retries: int = 3, verbose: bool = True):
        super().__init__(name="ResearchAgent", max_retries=max_retries, verbose=verbose)

    def execute(
        self,
        topic: str,
        plan: Optional[str] = None,
        context: Optional[str] = None,
    ) -> str:
        """
        Collect information and generate structured research notes.

        Args:
            topic: The research topic or question
            plan: Execution plan from Planner Agent (optional)
            context: Additional context for research (optional)

        Returns:
            Structured research notes with key findings
        """
        clean_topic = self.validate_text_input(topic, "topic")
        clean_plan = self.validate_text_input(plan, "plan", allow_empty=True)
        clean_context = self.validate_text_input(context, "context", allow_empty=True)

        system_message = (
            "You are an expert researcher who collects, analyzes, and synthesizes "
            "information on any topic. You produce well-structured research notes that "
            "capture key insights, sources, and actionable information."
        )

        user_content = f"Conduct comprehensive research on the following topic:\n\nTopic: {clean_topic}\n\n"

        if clean_plan:
            user_content += f"Execution Plan Context:\n{clean_plan}\n\n"

        if clean_context:
            user_content += f"Additional Context:\n{clean_context}\n\n"

        user_content += """Please provide:
1. Key concepts and definitions
2. Main findings and insights
3. Relevant examples or case studies
4. Important sources or references (if applicable)
5. Gaps or areas requiring further investigation
6. Actionable takeaways

Format your response as structured research notes with clear sections."""

        messages = [
            {"role": "system", "content": system_message},
            {"role": "user", "content": user_content},
        ]

        return self.call_openai(messages, max_tokens=2000)
