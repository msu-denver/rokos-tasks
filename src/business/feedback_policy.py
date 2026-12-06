"""
File: feedback_policy.py
Description: Filters player-visible grading feedback by difficulty,
    preventing restricted grading details from reaching the browser.
Author(s): Steph Rivera
"""

from dataclasses import dataclass

from src.business.difficulty import Difficulty
from src.business.grading_service import Verdict

DETAILED_TIERS = frozenset({"beginner", "easy", "medium"})


@dataclass(frozen=True)
class FeedbackPolicy:
    """Control which grading details a player may receive."""

    show_details: bool

    @classmethod
    def for_tier(cls, difficulty: Difficulty) -> "FeedbackPolicy":
        """Create the feedback policy for the run's difficulty."""
        return cls(show_details=difficulty.value in DETAILED_TIERS)

    def serialize(self, verdict: Verdict) -> dict:
        """Return only the verdict fields permitted for the player."""
        feedback = {
            "passed": verdict.passed,
            "heading": verdict.heading,
            "kind": verdict.kind,
            "reason": verdict.reason,
        }

        if self.show_details:
            feedback.update(
                {
                    "turn": verdict.turn,
                    "inputs": list(verdict.inputs),
                    "last_screen": verdict.last_screen,
                    "traceback": verdict.traceback,
                }
            )
        elif not verdict.passed and verdict.kind == "crashed":
            feedback["traceback"] = verdict.traceback

        return feedback
