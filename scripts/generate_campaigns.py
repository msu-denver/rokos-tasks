"""
File: generate_campaigns.py
Description: Generates campaigns by hand (make generate-campaigns for
    live Azure; make generate-local and make stock-local for free runs on
    a local AI tool: Codex, Claude Code, or Gemini). Runs on the host on
    any OS; every LLM-written program is validated inside the runner
    container. Accepted campaigns are written to
    content/campaigns/generated/<tier>/ for a human to review and commit;
    rejected ones are printed with their reasons. --fill tops each tier's
    folder up to the pool target, so every tier has campaigns in stock.
Author(s): Tyler Black
"""

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from src.business.campaigns import paths  # noqa: E402
from src.business.campaigns.runner_player import (  # noqa: E402
    RunnerCheckPlayer,
)
from src.business.campaigns.stock import tier_stock  # noqa: E402
from src.business.config_files import ConfigError  # noqa: E402
from src.business.difficulty import Difficulty  # noqa: E402
from src.business.llm.budget import BudgetExceededError  # noqa: E402
from src.business.llm.client import LlmError, llm_mode  # noqa: E402
from src.business.llm.generator import GenerationResult  # noqa: E402
from src.business.llm.refill import (  # noqa: E402
    CampaignFactory,
    campaign_slug,
)
from src.business.llm.settings import (  # noqa: E402
    load_generation_settings,
    load_llm_settings,
)
from src.business.llm.topics import TopicPicker  # noqa: E402
from src.business.runner_client import (  # noqa: E402
    RunnerClient,
    RunnerUnavailableError,
)
from src.business.runner_transport import (  # noqa: E402
    default_runner_transport,
)
from src.business.service_factory import (  # noqa: E402
    build_budget_ledger,
    build_campaign_generator,
)
from src.data.database import DEFAULT_DATABASE_URL, db  # noqa: E402

# Anchored at the repository, not the working directory: the seed-folder
# check below must hold wherever this is run from.
DEFAULT_OUT = _ROOT / paths.GENERATED_DIR
# Files here are trusted and may be played on the host, so the generator
# must never write LLM-written campaigns into it.
SEED_DIR = _ROOT / paths.SEED_DIR
# Exit code when every campaign was rejected.
NOTHING_ACCEPTED = 2
ALL_TIERS = "all"
# With --fill, the most attempts per campaign still needed in a tier.
FILL_ATTEMPTS_PER_CAMPAIGN = 3
# Exit code when --fill ran out of attempts with a tier still short.
TIERS_STILL_SHORT = 3
SEED_FOLDER_REFUSED = (
    "Stopped: --out can't be the hand-written seed folder; generated "
    "campaigns only ever play in the runner."
)


class SeedFolderError(Exception):
    """A generated campaign would land in the trusted seed folder."""


def in_seed_folder(path: Path) -> bool:
    """Return True if ``path``, links followed, is in the seed folder."""
    return paths.in_seed_folder(path, SEED_DIR)


# Live runs record every call in the database, so it must be up first.
DATABASE_DOWN = (
    "The database isn't reachable, so spending can't be checked or "
    "recorded. Start it with `make db`, and run `make migrate` once."
)


class FilePool:
    """Recent topics come from the files already in the output folder."""

    def __init__(self, out_dir: Path) -> None:
        """Look for campaigns under ``out_dir``/<tier>/."""
        self._out_dir = out_dir

    def recent_slugs(self, difficulty: str, limit: int) -> list[str]:
        """Return the tier's newest file slugs, newest first."""
        files = sorted(
            (self._out_dir / difficulty).glob("*.json"),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        return [f"{difficulty}/{path.stem}" for path in files[:limit]]

    def count_in_stock(self, difficulty: str) -> int:
        """Return 0: the manual command always generates what it's asked."""
        return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tier",
        required=True,
        choices=[tier.value for tier in Difficulty] + [ALL_TIERS],
    )
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument(
        "--fill",
        action="store_true",
        help="instead of --count, top each tier's folder up to "
        "[pool] fresh_per_tier campaigns (config/generation.toml)",
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="generate free on a local AI tool (LLM_MODE=command)",
    )
    parser.add_argument(
        "--backend",
        help="the local tool: codex, claude, or gemini (implies --local; "
        "default: [command] backend in config/llm.toml)",
    )
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--shape",
        help="the kind of program to build, instead of a random one from "
        "the tier's shapes in config/generation.toml",
    )
    parser.add_argument(
        "--record",
        type=Path,
        help="also save every LLM reply to this file, for replay tests",
    )
    return parser.parse_args(argv)


def report(result: GenerationResult, path: Path | None) -> None:
    """Print one attempt's outcome and its step log."""
    if result.campaign is not None:
        title = result.campaign["title"]
        print(f"ACCEPTED {result.tier.value} {title!r} -> {path}")
    else:
        print(
            f"REJECTED {result.tier.value} topic {result.topic!r}: "
            f"{result.rejection}"
        )
    for line in result.log:
        print(f"    {line}")


