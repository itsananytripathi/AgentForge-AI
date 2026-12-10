# agents/reviewer_agent.py

import re
from typing import Any, Dict, Optional

from .agent_base import AgentBase


class ReviewerAgent(AgentBase):
    """Agent responsible for reviewing outputs and computing quantitative quality and pillar metrics."""

    def __init__(self, max_retries: int = 3, verbose: bool = True):
        super().__init__(name="ReviewerAgent", max_retries=max_retries, verbose=verbose)

    def execute(
        self,
        content: str,
        task: Optional[str] = None,
        criteria: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Review outputs, detect mistakes, and suggest improvements with evaluation scores.

        Args:
            content: The content to review (code, text, research, etc.)
            task: Original task or requirement (optional)
            criteria: Specific review criteria (optional)

        Returns:
            Dictionary with 'review' and 'evaluation_scores'
        """
        clean_content = self.validate_text_input(content, "content")
        clean_task = self.validate_text_input(task, "task", allow_empty=True)
        clean_criteria = self.validate_text_input(
            criteria, "criteria", allow_empty=True
        )

        system_message = (
            "You are an expert reviewer who critically analyzes outputs for quality, "
            "accuracy, completeness, and adherence to requirements. You provide constructive "
            "feedback and actionable improvement suggestions with quantitative evaluation scores."
        )

        user_content = f"Review the following content:\n\nContent:\n{clean_content}\n\n"

        if clean_task:
            user_content += f"Original Task:\n{clean_task}\n\n"

        if clean_criteria:
            user_content += f"Review Criteria:\n{clean_criteria}\n\n"

        user_content += """Please provide:
1. Overall assessment (strengths and weaknesses)
2. Specific issues or mistakes found
3. Areas that need improvement
4. Suggestions for enhancement
5. Rating of quality (1-10 scale)
6. Whether the content meets requirements

IMPORTANT: At the end of your review, provide the following evaluation scores in this exact format:

ACCURACY_SCORE: [score from 0.0 to 1.0]
COMPLETENESS_SCORE: [score from 0.0 to 1.0]
CONFIDENCE_SCORE: [score from 0.0 to 1.0]

Format your response as a structured review with clear sections."""

        messages = [
            {"role": "system", "content": system_message},
            {"role": "user", "content": user_content},
        ]

        review = self.call_openai(messages, max_tokens=1500)
        evaluation_scores = self._extract_evaluation_scores(review)

        return {
            "review": review,
            "evaluation_scores": evaluation_scores,
        }

    def _extract_evaluation_scores(self, review_text: Any) -> Dict[str, float]:
        """Extract evaluation scores from review text, clamped to [0.0, 1.0]."""
        text = (
            review_text.content
            if hasattr(review_text, "content")
            else str(review_text or "")
        )
        scores = {
            "accuracy_score": 0.0,
            "completeness_score": 0.0,
            "confidence_score": 0.0,
        }

        patterns = {
            "accuracy_score": r"ACCURACY_SCORE:\s*([0-9]+(?:\.[0-9]+)?)",
            "completeness_score": r"COMPLETENESS_SCORE:\s*([0-9]+(?:\.[0-9]+)?)",
            "confidence_score": r"CONFIDENCE_SCORE:\s*([0-9]+(?:\.[0-9]+)?)",
        }

        for key, pattern in patterns.items():
            match = re.search(pattern, text, re.IGNORECASE)
            if match:
                val = float(match.group(1))
                scores[key] = max(0.0, min(1.0, val))

        return scores

    @staticmethod
    def evaluate_workflow_pillars(
        workflow_summary: Dict[str, Any],
        safety_checks: Optional[Dict[str, Any]] = None,
        security_checks: Optional[Dict[str, Any]] = None,
        tool_metrics: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Compute measurable five-pillar indicators from runtime workflow telemetry."""
        safety = safety_checks or {}
        security = security_checks or {}
        tools = tool_metrics or {}

        agent_count = int(workflow_summary.get("agent_count", 0))
        success_count = int(workflow_summary.get("successful_executions", 0))
        total_duration = float(workflow_summary.get("total_duration") or 0.0)
        traces_with_timestamps = int(
            workflow_summary.get("traces_with_timestamps", agent_count)
        )

        total_tool_calls = int(tools.get("total_calls", 0))
        cache_hits = int(tools.get("cache_hits", 0))

        return {
            "safety": {
                "human_approval_confirmed": bool(
                    safety.get("human_approval_confirmed", False)
                ),
                "blocked_unsafe_calls": int(safety.get("blocked_unsafe_calls", 0)),
                "input_validation_passed": bool(
                    safety.get("input_validation_passed", True)
                ),
            },
            "security": {
                "secret_redaction_active": bool(
                    security.get("secret_redaction_active", True)
                ),
                "path_boundary_enforced": bool(
                    security.get("path_boundary_enforced", True)
                ),
                "blocked_security_violations": int(
                    security.get("blocked_security_violations", 0)
                ),
            },
            "experience": {
                "steps_completed": success_count,
                "total_steps": agent_count,
                "completion_ratio": round(success_count / max(agent_count, 1), 3),
            },
            "compliance": {
                "audit_trail_available": bool(workflow_summary.get("workflow_id")),
                "trace_completeness_ratio": round(
                    traces_with_timestamps / max(agent_count, 1), 3
                ),
                "audit_event_count": int(workflow_summary.get("audit_event_count", 0)),
            },
            "efficiency": {
                "total_duration_seconds": round(total_duration, 4),
                "avg_step_duration_seconds": round(
                    total_duration / max(agent_count, 1), 4
                ),
                "tool_cache_hits": cache_hits,
                "tool_cache_hit_rate": (
                    round(cache_hits / max(total_tool_calls, 1), 3)
                    if total_tool_calls > 0
                    else 0.0
                ),
            },
        }
