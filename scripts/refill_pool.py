"""
File: refill_pool.py
Description: The background pool refill job's process (the "refill"
    Compose service, started with the rest of the stack). Every interval
    it tops each tier up to its target stock of campaigns. It does
    nothing unless LLM_MODE is live, and it pauses at the budget cap.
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
# Seconds between passes until config/generation.toml has been read.
DEFAULT_INTERVAL_SECONDS = 60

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


def next_interval(last: int) -> int:
    """Return the configured seconds between passes, or ``last``.

    A config file saved mid-edit with a mistake must not stop the job:
    it keeps the last good interval, and the next pass reports the error.
    """
    try:
        return load_generation_settings().interval_seconds
    except ConfigError as error:
        logger.error("keeping a %d second interval: %s", last, error)
        return last


def main(argv: list[str]) -> int:
    """Refill forever (or once with --once); return an exit code."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    if llm_mode() != "live":
        logger.info("LLM_MODE isn't live, so the refill job does nothing")
        return 0
    db.init(os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL))
    runner_url = os.getenv("RUNNER_URL", DEFAULT_RUNNER_URL)
    interval = DEFAULT_INTERVAL_SECONDS
    while True:
        run_pass(runner_url)
        if "--once" in argv:
            return 0
        interval = next_interval(interval)
        time.sleep(interval)


if __name__ == "__main__":  # pragma: no cover - thin CLI entrypoint
    sys.exit(main(sys.argv[1:]))
