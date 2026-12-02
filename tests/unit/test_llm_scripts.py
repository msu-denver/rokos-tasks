"""
File: test_llm_scripts.py
Description: Unit tests for the US11 command-line scripts:
    generate_campaigns (writes accepted campaigns, reports rejections and
    infrastructure stops), llm_tools (usage and spend), refill_pool (one
    pass and its error handling), and seed/validate_campaigns now reading
    content/campaigns/generated/ too. Nothing here calls an LLM.
Author(s): Tyler Black
"""

import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from scripts import (
    generate_campaigns,
    llm_tools,
    refill_pool,
    seed,
    validate_campaigns,
)
from src.business.difficulty import Difficulty
from src.business.llm.budget import BudgetExceededError
from src.business.llm.client import LlmUnavailableError
from src.business.llm.generator import GenerationResult

CAMPAIGN = {"title": "Tiny", "difficulty": "beginner", "stages": []}


class ScriptedGenerator:
    """Returns the results it was given, one per call."""

    def __init__(self, results: list[GenerationResult | Exception]) -> None:
        """Answer each generate() call with the next result or error."""
        self._results = list(results)
        self.topics: list[str] = []

    def generate(self, tier: Difficulty, topic: str) -> GenerationResult:
        """Return or raise the next scripted result."""
        self.topics.append(topic)
        result = self._results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def run_generate(
    tmp_path: Path,
    generator: ScriptedGenerator,
    count: int,
    capsys: pytest.CaptureFixture[str],
) -> tuple[int, str]:
    """Run generate_campaigns.main with fakes; return (code, output)."""
    with (
        patch.object(generate_campaigns, "db", MagicMock()),
        patch.object(
            generate_campaigns,
            "build_campaign_generator",
            return_value=generator,
        ),
        patch.object(generate_campaigns, "llm_mode", return_value="replay"),
    ):
        code = generate_campaigns.main(
            [
                "--tier",
                "beginner",
                "--count",
                str(count),
                "--out",
                str(tmp_path),
            ]
        )
    out = capsys.readouterr()
    return code, out.out + out.err


def test_generate_writes_accepted_and_reports_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Accepted campaigns are saved as JSON; rejections print a reason."""
    accepted = GenerationResult(
        Difficulty.BEGINNER, "Dice Roller", CAMPAIGN, log=["plan: 'Tiny'"]
    )
    rejected = GenerationResult(
        Difficulty.BEGINNER, "Thermostat", rejection="Stage 1: too weak"
    )
    code, output = run_generate(
        tmp_path, ScriptedGenerator([accepted, rejected]), 2, capsys
    )

    assert code == 0
    files = list((tmp_path / "beginner").glob("gen-dice-roller-*.json"))
    assert len(files) == 1
    assert json.loads(files[0].read_text()) == CAMPAIGN
    assert "ACCEPTED beginner 'Tiny'" in output
    assert "plan: 'Tiny'" in output
    assert "REJECTED beginner topic 'Thermostat': Stage 1: too weak" in output
    assert "1 of 2 accepted." in output
    assert "Spent: $0 (not live mode)." in output


def test_generate_stops_on_infrastructure_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """An LLM outage stops the run with exit code 1 and a message."""
    generator = ScriptedGenerator([LlmUnavailableError("Azure is down")])

    code, output = run_generate(tmp_path, generator, 1, capsys)

    assert code == 1
    assert "Stopped: Azure is down" in output


def test_file_pool_reads_recent_slugs_newest_first(tmp_path: Path) -> None:
    """Recent topics come from the newest files of the tier's folder."""
    folder = tmp_path / "easy"
    folder.mkdir()
    for index, name in enumerate(["gen-a-1", "gen-b-2", "gen-c-3"]):
        path = folder / f"{name}.json"
        path.write_text("{}")
        stamp = 1_000_000 + index
        os.utime(path, (stamp, stamp))
    pool = generate_campaigns.FilePool(tmp_path)

    assert pool.recent_slugs("easy", 2) == ["easy/gen-c-3", "easy/gen-b-2"]
    assert pool.recent_slugs("hard", 2) == []
    assert pool.count_fresh_validated("easy") == 0