def save(result: GenerationResult, out_dir: Path) -> Path:
    """Write an accepted campaign to <out>/<tier>/<slug>.json."""
    slug = campaign_slug(result.campaign, result.topic)
    path = out_dir / f"{slug}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    # The tier folder itself could be a link into the seed folder.
    if in_seed_folder(path):
        raise SeedFolderError(str(path))
    # Write a new file, then swap it in: writing through the old name
    # would change any file it's hard-linked to, such as a seed.
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=path.parent,
        prefix=".gen-",
        suffix=".tmp",
        delete=False,
    ) as file:
        temp = Path(file.name)
        try:
            file.write(json.dumps(result.campaign, indent=2) + "\n")
        except BaseException:
            file.close()
            temp.unlink()
            raise
    os.replace(temp, path)
    return path


def existing(out_dir: Path, tier: Difficulty) -> int:
    """Return how many campaign files in its folder stock ``tier``.

    Counted as `make validate-campaigns` counts them: a file in the
    folder that declares another tier doesn't count.
    """
    return tier_stock(out_dir, tier).count


def plan_runs(
    args: argparse.Namespace, target: int
) -> list[tuple[Difficulty, int, int]]:
    """Return (tier, campaigns wanted, most attempts) for each tier.

    Args:
        args: The parsed command line.
        target: The pool target per tier, for --fill.

    Returns:
        One entry per tier that needs campaigns.
    """
    tiers = (
        list(Difficulty) if args.tier == ALL_TIERS else [Difficulty(args.tier)]
    )
    runs = []
    for tier in tiers:
        wanted = (
            max(0, target - existing(args.out, tier))
            if args.fill
            else args.count
        )
        if wanted:
            attempts = (
                wanted * FILL_ATTEMPTS_PER_CAMPAIGN if args.fill else wanted
            )
            runs.append((tier, wanted, attempts))
    return runs


def print_spend(mode: str) -> None:
    """Print the money spent and left (live mode only)."""
    if mode != "live":
        print("Spent: $0 (not live mode).")
        return
    try:
        ledger = build_budget_ledger(load_llm_settings())
        total_left, today_left = ledger.remaining()
    except SQLAlchemyError:
        print(DATABASE_DOWN, file=sys.stderr)
        return
    print(f"Budget left: ${total_left:.2f} total, ${today_left:.2f} today.")


def main(argv: list[str]) -> int:
    """Generate the campaigns asked for; return an exit code."""
    args = parse_args(argv)
    if in_seed_folder(args.out):
        print(SEED_FOLDER_REFUSED, file=sys.stderr)
        return 1
    mode = "command" if args.local or args.backend else llm_mode()
    db.init(os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL))
    transport = default_runner_transport()
    player = RunnerCheckPlayer(RunnerClient(transport=transport))
    accepted = attempted = 0
    short: list[str] = []
    try:
        settings = load_generation_settings()
        factory = CampaignFactory(
            build_campaign_generator(
                player, mode, args.record, backend=args.backend
            ),
            FilePool(args.out),
            TopicPicker(),
            settings,
        )
        target = settings.fresh_per_tier
        for tier, wanted, attempts in plan_runs(args, target):
            made = 0
            for _ in range(attempts):
                # --fill counts files, so a duplicate (same file) doesn't
                # fill the tier; otherwise count acceptances.
                done = (
                    existing(args.out, tier) >= target
                    if args.fill
                    else made == wanted
                )
                if done:
                    break
                result = factory.generate(tier, args.shape)
                path = save(result, args.out) if result.accepted else None
                made += result.accepted
                attempted += 1
                report(result, path)
            accepted += made
            have = existing(args.out, tier)
            if args.fill and have < target:
                short.append(f"{tier.value} ({have} of {target})")
    except SeedFolderError:
        print(SEED_FOLDER_REFUSED, file=sys.stderr)
        return 1
    except (
        BudgetExceededError,
        ConfigError,
        LlmError,
        RunnerUnavailableError,
    ) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print(f"Stopped: {DATABASE_DOWN}", file=sys.stderr)
        return 1
    finally:
        transport.close()
        print_spend(mode)
        db.remove()
    if not attempted:
        print("Every tier already has its campaigns; nothing to do.")
        return 0
    print(f"{accepted} of {attempted} accepted.")
    # Nothing accepted is a failure, so a make target stops here instead
    # of going on to play a pool with nothing new in it.
    if not accepted:
        return NOTHING_ACCEPTED
    if short:
        print(f"Still short: {', '.join(short)}. Run it again.")
        return TIERS_STILL_SHORT
    return 0


if __name__ == "__main__":  # pragma: no cover - thin CLI entrypoint
    sys.exit(main(sys.argv[1:]))
