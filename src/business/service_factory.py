"""
File: service_factory.py
Description: Factory functions for constructing business-layer services
    wired with database repositories, including the US11 generation
    pipeline, budget ledger, and pool refill job.
Author(s): Tyler Black, Richard Hall, Steph Rivera
"""

from datetime import UTC, datetime
from functools import partial
from pathlib import Path

from src.business.auth_service import AuthService
from src.business.budget_service import BudgetService
from src.business.campaign_selector import CampaignSelector
from src.business.campaigns.check_runner import CheckPlayer
from src.business.campaigns.runner_player import RunnerCheckPlayer
from src.business.campaigns.seed_loader import SeedLoader
from src.business.dialogue_service import (
    DialogueService,
    load_default_dialogue,
)
from src.business.game_service import GameService
from src.business.grading_service import GradingService
from src.business.leaderboard_service import LeaderboardService
from src.business.llm.budget import BudgetLedger
from src.business.llm.client import build_llm_client
from src.business.llm.generator import CampaignGenerator
from src.business.llm.prompts import PromptBuilder
from src.business.llm.refill import CampaignFactory, PoolRefillJob
from src.business.llm.settings import (
    LlmSettings,
    load_generation_settings,
    load_llm_settings,
)
from src.business.llm.topics import TopicPicker
from src.business.runner_client import RunnerClient
from src.data.database import db
from src.data.repositories.budget_caps_repository import BudgetCapsRepository
from src.data.repositories.campaign_repository import CampaignRepository
from src.data.repositories.llm_usage_repository import LlmUsageRepository
from src.data.repositories.run_repository import RunRepository
from src.data.repositories.user_repository import UserRepository


def build_auth_service() -> AuthService:
    """Construct an AuthService instance wired to the database session.

    Returns:
        AuthService configured with UserRepository.
    """
    return AuthService(UserRepository(db.session))


def build_game_service(runner_url: str | None = None) -> GameService:
    """Construct the game service with a shared session and a UTC clock.

    Args:
        runner_url: The runner's base URL. Pass it to grade submits; pages
            that only show a run don't need it.

    Returns:
        GameService, with a GradingService when ``runner_url`` is given.
    """
    session = db.session
    runs = RunRepository(session)
    selector = CampaignSelector(CampaignRepository(session), runs)
    grading = (
        GradingService(runs, RunnerClient(runner_url))
        if runner_url is not None
        else None
    )
    return GameService(
        selector, runs, partial(datetime.now, UTC), grading=grading
    )


def build_budget_service(settings: LlmSettings | None = None) -> BudgetService:
    """Construct the budget service on the shared database session."""
    session = db.session
    return BudgetService(
        BudgetCapsRepository(session),
        LlmUsageRepository(session),
        settings or load_llm_settings(),
        partial(datetime.now, UTC),
    )


def build_budget_ledger(settings: LlmSettings) -> BudgetLedger:
    """Construct the LLM budget ledger on the shared database session.

    Args:
        settings: The parsed config/llm.toml (prices and caps).

    Returns:
        BudgetLedger that records to the llm_usage_records table.
    """
    caps = build_budget_service(settings).effective_caps
    total, daily = caps()
    return BudgetLedger(
        LlmUsageRepository(db.session),
        settings.prices,
        total,
        daily,
        partial(datetime.now, UTC),
        caps=caps,
    )


def build_campaign_generator(
    player: CheckPlayer,
    mode: str | None = None,
    record_to: Path | None = None,
    backend: str | None = None,
) -> CampaignGenerator:
    """Construct the generation pipeline from the files in config/.

    Args:
        player: Plays programs for validation; must use the runner.
        mode: The LLM mode instead of LLM_MODE.
        record_to: Also save every LLM reply here, for replay.
        backend: The local tool for LLM_MODE=command (codex, claude,
            gemini) instead of the configured default.

    Returns:
        CampaignGenerator ready to generate.

    Raises:
        GenerationDisabledError: In fake mode.
    """
    llm_settings = load_llm_settings(backend)
    generation = load_generation_settings()
    client = build_llm_client(
        llm_settings,
        partial(build_budget_ledger, llm_settings),
        mode=mode,
        record_to=record_to,
    )
    return CampaignGenerator(
        client, PromptBuilder(generation), player, generation
    )


def build_pool_refill_job(runner_url: str) -> PoolRefillJob:
    """Construct the background refill job (live mode only).

    Args:
        runner_url: The runner's base URL; every generated program is
            validated there.

    Returns:
        PoolRefillJob wired to the database and the runner.
    """
    session = db.session
    campaigns = CampaignRepository(session)
    generation = load_generation_settings()
    player = RunnerCheckPlayer(RunnerClient(runner_url))
    factory = CampaignFactory(
        build_campaign_generator(player), campaigns, TopicPicker(), generation
    )
    loader = SeedLoader(campaigns)

    def save(campaign: dict, slug: str) -> None:
        loader.save_validated(campaign, slug, "generated")
        campaigns.commit()

    return PoolRefillJob(factory, campaigns, save, generation)


def build_leaderboard_service() -> LeaderboardService:
    """Construct the leaderboard service wired to the database session.

    Returns:
        LeaderboardService configured with RunRepository.
    """
    return LeaderboardService(RunRepository(db.session))


def build_dialogue_service() -> DialogueService:
    """Return the shared service with dialogue loaded once per process."""
    return load_default_dialogue()
