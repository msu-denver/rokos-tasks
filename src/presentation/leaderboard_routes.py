"""
File: leaderboard_routes.py
Description: Leaderboard blueprint: the public page of top scores (US9).
Author(s): Richard Hall
"""

from flask import Blueprint, render_template, request
from flask_login import current_user

from src.business.service_factory import build_leaderboard_service

leaderboard_blueprint = Blueprint("leaderboard", __name__)

# Run ids are 32-bit; a larger number can't be looked up at all.
MAX_RUN_ID = 2**31 - 1


def _run_id(value: str) -> int:
    """Parse ``?run=``, refusing a number no run can have.

    Raises:
        ValueError: If the value isn't a possible run id. ``request.args``
            turns that into "no run given".
    """
    run_id = int(value)
    if not 0 < run_id <= MAX_RUN_ID:
        raise ValueError(value)
    return run_id


@leaderboard_blueprint.get("/leaderboard")
def leaderboard() -> str:
    """Show the top scores overall and per tier, logged in or not.

    ``?run=<id>`` (from the victory screen) highlights that run when it
    is the logged-in player's own won run. Any other value is ignored.
    """
    run_id = request.args.get("run", type=_run_id)
    user_id = current_user.id if current_user.is_authenticated else None
    overall, *tiers = build_leaderboard_service().boards(user_id, run_id)
    return render_template("leaderboard.html", overall=overall, tiers=tiers)