def test_print_spend_live_shows_what_is_left(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """In live mode the money left under both caps is printed."""
    ledger = MagicMock()
    ledger.remaining.return_value = (12.5, 3.25)
    with patch.object(
        generate_campaigns, "build_budget_ledger", return_value=ledger
    ):
        generate_campaigns.print_spend("live")

    assert "Budget left: $12.50 total, $3.25 today." in capsys.readouterr().out


def test_llm_tools_rejects_unknown_command(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Anything but smoke or spend prints the usage line."""
    assert llm_tools.main(["explode"]) == 2
    assert "usage" in capsys.readouterr().err


def test_llm_tools_spend_prints_summary(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Spend prints one line per model and job, then what's left."""
    repo = MagicMock()
    repo.summary.return_value = [("gpt-5.4", "build", 3, 9000, 0.12)]
    ledger = MagicMock()
    ledger.remaining.return_value = (80.0, 9.5)
    with (
        patch.object(llm_tools, "db", MagicMock()),
        patch.object(llm_tools, "LlmUsageRepository", return_value=repo),
        patch.object(llm_tools, "build_budget_ledger", return_value=ledger),
    ):
        assert llm_tools.main(["spend"]) == 0

    output = capsys.readouterr().out
    assert "gpt-5.4" in output and "$0.1200" in output
    assert "Left: $80.00" in output and "$9.50" in output


def test_llm_tools_reports_a_stop(capsys: pytest.CaptureFixture[str]) -> None:
    """A budget stop is printed, with exit code 1."""
    with (
        patch.object(llm_tools, "db", MagicMock()),
        patch.object(
            llm_tools, "spend", side_effect=BudgetExceededError("cap hit")
        ),
    ):
        assert llm_tools.main(["spend"]) == 1
    assert "Stopped: cap hit" in capsys.readouterr().err


@pytest.mark.parametrize(
    "error",
    [
        BudgetExceededError("cap"),
        LlmUnavailableError("down"),
    ],
)
def test_refill_pass_logs_and_survives_errors(error: Exception) -> None:
    """A pass that hits the cap or an outage logs it and returns."""
    job = MagicMock()
    job.run_pass.side_effect = error
    with (
        patch.object(refill_pool, "build_pool_refill_job", return_value=job),
        patch.object(refill_pool, "db", MagicMock()) as fake_db,
    ):
        refill_pool.run_pass("http://runner:9000")
    fake_db.remove.assert_called_once()


def test_refill_pass_counts_accepted() -> None:
    """A normal pass runs the job once and cleans up the session."""
    job = MagicMock()
    job.run_pass.return_value = [
        GenerationResult(Difficulty.EASY, "Jukebox", CAMPAIGN),
        GenerationResult(Difficulty.EASY, "Jukebox", rejection="no"),
    ]
    with (
        patch.object(refill_pool, "build_pool_refill_job", return_value=job),
        patch.object(refill_pool, "db", MagicMock()),
    ):
        refill_pool.run_pass("http://runner:9000")
    job.run_pass.assert_called_once()


def test_seed_defaults_to_seed_and_generated_folders() -> None:
    """With no argument, seed loads the seeds and generated campaigns."""
    with patch.object(seed, "seed_campaigns", return_value=0) as seeder:
        assert seed.main(["scripts/seed.py"]) == 0
    folders = seeder.call_args.args[0]
    assert folders == [
        (seed.SEED_DIR, "seed"),
        (seed.GENERATED_DIR, "generated"),
    ]


def test_validate_campaigns_includes_generated_folder() -> None:
    """CI validates the committed generated campaigns like seeds."""
    assert Path("content/campaigns/generated") in (
        validate_campaigns.CAMPAIGN_DIRS
    )
