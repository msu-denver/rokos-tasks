"""
File: validate_campaigns.py
Description: Validates every committed campaign JSON file (hand-written
    seeds and reviewed generated campaigns) against the schema and rules.
Author(s): Tyler Black
"""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.business.campaigns.check_runner import (  # noqa: E402
    CheckPlayer,
    host_play_supported,
)
from src.business.campaigns.runner_player import (  # noqa: E402
    RunnerCheckPlayer,
)
from src.business.campaigns.validator import CampaignValidator  # noqa: E402
from src.business.runner_client import (  # noqa: E402
    RunnerClient,
    RunnerUnavailableError,
)
from src.business.runner_transport import (  # noqa: E402
    default_runner_transport,
)

SEED_DIR = Path("content/campaigns/seed")
GENERATED_DIR = Path("content/campaigns/generated")
CAMPAIGN_DIRS = (SEED_DIR, GENERATED_DIR)


def is_generated(path: Path) -> bool:
    """Return True unless ``path`` is a hand-written seed.

    Only files under content/campaigns/seed/ may be played on this
    machine; anything else might hold LLM-written code, so it plays in
    the runner.
    """
    return SEED_DIR.resolve() not in path.resolve().parents


def runner_player() -> CheckPlayer:
    """Return a player that runs every program in the runner sandbox."""
    return RunnerCheckPlayer(
        RunnerClient(transport=default_runner_transport())
    )


def validate_all_campaigns(paths: list[Path]) -> int:
    """Validate all given campaign files and report errors.

    Args:
        paths: List of campaign JSON files to validate.

    Returns:
        0 if all campaigns are valid, 1 otherwise.
    """
    if not paths:
        print("No campaign files found to validate.")
        return 0

    all_errors: list[str] = []
    player = None
    for file_path in paths:
        if is_generated(file_path):
            player = player or runner_player()
            try:
                errors = CampaignValidator.validate_file(file_path, player)
            except RunnerUnavailableError as error:
                errors = [
                    f"[{file_path}] Generated campaigns are validated in the "
                    f"runner; start it with `make runner` ({error})."
                ]
        else:
            errors = CampaignValidator.validate_file(file_path)
        all_errors.extend(errors)

    if all_errors:
        print(f"Validation failed with {len(all_errors)} error(s):")
        for err in all_errors:
            print(f"  - {err}")
        return 1

    print(f"All {len(paths)} campaign file(s) valid.")
    if not host_play_supported():
        print(
            "Note: this machine can't play programs (Windows), so only the "
            "checks that don't play one ran. CI runs every check."
        )
    return 0


def main(argv: list[str]) -> int:
    """Entry point for the validate_campaigns CLI utility."""
    if len(argv) > 1:
        paths = [Path(arg) for arg in argv[1:]]
    else:
        paths = [
            path
            for folder in CAMPAIGN_DIRS
            if folder.exists()
            for path in sorted(folder.rglob("*.json"))
        ]
    return validate_all_campaigns(paths)


if __name__ == "__main__":  # pragma: no cover - thin CLI entrypoint
    sys.exit(main(sys.argv))
