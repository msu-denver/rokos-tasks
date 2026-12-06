"""
File: validate_dialogue.py
Description: Validates the Overlord dialogue content for local checks and CI.
Author(s): Steph Rivera
"""

import sys
from pathlib import Path

from src.business.dialogue_service import (
    DEFAULT_DIALOGUE_PATH,
    DialogueService,
    DialogueValidationError,
)


def main(path: Path = DEFAULT_DIALOGUE_PATH) -> int:
    """Validate the dialogue file and return an exit code."""
    try:
        DialogueService(path)
    except DialogueValidationError as error:
        print(f"Dialogue validation failed: {error}")
        return 1

    print("Overlord dialogue is valid.")
    return 0


if __name__ == "__main__":  # pragma: no cover - thin CLI entrypoint
    sys.exit(main())
