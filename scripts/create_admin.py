"""
File: create_admin.py
Description: Create an administrator, or reset an existing admin's
    password, from a Werkzeug hash read on stdin. Never promotes a player.
Author(s): Tyler Black
"""

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from src.business.auth_service import AdminProvisioningError  # noqa: E402
from src.business.service_factory import build_auth_service  # noqa: E402
from src.data.database import db  # noqa: E402


def main(argv: list[str]) -> int:
    """Read a Werkzeug hash, provision an admin, and return an exit code."""
    if len(argv) != 1:
        print(
            "Usage: python scripts/create_admin.py <username>", file=sys.stderr
        )
        return 2
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        print("DATABASE_URL is required.", file=sys.stderr)
        return 2
    password_hash = sys.stdin.readline().rstrip("\r\n")
    try:
        db.init(database_url)
        build_auth_service().upsert_admin(argv[0], password_hash)
    except AdminProvisioningError as error:
        print(error, file=sys.stderr)
        return 2
    except SQLAlchemyError:
        print("Could not save the administrator.", file=sys.stderr)
        return 1
    finally:
        db.remove()
    print("Administrator saved.")
    return 0


if __name__ == "__main__":  # pragma: no cover - thin CLI entrypoint
    sys.exit(main(sys.argv[1:]))
