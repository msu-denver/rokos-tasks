"""
File: game_routes.py
Description: Game blueprint providing player interaction and campaign routes.
Author(s): Tyler Black, Richard Hall, Steph Rivera, Cameron Greeson
"""

import logging
from http import HTTPStatus

from flask import (
    Blueprint,
    abort,
    current_app,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required
from werkzeug.wrappers import Response

from src.business.campaign_selector import NoCampaignAvailableError
from src.business.dialogue_service import (
    DialogueHistory,
    event_for_verdict,
)
from src.business.difficulty import Difficulty, keys_turns_per_second
from src.business.feedback_policy import FeedbackPolicy
from src.business.game_service import (
    STAGE_TIMEOUT,
    ActiveRunExistsError,
    GameService,
    RunNotFoundError,
    StaleSubmitError,
)
from src.business.grading_service import (
    InvalidCodeError,
    RunFinishedError,
    StageNotGradableError,
)
from src.business.runner_client import (
    CheckScriptBrokenError,
    RunnerUnavailableError,
)
from src.business.service_factory import (
    build_dialogue_service,
    build_game_service,
)

game_blueprint = Blueprint("game", __name__)
logger = logging.getLogger(__name__)

UNAVAILABLE = "Grading is unavailable. This submit didn't count."
STALE = "This page is out of date."

DIALOGUE_SESSION_KEY = "overlord_dialogue"


def _dialogue_history(run_id: int) -> DialogueHistory:
    state = session.get(DIALOGUE_SESSION_KEY, {})
    if state.get("run_id") != run_id:
        state = {"run_id": run_id}
    return DialogueHistory(build_dialogue_service(), state)


def _save_dialogue(history: DialogueHistory) -> None:
    session[DIALOGUE_SESSION_KEY] = history.state


def _render_start(game: GameService, error: str | None = None) -> str:
    run = game.active_run(current_user.id)
    return render_template(
        "game/start.html",
        tiers=game.tier_overview(),
        resume_run_id=run.id if run is not None else None,
        error=error,
    )


@game_blueprint.get("/start")
@login_required
def start() -> str:
    """Show the difficulty tiers and any run the player can resume."""
    return _render_start(build_game_service())


@game_blueprint.post("/runs")
@login_required
def create_run() -> Response | str:
    """Start a run at the requested difficulty and open its play page."""
    try:
        difficulty = Difficulty(request.form.get("difficulty"))
    except ValueError:
        abort(HTTPStatus.BAD_REQUEST)

    replace_active = request.form.get("replace_active") == "yes"
    expected_active_id = request.form.get("active_run_id", type=int)
    if "active_run_id" in request.form and expected_active_id is None:
        abort(HTTPStatus.BAD_REQUEST)

    game = build_game_service()
    try:
        run = game.start_run(
            current_user.id,
            difficulty,
            replace_active=replace_active,
            expected_active_id=expected_active_id,
        )
    except ActiveRunExistsError as error:
        return render_template(
            "game/start.html",
            active_run_id=error.run_id,
            replacement_difficulty=difficulty,
        )
    except NoCampaignAvailableError:
        return _render_start(game, "No campaigns for this tier yet.")
    return redirect(url_for("game.play", run_id=run.id))


@game_blueprint.get("/play/<int:run_id>")
@login_required
def play(run_id: int) -> Response | str:
    """Show the current stage or the result of the player's run."""
    game = build_game_service()
    dialogue = build_dialogue_service()

    try:
        expired = game.expire_overdue_stage(current_user.id, run_id)
        stage = game.get_stage_view(current_user.id, run_id)
        history = _dialogue_history(run_id)
        result = None
        lines = []
        initial_verdict = None

        if stage is None:
            result = game.get_result_view(current_user.id, run_id)

            if result is not None:
                if expired:
                    lines.append(history.line_for("fail_timeout"))
                lines = history.finish(result.status, lines)
                saved_run = session.get(DIALOGUE_SESSION_KEY, {}).get("run_id")
                if saved_run in (None, run_id):
                    _save_dialogue(history)
        else:
            lines.append(history.stage_start(stage.number))

            if expired:
                lines.append(history.line_for("fail_timeout"))

            _save_dialogue(history)

        if expired:
            difficulty = (
                stage.difficulty if stage is not None else result.difficulty
            )
            initial_verdict = FeedbackPolicy.for_tier(difficulty).serialize(
                STAGE_TIMEOUT
            )

    except RunNotFoundError:
        abort(HTTPStatus.NOT_FOUND)

    response = make_response(
        render_template(
            "game/play.html",
            stage=stage,
            result=result,
            run_id=run_id,
            overlord_lines=lines,
            initial_verdict=initial_verdict,
            escalation_lines=(
                dialogue.escalation_lines() if stage is not None else {}
            ),
            keys_turns_per_second=keys_turns_per_second(),
        )
    )

    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Embedder-Policy"] = "require-corp"
    response.headers["Cache-Control"] = "no-store"

    return response


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _message(status: HTTPStatus, message: str) -> tuple[Response, int]:
    return jsonify(message=message), status


@game_blueprint.post("/game/submit")
@login_required
def submit() -> tuple[Response, int]:
    """Grade the editor's code and apply the verdict to the run."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        abort(HTTPStatus.BAD_REQUEST)
    run_id, stage = payload.get("run_id"), payload.get("stage")
    code = payload.get("code")
    auto = payload.get("auto", False)
    if not (
        _is_int(run_id)
        and _is_int(stage)
        and isinstance(code, str)
        and isinstance(auto, bool)
    ):
        abort(HTTPStatus.BAD_REQUEST)

    game = build_game_service(current_app.config["RUNNER_URL"])
    try:
        result = game.submit_stage(
            current_user.id, run_id, code, stage, auto=auto
        )
    except RunNotFoundError:
        abort(HTTPStatus.NOT_FOUND)
    except RunFinishedError:
        abort(HTTPStatus.CONFLICT)
    except InvalidCodeError:
        abort(HTTPStatus.BAD_REQUEST)
    except StaleSubmitError:
        return _message(HTTPStatus.CONFLICT, STALE)
    except (
        RunnerUnavailableError,
        CheckScriptBrokenError,
        StageNotGradableError,
    ):
        logger.exception("grading failed for run %s", run_id)
        return _message(HTTPStatus.SERVICE_UNAVAILABLE, UNAVAILABLE)
    history = _dialogue_history(run_id)
    event = event_for_verdict(result.verdict.kind)
    line = history.line_for(event)

    body = result.to_dict()
    body["overlord_line"] = line

    if result.verdict.passed:
        body["verdict"]["heading"] = line

    if result.next_stage is not None:
        body["stage_start_line"] = history.stage_start(
            result.next_stage.number
        )

    if result.run.status in ("won", "lost"):
        history.finish(result.run.status, [line])

    _save_dialogue(history)
    return jsonify(body), HTTPStatus.OK
