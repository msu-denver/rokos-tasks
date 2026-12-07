"""
File: test_scripts.py
Description: Unit tests for the validate_campaigns and seed scripts.
Author(s): Tyler Black
"""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy.exc import SQLAlchemyError

from scripts import seed, validate_campaigns
from src.business.campaigns.check_runner import (
    TrustedSeedPlayer,
    host_play_supported,
)
from src.business.campaigns.seed_loader import CampaignValidationError

FIXTURE_PATH = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "campaigns"
    / "valid_beginner.json"
)


class TestValidateCampaignsScript:
    """Tests for validate_campaigns CLI utility."""

    def test_validate_all_empty_directory(self, tmp_path: Path) -> None:
        """Verify exits 1 when the named campaign file does not exist."""
        ret = validate_campaigns.main(
            ["scripts/validate_campaigns.py", str(tmp_path / "none.json")]
        )
        assert ret == 1

    def test_validate_valid_file(
        self, monkeypatch: pytest.MonkeyPatch, local_runner: str
    ) -> None:
        """Verify exits 0 on valid campaign fixture."""
        # The fixture is outside the seed folder, so the script plays it
        # in the runner. Where this machine can play programs that is the
        # in-process runner, so the unit tests need no Docker; Windows
        # can't, so there the script still reaches the Docker runner.
        if host_play_supported():
            monkeypatch.setenv("RUNNER_URL", local_runner)
        ret = validate_campaigns.main(
            ["scripts/validate_campaigns.py", str(FIXTURE_PATH)]
        )
        assert ret == 0

    def test_validate_notes_skipped_checks_on_windows(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """On Windows, the script says which checks it couldn't run."""
        # A seed, because only seeds are played on the host: a file from
        # anywhere else goes to the runner and never takes this path.
        seed_file = (
            validate_campaigns.SEED_DIR / "beginner" / "traffic_light.json"
        )
        with (
            patch(
                "scripts.validate_campaigns.host_play_supported",
                return_value=False,
            ),
            patch(
                "src.business.campaigns.validator.host_play_supported",
                return_value=False,
            ),
            patch.object(TrustedSeedPlayer, "grade") as grade,
        ):
            ret = validate_campaigns.main(
                ["scripts/validate_campaigns.py", str(seed_file)]
            )
        assert ret == 0
        assert "CI runs every check" in capsys.readouterr().out
        grade.assert_not_called()

    def test_validate_invalid_file(self, tmp_path: Path) -> None:
        """Verify exits 1 when validation fails."""
        data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        data["difficulty"] = "super_hard"
        bad_file = tmp_path / "invalid.json"
        bad_file.write_text(json.dumps(data), encoding="utf-8")

        ret = validate_campaigns.main(
            ["scripts/validate_campaigns.py", str(bad_file)]
        )
        assert ret == 1

    def test_stock_warnings_name_each_short_tier(self, tmp_path: Path) -> None:
        """A tier below the stock target gets a warning that says the fix."""
        for tier, count in (("beginner", 3), ("easy", 1)):
            (tmp_path / tier).mkdir()
            for number in range(count):
                (tmp_path / tier / f"gen-{number}.json").write_text(
                    json.dumps({"difficulty": tier})
                )

        warnings = validate_campaigns.stock_warnings(tmp_path, 3)

        assert len(warnings) == 5
        assert "1 generated campaign(s)" in warnings[0]
        assert "make stock-local TIER=easy" in warnings[0]
        assert all("beginner" not in warning for warning in warnings)

    def test_stock_counts_only_the_folders_own_tier(
        self, tmp_path: Path
    ) -> None:
        """Beginner campaigns in the Hard folder don't stock Hard."""
        (tmp_path / "hard").mkdir()
        for number in range(3):
            (tmp_path / "hard" / f"gen-{number}.json").write_text(
                json.dumps({"difficulty": "beginner"})
            )
        (tmp_path / "hard" / "broken.json").write_text("{not json")

        problems = validate_campaigns.misfiled_problems(tmp_path)
        warnings = validate_campaigns.stock_warnings(tmp_path, 3)

        assert len(problems) == 3
        assert all("declares difficulty 'beginner'" in p for p in problems)
        assert any("hard] 0 generated campaign(s)" in w for w in warnings)

    def test_short_stock_warns_but_passes(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A tier short of stock is printed but doesn't fail validation."""
        with (
            patch.object(validate_campaigns, "CAMPAIGN_DIRS", ()),
            patch.object(
                validate_campaigns, "misfiled_problems", return_value=[]
            ),
            patch.object(
                validate_campaigns,
                "stock_warnings",
                return_value=["[easy] 0 generated campaign(s)"],
            ),
        ):
            ret = validate_campaigns.main(["scripts/validate_campaigns.py"])

        assert ret == 0
        assert (
            "Warning: [easy] 0 generated campaign(s)"
            in capsys.readouterr().out
        )

    def test_misfiled_campaign_fails_the_full_run(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        """A campaign in the wrong tier's folder still fails validation."""
        with (
            patch.object(validate_campaigns, "CAMPAIGN_DIRS", ()),
            patch.object(
                validate_campaigns,
                "misfiled_problems",
                return_value=["[hard/x.json] declares difficulty 'easy'"],
            ),
            patch.object(
                validate_campaigns, "stock_warnings", return_value=[]
            ),
        ):
            ret = validate_campaigns.main(["scripts/validate_campaigns.py"])

        assert ret == 1
        assert "declares difficulty 'easy'" in capsys.readouterr().out


class TestSeedScript:
    """Tests for seed CLI utility."""

    @pytest.mark.parametrize(
        "error",
        [
            SQLAlchemyError("db error"),
            CampaignValidationError(["validation failed"]),
            json.JSONDecodeError("bad json", "{", 0),
            OSError("file error"),
        ],
    )
    def test_seed_failure_rolls_back(
        self, tmp_path: Path, error: Exception
    ) -> None:
        """Verify database transaction rolls back on expected errors."""
        mock_session = MagicMock()
        mock_db = MagicMock()
        mock_db.session = mock_session
        with patch("scripts.seed.db", mock_db):
            with patch("scripts.seed.SeedLoader") as mock_loader_cls:
                mock_loader_cls.return_value.load_directory.side_effect = error
                ret = seed.main(["scripts/seed.py", str(tmp_path)])
                assert ret == 1
                mock_session.rollback.assert_called_once()
                mock_db.remove.assert_called_once()

    def test_seed_unhandled_exception_raises(self, tmp_path: Path) -> None:
        """Verify unhandled exceptions bubble up instead of being caught."""
        mock_session = MagicMock()
        mock_db = MagicMock()
        mock_db.session = mock_session
        with patch("scripts.seed.db", mock_db):
            with patch("scripts.seed.SeedLoader") as mock_loader_cls:
                mock_loader_cls.return_value.load_directory.side_effect = (
                    RuntimeError("unexpected boom")
                )
                with pytest.raises(RuntimeError):
                    seed.main(["scripts/seed.py", str(tmp_path)])

    def test_seed_success(self, tmp_path: Path) -> None:
        """Verify successful seeding commits transaction."""
        mock_session = MagicMock()
        mock_db = MagicMock()
        mock_db.session = mock_session
        with patch("scripts.seed.db", mock_db):
            with patch("scripts.seed.SeedLoader") as mock_loader_cls:
                mock_loader_cls.return_value.load_directory.return_value = [
                    MagicMock()
                ]
                ret = seed.main(["scripts/seed.py", str(tmp_path)])
                assert ret == 0
                mock_session.commit.assert_called_once()
                mock_db.remove.assert_called_once()
