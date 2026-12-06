"""
File: llm_tools.py
Description: Two small LLM commands for humans. "smoke" (make llm-smoke)
    makes one tiny live call to prove the Azure setup works and prints its
    cost. "spend" (make llm-spend) prints the ledger: spend per model and
    job, and what is left under each cap. Only "smoke" calls Azure.
Author(s): Tyler Black
"""

import os
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from src.business.config_files import ConfigError  # noqa: E402
from src.business.llm.budget import BudgetExceededError  # noqa: E402
from src.business.llm.client import (  # noqa: E402
    LlmError,
    LlmRequest,
    build_llm_client,
    llm_mode,
)
from src.business.llm.schemas import SMOKE_SCHEMA  # noqa: E402
from src.business.llm.settings import load_llm_settings  # noqa: E402
from src.business.service_factory import build_budget_ledger  # noqa: E402
from src.data.database import db  # noqa: E402
from src.data.repositories.llm_usage_repository import (  # noqa: E402
    LlmUsageRepository,
)

DEFAULT_DATABASE_URL = (
    "postgresql+psycopg://rokos:rokos@localhost:5433/rokos_tasks"
)
SMOKE_REQUEST = LlmRequest(
    role="smoke",
    purpose="smoke",
    system="You are a connectivity check.",
    user='Reply with {"reply": "ready"}.',
    schema_name="smoke",
    schema=SMOKE_SCHEMA,
)


def smoke() -> int:
    """Make one tiny live call and print what it cost."""
    if llm_mode() != "live":
        print("make llm-smoke runs only with LLM_MODE live.", file=sys.stderr)
        return 1
    settings = load_llm_settings()
    client = build_llm_client(settings, lambda: build_budget_ledger(settings))
    reply = client.complete(SMOKE_REQUEST)
    cost = build_budget_ledger(settings).cost_of(reply.usage)
    print(f"Azure replied {reply.data}. That call cost ${cost:.6f}.")
    return 0


def spend() -> int:
    """Print spend per model and job, and what's left under the caps."""
    settings = load_llm_settings()
    for model, purpose, calls, tokens, cost in LlmUsageRepository(
        db.session
    ).summary():
        print(
            f"{model:16} {purpose:8} {calls:5} calls {tokens:9} tokens "
            f"${cost:.4f}"
        )
    total_left, today_left = build_budget_ledger(settings).remaining()
    print(
        f"Left: ${total_left:.2f} of ${settings.total_budget_usd:.2f} "
        f"total, ${today_left:.2f} of ${settings.daily_budget_usd:.2f} "
        "today."
    )
    return 0


def main(argv: list[str]) -> int:
    """Run ``smoke`` or ``spend``; return an exit code."""
    commands = {"smoke": smoke, "spend": spend}
    if len(argv) != 1 or argv[0] not in commands:
        print("usage: llm_tools.py smoke|spend", file=sys.stderr)
        return 2
    db.init(os.getenv("DATABASE_URL", DEFAULT_DATABASE_URL))
    try:
        return commands[argv[0]]()
    except (BudgetExceededError, ConfigError, LlmError) as error:
        print(f"Stopped: {error}", file=sys.stderr)
        return 1
    finally:
        db.remove()


if __name__ == "__main__":  # pragma: no cover - thin CLI entrypoint
    sys.exit(main(sys.argv[1:]))
