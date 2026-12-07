"""
File: test_seed_campaigns.py
Description: Verify that the shipped seed campaigns load into PostgreSQL,
    and that the full validator accepts every one. The validator plays
    each stage with the real player and applies the game-design §4.4
    checks: the reference passes on 3 runs, and the broken program, an
    empty program, the previous stage's reference, and (from Stage 2) one
    fixed screen all fail.
Author(s): Tyler Black, Richard Hall, Steph Rivera
"""

from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from src.business.campaigns.seed_loader import SeedLoader
from src.business.campaigns.validator import CampaignValidator
from src.business.difficulty import Difficulty
from src.data.repositories.campaign_repository import CampaignRepository
from tests.conftest import MemoSeedPlayer

SEED_DIR = Path(__file__).resolve().parents[2] / "content/campaigns/seed"
SEED_FILES = sorted(SEED_DIR.rglob("*.json"))


def test_shipped_seed_campaigns_load(
    db_session: Session, seed_player: MemoSeedPlayer | None
) -> None:
    """Load every shipped campaign with all stages in the validated pool."""
    repository = CampaignRepository(db_session)

    # The session's shared player: test_seed_file_is_valid below plays
    # every seed with the real one, and this test is about the database.
    campaigns = SeedLoader(repository).load_directory(
        SEED_DIR, player=seed_player
    )

    assert {campaign.slug for campaign in campaigns} == {
        "beginner/traffic_light",
        "easy/vending_machine",
        "medium/pong",
    }
    db_session.expire_all()
    tiers = (
        (Difficulty.BEGINNER, 2, ["none", "lines"]),
        (Difficulty.EASY, 3, ["lines", "lines", "lines"]),
        (Difficulty.MEDIUM, 3, ["none", "keys", "keys"]),
    )
    for tier, stage_count, input_styles in tiers:
        (campaign,) = repository.validated_for(tier)
        assert [stage.number for stage in campaign.stages] == list(
            range(1, stage_count + 1)
        )
        assert [stage.input_style for stage in campaign.stages] == (
            input_styles
        )
        assert all(
            "def check(game)" in stage.check_script
            for stage in campaign.stages
        )


@pytest.mark.parametrize("path", SEED_FILES, ids=lambda path: path.stem)
def test_seed_file_is_valid(path: Path) -> None:
    """The full validator, with the real player, accepts every seed."""
    assert CampaignValidator.validate_file(path) == []
