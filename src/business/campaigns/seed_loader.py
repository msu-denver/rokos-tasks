"""
File: seed_loader.py
Description: Validates and loads campaign files into the database: the
    hand-written seeds and the generated campaigns committed under
    content/campaigns/generated/. Only hand-written seeds may use the local
    validation player; anything an LLM wrote is validated in the runner
    (pass a runner-backed player), and campaigns fresh from the pipeline
    are stored with save_validated after the runner accepted them.
Author(s): Tyler Black, Steph Rivera
"""

import hashlib
import json
import logging
from pathlib import Path
from typing import Any

from src.business.campaigns.check_runner import (
    CheckPlayer,
    TrustedSeedPlayer,
    host_play_supported,
)
from src.business.campaigns.validator import CampaignValidator
from src.data.models.campaign import Campaign, Stage
from src.data.repositories.campaign_repository import CampaignRepository

logger = logging.getLogger(__name__)


class CampaignValidationError(Exception):
    """Raised when a campaign fails validation during loading."""

    def __init__(self, errors: list[str]) -> None:
        """Initialize with validation error messages."""
        super().__init__("; ".join(errors))
        self.errors = errors


class UntrustedCampaignError(ValueError):
    """An untrusted campaign was loaded without a runner-backed player."""


# Only hand-written seeds may be played on the host. LLM-written code runs
# only in the runner sandbox (US11 AC6), even after a human reviewed it.
TRUSTED_FILE_SOURCES = ("seed",)


class SeedLoader:
    """Service that validates seed files and persists them via repository."""

    def __init__(self, campaign_repo: CampaignRepository) -> None:
        """Initialize with campaign repository dependency."""
        self._repo = campaign_repo

    def load_campaign_data(
        self,
        data: dict[str, Any],
        slug: str,
        source: str = "seed",
        player: CheckPlayer | None = None,
        replay: bool = True,
    ) -> Campaign:
        """Validate and upsert a campaign from a data dictionary.

        Args:
            data: Parsed campaign dictionary.
            slug: Unique slug identifier for the campaign.
            source: Campaign origin source (default 'seed').
            player: Plays the campaign's programs during validation.
                Required for anything but a hand-written seed, because
                the default player runs programs on this host unsandboxed.
            replay: Play the programs. False runs only the checks that
                don't play one, for committed files that CI already
                played in full (``make validate-campaigns``).

        Returns:
            The persisted Campaign instance.

        Raises:
            UntrustedCampaignError: If a non-seed campaign has no player.
            CampaignValidationError: If validation fails.
        """
        if replay:
            errors = self._replay_errors(data, slug, source, player)
        else:
            errors = CampaignValidator.validate_structure(data, filename=slug)
        if errors:
            raise CampaignValidationError(errors)
        return self.save_validated(data, slug, source)

    @staticmethod
    def _replay_errors(
        data: dict[str, Any],
        slug: str,
        source: str,
        player: CheckPlayer | None,
    ) -> list[str]:
        """Return the validation errors, playing the campaign's programs.

        Raises:
            UntrustedCampaignError: If a non-seed campaign has no player.
        """
        if player is None:
            if source not in TRUSTED_FILE_SOURCES:
                raise UntrustedCampaignError(
                    f"a {source} campaign must be validated in the runner"
                )
            if host_play_supported():
                player = TrustedSeedPlayer()
        if player is None:
            # Windows can't play programs locally, and seeds are committed
            # files that Linux CI plays in full on every PR.
            logger.warning(
                "%s: this machine can't play programs, so only the checks "
                "that don't play one ran; CI runs the rest",
                slug,
            )
            errors = CampaignValidator.validate_structure(data, filename=slug)
        else:
            errors = CampaignValidator.validate(
                data, filename=slug, player=player
            )
        return errors

    def save_validated(
        self, data: dict[str, Any], slug: str, source: str
    ) -> Campaign:
        """Upsert a campaign that already passed every validation check.

        Only call this with a campaign the validator accepted, such as one
        the generation pipeline validated in the runner sandbox.

        Args:
            data: The validated campaign dictionary.
            slug: Unique slug identifier for the campaign.
            source: Campaign origin, for example ``"generated"``.

        Returns:
            The persisted Campaign instance.
        """
        canonical_json = json.dumps(data, sort_keys=True)
        content_hash = hashlib.sha256(canonical_json.encode()).hexdigest()

        campaign = Campaign(
            title=data["title"],
            difficulty=data["difficulty"],
            status="validated",
            source=source,
            slug=slug,
            content_hash=content_hash,
        )

        for stage_data in data["stages"]:
            campaign.stages.append(
                Stage(
                    number=stage_data["stage"],
                    prompt=stage_data["prompt"],
                    input_style=stage_data["input"],
                    reference_program=stage_data["reference_program"],
                    check_script=stage_data["check_script"],
                )
            )

        return self._repo.upsert(campaign)

    def load_file(
        self,
        path: Path | str,
        source: str = "seed",
        player: CheckPlayer | None = None,
        replay: bool = True,
    ) -> Campaign:
        """Load a single campaign JSON file into the database.

        The slug is generated as '<tier>/<file stem>'
        (for example 'medium/pong').

        Args:
            path: Path to the campaign JSON file.
            source: ``"seed"`` or ``"generated"`` (a committed file).
            player: Plays the programs; required for generated files.
            replay: Play the programs (see ``load_campaign_data``).

        Returns:
            The persisted Campaign instance.
        """
        file_path = Path(path)
        data = json.loads(file_path.read_text(encoding="utf-8"))
        tier = file_path.parent.name
        if isinstance(data, dict):
            difficulty = data.get("difficulty")
            if isinstance(difficulty, str):
                tier = difficulty
        slug = f"{tier}/{file_path.stem}"
        return self.load_campaign_data(
            data, slug=slug, source=source, player=player, replay=replay
        )

    def load_directory(
        self,
        directory: Path | str,
        source: str = "seed",
        player: CheckPlayer | None = None,
        replay: bool = True,
    ) -> list[Campaign]:
        """Find and load all campaign JSON files under directory recursively.

        Args:
            directory: Root directory to search for campaign JSON files.
            source: ``"seed"`` or ``"generated"`` for every file found.
            player: Plays the programs; required for generated files.
            replay: Play the programs (see ``load_campaign_data``).

        Returns:
            List of successfully loaded Campaign instances.
        """
        root = Path(directory)
        loaded: list[Campaign] = []
        if not root.exists():
            return loaded
        for path in sorted(root.rglob("*.json")):
            if path.name == "schema.json":
                continue
            if source in TRUSTED_FILE_SOURCES and path.is_symlink():
                # A link could point at LLM-written code outside the
                # trusted seed folder; seeds must be real files.
                raise UntrustedCampaignError(
                    f"{path} is a link; seed campaigns must be real files"
                )
            loaded.append(self.load_file(path, source, player, replay))
        return loaded
