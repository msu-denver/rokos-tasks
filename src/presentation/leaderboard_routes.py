"""
File: leaderboard_routes.py
Description: Leaderboard blueprint: the public page of top scores (US9).
Author(s): Richard Hall
"""

from flask import Blueprint, render_template, request
from flask_login import current_user

from src.business.service_factory import build_leaderboard_service

leaderboard_blueprint = Blueprint("leaderboard", __name__)


@leaderboard_blueprint.get("/leaderboard")
def leaderboard() -> str:
    """Show the top scores overall and per tier, logged in or not.

    ``?run=<id>`` (from the victory screen) highlights that run when it
    is the logged-in player's own won run. Any other value is ignored.
    """
    run_id = request.args.get("run", type=int)
    user_id = current_user.id if current_user.is_authenticated else None
    overall, *tiers = build_leaderboard_service().boards(user_id, run_id)
    return render_template("leaderboard.html", overall=overall, tiers=tiers)
