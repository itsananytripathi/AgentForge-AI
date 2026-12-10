# agents/report_agent.py

from typing import Optional

from .agent_base import AgentBase


class ReportAgent(AgentBase):
    """Agent responsible for synthesizing workflow outputs into a structured final report."""

    def __init__(self, max_retries: int = 3, verbose: bool = True):
        super().__init__(name="ReportAgent", max_retries=max_retries, verbose=verbose)

    def execute(
        self,
        task: str,
        plan: Optional[str] = None,
        research_notes: Optional[str] = None,
        output: Optional[str] = None,
        review: Optional[str] = None,
    ) -> str:
        """
        Generate final summary and structured report.

        Args:
            task: Original task or requirement
            plan: Execution plan from Planner Agent (optional)
            research_notes: Research context from Research Agent (optional)
            output: Final output from the workflow (optional)
            review: Review feedback (optional)

        Returns:
            Structured final report
        """
        clean_task = self.validate_text_input(task, "task")
        clean_plan = self.validate_text_input(plan, "plan", allow_empty=True)
        clean_research = self.validate_text_input(
            research_notes, "research_notes", allow_empty=True
        )
        clean_output = self.validate_text_input(output, "output", allow_empty=True)
        clean_review = self.validate_text_input(review, "review", allow_empty=True)

        system_message = (
            "You are an expert report writer who synthesizes information into clear, "
            "comprehensive, and actionable reports. You structure information logically "
            "and highlight key insights and outcomes."
        )

        user_content = (
            f"Generate a final report for the following task:\n\nTask: {clean_task}\n\n"
        )

        if clean_plan:
            user_content += f"Execution Plan:\n{clean_plan}\n\n"

        if clean_research:
            user_content += f"Research Notes:\n{clean_research}\n\n"

        if clean_output:
            user_content += f"Final Output:\n{clean_output}\n\n"

        if clean_review:
            user_content += f"Review Summary:\n{clean_review}\n\n"

        user_content += """Please provide a structured report including:
1. Executive Summary
2. Task Overview
3. Methodology/Approach
4. Key Findings or Results
5. Deliverables
6. Recommendations or Next Steps
7. Conclusion

Format your response as a professional report with clear sections."""

        messages = [
            {"role": "system", "content": system_message},
            {"role": "user", "content": user_content},
        ]

        return self.call_openai(messages, max_tokens=2000)
