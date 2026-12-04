"""
File: generate_campaigns.py
Description: Generates campaigns by hand (make generate-campaigns for
    live Azure, make generate-local for a free dry run on a local command
    such as Codex). Runs on the host; every LLM-written program is
    validated inside the runner container. Accepted campaigns are written
    to content/campaigns/generated/<tier>/ for a human to review and
    commit; rejected ones are printed with their reasons.
Author(s): Tyler Black
"""

import argparse
import json
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from src.business.campaigns.runner_player import (  # noqa: E402
    RunnerCheckPlayer,
)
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
    ComposeExecRunnerTransport,
)
from src.business.service_factory import (  # noqa: E402
    build_budget_ledger,
    build_campaign_generator,
)
from src.data.database import db  # noqa: E402

DEFAULT_OUT = _ROOT / "content" / "campaigns" / "generated"
DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://rokos:rokos@localhost:5433/rokos_tasks"
)
# Exit code when every campaign was rejected.
NOTHING_ACCEPTED = 2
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

    def count_fresh_validated(self, difficulty: str) -> int:
        """Return 0: the manual command always generates what it's asked."""
        return 0


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tier", required=True, choices=[tier.value for tier in Difficulty]
    )
    parser.add_argument("--count", type=int, default=1)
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
    path.write_text(json.dumps(result.campaign, indent=2) + "\n")
    return path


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
    """Generate ``--count`` campaigns for ``--tier``; return an exit code."""
    args = parse_args(argv)
    mode = llm_mode()
    db.init(os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL))
    player = RunnerCheckPlayer(
        RunnerClient(transport=ComposeExecRunnerTransport())
    )
    try:
        factory = CampaignFactory(
            build_campaign_generator(player, mode, args.record),
            FilePool(args.out),
            TopicPicker(),
            load_generation_settings(),
        )
        accepted = 0
        for _ in range(args.count):
            result = factory.generate(Difficulty(args.tier), args.shape)
            path = save(result, args.out) if result.accepted else None
            accepted += result.accepted
            report(result, path)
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
        print_spend(mode)
        db.remove()
    print(f"{accepted} of {args.count} accepted.")
    # Nothing accepted is a failure, so a make target stops here instead
    # of going on to play a pool with nothing new in it.
    return 0 if accepted else NOTHING_ACCEPTED


if __name__ == "__main__":  # pragma: no cover - thin CLI entrypoint
    sys.exit(main(sys.argv[1:]))
