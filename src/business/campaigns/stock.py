"""
File: stock.py
Description: Counts the committed generated campaigns that stock each
    tier. A file counts only for the tier it declares, so a campaign in
    the wrong folder never makes a tier look stocked. Shared by
    `make validate-campaigns` and `generate_campaigns.py --fill`.
Author(s): Tyler Black
"""

import json
from dataclasses import dataclass, field
from pathlib import Path

from src.business.difficulty import Difficulty


@dataclass
class TierStock:
    """One tier folder's campaigns: those that count and those misfiled."""

    count: int = 0
    misfiled: list[tuple[Path, str]] = field(default_factory=list)


def declared_tier(path: Path) -> str | None:
    """Return the difficulty a campaign file declares, if it reads."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None  # Validation reports the broken file itself.
    difficulty = data.get("difficulty") if isinstance(data, dict) else None
    return difficulty if isinstance(difficulty, str) else None


def tier_stock(generated_dir: Path, tier: Difficulty) -> TierStock:
    """Count the campaigns in ``generated_dir``/<tier> that stock ``tier``.

    Args:
        generated_dir: The folder holding one subfolder per tier.
        tier: The tier to count.

    Returns:
        How many files declare ``tier``, and each file that declares
        another tier with the tier it declares.
    """
    stock = TierStock()
    for path in sorted((generated_dir / tier.value).glob("*.json")):
        declared = declared_tier(path)
        if declared == tier.value:
            stock.count += 1
        elif declared is not None:
            stock.misfiled.append((path, declared))
    return stock
