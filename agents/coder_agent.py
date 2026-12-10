# agents/coder_agent.py

from typing import Optional

from .agent_base import AgentBase


class CoderAgent(AgentBase):
    """Agent responsible for generating code implementations and examples."""

    def __init__(self, max_retries: int = 3, verbose: bool = True):
        super().__init__(name="CoderAgent", max_retries=max_retries, verbose=verbose)

    def execute(
        self,
        task: str,
        plan: Optional[str] = None,
        research_notes: Optional[str] = None,
        language: str = "python",
    ) -> str:
        """
        Generate code and produce implementation drafts.

        Args:
            task: The coding task or requirement
            plan: Execution plan from Planner Agent (optional)
            research_notes: Research context from Research Agent (optional)
            language: Programming language (default: python)

        Returns:
            Code implementation with explanations
        """
        clean_task = self.validate_text_input(task, "task")
        clean_plan = self.validate_text_input(plan, "plan", allow_empty=True)
        clean_research = self.validate_text_input(
            research_notes, "research_notes", allow_empty=True
        )
        clean_language = self.validate_text_input(language, "language", max_length=40)

        system_message = (
            f"You are an expert software engineer who writes clean, efficient, and "
            f"well-documented code in {clean_language}. You follow best practices and "
            "produce production-ready implementations."
        )

        user_content = (
            f"Generate code for the following task:\n\nTask: {clean_task}\n\n"
        )
        user_content += f"Programming Language: {clean_language}\n\n"

        if clean_plan:
            user_content += f"Execution Plan:\n{clean_plan}\n\n"

        if clean_research:
            user_content += f"Research Context:\n{clean_research}\n\n"

        user_content += """Please provide:
1. Complete, runnable code implementation
2. Clear comments explaining key logic
3. Usage examples or test cases
4. Dependencies or requirements (if any)
5. Brief explanation of the approach taken

Format your response with code blocks and clear explanations."""

        messages = [
            {"role": "system", "content": system_message},
            {"role": "user", "content": user_content},
        ]

        return self.call_openai(messages, max_tokens=2500)
