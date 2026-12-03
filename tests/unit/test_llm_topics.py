"""
File: test_llm_topics.py
Description: Tests generated slug formatting and recent-topic avoidance.
Author(s): Tyler Black
"""

import random

import pytest

from src.business.llm.topics import (
    TopicPicker,
    generated_slug,
    topic_of,
    topic_slug,
)


@pytest.mark.parametrize(
    ("topic", "slug"),
    [
        ("  ASCII / Snake 2! ", "ascii-snake-2"),
        ("Straße", "strasse"),
        ("?!", "campaign"),
    ],
)
def test_topic_slug(topic: str, slug: str) -> None:
    """Case-fold topics, collapse separators, and handle empty slugs."""
    assert topic_slug(topic) == slug


def test_generated_slug_round_trip() -> None:
    """Recover a dashed topic from a generated slug with a short hash."""
    slug = generated_slug("hard", "ASCII Snake", "1a2b3c4d5e6f")
    assert slug == "hard/gen-ascii-snake-1a2b3c4d"
    assert topic_of(slug) == "ascii-snake"
    assert topic_of("hard/ascii-snake") is None


def test_picker_prefers_unused_topics() -> None:
    """Exclude generated recent topics while ignoring seed slugs."""
    topics = ("ASCII Snake", "Tetris Lite")
    recent = ["hard/gen-ascii-snake-12345678", "hard/tetris-lite"]
    assert TopicPicker(random.Random(0)).pick(topics, recent) == "Tetris Lite"


def test_picker_falls_back_when_all_topics_are_recent() -> None:
    """Choose from the entire tier when there are no fresh topics."""
    topics = ("ASCII Snake", "Tetris Lite")
    recent = [generated_slug("hard", topic, "12345678") for topic in topics]
    expected = random.Random(0).choice(topics)
    assert TopicPicker(random.Random(0)).pick(topics, recent) == expected


def test_pick_shape_chooses_from_the_tier_list() -> None:
    """The kind of program is picked by our code, from the given list."""
    shapes = ["a board game on a grid", "a list or inventory manager"]
    picked = {
        TopicPicker(random.Random(seed)).pick_shape(shapes)
        for seed in range(20)
    }
    assert picked == set(shapes)
