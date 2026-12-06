"""
File: topics.py
Description: Picks the topic and the kind of program for a new campaign.
    Our code chooses at random from the tier's lists in
    config/generation.toml, skipping
    topics used recently, and the LLM only ever sees the one chosen
    topic, so a repeat (another Pong) happens only by chance.
Author(s): Tyler Black
"""

import random
import re
from collections.abc import Sequence

_NOT_SLUG = re.compile(r"[^a-z0-9]+")
GENERATED_PREFIX = "gen"


def topic_slug(topic: str) -> str:
    """Return ``topic`` as a lowercase, dash-separated slug."""
    return _NOT_SLUG.sub("-", topic.casefold()).strip("-") or "campaign"


def generated_slug(tier: str, topic: str, content_hash: str) -> str:
    """Return the slug for a generated campaign.

    The topic is part of the slug so the picker can see which topics
    were used recently without the LLM ever seeing them.

    Args:
        tier: The difficulty value, for example ``"hard"``.
        topic: The topic the campaign was generated from.
        content_hash: Any hex digest of the campaign's content.

    Returns:
        For example ``"hard/gen-ascii-snake-1a2b3c4d"``.
    """
    return f"{tier}/{GENERATED_PREFIX}-{topic_slug(topic)}-{content_hash[:8]}"


def topic_of(slug: str) -> str | None:
    """Return the topic slug inside a generated slug, or None."""
    _, _, name = slug.partition("/")
    prefix = f"{GENERATED_PREFIX}-"
    if not name.startswith(prefix):
        return None
    return name[len(prefix) :].rsplit("-", 1)[0]


class TopicPicker:
    """Chooses topics at random, avoiding the ones used recently."""

    def __init__(self, rng: random.Random | None = None) -> None:
        """Use ``rng`` (a seeded one in tests) to choose."""
        self._rng = rng or random.Random()

    def pick(self, topics: Sequence[str], recent_slugs: Sequence[str]) -> str:
        """Return one topic, preferring those not in ``recent_slugs``.

        Args:
            topics: The tier's topic list.
            recent_slugs: Slugs of the tier's most recent campaigns.

        Returns:
            A topic from ``topics``. If every topic was used recently,
            any of them.
        """
        used = {topic_of(slug) for slug in recent_slugs}
        fresh = [topic for topic in topics if topic_slug(topic) not in used]
        return self._rng.choice(fresh or list(topics))

    def pick_shape(self, shapes: Sequence[str]) -> str:
        """Return one kind of program, at random, from the tier's list.

        Picked by our code, like the topic, so campaigns differ in
        structure and not only in story.
        """
        return self._rng.choice(list(shapes))
