"""
File: refill_pool.py
Description: The background pool refill job's process (the "refill"
    Compose service, profile "llm"). Every interval it tops each tier up
    to its target of fresh validated campaigns. It does nothing unless
    LLM_MODE is live, and it pauses at the budget cap.
Author(s): Tyler Black
"""

import logging
import os
import sys
import time
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from sqlalchemy.exc import SQLAlchemyError  # noqa: E402

from src.business.config_files import ConfigError  # noqa: E402
from src.business.llm.budget import BudgetExceededError  # noqa: E402
from src.business.llm.client import LlmError, llm_mode  # noqa: E402
from src.business.llm.settings import (  # noqa: E402
    load_generation_settings,
)
from src.business.runner_client import RunnerUnavailableError  # noqa: E402
from src.business.service_factory import build_pool_refill_job  # noqa: E402
from src.data.database import db  # noqa: E402

DEFAULT_DATABASE_URL = "postgresql+psycopg://rokos:rokos@db:5432/rokos_tasks"
DEFAULT_RUNNER_URL = "http://runner:9000"

logger = logging.getLogger("refill")


def run_pass(runner_url: str) -> None:
    """Run one refill pass, logging anything that stops it."""
    try:
        results = build_pool_refill_job(runner_url).run_pass()
        accepted = sum(result.accepted for result in results)
        logger.info("pass done: %d of %d accepted", accepted, len(results))
    except BudgetExceededError as error:
        logger.warning("budget cap reached, waiting: %s", error)
    except (
        ConfigError,
        LlmError,
        RunnerUnavailableError,
        SQLAlchemyError,
    ) as error:
        logger.error("pass stopped: %s", error)
    finally:
        db.remove()


def main(argv: list[str]) -> int:
    """Refill forever (or once with --once); return an exit code."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if llm_mode() != "live":
        logger.info("LLM_MODE isn't live, so the refill job does nothing")
        return 0
    db.init(os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL))
    runner_url = os.getenv("RUNNER_URL", DEFAULT_RUNNER_URL)
    while True:
        run_pass(runner_url)
        if "--once" in argv:
            return 0
        time.sleep(load_generation_settings().interval_seconds)


if __name__ == "__main__":  # pragma: no cover - thin CLI entrypoint
    sys.exit(main(sys.argv[1:]))
