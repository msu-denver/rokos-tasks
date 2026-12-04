"""
File: test_llm_refill.py
Description: Tests campaign factory logging and pool refill limits.
Author(s): Tyler Black
"""

import logging
from dataclasses import replace
from unittest.mock import Mock, call

import pytest

from src.business.difficulty import Difficulty
from src.business.llm import refill
from src.business.llm.budget import BudgetExceededError
from src.business.llm.generator import CampaignGenerator, GenerationResult
from src.business.llm.refill import (
    CampaignFactory,
    CampaignPool,
    PoolRefillJob,
    campaign_slug,
)
from src.business.llm.settings import (
    GenerationSettings,
    load_generation_settings,
)
from src.business.llm.topics import TopicPicker, topic_of

TIER = Difficulty.BEGINNER
TOPIC = "Paper Airplanes"
CAMPAIGN = {"title": TOPIC, "difficulty": TIER.value}


@pytest.fixture
def settings(monkeypatch: pytest.MonkeyPatch) -> GenerationSettings:
    """Read shipped guidance with small pool and attempt limits."""
    monkeypatch.delenv("ROKOS_CONFIG_DIR", raising=False)
    return replace(
        load_generation_settings(),
        fresh_per_tier=2,
        max_attempts_per_pass=2,
        avoid_recent=3,
    )


def test_campaign_slug_is_content_stable() -> None:
    """Keep a slug across key order changes and vary it with the content."""
    slug = campaign_slug(CAMPAIGN, TOPIC)
    assert slug == campaign_slug(dict(reversed(list(CAMPAIGN.items()))), TOPIC)
    assert topic_of(slug) == "paper-airplanes"
    assert slug.startswith("beginner/gen-paper-airplanes-")
    assert len(slug.rsplit("-", 1)[1]) == 8
    assert campaign_slug({**CAMPAIGN, "title": "Another"}, TOPIC) != slug


@pytest.mark.parametrize("accepted", [True, False])
def test_factory_uses_recent_slugs_and_logs(
    settings: GenerationSettings,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    accepted: bool,
) -> None:
    """Forward recent slugs to the picker and log the generation outcome."""
    pool = Mock(spec=CampaignPool)
    recent = ["beginner/gen-traffic-light-aa123456"]
    pool.recent_slugs.return_value = recent
    picker = Mock(spec=TopicPicker)
    picker.pick.return_value = TOPIC
    picker.pick_shape.return_value = "a list or inventory manager"
    generator = Mock(spec=CampaignGenerator)
    result = GenerationResult(
        TIER,
        TOPIC,
        campaign=CAMPAIGN if accepted else None,
        rejection=None if accepted else "missing rule",
    )
    generator.generate.return_value = result
    factory = CampaignFactory(generator, pool, picker, settings)

    monkeypatch.setattr(logging.getLogger(refill.__name__), "disabled", False)
    with caplog.at_level(logging.INFO, logger=refill.__name__):
        assert factory.generate(TIER) is result

    pool.recent_slugs.assert_called_once_with(
        TIER.value, settings.avoid_recent
    )
    picker.pick.assert_called_once_with(settings.tiers[TIER].topics, recent)
    picker.pick_shape.assert_called_once_with(settings.tiers[TIER].shapes)
    generator.generate.assert_called_once_with(
        TIER, TOPIC, "a list or inventory manager"
    )
    expected = (
        (logging.INFO, "accepted beginner campaign on 'Paper Airplanes'")
        if accepted
        else (
            logging.WARNING,
            "rejected beginner campaign on 'Paper Airplanes': missing rule",
        )
    )
    assert [(record.levelno, record.message) for record in caplog.records] == [
        expected
    ]


def test_refill_pass_respects_targets_and_attempt_limit(
    settings: GenerationSettings,
) -> None:
    """Save accepted results, stop full tiers, and cap unsuccessful tiers."""
    pool = Mock(spec=CampaignPool)
    counts = {
        TIER.value: 1,
        Difficulty.EASY.value: 0,
        Difficulty.HARD.value: 3,
    }
    pool.count_fresh_validated.side_effect = lambda tier: counts.get(
        tier, settings.fresh_per_tier
    )
    factory = Mock(spec=CampaignFactory)
    accepted = GenerationResult(TIER, TOPIC, campaign=CAMPAIGN)
    rejected = GenerationResult(
        Difficulty.EASY, "Vending Machine", rejection="missing rule"
    )
    easy_campaign = {"title": "Stopwatch", "difficulty": Difficulty.EASY.value}
    easy_accepted = GenerationResult(
        Difficulty.EASY, "Stopwatch", campaign=easy_campaign
    )
    factory.generate.side_effect = [accepted, rejected, easy_accepted]
    save = Mock()

    assert PoolRefillJob(factory, pool, save, settings).run_pass() == [
        accepted,
        rejected,
        easy_accepted,
    ]
    assert pool.count_fresh_validated.call_args_list == [
        call(tier.value) for tier in Difficulty
    ]
    assert factory.generate.call_args_list == [
        call(TIER),
        call(Difficulty.EASY),
        call(Difficulty.EASY),
    ]
    assert save.call_args_list == [
        call(CAMPAIGN, campaign_slug(CAMPAIGN, TOPIC)),
        call(easy_campaign, campaign_slug(easy_campaign, "Stopwatch")),
    ]


def test_refill_propagates_budget_failure(
    settings: GenerationSettings,
) -> None:
    """Stop the pass immediately when generation reaches the budget cap."""
    pool = Mock(spec=CampaignPool)
    pool.count_fresh_validated.return_value = 0
    factory = Mock(spec=CampaignFactory)
    factory.generate.side_effect = BudgetExceededError("total cap")
    save = Mock()
    with pytest.raises(BudgetExceededError, match="total cap"):
        PoolRefillJob(factory, pool, save, settings).run_pass()
    pool.count_fresh_validated.assert_called_once_with(TIER.value)
    factory.generate.assert_called_once_with(TIER)
    save.assert_not_called()


def test_factory_uses_a_given_shape() -> None:
    """A shape passed in replaces the random pick (for tuning runs)."""
    generator = Mock()
    generator.generate.return_value = GenerationResult(TIER, TOPIC)
    pool = Mock()
    pool.recent_slugs.return_value = []
    picker = Mock(spec=TopicPicker)
    picker.pick.return_value = TOPIC
    factory = CampaignFactory(
        generator, pool, picker, load_generation_settings()
    )

    factory.generate(TIER, "a puzzle adventure")

    picker.pick_shape.assert_not_called()
    generator.generate.assert_called_once_with(
        TIER, TOPIC, "a puzzle adventure"
    )
