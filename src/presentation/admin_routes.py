"""
File: admin_routes.py
Description: Administrator-only controls for the LLM budget.
Author(s): Tyler Black
"""

from flask import Blueprint, abort, flash, redirect, render_template, url_for
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from src.business.budget_service import BudgetCapError
from src.business.service_factory import build_budget_service
from src.presentation.forms import BudgetForm

admin_blueprint = Blueprint("admin", __name__, url_prefix="/admin")


@admin_blueprint.route("/budget", methods=["GET", "POST"])
@login_required
def budget() -> Response | tuple[str, int]:
    """Show the LLM spend and caps, or save an admin's new caps.

    Returns:
        The page, or a redirect back to it after a save.
    """
    if not current_user.is_admin:
        abort(404)
    form = BudgetForm()
    service = build_budget_service()
    error = None
    if form.validate_on_submit():
        try:
            service.set_caps(
                total=form.total_usd.data or "",
                daily=form.daily_usd.data or "",
                admin_id=current_user.id,
            )
        except BudgetCapError as exc:
            error = str(exc)
        else:
            flash("Budget saved.")
            return redirect(url_for("admin.budget"))
    status = service.status()
    if not form.is_submitted():
        form.daily_usd.data = f"{status.daily_cap_usd:.2f}"
        form.total_usd.data = f"{status.total_cap_usd:.2f}"
    return (
        render_template(
            "admin/budget.html", form=form, status=status, error=error
        ),
        400 if error else 200,
    )
