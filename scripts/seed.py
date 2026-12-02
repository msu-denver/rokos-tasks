"""
File: seed.py
Description: Seeds validated campaign files into the database: the
    hand-written seeds and the reviewed, committed generated campaigns.
Author(s): Tyler Black
"""

import json
import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from src.business.campaigns.seed_loader import (  # noqa: E402
    CampaignValidationError,
    SeedLoader,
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


def seed_campaigns(
    directories: list[tuple[Path, str]], database_url: str
) -> int:
    """Validate and upsert campaign files into the database.

    Args:
        directories: Each folder to load and the source it records
            (``"seed"`` or ``"generated"``).
        database_url: Database connection string.

    Returns:
        0 on success, 1 on failure.
    """
    db.init(database_url)
    session = db.session
    repo = CampaignRepository(session)
    try:
        loader = SeedLoader(repo)
        loaded = [
            campaign
            for directory, source in directories
            for campaign in loader.load_directory(directory, source)
        ]
        repo.commit()
        print(f"Successfully seeded {len(loaded)} campaign(s).")
        return 0
    except (
        CampaignValidationError,
        json.JSONDecodeError,
        OSError,
        SQLAlchemyError,
    ) as exc:
        repo.rollback()
        print(f"Error during seeding: {exc}", file=sys.stderr)
        return 1
    finally:
        db.remove()


def main(argv: list[str]) -> int:
    """Entry point for the seed CLI utility."""
    directories = (
        [(Path(argv[1]), "seed")]
        if len(argv) > 1
        else [(SEED_DIR, "seed"), (GENERATED_DIR, "generated")]
    )
    db_url = os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL)
    return seed_campaigns(directories, db_url)


if __name__ == "__main__":  # pragma: no cover - thin CLI entrypoint
    sys.exit(main(sys.argv))
