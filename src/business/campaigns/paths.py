"""
File: paths.py
Description: Where the committed campaign files live, and the test for the
    one folder whose files are trusted. Shared by the seed, validate, and
    generate scripts, so they agree on which files may be played on the
    host and which only in the runner.
Author(s): Richard Hall
"""

from pathlib import Path

# Relative to the repository root, which is where make runs the scripts.
# Hand-written campaigns: trusted, and the only files played on the host.
SEED_DIR = Path("content/campaigns/seed")
# Reviewed LLM-written campaigns: played only in the runner sandbox.
GENERATED_DIR = Path("content/campaigns/generated")


def in_seed_folder(path: Path, seed_dir: Path = SEED_DIR) -> bool:
    """Return True if ``path`` is the seed folder or inside it.

    Links are followed first, so a link that points into the seed folder
    counts as being in it.

    Args:
        path: A file or folder.
        seed_dir: The seed folder, when it isn't the working directory's.

    Returns:
        Whether ``path`` resolves to the seed folder or something in it.
    """
    seed = seed_dir.resolve()
    target = path.resolve()
    return target == seed or seed in target.parents
