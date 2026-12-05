"""
File: campaign_selector.py
Description: Chooses a validated campaign based on a player's run history,
    preferring campaigns the Overlord generated over hand-written seeds.
    Campaigns are shared between players, and each player gets them in a
    random order, so two players never walk the pool in the same sequence.
Author(s): Tyler Black
"""

import random
from collections.abc import Sequence

from src.business.difficulty import Difficulty
from src.data.models.campaign import Campaign
from src.data.repositories.campaign_repository import CampaignRepository
from src.data.repositories.run_repository import RunRepository

# Campaigns the generation pipeline wrote (US11), as opposed to "seed".
GENERATED_SOURCE = "generated"


class NoCampaignAvailableError(Exception):
    """Raised when a difficulty has no validated campaigns."""


class CampaignSelector:
    """Assign a random unplayed campaign, or the one started longest ago."""

    def __init__(
        self,
        campaigns: CampaignRepository,
        runs: RunRepository,
        rng: random.Random | None = None,
    ) -> None:
        """Use the repositories for the campaign pool and run history.

        Args:
            campaigns: The validated campaign pool.
            runs: Each player's run history.
            rng: The random source (tests pass a seeded one).
        """
        self._campaigns = campaigns
        self._runs = runs
        self._rng = rng or random.SystemRandom()

    def choose(self, user_id: int, difficulty: Difficulty) -> Campaign:
        """Choose an eligible campaign for one player.

        A random campaign the Overlord generated that this player hasn't
        started comes first, then a random unplayed hand-written seed
        (seeds only fill gaps in the generated pool), then the campaign
        this player started longest ago. Any campaign can go to any
        player, whoever it was generated for.
        """
        campaigns = self._campaigns.validated_for(difficulty)
        if not campaigns:
            raise NoCampaignAvailableError(difficulty.value)

        last_started = self._runs.last_started_by_user(user_id)
        unplayed = [
            campaign
            for campaign in campaigns
            if campaign.id not in last_started
        ]
        generated = [
            campaign
            for campaign in unplayed
            if campaign.source == GENERATED_SOURCE
        ]
        if generated or unplayed:
            return self._pick(generated or unplayed)

        oldest = min(last_started[campaign.id] for campaign in campaigns)
        return self._pick(
            [
                campaign
                for campaign in campaigns
                if last_started[campaign.id] == oldest
            ]
        )

    def _pick(self, campaigns: Sequence[Campaign]) -> Campaign:
        """Return one of ``campaigns`` at random."""
        return self._rng.choice(sorted(campaigns, key=lambda c: c.id))

    def available_difficulties(self) -> set[str]:
        """Return the difficulty names present in the validated pool."""
        return self._campaigns.validated_difficulties()
