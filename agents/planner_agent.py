# agents/planner_agent.py

from typing import Optional

from .agent_base import AgentBase


class PlannerAgent(AgentBase):
    """Agent responsible for task decomposition and execution planning."""

    def __init__(self, max_retries: int = 3, verbose: bool = True):
        super().__init__(name="PlannerAgent", max_retries=max_retries, verbose=verbose)

    def execute(self, task_description: str, context: Optional[str] = None) -> str:
        """
        Understand the user task and create an execution plan.

        Args:
            task_description: The user's task or goal
            context: Additional context about the task (optional)

        Returns:
            A structured execution plan with steps
        """
        clean_task = self.validate_text_input(task_description, "task_description")
        clean_context = self.validate_text_input(context, "context", allow_empty=True)

        system_message = (
            "You are an expert project planner who breaks down complex tasks into clear, "
            "actionable steps. You analyze requirements and create structured execution plans."
        )

        user_content = f"Create a detailed execution plan for the following task:\n\nTask: {clean_task}\n\n"

        if clean_context:
            user_content += f"Additional Context:\n{clean_context}\n\n"

        user_content += """Please provide:
1. A clear understanding of the task
2. A breakdown of the work into 3-7 logical steps
3. Dependencies between steps (if any)
4. Required information or resources for each step
5. Expected deliverables

Format your response as a structured plan with numbered steps."""

        messages = [
            {"role": "system", "content": system_message},
            {"role": "user", "content": user_content},
        ]

        return self.call_openai(messages, max_tokens=1500)
