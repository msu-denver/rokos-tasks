"""
File: validate_campaigns.py
Description: Validates every committed campaign JSON file (hand-written
    seeds and reviewed generated campaigns) against the schema and rules,
    and warns (without failing) when a tier is short of its stock of
    generated campaigns.
Author(s): Tyler Black
"""

import sys
from contextlib import closing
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
from src.business.campaigns.stock import tier_stock  # noqa: E402
from src.business.campaigns.validator import CampaignValidator  # noqa: E402
from src.business.difficulty import Difficulty  # noqa: E402
from src.business.llm.settings import (  # noqa: E402
    load_generation_settings,
)
from src.business.runner_client import (  # noqa: E402
    RunnerClient,
    RunnerUnavailableError,
)
from src.business.runner_transport import (  # noqa: E402
    RunnerTransport,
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


def runner_player(transport: RunnerTransport) -> CheckPlayer:
    """Return a player that runs every program in the runner sandbox."""
    return RunnerCheckPlayer(RunnerClient(transport=transport))


def campaign_errors(file_path: Path, player: CheckPlayer) -> list[str]:
    """Return one file's errors, playing a generated file in the runner.

    Args:
        file_path: The campaign JSON file.
        player: The runner-backed player, used for generated files only.

    Returns:
        The file's validation errors, or an empty list if it is valid.
    """
    if not is_generated(file_path):
        return CampaignValidator.validate_file(file_path)
    try:
        return CampaignValidator.validate_file(file_path, player)
    except RunnerUnavailableError as error:
        return [
            f"[{file_path}] Generated campaigns are validated in the "
            f"runner; start it with `make runner` ({error})."
        ]


def misfiled_problems(generated_dir: Path) -> list[str]:
    """Return an error for each generated file in the wrong tier's folder.

    Args:
        generated_dir: content/campaigns/generated/.

    Returns:
        One message per misfiled campaign.
    """
    return [
        f"[{path}] declares difficulty {declared!r} but is in the "
        f"{tier.value} folder; it would stock the wrong tier."
        for tier in Difficulty
        for path, declared in tier_stock(generated_dir, tier).misfiled
    ]


def stock_warnings(generated_dir: Path, target: int) -> list[str]:
    """Return a warning for each tier with too few generated campaigns.

    Not everyone has the AI usage to generate a full stock, so this never
    fails validation. A short tier still plays the campaigns it has; one
    with none and no hand-written seed has nothing to play in fake mode.

    Args:
        generated_dir: content/campaigns/generated/.
        target: [pool] fresh_per_tier from config/generation.toml.

    Returns:
        One message per tier that is short.
    """
    warnings = []
    for tier in Difficulty:
        count = tier_stock(generated_dir, tier).count
        if count < target:
            warnings.append(
                f"[{generated_dir / tier.value}] {count} generated "
                f"campaign(s); the stock target is {target}. To fill it, run "
                f"`make stock-local TIER={tier.value}` (HOW_TO_CONFIG.md "
                "section 7)."
            )
    return warnings


def validate_all_campaigns(
    paths: list[Path],
    problems: list[str] | None = None,
    warnings: list[str] | None = None,
) -> int:
    """Validate all given campaign files and report errors.

    Args:
        paths: List of campaign JSON files to validate.
        problems: Errors already found, such as a misfiled campaign.
        warnings: Printed, but never fail the run (a tier short of stock).

    Returns:
        0 if all campaigns are valid, 1 otherwise.
    """
    for warning in warnings or []:
        print(f"Warning: {warning}")
    if not paths and not problems:
        print("No campaign files found to validate.")
        return 0

    all_errors: list[str] = list(problems or [])
    # One transport for the whole run. It reaches the runner only when a
    # generated file is played, so a run of seeds alone never needs it.
    with closing(default_runner_transport()) as transport:
        player = runner_player(transport)
        for file_path in paths:
            all_errors.extend(campaign_errors(file_path, player))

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
        return validate_all_campaigns([Path(arg) for arg in argv[1:]])
    paths = [
        path
        for folder in CAMPAIGN_DIRS
        if folder.exists()
        for path in sorted(folder.rglob("*.json"))
    ]
    target = load_generation_settings().fresh_per_tier
    return validate_all_campaigns(
        paths,
        misfiled_problems(GENERATED_DIR),
        stock_warnings(GENERATED_DIR, target),
    )


if __name__ == "__main__":  # pragma: no cover - thin CLI entrypoint
    sys.exit(main(sys.argv))
