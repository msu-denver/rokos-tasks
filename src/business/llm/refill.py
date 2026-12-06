"""
File: refill.py
Description: The background pool refill job (game-design §4.6). Each pass
    tops every tier up to its target stock: generated campaigns that even
    the busiest player hasn't started (campaigns are shared between
    players), so starting a run never waits on the LLM. Accepted
    campaigns join the pool as source "generated"; rejected ones are
    logged with the reason. It stops at the budget cap.
Author(s): Tyler Black
"""

import hashlib
import json
import logging
from collections.abc import Callable
from typing import Any, Protocol

from src.business.difficulty import Difficulty
from src.business.llm.generator import CampaignGenerator, GenerationResult
from src.business.llm.settings import GenerationSettings
from src.business.llm.topics import TopicPicker, generated_slug

logger = logging.getLogger(__name__)

SaveCampaign = Callable[[dict[str, Any], str], None]


class CampaignPool(Protocol):
    """The pool queries the job needs (CampaignRepository has them)."""

    def count_in_stock(self, difficulty: str) -> int:
        """Return how many campaigns the busiest player hasn't started."""

    def recent_slugs(self, difficulty: str, limit: int) -> list[str]:
        """Return the tier's newest campaign slugs, newest first."""


def campaign_slug(campaign: dict[str, Any], topic: str) -> str:
    """Return a stable, unique slug for a generated campaign."""
    digest = hashlib.sha256(
        json.dumps(campaign, sort_keys=True).encode()
    ).hexdigest()
    return generated_slug(campaign["difficulty"], topic, digest)


class CampaignFactory:
    """Picks a topic and generates one campaign for a tier."""

    def __init__(
        self,
        generator: CampaignGenerator,
        pool: CampaignPool,
        picker: TopicPicker,
        settings: GenerationSettings,
    ) -> None:
        """Generate with ``generator``; avoid topics ``pool`` used lately."""
        self._generator = generator
        self._pool = pool
        self._picker = picker
        self._settings = settings

    def generate(
        self, tier: Difficulty, shape: str | None = None
    ) -> GenerationResult:
        """Generate one campaign for ``tier`` on a randomly picked topic.

        Args:
            tier: The difficulty tier.
            shape: A kind of program to use instead of a random one.

        Returns:
            The generation result.
        """
        recent = self._pool.recent_slugs(
            tier.value, self._settings.avoid_recent
        )
        guidance = self._settings.tiers[tier]
        topic = self._picker.pick(guidance.topics, recent)
        shape = shape or self._picker.pick_shape(guidance.shapes)
        result = self._generator.generate(tier, topic, shape)
        if result.accepted:
            logger.info("accepted %s campaign on %r", tier.value, topic)
        else:
            logger.warning(
                "rejected %s campaign on %r: %s",
                tier.value,
                topic,
                result.rejection,
            )
        return result


class PoolRefillJob:
    """Keeps each tier stocked with fresh validated campaigns."""

    def __init__(
        self,
        factory: CampaignFactory,
        pool: CampaignPool,
        save: SaveCampaign,
        settings: GenerationSettings,
    ) -> None:
        """Generate with ``factory`` and store accepted ones with ``save``."""
        self._factory = factory
        self._pool = pool
        self._save = save
        self._settings = settings

    def run_pass(self) -> list[GenerationResult]:
        """Top up every tier that is below its target.

        Returns:
            Every generation attempt made in this pass.

        Raises:
            BudgetExceededError: When a cap is reached; the caller stops
                until the next pass.
        """
        results = []
        for tier in Difficulty:
            results += self._refill(tier)
        return results

    def _refill(self, tier: Difficulty) -> list[GenerationResult]:
        """Generate for one tier until it's stocked or out of attempts.

        The stock is counted again after every save, so a duplicate (an
        identical campaign already stored) never counts as a new one.
        """
        results: list[GenerationResult] = []
        while (
            self._pool.count_in_stock(tier.value)
            < self._settings.fresh_per_tier
            and len(results) < self._settings.max_attempts_per_pass
        ):
            result = self._factory.generate(tier)
            results.append(result)
            if result.campaign is not None:
                self._save(
                    result.campaign,
                    campaign_slug(result.campaign, result.topic),
                )
        return results
