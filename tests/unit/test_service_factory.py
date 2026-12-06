"""
File: test_service_factory.py
Description: Unit tests for business-layer service factory functions.
Author(s): Tyler Black, Richard Hall, Steph Rivera
"""

from unittest.mock import MagicMock

import pytest

from src.business.auth_service import AuthService
from src.business.dialogue_service import DialogueService
from src.business.leaderboard_service import LeaderboardService
from src.business.service_factory import (
    build_auth_service,
    build_dialogue_service,
    build_leaderboard_service,
)
from src.data.database import Database
from src.data.repositories.run_repository import RunRepository
from src.data.repositories.user_repository import UserRepository


def test_build_auth_service_wires_user_repository(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify build_auth_service constructs AuthService with UserRepository."""
    fake_session = MagicMock()
    monkeypatch.setattr(
        Database, "session", property(lambda _self: fake_session)
    )

    service = build_auth_service()

    assert isinstance(service, AuthService)
    assert isinstance(service._user_repository, UserRepository)
    assert service._user_repository._session is fake_session


def test_build_leaderboard_service_wires_run_repository(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify the leaderboard service reads runs through the session."""
    fake_session = MagicMock()
    monkeypatch.setattr(
        Database, "session", property(lambda _self: fake_session)
    )

    service = build_leaderboard_service()

    assert isinstance(service, LeaderboardService)
    assert isinstance(service._runs, RunRepository)
    assert service._runs._session is fake_session


def test_build_dialogue_service_reuses_instance() -> None:
    """Verify dialogue content is cached across factory calls."""
    first = build_dialogue_service()
    second = build_dialogue_service()

    assert isinstance(first, DialogueService)
    assert first is second
