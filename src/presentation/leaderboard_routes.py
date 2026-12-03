"""
File: leaderboard_routes.py
Description: Leaderboard blueprint: the public page of top scores (US9).
Author(s): Richard Hall
"""

from flask import Blueprint, render_template

from src.business.service_factory import build_leaderboard_service

leaderboard_blueprint = Blueprint("leaderboard", __name__)


@leaderboard_blueprint.get("/leaderboard")
def leaderboard() -> str:
    """Show the top scores overall and per tier, logged in or not."""
    overall, *tiers = build_leaderboard_service().boards()
    return render_template("leaderboard.html", overall=overall, tiers=tiers)
