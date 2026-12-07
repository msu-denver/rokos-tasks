"""
File: seed.py
Description: Seeds validated campaign files into the database: the
    hand-written seeds and the reviewed, committed generated campaigns.
    Committed files only get the checks that don't play a program, because
    CI already played every one in full; a folder named on the command
    line is played in full (generated files in the runner).
Author(s): Tyler Black
"""

import json
import os
import sys
from contextlib import closing
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from src.business.campaigns.check_runner import CheckPlayer  # noqa: E402
from src.business.campaigns.runner_player import (  # noqa: E402
    RunnerCheckPlayer,
)
from src.business.campaigns.seed_loader import (  # noqa: E402
    CampaignValidationError,
    SeedLoader,
)
from src.business.runner_client import (  # noqa: E402
    RunnerClient,
    RunnerUnavailableError,
)
from src.business.runner_transport import (  # noqa: E402
    RunnerTransport,
    default_runner_transport,
)
from src.data.database import db  # noqa: E402
from src.data.repositories.campaign_repository import (  # noqa: E402
    CampaignRepository,
)

DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://rokos:rokos@localhost:5433/rokos_tasks"
)


SEED_DIR = Path("content/campaigns/seed")
GENERATED_DIR = Path("content/campaigns/generated")


def source_of(directory: Path) -> str:
    """Return "seed" only for the hand-written seed folder.

    Anything else might hold LLM-written code, so it's treated as
    generated and played only in the runner.
    """
    seed_root = SEED_DIR.resolve()
    folder = directory.resolve()
    return (
        "seed"
        if folder == seed_root or seed_root in folder.parents
        else ("generated")
    )


def player_for(
    source: str, directory: Path, transport: RunnerTransport | None = None
) -> CheckPlayer | None:
    """Return the runner-backed player for generated files, else None.

    LLM-written campaigns are only ever played in the runner sandbox, so a
    folder of them needs the runner (``make runner``).

    Args:
        source: ``"seed"`` or ``"generated"``.
        directory: The folder of campaign files.
        transport: Reaches the runner. Pass one to share it across folders
            and close it afterwards; the default opens its own.
    """
    if source == "seed" or not any(directory.rglob("*.json")):
        return None
    return RunnerCheckPlayer(
        RunnerClient(transport=transport or default_runner_transport())
    )


def seed_campaigns(
    directories: list[tuple[Path, str]],
    database_url: str,
    replay: bool = True,
) -> int:
    """Validate and upsert campaign files into the database.

    Args:
        directories: Each folder to load and the source it records
            (``"seed"`` or ``"generated"``).
        database_url: Database connection string.
        replay: Play every program. False skips that for the committed
            folders, which CI played in full (``make validate-campaigns``)
            before they merged, so the stack starts in seconds.

    Returns:
        0 on success, 1 on failure.
    """
    db.init(database_url)
    session = db.session
    repo = CampaignRepository(session)
    try:
        loader = SeedLoader(repo)
        loaded = []
        # One transport for every folder, closed even if a load fails.
        with closing(default_runner_transport()) as transport:
            for directory, source in directories:
                player = (
                    player_for(source, directory, transport)
                    if replay
                    else None
                )
                loaded.extend(
                    loader.load_directory(directory, source, player, replay)
                )
        repo.commit()
        print(f"Successfully seeded {len(loaded)} campaign(s).")
        return 0
    except (
        CampaignValidationError,
        json.JSONDecodeError,
        OSError,
        RunnerUnavailableError,
        SQLAlchemyError,
    ) as exc:
        repo.rollback()
        print(f"Error during seeding: {exc}", file=sys.stderr)
        return 1
    finally:
        db.remove()


def main(argv: list[str]) -> int:
    """Entry point for the seed CLI utility."""
    db_url = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
    if len(argv) > 1:
        folder = Path(argv[1])
        return seed_campaigns([(folder, source_of(folder))], db_url)
    committed = [(SEED_DIR, "seed"), (GENERATED_DIR, "generated")]
    return seed_campaigns(committed, db_url, replay=False)


if __name__ == "__main__":  # pragma: no cover - thin CLI entrypoint
    sys.exit(main(sys.argv))
