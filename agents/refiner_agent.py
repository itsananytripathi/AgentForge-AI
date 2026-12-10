# agents/refiner_agent.py

from typing import Optional

from .agent_base import AgentBase


class RefinerAgent(AgentBase):
    """Agent responsible for applying review feedback and refining deliverables."""

    def __init__(self, max_retries: int = 3, verbose: bool = True):
        super().__init__(name="RefinerAgent", max_retries=max_retries, verbose=verbose)

    def execute(
        self,
        content: str,
        review_feedback: Optional[str] = None,
        task: Optional[str] = None,
    ) -> str:
        """
        Apply review feedback and improve final output.

        Args:
            content: The content to refine
            review_feedback: Feedback from Reviewer Agent (optional)
            task: Original task or requirement (optional)

        Returns:
            Refined and improved content
        """
        clean_content = self.validate_text_input(content, "content")
        clean_feedback = self.validate_text_input(
            review_feedback, "review_feedback", allow_empty=True
        )
        clean_task = self.validate_text_input(task, "task", allow_empty=True)

        system_message = (
            "You are an expert refiner who improves content based on feedback. You apply "
            "constructive criticism to enhance quality, clarity, and completeness while "
            "preserving the original intent."
        )

        user_content = f"Refine the following content:\n\nContent:\n{clean_content}\n\n"

        if clean_feedback:
            user_content += f"Review Feedback:\n{clean_feedback}\n\n"

        if clean_task:
            user_content += f"Original Task:\n{clean_task}\n\n"

        user_content += """Please:
1. Address all issues raised in the review feedback
2. Improve clarity, coherence, and completeness
3. Fix any mistakes or weaknesses identified
4. Enhance overall quality while maintaining original intent
5. Provide the refined version of the content

Format your response as the refined content ready for final delivery."""

        messages = [
            {"role": "system", "content": system_message},
            {"role": "user", "content": user_content},
        ]

        return self.call_openai(messages, temperature=0.5, max_tokens=2500)
